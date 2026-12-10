"""工具注册表"""
import asyncio
import contextvars
import functools
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from langchain_core.tools import tool as lc_tool

# 工具调用计数（效率指标 E-3）：per-request contextvar，exec_query 重置并读取。
# 注意：LangChain 工具 ainvoke 在子任务中执行，int 型 set 不跨 context 回传；
# 故用可变容器（list）——context 浅拷贝共享同一引用，append 全局可见。
_tool_call_count_ctx: contextvars.ContextVar = contextvars.ContextVar(
    'tool_call_count', default=None
)


def get_tool_call_count() -> int:
    """读取当前请求的工具调用计数"""
    v = _tool_call_count_ctx.get()
    return len(v) if v else 0


def reset_tool_call_count() -> None:
    """重置当前请求的工具调用计数"""
    _tool_call_count_ctx.set([])


def _bump_tool_call_count() -> None:
    v = _tool_call_count_ctx.get()
    if v is None:
        v = []
        _tool_call_count_ctx.set(v)
    v.append(1)


# 工具级超时（秒）：单个工具调用卡死不再拖死整图（T1）
# sql_execute/sql_fetcher 在注册处覆盖为更短的 60s（SQL 有 statement_timeout 兜底）
TOOL_TIMEOUT_SECONDS = float(os.getenv("TOOL_TIMEOUT_SECONDS", "120"))


def _counted(func: Callable, timeout: float | None = None) -> Callable:
    """包装工具函数，真实调用时计数到 contextvar + 工具级超时（async/sync 兼容）。

    timeout: 覆盖 TOOL_TIMEOUT_SECONDS 的秒数；超时抛 TimeoutError，
    由调用方（sql_fetcher 节点 / React Agent 工具结果）转为结构化 error 返回。
    """
    effective_timeout = timeout if timeout is not None else TOOL_TIMEOUT_SECONDS

    if asyncio.iscoroutinefunction(func):

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            _bump_tool_call_count()
            return await asyncio.wait_for(
                func(*args, **kwargs), timeout=effective_timeout
            )

        return async_wrapper

    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        _bump_tool_call_count()
        return await asyncio.wait_for(
            asyncio.to_thread(func, *args, **kwargs), timeout=effective_timeout
        )

    return wrapper


@dataclass
class AgentMeta:
    """Agent 能力声明，Supervisor 读取后自动知道可以派发什么任务"""
    name: str
    display_name: str  # 展示给用户的角色名，如「数据分析师」
    description: str  # 擅长做什么，给 Supervisor LLM 看的
    input_description: str  # 期望接收什么输入
    output_description: str  # 会输出什么
    not_for: str = ""  # 明确不适合的场景，减少误路由


class ToolRegistry:
    """工具注册表，支持 LangChain @tool 装饰器 + Agent 注册"""
    _tools: dict[str, Callable] = {}
    _agents: dict[str, AgentMeta] = {}

    @classmethod
    def register_tool(cls, name: str = None, timeout: float | None = None):
        """注册 LangChain Tool

        timeout: 该工具的超时秒数覆盖（默认用 TOOL_TIMEOUT_SECONDS）
        """
        def deco(func: Callable) -> Callable:
            tool_name = name or func.__name__
            cls._tools[tool_name] = lc_tool(_counted(func, timeout=timeout))
            return func
        return deco

    @classmethod
    def register_agent(cls, meta: AgentMeta):
        """注册 Agent 及其能力声明"""
        def deco(func: Callable) -> Callable:
            cls._agents[meta.name] = meta
            cls._tools[meta.name] = _counted(func)  # Agent 也可以作为 Tool 被调用
            return func
        return deco

    @classmethod
    def get_tool(cls, name: str) -> Callable:
        return cls._tools.get(name)

    @classmethod
    def list_tools(cls) -> list:
        """返回所有工具（用于创建 Agent）"""
        return list(cls._tools.values())

    @classmethod
    def list_agents_for_supervisor(cls) -> str:
        """生成给 Supervisor LLM 看的 Agent 能力描述"""
        lines = []
        for meta in cls._agents.values():
            lines.append(
                f"- {meta.name}（{meta.display_name}）\n"
                f"  擅长：{meta.description}\n"
                f"  输入：{meta.input_description}\n"
                f"  输出：{meta.output_description}"
                + (f"\n  不适合：{meta.not_for}" if meta.not_for else "")
            )
        return "\n".join(lines)

    @classmethod
    def register_workflow(cls, name: str):
        """注册 Workflow 作为 Tool"""
        def deco(func: Callable) -> Callable:
            cls._tools[name] = _counted(func)
            return func
        return deco


# 全局事件类型
EventType = Literal["thinking", "tool_call", "tool_done", "done", "error", "plan"]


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
