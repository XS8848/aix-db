"""数据分析 Agent（React Agent）"""
import asyncio
import json
from datetime import datetime

from pydantic import BaseModel

from multiAgent.context import _sse_emitter_ctx
from multiAgent.state.team_state import TeamState
from multiAgent.tools.registry import ToolRegistry
from multiAgent.workflows.events import done, think, thinking


class AnalystInput(BaseModel):
    user_query: str
    sql_result: dict | None = None
    depth: str = "standard"


DISPLAY_NAME = "数据分析师"

# ── 提示词（PM1：从 yaml/prompts/analyst.yaml 加载，改提示词不改代码） ──
from services.template.loader import PromptLoader

ANALYST_SYSTEM = PromptLoader.load_prompt("analyst")["system"]



def create_analyst_agent(llm, tools):
    """创建数据分析 Agent"""
    from langgraph.prebuilt import create_react_agent

    return create_react_agent(
        model=llm, tools=tools, prompt=ANALYST_SYSTEM,
    )


def _find_tool_call_msg(messages: list, target_id: str):
    """在消息列表中查找与 tool_call_id 对应的父 tool_calls 消息"""
    for m in messages:
        if hasattr(m, "tool_calls"):
            for tc in m.tool_calls:
                if tc.get("id") == target_id:
                    return m
    return None


