"""Supervisor（LLM 路由）"""

import logging

from langgraph.graph import END, StateGraph

logger = logging.getLogger(__name__)
from langgraph.types import Send
from pydantic import BaseModel, Field

from multiAgent.context import _sse_emitter_ctx
from multiAgent.state.team_state import TeamState
from multiAgent.tools.registry import ToolRegistry
from multiAgent.workflows.events import plan, think

# ── 结构化输出 Schema ─────────────────────────────────────────


class PlanStep(BaseModel):
    name: str = Field(description="Agent 或 Workflow 的注册名称")
    task: str = Field(description="给这个 Agent 的具体任务描述")
    parallel_group: int = Field(
        default=0,
        description="并行组编号。同一组内的步骤并行执行，不同组顺序执行。0=第一批，1=第二批...",
    )


class ExecutionPlan(BaseModel):
    reasoning: str = Field(description="简短说明为什么这样安排")
    steps: list[PlanStep] = Field(description="执行步骤列表")
    needs_data_fetch: bool = Field(description="是否需要先取数")


# ── Supervisor 提示词 ──────────────────────────────────────────

# ── 提示词（PM1：从 yaml/prompts/supervisor.yaml 加载） ──
from services.template.loader import PromptLoader

SUPERVISOR_PROMPT = PromptLoader.load_prompt("supervisor")["system"]



async def supervisor_node(state: TeamState) -> dict:
    """
    Supervisor 决策节点：LLM 生成 ExecutionPlan，不写 if-else。
    """
    from common.llm_util import get_llm

    llm = get_llm(temperature=0, timeout=30)  # M2: 路由决策 30s
    structured_llm = llm.with_structured_output(ExecutionPlan)

    # ── C3：用户偏好注入（AGENT_MEMORY_ENABLED=true 时生效，失败不影响路由） ──
    preference_section = ""
    try:
        from common.agent_memory import (
            AGENT_MEMORY_ENABLED,
            format_preferences_for_prompt,
        )

        user_id = state.get("user_id")
        if AGENT_MEMORY_ENABLED and user_id:
            prefs = format_preferences_for_prompt(user_id, limit=5)
            if prefs:
                preference_section = (
                    f"\n<user-preferences>\n该用户的长期记忆偏好：\n{prefs}\n</user-preferences>\n"
                )
    except Exception as pref_err:
        logger.warning("用户偏好注入失败: %s", pref_err)

    # system 保持静态（available_agents 固定），user_query/偏好进 user 消息，
    # 保证 system 前缀跨轮/跨会话一致 → 供应商前缀缓存可命中
    from langchain_core.messages import HumanMessage, SystemMessage

    system_prompt = SUPERVISOR_PROMPT.format(
        available_agents=ToolRegistry.list_agents_for_supervisor(),
    )
    user_prompt = f"用户需求：{state['user_query']}"
    history_context = state.get("history_context", "") or ""
    if history_context:
        user_prompt = (
            f"{user_prompt}\n\n"
            "<Conversation-History>\n"
            "以下是该会话最近的问答记录，用于理解用户问题中的指代（如“刚才/上次/在此基础上”）。\n"
            f"{history_context}\n"
            "</Conversation-History>"
        )
    if preference_section:
        user_prompt = f"{user_prompt}\n\n{preference_section}"
    plan_obj: ExecutionPlan = await structured_llm.ainvoke(
        [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ]
    )

    # 生成计划事件
    emit_fn = _sse_emitter_ctx.get()
    agent_names = [f"「{s.name}」" for s in plan_obj.steps]
    plan_message = (
        f"已制定执行计划，安排 {len(plan_obj.steps)} 个步骤：{' → '.join(agent_names)}"
    )
    # think → t16 思考框，plan → t14 星星（走 astream）
    think("项目负责人", plan_message, emit_fn=emit_fn)
    events = [
        plan(
            "项目负责人",
            plan_message,
            data={
                "reasoning": plan_obj.reasoning,
                "steps": [s.model_dump() for s in plan_obj.steps],
            },
        )
    ]

    return {
        "execution_plan": [s.model_dump() for s in plan_obj.steps],
        "current_step": 0,
        "events": events,
    }


# ── 并行路由：将同一 parallel_group 的步骤用 Send 并发派发 ──


def route_next_group(state: TeamState):
    """
    找出当前 parallel_group 中的所有步骤，用 Send 并发派发。
    所有步骤完成后，current_step 推进到下一组。
    """
    plan_list = state.get("execution_plan", [])
    current_step = state.get("current_step", 0)

    if current_step >= len(plan_list):
        return END

    current_group = plan_list[current_step]["parallel_group"]
    group_steps = [s for s in plan_list if s["parallel_group"] == current_group]

    if not group_steps:
        return END

    # 用 LangGraph Send API 并行发送
    return [
        Send(step["name"], {**state, "current_task": step["task"]})
        for step in group_steps
    ]


