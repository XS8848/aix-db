"""multiAgent State 定义"""
import operator
from typing import Annotated, Any, TypedDict


def merge_results(a: dict, b: dict) -> dict:
    """LangGraph reducer：合并两个 results 字典"""
    return {**a, **b}


def append_events(a: list, b: list) -> list:
    """LangGraph reducer：追加事件列表"""
    return a + b


class TeamState(TypedDict):
    """
    团队共享状态

    - results: 动态结果桶，key = agent/workflow 名称，value = 其输出
    - events: 事件流，供前端 SSE 实时消费
    - errors: 错误列表
    - execution_plan: Supervisor 生成的执行计划
    - current_step: 当前执行步骤索引
    """

    # ── 输入 ──────────────────────────────────────────────────
    user_query: str
    datasource_id: int | None
    user_id: int | None

    # ── 多轮上下文（可选，MULTI_TURN_CONTEXT=true 时注入） ────
    # 该会话最近几轮问答的摘要文本，供 SQL 生成理解"刚才/上次"等指代
    history_context: str = ""

    # ── 动态结果桶 ────────────────────────────────────────────
    # key = agent/workflow 名称，value = 其输出
    # 示例：{"sql_fetcher": {"rows": [...], "sql": "..."}, "analyst": {...}}
    results: Annotated[dict[str, Any], merge_results]

    # ── 执行计划（Supervisor 生成） ───────────────────────────
    execution_plan: list[dict]  # [{"name": "sql_fetcher", "type": "workflow", "parallel_group": 0}, ...]
    current_step: int

    # ── 事件流（前端实时消费） ────────────────────────────────
    events: Annotated[list[dict], append_events]

    # ── 元数据 ────────────────────────────────────────────────
    errors: Annotated[list[str], operator.add]
    metadata: dict
