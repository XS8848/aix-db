"""默认数据分析团队工作流"""
from multiAgent.agents.langchain.analyst import analyst_node
from multiAgent.agents.langchain.reporter import reporter_node
from multiAgent.agents.nodes.sql_fetcher import sql_fetcher
from multiAgent.workflows.supervisor import (
    advance_step,
    create_simple_supervisor_graph,
    create_supervisor_graph,
    route_next_group,
)


def create_team_workflow(use_llm_router: bool = False):
    """
    创建默认数据分析团队工作流

    Args:
        use_llm_router: 是否使用 LLM 路由（True = Supervisor LLM 决策，
                       False = 简单关键词匹配）
    """
    if use_llm_router:
        return create_supervisor_graph()
    else:
        return create_simple_supervisor_graph()


def create_simple_workflow():
    """创建简单取数工作流（只用 sql_fetcher）"""
    from multiAgent.workflows.builder import WorkflowBuilder

    return (
        WorkflowBuilder()
        .then("sql_fetcher", sql_fetcher)
        .build()
    )


def create_analysis_workflow():
    """创建分析工作流（sql_fetcher + analyst）"""
    from multiAgent.workflows.builder import WorkflowBuilder

    return (
        WorkflowBuilder()
        .then("sql_fetcher", sql_fetcher)
        .then("analyst", analyst_node)
        .build()
    )


def create_full_report_workflow():
    """创建完整报告工作流（sql_fetcher + analyst + reporter）"""
    from multiAgent.workflows.builder import WorkflowBuilder

    return (
        WorkflowBuilder()
        .then("sql_fetcher", sql_fetcher)
        .then("analyst", analyst_node)
        .then("reporter", reporter_node)
        .build()
    )


# 工具级技能节点：白名单工具可注册为图节点（阶段 1）
# - sql_execute：task 作为 SQL 模板（{query} 已由 exec_query 替换为实际问题）
# - sql_generate / terminology_search / qa_example_search：task 作为 query 参数
# chart_tool 依赖上游查询结果（columns/data 无法从 state 映射），不作为独立节点
TOOL_STEP_NAMES = {
    "sql_execute",
    "sql_generate",
    "terminology_search",
    "qa_example_search",
}


def _make_tool_node(tool_name: str):
    """把 ToolRegistry 工具包装为图节点：从 state 映射参数，结果写 results 桶。"""

    async def tool_node(state) -> dict:
        from multiAgent.tools.registry import ToolRegistry

        tool = ToolRegistry.get_tool(tool_name)
        if tool is None:
            return {
                "results": {
                    f"tool:{tool_name}": {
                        "error": f"工具未注册：{tool_name}",
                        "error_type": "unknown",
                    }
                }
            }
        task = state.get("current_task") or state.get("user_query", "")
        schema = tool.args or {}
        args = {}
        if "query" in schema:
            args["query"] = task
        if "datasource_id" in schema:
            args["datasource_id"] = state.get("datasource_id")
        if "sql" in schema:
            args["sql"] = task
        try:
            result = await tool.ainvoke(args)
            return {"results": {f"tool:{tool_name}": result}}
        except Exception as e:
            return {
                "results": {
                    f"tool:{tool_name}": {
                        "error": str(e),
                        "error_type": "unknown",
                    }
                }
            }

    tool_node.__name__ = f"tool_{tool_name}"
    return tool_node


def create_skill_graph():
    """创建技能执行图（S2）：按 execution_plan 步骤顺序执行，跳过 supervisor 决策。

    与 supervisor 图复用同一执行骨架：
    - entry 经 route_next_group 派发第一组（parallel_group=0）
    - 执行节点完成后 → advance（推进 current_step）→ route_next_group 派发下一组
    - 技能步骤 name 支持 Agent 节点（sql_fetcher/analyst/reporter）与工具级节点
      （sql_execute/sql_generate/terminology_search/qa_example_search）；
      exec_query 已把 {query} 占位符替换为实际 user_query。
    """
    from langgraph.graph import END, StateGraph

    from multiAgent.state.team_state import TeamState
    from multiAgent.workflows.supervisor import _compile_graph

    graph = StateGraph(TeamState)

    graph.add_node("advance", advance_step)
    graph.add_node("sql_fetcher", sql_fetcher)
    graph.add_node("analyst", analyst_node)
    graph.add_node("reporter", reporter_node)

    graph.set_conditional_entry_point(route_next_group)
    graph.add_conditional_edges("advance", route_next_group)

    # 各执行节点完成后 → advance（推进到下一组）
    for node in ["sql_fetcher", "analyst", "reporter"]:
        graph.add_edge(node, "advance")

    # 工具级节点：动态注册 + 完成后 → advance
    for tool_name in TOOL_STEP_NAMES:
        graph.add_node(tool_name, _make_tool_node(tool_name))
        graph.add_edge(tool_name, "advance")

    return _compile_graph(graph)
