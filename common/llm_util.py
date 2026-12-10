import logging
import os
import threading
from dataclasses import dataclass, field
from functools import lru_cache

from langchain_core.callbacks import BaseCallbackHandler

from model.db_connection_pool import get_db_pool
from model.db_models import TAiModel

logger = logging.getLogger(__name__)

# ── C1：LLM usage 采集（token 预算度量的数据基础） ──────────────
# 进程级统计：model → 累计次数/输入/输出/缓存命中 token。
# cached_tokens 来源：dashscope 兼容模式返回 usage.prompt_tokens_details.cached_tokens；
# deepseek 官方返回 usage.prompt_cache_hit_tokens（LangChain 集成解析进 token_usage 的
# 字段名可能不同，两处都读，取非零者）。
_llm_usage_lock = threading.Lock()
_llm_usage_stats: dict[str, dict] = {}


class _UsageCallbackHandler(BaseCallbackHandler):
    """采集每次 LLM 调用的 token usage（含缓存命中），写入进程级统计 + 日志。"""

    def on_llm_end(self, response, **kwargs):
        try:
            llm_output = response.llm_output or {}
            token_usage = llm_output.get("token_usage") or {}
            model_name = llm_output.get("model_name") or "unknown"

            prompt_tokens = int(token_usage.get("prompt_tokens") or 0)
            completion_tokens = int(token_usage.get("completion_tokens") or 0)

            # 缓存命中 token：优先 usage.prompt_tokens_details.cached_tokens，
            # 兼容 deepseek 官方字段 prompt_cache_hit_tokens（dashscope 兼容层可能透传）
            cached_tokens = 0
            details = token_usage.get("prompt_tokens_details") or {}
            if isinstance(details, dict):
                cached_tokens = int(details.get("cached_tokens") or 0)
            if not cached_tokens:
                cached_tokens = int(token_usage.get("prompt_cache_hit_tokens") or 0)

            with _llm_usage_lock:
                stat = _llm_usage_stats.setdefault(
                    model_name,
                    {
                        "calls": 0,
                        "prompt_tokens": 0,
                        "cached_tokens": 0,
                        "completion_tokens": 0,
                    },
                )
                stat["calls"] += 1
                stat["prompt_tokens"] += prompt_tokens
                stat["cached_tokens"] += cached_tokens
                stat["completion_tokens"] += completion_tokens

            if prompt_tokens or completion_tokens:
                logger.info(
                    "LLM usage: model=%s prompt=%d cached=%d completion=%d "
                    "(缓存命中率=%.1f%%)",
                    model_name,
                    prompt_tokens,
                    cached_tokens,
                    completion_tokens,
                    (cached_tokens / prompt_tokens * 100) if prompt_tokens else 0,
                )
        except Exception as e:  # 采集失败不影响主流程
            logger.debug("LLM usage 采集失败: %s", e)


_usage_handler = _UsageCallbackHandler()


def get_llm_usage_stats() -> dict[str, dict]:
    """返回进程级 LLM usage 统计快照（按模型名分组）。"""
    with _llm_usage_lock:
        return {k: dict(v) for k, v in _llm_usage_stats.items()}


def reset_llm_usage_stats() -> None:
    """清零 LLM usage 统计（新一轮统计前调用）。"""
    with _llm_usage_lock:
        _llm_usage_stats.clear()

# 默认超时时间:30分钟
DEFAULT_LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", 30 * 60))
# 多模型 fallback 链开关（M1）：主模型故障时自动切备用模型
LLM_FALLBACK_ENABLED = os.getenv("LLM_FALLBACK_ENABLED", "true").lower() not in {
    "0",
    "false",
    "no",
}
DISABLE_QWEN_THINKING = os.getenv("LLM_DISABLE_QWEN_THINKING", "true").lower() not in {
    "0",
    "false",
    "no",
}


@dataclass(frozen=True)
class _ModelConfig:
    """默认模型配置快照（不可变，适合缓存）"""

    supplier: int
    base_model: str
    api_key: str | None
    api_domain: str
    protocol: int
    name: str


@lru_cache(maxsize=1)
def _get_default_model_config() -> _ModelConfig:
    """获取默认 LLM 模型配置（缓存避免每次调用都查库）"""
    with get_db_pool().get_session() as session:
        model = (
            session
            .query(TAiModel)
            .filter(TAiModel.default_model, TAiModel.model_type == 1)
            .first()
        )
        if not model:
            raise ValueError("No default AI model configured in database.")
        return _ModelConfig(
            supplier=model.supplier,
            base_model=model.base_model,
            api_key=model.api_key,
            api_domain=model.api_domain,
            protocol=model.protocol,
            name=model.name,
        )


