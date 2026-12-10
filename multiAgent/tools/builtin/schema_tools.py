"""Schema 确定性工具集（T3）：给 analyst/用户更多确定性能力，减少幻觉。

四个工具全部注册进 ToolRegistry，并在 ANALYST_SYSTEM 声明：
- describe_table: 返回单表 M-Schema（列名/类型/注释）
- list_tables:    返回表名 + 注释
- validate_sql:   只读 SQL 校验（is_safe_sql + sqlglot parse），不执行
- explain_sql:    LLM 生成 SQL 语义说明（人话），temperature=0，无执行
"""

import logging

from multiAgent.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def _get_datasource_type(datasource_id: int) -> str:
    """获取数据源类型（postgresql/mysql/oracle 等），失败默认 postgresql。"""
    try:
        from common.row_permission import get_datasource_type

        return get_datasource_type(datasource_id) or "postgresql"
    except Exception:
        return "postgresql"


@ToolRegistry.register_tool("describe_table")
async def describe_table(table_name: str, datasource_id: int) -> dict:
    """返回单表结构（M-Schema 格式：列名/类型/注释）。

    复用 _get_schema_with_retrieval 的 M-Schema 格式化，再按表名过滤。
    """
    try:
        from multiAgent.tools.builtin.sql_tool import _get_schema_with_retrieval

        schema_str, _engine_info, _ = _get_schema_with_retrieval("", datasource_id)
        if not schema_str:
            return {"found": False, "error": "无法获取 schema 信息", "schema": ""}

        # M-Schema 文本按表切块（"表名(列名 类型 注释)" 形式）
        lines = [ln for ln in schema_str.splitlines() if ln.strip()]
        table_lines = []
        in_target = False
        target = f"{table_name}("
        for ln in lines:
            stripped = ln.strip()
            if in_target:
                table_lines.append(stripped)
                if stripped.endswith(")"):
                    break
            elif target in stripped.replace(" ", ""):
                in_target = True
                table_lines.append(stripped)
        if not table_lines:
            return {"found": False, "error": f"表 {table_name} 不存在或未检索到", "schema": ""}
        return {"found": True, "table": table_name, "schema": "\n".join(table_lines)}
    except Exception as e:
        logger.warning("describe_table 失败: %s", e)
        return {"found": False, "error": str(e), "schema": ""}


@ToolRegistry.register_tool("list_tables")
async def list_tables(datasource_id: int) -> dict:
    """返回数据源全部表名 + 注释。"""
    try:
        from multiAgent.core.table_retriever import TableRetriever

        retriever = TableRetriever(datasource_id)
        table_info = retriever._fetch_all_table_info()
        tables = [
            {
                "name": name,
                "comment": info.get("table_comment", ""),
                "column_count": len(info.get("columns", {})),
            }
            for name, info in table_info.items()
        ]
        tables.sort(key=lambda t: t["name"])
        return {"count": len(tables), "tables": tables}
    except Exception as e:
        logger.warning("list_tables 失败: %s", e)
        return {"count": 0, "tables": [], "error": str(e)}


@ToolRegistry.register_tool("validate_sql")
async def validate_sql(sql: str) -> dict:
    """校验 SQL 是否只读安全 + 语法可解析（不执行）。返回 {valid, issues[], reason}。"""
    from common.sql_util import is_safe_sql

    issues: list[str] = []
    if not sql or not sql.strip():
        return {"valid": False, "issues": ["SQL 为空"], "reason": "SQL 为空"}

    if not is_safe_sql(sql):
        issues.append("非只读语句（仅允许 SELECT/WITH）")
    try:
        import sqlglot

        sqlglot.parse_one(sql, read="postgres")
    except Exception as e:
        issues.append(f"语法解析失败: {e}")

    if issues:
        return {"valid": False, "issues": issues, "reason": "; ".join(issues)}
    return {"valid": True, "issues": [], "reason": "只读且语法合法"}


@ToolRegistry.register_tool("explain_sql")
async def explain_sql(sql: str, datasource_id: int) -> dict:
    """LLM 生成 SQL 语义说明（人话），temperature=0，无执行。"""
    from langchain_core.messages import HumanMessage, SystemMessage

    from common.llm_util import get_llm

    try:
        llm = get_llm(temperature=0, timeout=60)
        system = (
            "你是 SQL 语义解释器。用通俗中文解释给定 SQL 的查询意图："
            "查什么表、过滤/聚合/排序逻辑、输出什么。只解释，不生成新 SQL，不评价。"
        )
        resp = await llm.ainvoke([
            SystemMessage(content=system),
            HumanMessage(content=f"SQL:\n{sql}"),
        ])
        text = getattr(resp, "content", str(resp))
        return {"success": True, "sql": sql, "explanation": str(text).strip()}
    except Exception as e:
        logger.warning("explain_sql 失败: %s", e)
        return {"success": False, "sql": sql, "explanation": "", "error": str(e)}
