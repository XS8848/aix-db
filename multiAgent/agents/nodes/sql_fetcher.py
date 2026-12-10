"""SQL 取数 Workflow 节点"""
import logging

from multiAgent.context import _sse_emitter_ctx
from multiAgent.state.team_state import TeamState
from multiAgent.tools.registry import ToolRegistry
from multiAgent.workflows.events import (
    done,
    error,
    report_step,
    think,
    thinking,
    tool_call,
)

logger = logging.getLogger(__name__)

DISPLAY_NAME = "数据工程师"


async def sql_fetcher(state: TeamState) -> dict:
    """
    SQL 取数 Workflow（确定性 Pipeline）：
    1. 术语表检索 → 注入 SQL 生成上下文
    2. Q&A 示例检索 → 注入 SQL 生成上下文
    3. SQL 生成 + 执行 → 返回结果
    """
    query = state["user_query"]
    datasource_id = state["datasource_id"]
    emit_fn = _sse_emitter_ctx.get()
    events = []

    try:
        # ── Step 1：术语表检索 ─────────────────────────
        term_tool = ToolRegistry.get_tool("terminology_search")
        term_result = await term_tool.ainvoke({"query": query, "datasource_id": datasource_id})
        term_context = term_result.get("context", "") if term_result else ""

        term_details = term_result.get("matched_term_details", []) if term_result else []
        if term_details:
            parts = []
            for item in term_details:
                words_str = '｜'.join(item["words"])
                desc = item.get("description", "")
                parts.append(f"{words_str}（{desc}）" if desc else words_str)
            think(DISPLAY_NAME, f"检索术语表，匹配[{', '.join(parts)}]", emit_fn=emit_fn)
        else:
            think(DISPLAY_NAME, "检索术语表，未匹配", emit_fn=emit_fn)

        # ── Step 2：Q&A 示例检索 ──────────────────────
        qa_tool = ToolRegistry.get_tool("qa_example_search")
        qa_result = await qa_tool.ainvoke({"query": query, "datasource_id": datasource_id})
        qa_context = qa_result.get("context", "") if qa_result else ""

        matched_questions = qa_result.get("matched_questions", []) if qa_result else []
        if matched_questions:
            think(DISPLAY_NAME, f"检索 SQL 示例，匹配[{', '.join(matched_questions)}]", emit_fn=emit_fn)
        else:
            think(DISPLAY_NAME, "检索 SQL 示例，未匹配", emit_fn=emit_fn)

        # ── Step 3：SQL 生成 ──────────────────────────────────
        events.append(report_step(DISPLAY_NAME, "正在编写 SQL 语句...", thinking, emit_fn=emit_fn))

        from multiAgent.tools.builtin.sql_tool import _sql_generate_internal

        generated = await _sql_generate_internal(
            query=query,
            datasource_id=datasource_id,
            terminologies=term_context,
            data_training=qa_context,
            history_context=state.get("history_context", ""),
        )

        if not generated.get("success"):
            events.append(report_step(DISPLAY_NAME, f"SQL 生成失败：{generated.get('error', '未知错误')}", error, emit_fn=emit_fn))
            return {
                "results": {
                    "sql_fetcher": {
                        "error": generated.get("error", "SQL生成失败"),
                        "error_type": generated.get("error_type", "llm"),
                    }
                },
                "events": events,
            }

        # ── Step 4：SQL 执行 ─────────────────────────────────
        sql = generated.get("sql", "")
        events.append(report_step(DISPLAY_NAME, "SQL 已生成，正在执行查询...", tool_call, data={"sql": sql}, emit_fn=emit_fn))

        # ── Step 4：执行 SQL ───────────────────────────
        sql_execute_tool = ToolRegistry.get_tool("sql_execute")
        result = await sql_execute_tool.ainvoke({
            "sql": sql,
            "datasource_id": datasource_id,
        })

        if result.get("error"):
            events.append(report_step(DISPLAY_NAME, f"SQL 执行失败：{result['error']}", error, emit_fn=emit_fn))
            return {
                "results": {
                    "sql_fetcher": {
                        "error": result["error"],
                        "error_type": result.get("error_type", "db"),
                    }
                },
                "events": events,
            }

        events.append(report_step(DISPLAY_NAME, f"取数完成，获取到 {result['row_count']} 条记录", done, data={"source": "sql_generate", "row_count": result["row_count"]}, emit_fn=emit_fn))

        return {
            "results": {
                "sql_fetcher": {
                    "sql": sql,
                    "rows": result.get("rows", []),
                    "columns": result.get("columns", []),
                    "row_count": result.get("row_count", 0),
                }
            },
            "events": events,
        }

    except Exception as e:
        logger.error(f"SQL fetcher error: {e}", exc_info=True)
        events.append(report_step(DISPLAY_NAME, f"取数失败：{str(e)}", error, emit_fn=emit_fn))
        return {
            "results": {
                "sql_fetcher": {
                    "error": str(e),
                    "error_type": "timeout" if isinstance(e, TimeoutError) else "unknown",
                }
            },
            "events": events,
        }
