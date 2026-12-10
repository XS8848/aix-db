"""事件类型定义 + emit 工具函数"""
import asyncio
import logging
import time
from collections.abc import Callable
from typing import Literal

logger = logging.getLogger(__name__)

# 事件类型枚举
EventType = Literal["thinking", "tool_call", "tool_done", "done", "error", "plan", "think"]

# ── L2：事件流背压——有界队列 + 单消费者，替代 fire-and-forget create_task ──
# emit_fn 是请求级闭包（绑定 res.write），队列存 (emit_fn, event) 元组；
# 满时丢弃最旧（前端是进度展示，可容忍丢帧），避免高频事件拖垮事件循环。
EVENT_QUEUE_MAXSIZE = 200
_event_queue: asyncio.Queue = None  # type: ignore[assignment]
_consumer_task: asyncio.Task | None = None


def start_event_consumer() -> None:
    """启动全局事件消费者（进程级，serv.py 启动时调用）。"""
    global _event_queue, _consumer_task
    if _consumer_task is not None and not _consumer_task.done():
        return
    _event_queue = asyncio.Queue(maxsize=EVENT_QUEUE_MAXSIZE)

    async def _consume():
        while True:
            emit_fn, event = await _event_queue.get()
            try:
                if emit_fn:
                    await emit_fn(event)
            except Exception:
                pass  # 单个事件发送失败不影响后续
            finally:
                _event_queue.task_done()

    _consumer_task = asyncio.create_task(_consume())


def stop_event_consumer() -> None:
    """停止事件消费者（服务关闭时调用）。"""
    global _consumer_task
    if _consumer_task is not None:
        _consumer_task.cancel()
        _consumer_task = None


def _emit_if_needed(emit_fn: Callable | None, event: dict):
    """如果提供了 emit_fn，入有界队列异步发送（满时丢弃最旧）。"""
    if not emit_fn or _event_queue is None:
        return
    try:
        if _event_queue.full():
            try:
                _event_queue.get_nowait()  # 丢弃最旧
            except asyncio.QueueEmpty:
                pass
        _event_queue.put_nowait((emit_fn, event))
    except Exception:
        pass  # 非阻塞，emit 失败不影响主流程


def make_event(
    agent: str,
    event_type: EventType,
    message: str,
    data: dict = None,
) -> dict:
    """
    构造一条事件。
    agent:   展示给用户的角色名，如「数据工程师」「分析师」
    message: 人话描述，不是日志，不是代码
    data:    可选的附加结构化数据
    """
    return {
        "agent": agent,
        "type": event_type,
        "message": message,
        "data": data or {},
        "ts": time.time(),
    }


def _emit_if_needed(emit_fn: Callable | None, event: dict):
    """如果提供了 emit_fn，立即异步发送 SSE（不等待）"""
    if emit_fn:
        try:
            asyncio.create_task(emit_fn(event))
        except Exception:
            pass  # 非阻塞，emit 失败不影响主流程


def thinking(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """thinking 事件：正在思考/处理中"""
    event = make_event(agent, "thinking", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def tool_call(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """tool_call 事件：正在调用工具"""
    event = make_event(agent, "tool_call", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def tool_done(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """tool_done 事件：工具调用完成"""
    event = make_event(agent, "tool_done", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def done(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """done 事件：任务完成"""
    event = make_event(agent, "done", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def error(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """error 事件：发生错误"""
    event = make_event(agent, "error", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def plan(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """plan 事件：制定计划"""
    event = make_event(agent, "plan", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def think(agent: str, message: str, data: dict = None, emit_fn=None) -> dict:
    """think 事件：思考过程细节（t16），显示在前端思考框内。"""
    event = make_event(agent, "think", message, data)
    _emit_if_needed(emit_fn, event)
    return event


def report_step(agent: str, message: str, event_func: Callable, data: dict = None, emit_fn=None) -> dict:
    """同时写入 t16 思考框（think）+ 产生 step 事件（thinking/tool_call/done/error）。

    event_func: thinking / tool_call / done / error 之一。
    返回值供调用方 append 到 events list，走 astream → t14 步骤星。
    """
    think(agent, message, data=data, emit_fn=emit_fn)
    return event_func(agent, message, data=data)
