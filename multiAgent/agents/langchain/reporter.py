"""报告撰写 Agent（React Agent）"""

from pydantic import BaseModel

from multiAgent.context import _sse_emitter_ctx
from multiAgent.state.team_state import TeamState
from multiAgent.tools.registry import ToolRegistry
from multiAgent.workflows.events import done, thinking


class ReporterInput(BaseModel):
    user_query: str
    sql_result: dict | None = None
    analysis: dict | None = None
    chart: dict | None = None


DISPLAY_NAME = "报告撰写"

# ── 提示词（PM1：从 yaml/prompts/reporter.yaml 加载） ──
from services.template.loader import PromptLoader

REPORTER_SYSTEM = PromptLoader.load_prompt("reporter")["system"]


def create_reporter_agent(llm, tools):
    """创建报告撰写 Agent"""
    from langgraph.prebuilt import create_react_agent

    prompt = REPORTER_SYSTEM
    return create_react_agent(model=llm, tools=tools, prompt=prompt)


async def reporter_node(state: TeamState) -> dict:
    """
    React Agent 节点：报告撰写
    """
    from common.llm_util import get_llm

    emit_fn = _sse_emitter_ctx.get()
    events = []

    # 获取 sql_fetcher 和 analyst 的结果
    sql_result = state.get("results", {}).get("sql_fetcher", {})
    analysis_result = state.get("results", {}).get("analyst", {})

    events.append(thinking(DISPLAY_NAME, "正在整合分析结果，生成报告...", emit_fn=emit_fn))

    # 获取工具
    tools = [
        ToolRegistry.get_tool("sql_fetcher"),
        ToolRegistry.get_tool("chart_tool"),
        ToolRegistry.get_tool("create_skill"),
    ]
    tools = [t for t in tools if t is not None]

    # 创建 Agent 并执行
    llm = get_llm(timeout=180)  # M2: 分析/报告 Agent 180s
    agent = create_reporter_agent(llm, tools)

    input_message = (
        f"用户问题：{state['user_query']}\n\n"
        f"取数结果（{sql_result.get('row_count', 0)} 条）：\n"
        f"列名：{sql_result.get('columns', [])}\n"
        f"数据摘要：{sql_result.get('rows', [])[:5]}\n\n"
        f"分析洞察：{analysis_result.get('analysis', '无')}\n\n"
        "请生成完整的分析报告。"
    )

    from common.langfuse_setup import get_langfuse_handler
    lf_handler = get_langfuse_handler()
    config = {"callbacks": [lf_handler]} if lf_handler else None
    result = await agent.ainvoke({"messages": [("user", input_message)]}, config=config)
    final_text = result["messages"][-1].content

    events.append(done(DISPLAY_NAME, "报告已完成", emit_fn=emit_fn))

    return {
        "results": {"reporter": {"report": final_text}},
        "events": events,
    }
