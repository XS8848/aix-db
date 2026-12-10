"""TraceIdFormatter：从 contextvar 读取请求级 trace_id（SC2）。

logging.conf 的 formatter class 指向本类，格式串使用 %(trace_id)s；
exec_query 开头通过 multiAgent.context._trace_id_ctx.set(uuid) 注入，
同一请求的 graph → node → tool 日志自动带上 trace_id。

coloredFormatter（终端彩色）也继承本类，保证两类 handler 都注入 trace_id。
"""

import logging


class TraceIdFormatter(logging.Formatter):
    """格式化器：将 %(trace_id)s 替换为 contextvar 中的请求 trace_id。

    优先继承 colorlog.ColoredFormatter（终端彩色），不可用时退化为标准 Formatter。
    """

    def format(self, record):
        try:
            from multiAgent.context import _trace_id_ctx

            record.trace_id = _trace_id_ctx.get() or "-"
        except Exception:
            record.trace_id = "-"
        return super().format(record)


class _BaseFormatter:
    """动态基类：colorlog 可用时用 ColoredFormatter，否则 logging.Formatter。"""


def _make_base():
    try:
        import colorlog

        return colorlog.ColoredFormatter
    except ImportError:
        return logging.Formatter


class ColoredTraceIdFormatter(TraceIdFormatter, _make_base()):
    """彩色 + trace_id 格式化器（coloredFormatter handler 使用）。"""
