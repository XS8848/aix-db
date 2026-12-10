from typing import Any

from pydantic import BaseModel
from typing_extensions import TypedDict


class ExecutionResult(BaseModel):
    success: bool
    data: list[dict[str, Any]] | None = None
    error: str | None = None


class AgentState(TypedDict):
    user_query: str
    db_info: dict | None
    table_relationship: list[dict[str, Any]] | None
    generated_sql: str | None
    execution_result: ExecutionResult | None
    report_summary: str | None
    attempts: int = 0
    correct_attempts: int = 0
    chart_type: str | None
    chart_config: dict[str, Any] | None
    render_data: dict[str, Any] | None
    datasource_id: int | None
    user_id: int | None
    filtered_sql: str | None
    recommended_questions: list[str] | None
    used_tables: list[str] | None
    bm25_tokens: list[str] | None
    error_message: str | None
    memory_context: str | None
