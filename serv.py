import asyncio
import os

# 避免本地向量/Embedding 库重复初始化 OpenMP 导致崩溃或卡死
# 参考错误: "OMP: Error #15: Initializing libomp.dylib, but found libomp.dylib already initialized."
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

from sanic import Sanic
from sanic.response import empty
from sanic.worker.manager import WorkerManager

# 设置 worker 启动超时时间（单位：0.1秒）
# 设置为 180 秒（1800 * 0.1秒），允许 workers 有足够时间完成启动
startup_timeout_seconds = int(os.getenv("SANIC_WORKER_STARTUP_TIMEOUT", 180))
WorkerManager.THRESHOLD = startup_timeout_seconds * 10  # 转换为 0.1 秒单位

import controllers
from common.route_utility import autodiscover
from config.load_env import load_env

# 加载配置文件
load_env()

# 确保日志配置在 Sanic 启动前已正确加载
import logging

root_logger = logging.getLogger()
if not root_logger.handlers:
    # 如果 root logger 没有 handlers，说明配置加载失败，使用备用配置
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)-8s | %(asctime)s | [PID:%(process)d] | %(filename)s:%(lineno)d | %(funcName)s() | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )

app = Sanic("Aix-DB", configure_logging=False)


# 确保在每个 worker 启动时都重新加载日志配置
@app.before_server_start
async def ensure_logging_config(app, loop):
    """
    在每个 worker 启动时确保日志配置正确
    Sanic 使用多进程模式时，每个 worker 都会重新加载代码，需要确保日志配置正确
    """
    import logging

    from config.load_env import load_env

    # 重新加载日志配置（如果被覆盖了）
    root_logger = logging.getLogger()

    # 如果 root logger 没有 handlers 或者级别不对，重新加载配置
    if not root_logger.handlers or root_logger.level > logging.INFO:
        # 重新加载日志配置
        load_env()
        root_logger = logging.getLogger()
        root_logger.setLevel(logging.INFO)
        logging.info(
            "✅ [SERV] Logging configuration reloaded in worker - handlers: %d, level: %s",
            len(root_logger.handlers),
            root_logger.level,
        )


@app.before_server_start
async def init_memory_store(app, loop):
    """在每个 worker 启动时初始化记忆存储与 checkpoint（需在异步上下文中创建）"""
    store_type = os.getenv("MEMORY_STORE_TYPE", "memory").lower()
    if store_type == "postgres":
        from common.memory_store import (
            setup_postgres_checkpointer,
            setup_postgres_store,
        )

        await setup_postgres_store()
        await setup_postgres_checkpointer()


@app.before_server_start
async def seed_skill_defaults(app, loop):
    """t_skill 空表时插入内置技能（幂等；表未创建时静默跳过）"""
    from multiAgent.skills.registry import SkillRegistry

    await asyncio.to_thread(SkillRegistry.seed_default_skills)


@app.before_server_start
async def start_event_consumer(app, loop):
    """启动全局事件消费者（L2：有界队列背压，请求级 emit_fn 统一异步消费）"""
    from multiAgent.workflows.events import start_event_consumer

    start_event_consumer()


@app.before_server_start
async def start_checkpoint_cleanup(app, loop):
    """每日一次 checkpoint TTL 清理（C2）：删除超过保留期未活跃会话的 checkpoint 行。

    单 worker 执行锁（进程级）防多 worker 并发删；清理失败只记日志不影响启动。
    """
    from common.memory_store import cleanup_stale_checkpoints

    async def _daily_cleanup():
        while True:
            try:
                await asyncio.to_thread(cleanup_stale_checkpoints)
            except Exception as e:
                logging.getLogger(__name__).error("checkpoint 清理任务异常: %s", e)
            await asyncio.sleep(24 * 3600)

    app.ctx.checkpoint_cleanup_task = asyncio.create_task(_daily_cleanup())


@app.before_server_start
async def preload_ai_models(app, loop):
    """
    在每个 worker 启动时预热 AI 模型
    - Embedding 模型：文本向量化，用于表结构检索
    - Rerank 模型：重排序，优化检索结果
    预热后可避免首次请求时重新加载模型，减少响应延迟
    """
    import logging

    logger = logging.getLogger(__name__)

    # 1. 预热 Embedding 模型
    try:
        from common.local_embedding import EMBEDDING_MODEL_PATH, preload_embedding_model
        if EMBEDDING_MODEL_PATH:
            logger.info("🚀 开始预热 Embedding 模型...")
            if preload_embedding_model():
                logger.info("✅ Embedding 模型预热完成")
            else:
                logger.warning("⚠️ Embedding 模型预热失败，将在使用时再加载")
        else:
            logger.info("⏭️ 未配置 EMBEDDING_MODEL_PATH，跳过 Embedding 模型预热")
    except Exception as e:
        logger.error("Embedding 模型预热异常: %s", e)

    # 2. 预热 Rerank 模型
    try:
        from common.local_rerank import RERANK_MODEL_PATH, preload_rerank_model
        if RERANK_MODEL_PATH:
            logger.info("🚀 开始预热 Rerank 模型...")
            if preload_rerank_model():
                logger.info("✅ Rerank 模型预热完成")
            else:
                logger.warning("⚠️ Rerank 模型预热失败，将在使用时再加载")
        else:
            logger.info("⏭️ 未配置 RERANK_MODEL_PATH，跳过 Rerank 模型预热")
    except Exception as e:
        logger.error("Rerank 模型预热异常: %s", e)


@app.after_server_stop
async def close_memory_store(app, loop):
    task = getattr(app.ctx, "checkpoint_cleanup_task", None)
    if task:
        task.cancel()
    from multiAgent.workflows.events import stop_event_consumer

    stop_event_consumer()
    from common.memory_store import teardown_store
    await teardown_store()


autodiscover(
    app,
    controllers,
    recursive=True,
)

# 设置 worker 状态 TTL，优先使用环境变量
app.config.SANIC_WORKER_STATE_TTL = int(os.getenv("SANIC_WORKER_STATE_TTL", 120))

# SSE 流式响应超时设置（DeepAgent 报告生成可能耗时较长）
# 超时链路：LLM(15min) < TASK(30min) < RESPONSE_TIMEOUT(35min) < 前端 fetch(36min)
app.config.RESPONSE_TIMEOUT = int(os.getenv("SANIC_RESPONSE_TIMEOUT", 2100))  # 35分钟
app.config.REQUEST_TIMEOUT = int(os.getenv("SANIC_REQUEST_TIMEOUT", 300))  # 5分钟
app.config.KEEP_ALIVE_TIMEOUT = int(os.getenv("SANIC_KEEP_ALIVE_TIMEOUT", 120))  # 2分钟

# 添加api docs
app.extend(
    config={
        "OAS_UI_DEFAULT": "swagger",
        "OAS_VERSION": "3.1.0",
        "OAS_TITLE": "Aix-DB API",
        "OAS_DESCRIPTION": "Aix-DB API 接口文档",
        "OAS_VERSION_STRING": "1.0.0",
    }
)

app.route("/")(lambda _: empty())


def get_server_config():
    """获取服务器配置参数"""
    return {
        "host": os.getenv("SERVER_HOST", "0.0.0.0"),
        "port": int(os.getenv("SERVER_PORT", 8088)),
        "workers": int(os.getenv("SERVER_WORKERS", 2)),
        "auto_reload": False,
    }


if __name__ == "__main__":
    config = get_server_config()
    app.run(**config)
