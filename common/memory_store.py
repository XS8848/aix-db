import logging
import os

from langgraph.store.memory import InMemoryStore

logger = logging.getLogger(__name__)

_store = None
_store_cm = None
_saver = None
_saver_cm = None


def _pg_uri() -> str:
    """SQLALCHEMY_DATABASE_URI -> psycopg 可用的 DSN。"""
    db_uri = os.getenv(
        "SQLALCHEMY_DATABASE_URI",
        "postgresql+psycopg://aix_db:1@127.0.0.1:5432/aix_db",
    )
    return db_uri.replace("postgresql+psycopg2://", "postgresql://").replace(
        "postgresql+psycopg://", "postgresql://"
    )


def get_memory_store():
    global _store
    if _store is None:
        _store = InMemoryStore()
        logger.info("MemoryStore: using InMemoryStore (fallback/dev)")
    return _store


async def setup_postgres_store():
    global _store, _store_cm
    try:
        from langgraph.store.postgres import AsyncPostgresStore

        _store_cm = AsyncPostgresStore.from_conn_string(_pg_uri())
        _store = await _store_cm.__aenter__()
        try:
            await _store.setup()
        except Exception as setup_err:
            logger.warning(
                f"AsyncPostgresStore setup() 跳过（可能已由其他 worker 初始化）: {setup_err}"
            )
        logger.info("MemoryStore: using AsyncPostgresStore (production)")
    except Exception as e:
        logger.warning(f"AsyncPostgresStore 初始化失败，回退到 InMemoryStore: {e}")
        _store = InMemoryStore()


async def setup_postgres_checkpointer():
    """初始化 LangGraph AsyncPostgresSaver（checkpoint 持久化）。"""
    global _saver, _saver_cm
    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        _saver_cm = AsyncPostgresSaver.from_conn_string(_pg_uri())
        _saver = await _saver_cm.__aenter__()
        await _saver.setup()
        logger.info("Checkpointer: using AsyncPostgresSaver (production)")
    except Exception as e:
        logger.warning(f"AsyncPostgresSaver 初始化失败，跳过 checkpoint: {e}")
        _saver = None


def get_postgres_saver():
    """返回全局 checkpointer；未初始化或失败时返回 None。"""
    return _saver


async def teardown_store():
    global _store, _store_cm, _saver, _saver_cm
    if _saver_cm is not None:
        try:
            await _saver_cm.__aexit__(None, None, None)
        except Exception as e:
            logger.warning(f"Checkpointer teardown error: {e}")
        finally:
            _saver_cm = None
            _saver = None
    if _store_cm is not None:
        try:
            await _store_cm.__aexit__(None, None, None)
        except Exception as e:
            logger.warning(f"MemoryStore teardown error: {e}")
        finally:
            _store_cm = None
            _store = None

# ── C2：checkpoint TTL 清理 ─────────────────────────────────────
# checkpoint 表（checkpoints/checkpoint_blobs/checkpoint_writes）按 thread_id
# 与 t_user_qa_record.chat_id 关联；超过保留期的会话整组删除。
CHECKPOINT_RETENTION_DAYS = int(os.getenv("CHECKPOINT_RETENTION_DAYS", "90"))

# 进程级清理锁：多 worker 并发时仅一个执行（plan 要求的单 worker 执行锁简化实现）
_checkpoint_cleanup_lock = __import__("threading").Lock()
_checkpoint_last_cleanup_day: str | None = None


def _stale_thread_ids(conn, cutoff_ts, retention_days: int) -> list[str]:
    """找出最后活跃时间超过保留期的 chat_id 集合。"""
    # 先收集 t_user_qa_record 中超过保留期未活跃的 chat_id
    stale = set()
    try:
        rows = conn.execute(
            __import__("sqlalchemy").text(
                "SELECT DISTINCT chat_id FROM t_user_qa_record "
                "WHERE chat_id IS NOT NULL AND chat_id != '' "
                "GROUP BY chat_id HAVING MAX(create_time) < :cutoff"
            ),
            {"cutoff": cutoff_ts},
        ).fetchall()
        stale = {r[0] for r in rows}
    except Exception as e:
        logger.warning("t_user_qa_record 活跃时间查询失败（表可能不存在）: %s", e)
    # 补充：checkpoint 表里有但 t_user_qa_record 已无记录的老 thread_id（孤儿）
    try:
        cp_rows = conn.execute(
            __import__("sqlalchemy").text(
                "SELECT DISTINCT thread_id FROM checkpoints "
                "WHERE thread_id IS NOT NULL AND thread_id != '' "
                "AND NOT EXISTS (SELECT 1 FROM t_user_qa_record q "
                "                WHERE q.chat_id = checkpoints.thread_id "
                "                AND q.create_time >= :cutoff)"
            ),
            {"cutoff": cutoff_ts},
        ).fetchall()
        stale |= {r[0] for r in cp_rows}
    except Exception as e:
        logger.warning("checkpoints 孤儿 thread_id 查询失败: %s", e)
    return list(stale)


def cleanup_stale_checkpoints() -> int:
    """删除超过 CHECKPOINT_RETENTION_DAYS 未活跃会话的 checkpoint 行。

    返回删除的 checkpoint 行数；失败返回 -1 并记录日志（不影响主流程）。
    进程级锁保证多 worker 下仅一个执行。
    """
    import datetime as _dt
    import threading as _th

    global _checkpoint_last_cleanup_day
    today = _dt.date.today().isoformat()
    with _checkpoint_cleanup_lock:
        if _checkpoint_last_cleanup_day == today:
            return 0  # 本日已清理
        _checkpoint_last_cleanup_day = today

    try:
        from sqlalchemy import text as _text

        from model.db_connection_pool import get_db_pool

        retention_days = int(os.getenv("CHECKPOINT_RETENTION_DAYS", str(CHECKPOINT_RETENTION_DAYS)))
        cutoff = (_dt.datetime.now() - _dt.timedelta(days=retention_days)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        deleted = 0
        with get_db_pool().get_session() as session:
            stale_ids = _stale_thread_ids(session.connection(), cutoff, retention_days)
            if not stale_ids:
                logger.info("checkpoint 清理：无过期会话")
                return 0
            for table in ("checkpoints", "checkpoint_blobs", "checkpoint_writes"):
                try:
                    result = session.execute(
                        _text(f"DELETE FROM {table} WHERE thread_id = ANY(:ids)"),
                        {"ids": stale_ids},
                    )
                    deleted += result.rowcount or 0
                except Exception as e:
                    logger.warning("checkpoint 表 %s 清理失败（可能不存在）: %s", table, e)
        logger.info(
            "checkpoint 清理完成：%d 个过期会话，删除 %d 行（保留期 %d 天）",
            len(stale_ids),
            deleted,
            retention_days,
        )
        return deleted
    except Exception as e:
        logger.error("checkpoint 清理异常: %s", e, exc_info=True)
        return -1
