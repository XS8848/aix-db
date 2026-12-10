"""用户级长期记忆（C3）：t_agent_memory 表激活。

计划锚点 langmem MemoryManager（pyproject 已含 langmem>=0.0.30），但已装版本
API 已漂移（无 MemoryManager 类）；t_agent_memory 表 schema 为 langmem 兼容格式
(namespace/key/content/embedding)。本模块直接读写该表，实现同等的
save_user_preference / load_user_preferences，先落地后灰度（AGENT_MEMORY_ENABLED 默认 false）。
"""

import json
import logging
import uuid
from datetime import datetime

logger = logging.getLogger(__name__)

# 记忆开关：默认关闭，先落地后灰度（AGENT_MEMORY_ENABLED=true 开启）
def _env_enabled() -> bool:
    import os

    return os.getenv("AGENT_MEMORY_ENABLED", "false").lower() in ("true", "1", "yes")


AGENT_MEMORY_ENABLED = _env_enabled()

# 用户偏好记忆命名空间（与 langmem 语义 namespace 对齐）
PREFERENCE_NAMESPACE = "user:preference"


def _make_namespace(user_id: int) -> str:
    return f"{PREFERENCE_NAMESPACE}:{user_id}"


def save_user_preference(
    user_id: int,
    key: str,
    value: str | dict,
    embedding: list[float] | None = None,
) -> bool:
    """保存/更新一条用户偏好记忆（按 namespace+key 去重 upsert）。

    返回是否写入成功；表不存在或异常返回 False（不阻塞主流程）。
    """
    if not AGENT_MEMORY_ENABLED or not user_id:
        return False
    try:
        from model.db_connection_pool import get_db_pool
        from model.db_models import TAgentMemory

        content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        now = datetime.now()
        with get_db_pool().get_session() as session:
            existing = (
                session.query(TAgentMemory)
                .filter(
                    TAgentMemory.user_id == user_id,
                    TAgentMemory.namespace == _make_namespace(user_id),
                    TAgentMemory.key == key,
                )
                .first()
            )
            if existing:
                existing.content = content
                existing.embedding = embedding
                existing.updated_at = now
            else:
                session.add(
                    TAgentMemory(
                        user_id=user_id,
                        namespace=_make_namespace(user_id),
                        key=key,
                        content=content,
                        embedding=embedding,
                        created_at=now,
                        updated_at=now,
                    )
                )
        return True
    except Exception as e:
        logger.warning("保存用户偏好失败: %s", e)
        return False


def load_user_preferences(user_id: int, limit: int = 5) -> list[dict]:
    """读取用户偏好记忆（按更新时间倒序，最多 limit 条）。"""
    if not AGENT_MEMORY_ENABLED or not user_id:
        return []
    try:
        from model.db_connection_pool import get_db_pool
        from model.db_models import TAgentMemory

        with get_db_pool().get_session() as session:
            rows = (
                session.query(TAgentMemory)
                .filter(
                    TAgentMemory.user_id == user_id,
                    TAgentMemory.namespace == _make_namespace(user_id),
                )
                .order_by(TAgentMemory.updated_at.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "key": r.key,
                    "content": r.content,
                }
                for r in rows
            ]
    except Exception as e:
        logger.warning("读取用户偏好失败: %s", e)
        return []


def format_preferences_for_prompt(user_id: int, limit: int = 5) -> str:
    """将用户偏好格式化为 supervisor prompt 注入段（3-5 条）。"""
    prefs = load_user_preferences(user_id, limit=limit)
    if not prefs:
        return ""
    lines = []
    for p in prefs:
        content = p.get("content", "")
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                content = "；".join(f"{k}={v}" for k, v in parsed.items())
        except (json.JSONDecodeError, TypeError):
            pass
        if content:
            lines.append(f"- {content}")
    if not lines:
        return ""
    return "\n".join(lines[:limit])


def remember_query_preferences(
    user_id: int,
    datasource_id: int,
    user_query: str,
) -> None:
    """exec_query 成功路径异步记录用户偏好（数据源、高频表、问题类型）。

    简单实现：记录最近一次查询偏好（数据源 + 问题摘要），供 supervisor 注入。
    失败静默，不阻塞主流程。
    """
    if not AGENT_MEMORY_ENABLED or not user_id or not datasource_id:
        return
    try:
        save_user_preference(
            user_id,
            "recent_query",
            {
                "datasource_id": datasource_id,
                "query": user_query[:100],
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            },
        )
    except Exception as e:
        logger.warning("记录查询偏好失败: %s", e)


def _gen_memory_key() -> str:
    """生成记忆条目 Key（UUID，与 langmem 兼容）。"""
    return str(uuid.uuid4())