def advance_step(state: TeamState) -> dict:
    """一组并行任务完成后，current_step 推进"""
    plan_list = state.get("execution_plan", [])
    current_step = state.get("current_step", 0)

    if current_step >= len(plan_list):
        return {"current_step": current_step}

    current_group = plan_list[current_step]["parallel_group"]
    # 找下一个不同 parallel_group 的步骤索引
    next_step = next(
        (i for i, s in enumerate(plan_list) if s["parallel_group"] > current_group),
        len(plan_list),
    )
    return {"current_step": next_step}


def _compile_graph(graph):
    """编译图，接入全局 checkpoint（未初始化时降级为无状态）。

    thread_id 由调用方在 config 中提供（service.py 使用 chat_id），
    使同一会话的中间状态可持久化/恢复。
    """
    from common.memory_store import get_postgres_saver

    saver = get_postgres_saver()
    if saver is not None:
        return graph.compile(checkpointer=saver)
    return graph.compile()


def create_supervisor_graph():
    """
    创建 Supervisor 图
    使用 LLM 结构化输出进行路由决策
    """
    from multiAgent.agents.langchain.analyst import analyst_node
    from multiAgent.agents.nodes.sql_fetcher import sql_fetcher

    graph = StateGraph(TeamState)

    # 节点注册
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("advance", advance_step)
    graph.add_node("sql_fetcher", sql_fetcher)
    graph.add_node("analyst", analyst_node)

    # 边
    graph.set_entry_point("supervisor")
    graph.add_conditional_edges("supervisor", route_next_group)
    graph.add_conditional_edges("advance", route_next_group)

    # 各执行节点完成后 → advance（推进到下一组）
    for node in ["sql_fetcher", "analyst"]:
        graph.add_edge(node, "advance")

    return _compile_graph(graph)


# ── 简单的 Supervisor（基于规则的快速路由） ──────────────────────────

# ── 简单 Supervisor 提示词（PM1：从 yaml/prompts/simple_supervisor.yaml 加载） ──
SIMPLE_ROUTING_PROMPT = PromptLoader.load_prompt("simple_supervisor")["system"]



async def simple_supervisor_node(state: TeamState) -> dict:
    """
    简单的基于关键词的 Supervisor（快速路由，不走 LLM）
    适用于简单场景
    """
    import re

    from multiAgent.workflows.events import plan

    query = state["user_query"].lower()
    re.sub(r"\s+", "", query)
    emit_fn = _sse_emitter_ctx.get()

    # 关键词判断：只区分「分析意图」和「简单取数」
    # 注意：不含「排名」——"排名前N"是排序取数（简单查询），
    # 误判为 analyst 会引入不必要的分析链路（评估发现：hk_join_005/009）
    has_analysis = any(
        k in query
        for k in [
            "分析",
            "对比",
            "比较",
            "趋势",
            "走势",
            "变化",
            "分布",
            "洞察",
            "报告",
            "总结",
            "汇报",
            "预测",
            "预估",
            "forecast",
            "图表",
            "可视化",
            "柱状",
            "折线",
            "饼图",
            "画",
            "绘制",
        ]
    )

    if has_analysis:
        # 分析意图 → 只调 analyst（analyst 内部自己调 sql_fetcher 取数）
        steps = [
            {"name": "analyst", "task": state["user_query"], "parallel_group": 0},
        ]
    else:
        # 简单取数 → 只调 sql_fetcher
        steps = [
            {"name": "sql_fetcher", "task": state["user_query"], "parallel_group": 0},
        ]

    agent_name = "数据分析师" if steps[0]["name"] == "analyst" else "数据工程师"
    # think → t16 思考框，plan → t14 星星（走 astream）
    think("项目负责人", f"已制定执行计划，安排 {agent_name} 执行任务", emit_fn=emit_fn)
    events = [
        plan(
            "项目负责人",
            f"已制定执行计划，安排 {agent_name} 执行任务",
            data={"reasoning": "基于关键词匹配", "steps": steps},
        )
    ]

    return {
        "execution_plan": steps,
        "current_step": 0,
        "events": events,
    }


def create_simple_supervisor_graph():
    """
    创建简单的基于规则的 Supervisor 图（不走 LLM）
    适用于简单场景或调试
    """
    from multiAgent.agents.langchain.analyst import analyst_node
    from multiAgent.agents.nodes.sql_fetcher import sql_fetcher

    graph = StateGraph(TeamState)

    graph.add_node("supervisor", simple_supervisor_node)
    graph.add_node("advance", advance_step)
    graph.add_node("sql_fetcher", sql_fetcher)
    graph.add_node("analyst", analyst_node)

    graph.set_entry_point("supervisor")
    graph.add_conditional_edges("supervisor", route_next_group)
    graph.add_conditional_edges("advance", route_next_group)

    for node in ["sql_fetcher", "analyst"]:
        graph.add_edge(node, "advance")

    return _compile_graph(graph)
