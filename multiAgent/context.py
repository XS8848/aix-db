"""per-request 上下文变量（SSE emitter + think 日志收集器）

所有模块通过本模块获取 contextvar，消除 events.py → service.py 的反向依赖。
"""

import contextvars

_sse_emitter_ctx: contextvars.ContextVar = contextvars.ContextVar(
    "sse_emitter", default=None
)
_think_log_ctx: contextvars.ContextVar = contextvars.ContextVar(
    "think_log", default=None
)
_datasource_id_ctx: contextvars.ContextVar = contextvars.ContextVar(
    "datasource_id", default=None
)
_user_id_ctx: contextvars.ContextVar = contextvars.ContextVar("user_id", default=None)
_trace_id_ctx: contextvars.ContextVar = contextvars.ContextVar(
    "trace_id", default="-"
)
