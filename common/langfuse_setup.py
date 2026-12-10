import logging
import os

logger = logging.getLogger(__name__)


def get_langfuse_handler():
    """创建独立的 Langfuse CallbackHandler。

    每次调用返回新实例：单例复用会导致 OTel span 上下文跨请求泄漏，
    连续请求会被嵌套进上一个 trace（UI 表现为"死循环"嵌套树）。
    """
    tracing_enabled = os.getenv("LANGFUSE_TRACING_ENABLED", "true").lower() not in (
        "false",
        "0",
        "no",
    )
    if not tracing_enabled:
        logger.info("Langfuse tracing disabled by LANGFUSE_TRACING_ENABLED env var")
        return None

    pk = os.getenv("LANGFUSE_PUBLIC_KEY")
    sk = os.getenv("LANGFUSE_SECRET_KEY")
    if not pk or not sk:
        logger.warning(
            "LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY not set, skipping Langfuse tracing"
        )
        return None

    try:
        from langfuse.langchain import CallbackHandler

        return CallbackHandler()
    except Exception as e:
        logger.warning("Failed to init Langfuse CallbackHandler: %s", e)
        return None