async def analyst_node(state: TeamState) -> dict:
    """
    React Agent 节点：数据分析。
    analyst 自己调用 sql_fetcher 工具取数，不依赖 supervisor 预取数据。
    注入 M-Schema 让 LLM 知道可用表和字段，避免生成不存在的查询。
    """
    from common.llm_util import get_llm

    emit_fn = _sse_emitter_ctx.get()
    events = []

    events.append(thinking(DISPLAY_NAME, "正在分析问题，准备取数...", emit_fn=emit_fn))

    # ── 获取 M-Schema，让 analyst 知道可用表和字段 ──
    from multiAgent.tools.builtin.sql_tool import _executor, _get_schema_with_retrieval

    datasource_id = state["datasource_id"]
    user_query = state["user_query"]

    schema_str = ""
    try:
        loop = asyncio.get_event_loop()
        schema_str, _engine_info, _ = await loop.run_in_executor(
            _executor, _get_schema_with_retrieval, user_query, datasource_id,
        )
    except Exception:
        pass

    # ── 获取工具 ──
    tools = [
        ToolRegistry.get_tool("sql_fetcher"),
        ToolRegistry.get_tool("chart_tool"),
        ToolRegistry.get_tool("create_skill"),
    ]
    tools = [t for t in tools if t is not None]

    # ── 创建 Agent 并执行 ──
    llm = get_llm(timeout=180)  # M2: 分析/报告 Agent 180s
    agent = create_analyst_agent(llm, tools)

    schema_section = (
        f"\n\n当前数据源的表结构（M-Schema）：\n{schema_str}\n"
        "注意：只查询上述表和字段中确实存在的数据，不要假设存在年龄、性别、出生日期等未列出的字段。"
    ) if schema_str else ""

    # 多轮上下文：同会话历史滚动摘要（MULTI_TURN_CONTEXT=true 时由 service 注入 state），
    # 支持"刚才/上次/那..."等指代
    history_context = state.get("history_context", "") or ""
    history_section = (
        "<Conversation-History>\n"
        "以下是该会话最近的问答记录，用于理解用户问题中的指代（如“刚才/上次/在此基础上”）。"
        "仅作参考，不要重复提问或质疑。\n"
        f"{history_context}\n"
        "</Conversation-History>\n"
    ) if history_context else ""

    current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M")

    input_message = (
        f"用户问题：{user_query}\n"
        + f"当前时间：{current_time}\n"
        + history_section
        + schema_section
        + "\n请先使用 sql_fetcher 工具获取数据，然后进行分析。"
    )

    result = await agent.ainvoke(
        {"messages": [("user", input_message)]},
        {"recursion_limit": 15},
    )
    final_text = result["messages"][-1].content

    # ── 综合分析思考 ──
    think(DISPLAY_NAME, "综合分析已获取的所有数据...", emit_fn=emit_fn)

    # ── 从 agent 消息历史中提取工具调用结果 ──
    sql_result_data = None
    charts = []

    for msg in result["messages"]:
        # 提取 sql_fetcher 结果
        if hasattr(msg, "tool_calls"):
            for tc in msg.tool_calls:
                if tc.get("name") == "sql_fetcher":
                    tool_call_id = tc.get("id", "")
                    for m in result["messages"]:
                        if hasattr(m, "tool_call_id") and getattr(m, "tool_call_id", "") == tool_call_id:
                            content = m.content if hasattr(m, "content") else str(m)
                            if isinstance(content, str):
                                try:
                                    sql_result_data = json.loads(content)
                                except (json.JSONDecodeError, TypeError):
                                    sql_result_data = {"raw": content}
                            elif isinstance(content, dict):
                                sql_result_data = content
                            break
                    if sql_result_data:
                        break

        if hasattr(msg, "name") and getattr(msg, "name", "") == "sql_fetcher":
            content = msg.content if hasattr(msg, "content") else str(msg)
            if isinstance(content, str):
                try:
                    sql_result_data = json.loads(content)
                except (json.JSONDecodeError, TypeError):
                    sql_result_data = {"raw": content}
            elif isinstance(content, dict):
                sql_result_data = content

        # 提取 chart_tool 结果
        if hasattr(msg, "tool_call_id"):
            tool_call_id = getattr(msg, "tool_call_id", "")
            parent = _find_tool_call_msg(result["messages"], tool_call_id)
            if parent and hasattr(parent, "tool_calls"):
                is_chart = any(tc.get("name") == "chart_tool" for tc in parent.tool_calls)
                if is_chart:
                    content = msg.content if hasattr(msg, "content") else str(msg)
                    if isinstance(content, str):
                        try:
                            chart_config = json.loads(content)
                            if chart_config and chart_config.get("template_code"):
                                charts.append(chart_config)
                        except (json.JSONDecodeError, TypeError):
                            pass
                    elif isinstance(content, dict):
                        if content.get("template_code"):
                            charts.append(content)

    # ── 收集所有 sql_fetcher 调用（问题 + SQL），用于前端展示 ──
    sql_queries: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for msg in result["messages"]:
        if not hasattr(msg, "tool_calls"):
            continue
        for tc in msg.tool_calls:
            if tc.get("name") != "sql_fetcher":
                continue
            args = tc.get("args", {})
            if hasattr(args, "model_dump"):
                args = args.model_dump()
            elif hasattr(args, "dict"):
                args = args.dict()
            elif isinstance(args, str):
                try:
                    args = json.loads(args)
                except (json.JSONDecodeError, TypeError):
                    args = {}
            question = args.get("query", "") if isinstance(args, dict) else ""
            if not question:
                continue
            tool_call_id = tc.get("id", "")
            for m in result["messages"]:
                if not hasattr(m, "tool_call_id") or getattr(m, "tool_call_id", "") != tool_call_id:
                    continue
                content = m.content if hasattr(m, "content") else str(m)
                if isinstance(content, str):
                    try:
                        parsed = json.loads(content)
                        sql_text = parsed.get("sql", "") if isinstance(parsed, dict) else ""
                    except (json.JSONDecodeError, TypeError):
                        sql_text = ""
                elif isinstance(content, dict):
                    sql_text = content.get("sql", "")
                else:
                    sql_text = ""
                if not sql_text:
                    break
                dup_key = (question, sql_text)
                if dup_key in seen:
                    break
                seen.add(dup_key)
                sql_queries.append({"question": question, "sql": sql_text})
                break

    events.append(done(DISPLAY_NAME, "分析完成，已生成洞察", emit_fn=emit_fn))

    # 构建返回值
    analyst_output: dict = {"analysis": final_text, "charts": charts, "sql_queries": sql_queries}
    if sql_result_data:
        analyst_output["sql_result"] = sql_result_data

    return {
        "results": {"analyst": analyst_output},
        "events": events,
    }