@lru_cache(maxsize=1)
def _get_fallback_model_config() -> _ModelConfig | None:
    """获取备用 LLM 模型配置（M1 fallback 链）。

    优先返回前端显式标记的备选模型（fallback_model=True）；
    无显式标记时回退到默认模型以外的第一个启用模型（兼容旧数据）。
    """
    with get_db_pool().get_session() as session:
        models = (
            session
            .query(TAiModel)
            .filter(TAiModel.model_type == 1)
            .order_by(TAiModel.id.asc())
            .all()
        )
        # 显式备选优先
        for m in models:
            if m.fallback_model and m.status == 1:
                return _ModelConfig(
                    supplier=m.supplier,
                    base_model=m.base_model,
                    api_key=m.api_key,
                    api_domain=m.api_domain,
                    protocol=m.protocol,
                    name=m.name,
                )
        # 兼容旧数据：默认模型以外的第一个启用模型
        for m in models:
            if m.default_model:
                continue
            if m.status != 1:
                continue
            return _ModelConfig(
                supplier=m.supplier,
                base_model=m.base_model,
                api_key=m.api_key,
                api_domain=m.api_domain,
                protocol=m.protocol,
                name=m.name,
            )
    return None


def build_openai_extra_body(
    model_name: str | None,
    supplier: int | None = None,
    base_url: str | None = None,
):
    """为 OpenAI-compatible 客户端构造额外参数，默认禁用思考能力。

    仅对支持 enable_thinking 参数的供应商生效：
    - 阿里云百炼 (dashscope/aliyuncs)：qwen、deepseek 等模型默认开启思考链，
      不关闭会显著拖慢 SQL 生成等任务（实测 deepseek-v4-pro 耗时翻倍）。
    - 其它供应商（OpenAI 原生、DeepSeek 官方等）不传，避免未知参数报错。
    """
    if not DISABLE_QWEN_THINKING:
        return None

    normalized_model = (model_name or "").lower()
    normalized_url = (base_url or "").lower()
    is_dashscope = (
        "dashscope.aliyuncs.com" in normalized_url or "aliyuncs.com" in normalized_url
    )
    if supplier == 6 or "qwen" in normalized_model or is_dashscope:
        return {"enable_thinking": False}

    return None


def _build_openai(model_name, temperature, base_url, api_key, timeout, supplier):
    """构造 OpenAI-compatible LLM 客户端"""
    try:
        from langchain_openai import ChatOpenAI
    except Exception as e:
        logger.error("Failed to import ChatOpenAI: %s", e)
        raise

    return ChatOpenAI(
        model=model_name,
        temperature=temperature,
        base_url=base_url,
        api_key=api_key or "empty",
        timeout=timeout,
        extra_body=build_openai_extra_body(model_name, supplier, base_url),
        callbacks=[_usage_handler],
    )


def _build_ollama(model_name, temperature, base_url, timeout):
    """构造 Ollama LLM 客户端"""
    try:
        from langchain_ollama import ChatOllama
    except Exception as e:
        logger.warning("Failed to import ChatOllama, fallback to ChatOpenAI: %s", e)
        return _build_openai(model_name, temperature, base_url, "empty", timeout, None)

    return ChatOllama(
        model=model_name,
        temperature=temperature,
        base_url=base_url,
        timeout=timeout,
        callbacks=[_usage_handler],
    )


def clear_llm_cache():
    """清除默认模型配置缓存（模型配置变更后调用）"""
    _get_default_model_config.cache_clear()
    _get_fallback_model_config.cache_clear()


def _build_llm_from_config(
    config: _ModelConfig,
    temperature: float,
    timeout: int,
):
    """根据模型配置构造 LLM 实例（供主模型与 fallback 复用）。"""
    # 目前统一将 Qwen 也视为通过 OpenAI 协议接入
    if config.supplier == 3:
        model_type = "ollama"
    else:
        model_type = "openai"

    builders = {
        "openai": lambda: _build_openai(
            config.base_model,
            temperature,
            config.api_domain,
            config.api_key,
            timeout,
            config.supplier,
        ),
        "ollama": lambda: _build_ollama(
            config.base_model,
            temperature,
            config.api_domain,
            timeout,
        ),
    }

    builder = builders.get(model_type, builders["openai"])
    return builder()


def get_llm(temperature=0.75, timeout=None):
    """
    获取LLM模型
    :param temperature: 温度参数
    :param timeout: 超时时间（秒），默认使用环境变量 LLM_TIMEOUT
    :return: LLM模型实例
    """
    config = _get_default_model_config()

    try:
        temperature = float(temperature)
    except ValueError:
        temperature = 0.75

    if timeout is None:
        timeout = DEFAULT_LLM_TIMEOUT
    else:
        try:
            timeout = int(timeout)
        except (ValueError, TypeError):
            timeout = DEFAULT_LLM_TIMEOUT

    llm = _build_llm_from_config(config, temperature, timeout)

    # ── M1 多模型 fallback 链：主模型故障时自动切备用模型 ──
    # fallback 触发条件默认任何异常（不配 catch 过滤）；无备用模型时行为与现状完全一致
    if LLM_FALLBACK_ENABLED:
        try:
            fallback_config = _get_fallback_model_config()
        except Exception as e:
            logger.warning("获取备用模型配置失败，跳过 fallback: %s", e)
            fallback_config = None
        if fallback_config is not None:
            from langchain_core.runnables import RunnableWithFallbacks

            fallback_llm = _build_llm_from_config(fallback_config, temperature, timeout)
            llm = RunnableWithFallbacks(runnable=llm, fallbacks=[fallback_llm])

    return llm
