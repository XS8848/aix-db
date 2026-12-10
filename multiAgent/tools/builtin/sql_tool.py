"""SQL 工具集"""

import asyncio
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor

from multiAgent.context import _sse_emitter_ctx
from multiAgent.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=4)


# 无 LIMIT 查询的兜底行数上限（环境变量可调）
MAX_QUERY_ROWS = int(os.getenv("MAX_QUERY_ROWS", "5000"))

# ── 列值采样（注入 M-Schema 帮助 LLM 理解列的数据内容） ──────────
# 例：city 列存 '北京市/上海市'，模型看到样例后生成 city='北京市' 而非 city='北京'
ENABLE_COLUMN_SAMPLES = os.getenv("ENABLE_COLUMN_SAMPLES", "true").lower() in (
    "true",
    "1",
    "yes",
)
COLUMN_SAMPLE_COUNT = int(os.getenv("COLUMN_SAMPLE_COUNT", "3"))
COLUMN_SAMPLE_MAX_LEN = int(os.getenv("COLUMN_SAMPLE_MAX_LEN", "24"))

# ── M-Schema 显式缓存（dashscope context cache） ────────────────
# 小表数数据源用【全量 schema】挂 cache_control 标记（缓存块 = system + 全量 M-Schema，
# 需 ≥1024 token），跨请求/跨会话稳定命中（命中价 10%）；表数超过阈值时回退按问题
# 检索裁剪（避免全量提示词稀释注意力，代价是缓存不生效）。
ENABLE_SCHEMA_CACHE = os.getenv("ENABLE_SCHEMA_CACHE", "true").lower() in (
    "true",
    "1",
    "yes",
)
SCHEMA_CACHE_MAX_TABLES = int(os.getenv("SCHEMA_CACHE_MAX_TABLES", "12"))


def _table_count_ok_for_cache(datasource_id: int) -> bool:
    """数据源 checked 表数 ≤ SCHEMA_CACHE_MAX_TABLES 时可用全量 schema + 显式缓存。"""
    if not datasource_id:
        return False
    try:
        from model.datasource_models import DatasourceTable
        from model.db_connection_pool import get_db_pool

        with get_db_pool().get_session() as session:
            count = (
                session.query(DatasourceTable)
                .filter(
                    DatasourceTable.ds_id == datasource_id,
                    DatasourceTable.checked,
                )
                .count()
            )
        return count <= SCHEMA_CACHE_MAX_TABLES
    except Exception as e:
        logger.warning("表数统计失败，回退检索裁剪: %s", e)
        return False


def _is_sensitive_column(column_name: str) -> bool:
    # 与列内容分析器共享同一份敏感列黑名单
    from services.column_profiler import is_sensitive_column

    return is_sensitive_column(column_name)


def _quote_table_identifier(table_name: str, datasource_id: int) -> str:
    """按数据源方言给表名加引号（MySQL 反引号，其余双引号）。"""
    try:
        from common.row_permission import get_datasource_type

        if (get_datasource_type(datasource_id) or "").lower() == "mysql":
            return f"`{table_name}`"
    except Exception:
        pass
    return f'"{table_name}"'


def _fetch_column_samples(
    table_info: dict[str, dict],
    datasource_id: int,
) -> dict[str, dict[str, list]]:
    """并发取选中表的前 N 行，提取每列的非空值作为数据样例。

    返回 {table_name: {column: [value, ...]}}。样例供 M-Schema 使用，
    让 LLM 看到列的真实取值（如 city='北京市' 而非 '北京'），提升 SQL 条件准确率。
    复用 _execute_sql_sync：自带安全校验、行权限注入与行数兜底。
    """
    if not ENABLE_COLUMN_SAMPLES or not table_info:
        return {}

    # 多取几行再截取去重值，避免前 N 行全是同一值（如 city 前 3 行都是北京市）
    fetch_limit = COLUMN_SAMPLE_COUNT * 3

    def _sample_one(table_name: str) -> dict[str, list]:
        try:
            quoted = _quote_table_identifier(table_name, datasource_id)
            result = _execute_sql_sync(
                f"SELECT * FROM {quoted} LIMIT {fetch_limit}",
                datasource_id,
            )
            if result.get("error") or not result.get("rows"):
                return {}
            seen: dict[str, list] = {}
            for row in result["rows"]:
                for col, val in row.items():
                    if _is_sensitive_column(col):
                        continue
                    if col not in seen:
                        seen[col] = []
                    if len(seen[col]) >= COLUMN_SAMPLE_COUNT:
                        continue
                    if val is None or val == "":
                        continue
                    text = str(val)
                    # 过滤 pandas 空值标记与超长值
                    if text in ("NaT", "nan", "None") or len(text) > COLUMN_SAMPLE_MAX_LEN:
                        continue
                    if text not in seen[col]:
                        seen[col].append(text)
            return {k: v for k, v in seen.items() if v}
        except Exception as e:
            logger.warning("列值采样失败（表 %s）: %s", table_name, e)
            return {}

    # 用 concurrent.futures 而非 asyncio：本函数在 executor 线程内被调用，
    # 同步阻塞等待即可，避免依赖事件循环驱动 future 完成
    futures = {
        table_name: _executor.submit(_sample_one, table_name)
        for table_name in table_info
    }
    samples: dict[str, dict[str, list]] = {}
    for table_name, fut in futures.items():
        col_samples = fut.result()
        if col_samples:
            samples[table_name] = col_samples
    return samples


def _enforce_row_limit(sql: str, datasource_id: int) -> str:
    """对无 LIMIT 的 SELECT 追加行数上限，防止大表查询拖垮 worker"""
    import sqlglot
    from sqlglot import exp

    from common.row_permission import get_datasource_type

    try:
        from common.row_permission import _get_sqlglot_dialect

        dialect = _get_sqlglot_dialect(get_datasource_type(datasource_id))
        ast = sqlglot.parse_one(sql, read=dialect)
        if ast is None:
            return sql
        if isinstance(ast, exp.Select) and not ast.args.get("limit"):
            ast.set("limit", exp.Limit(expression=exp.Literal.number(MAX_QUERY_ROWS)))
            return ast.sql(dialect=dialect)
        return sql
    except Exception as e:
        logger.warning("行数限制注入失败，按原 SQL 执行: %s", e)
        return sql


def _execute_sql_sync(sql: str, datasource_id: int) -> dict:
    """同步执行 SQL（使用 DatabaseService）"""
    from common.sql_util import is_safe_sql

    start_ts = time.time()

    def elapsed() -> int:
        return int((time.time() - start_ts) * 1000)

    if not is_safe_sql(sql):
        logger.error("不安全的SQL被执行拦截: %s", sql)
        return {
            "rows": [],
            "columns": [],
            "row_count": 0,
            "error": "不安全的SQL语句，已拦截",
            "error_type": "parse",
            "elapsed_ms": elapsed(),
        }

    try:
        # ── 行级权限注入（fail-closed：重写失败则拒绝执行） ──
        from common.row_permission import apply_row_permission
        from multiAgent.context import _user_id_ctx

        user_id = _user_id_ctx.get()
        if user_id:
            filtered_sql, perm_error = apply_row_permission(sql, datasource_id, user_id)
            if perm_error:
                logger.error("行权限应用失败，拒绝执行: %s", perm_error)
                return {
                    "rows": [],
                    "columns": [],
                    "row_count": 0,
                    "error": perm_error,
                    "error_type": "permission",
                    "elapsed_ms": elapsed(),
                }
            sql = filtered_sql

        # ── 行数上限兜底 ──
        sql = _enforce_row_limit(sql, datasource_id)

        from multiAgent.core.database_service import get_database_service

        db_service = get_database_service(datasource_id)
        result = db_service.execute_raw_sql(sql)

        if result["success"]:
            return {
                "rows": result["data"],
                "columns": list(result["data"][0].keys()) if result["data"] else [],
                "row_count": len(result["data"]),
                "elapsed_ms": elapsed(),
            }
        else:
            return {
                "rows": [],
                "columns": [],
                "row_count": 0,
                "error": result["error"],
                "error_type": "db",
                "elapsed_ms": elapsed(),
            }
    except Exception as e:
        logger.error(f"SQL execute error: {e}")
        return {
            "rows": [],
            "columns": [],
            "row_count": 0,
            "error": str(e),
            "error_type": "unknown",
            "elapsed_ms": elapsed(),
        }


@ToolRegistry.register_tool("sql_execute", timeout=60)
async def sql_execute(sql: str, datasource_id: int) -> dict:
    """执行 SQL，返回查询结果。"""
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(
        _executor, _execute_sql_sync, sql, datasource_id
    )
    return result


# 工具结果截断行数（T2）：大结果集不再膨胀 analyst 上下文
SQL_RESULT_ROW_LIMIT = int(os.getenv("SQL_RESULT_ROW_LIMIT", "50"))


def _build_column_summary(rows: list[dict], columns: list[str]) -> dict:
    """对查询结果做纯统计摘要（LLM 不生成，避免幻觉）。

    数值列输出 min/max/avg；非数值列输出 distinct 数与 Top 值。
    空结果返回 {}，异常字段静默跳过。
    """
    if not rows or not columns:
        return {}
    summary: dict = {}
    for col in columns:
        try:
            values = [r.get(col) for r in rows if r.get(col) is not None]
            if not values:
                continue
            # 尝试数值化：全部可转 float 视为数值列
            numeric = []
            is_numeric = True
            for v in values:
                try:
                    numeric.append(float(v))
                except (TypeError, ValueError):
                    is_numeric = False
                    break
            if is_numeric and len(numeric) == len(values):
                summary[col] = {
                    "min": min(numeric),
                    "max": max(numeric),
                    "avg": round(sum(numeric) / len(numeric), 4),
                    "count": len(values),
                }
            else:
                from collections import Counter

                counter = Counter(str(v) for v in values)
                top = [{"value": k, "count": c} for k, c in counter.most_common(3)]
                summary[col] = {
                    "distinct": len(counter),
                    "count": len(values),
                    "top": top,
                }
        except Exception:
            continue
    return summary


@ToolRegistry.register_tool("sql_fetcher", timeout=60)
async def sql_fetcher(query: str) -> dict:
    """根据自然语言描述从数据库取数。参数 query 必须是一个自然语言问题（如"每个品类的月销售额趋势"），绝不能传 SQL 语句。"""
    from multiAgent.context import _datasource_id_ctx
    from multiAgent.workflows.events import think

    datasource_id = _datasource_id_ctx.get()
    emit_fn = _sse_emitter_ctx.get()

    # 开始在某个子问题上取数
    think("数据分析师", f"查询：{query}", emit_fn=emit_fn)

    # 1. 术语表检索
    term_result = await terminology_search(query, datasource_id)
    term_context = term_result.get("context", "") if term_result else ""

    # 2. Q&A 示例检索
    qa_result = await qa_example_search(query, datasource_id)
    qa_context = qa_result.get("context", "") if qa_result else ""

    # 3. SQL 生成
    generated = await _sql_generate_internal(
        query=query,
        datasource_id=datasource_id,
        terminologies=term_context,
        data_training=qa_context,
    )

    if not generated.get("success"):
        error_msg = generated.get("error", "SQL生成失败")
        think("数据分析师", f"查询：{query} — {error_msg}", emit_fn=emit_fn)
        return {
            "error": error_msg,
            "error_type": "llm",
            "rows": [],
            "columns": [],
            "row_count": 0,
            "sql": "",
        }

    sql = generated.get("sql", "")

    # 4. SQL 执行
    result = await sql_execute(sql=sql, datasource_id=datasource_id)

    if result.get("error"):
        think("数据分析师", f"查询：{query} — {result['error']}", emit_fn=emit_fn)
        return {
            "error": result["error"],
            "error_type": result.get("error_type", "db"),
            "rows": [],
            "columns": [],
            "row_count": 0,
            "sql": sql,
        }

    rows = result.get("rows", [])
    columns = result.get("columns", [])
    row_count = result.get("row_count", 0)
    think(
        "数据分析师", f"查询：{query} — 取数完成，{row_count} 条记录", emit_fn=emit_fn
    )

    return {
        "sql": sql,
        "rows": rows[:SQL_RESULT_ROW_LIMIT],
        "columns": columns,
        "row_count": row_count,
        "summary": _build_column_summary(rows, columns),
    }


def _get_schema_with_retrieval(user_query: str, datasource_id: int) -> tuple:
    """
    使用 DatabaseService 获取 schema 信息。
    返回 (schema_str, engine_info, datasource_type)
    """
    from multiAgent.core.database_service import get_database_service
    from services.schema_formatter import (
        format_schema_to_m_schema,
        get_database_engine_info,
    )

    try:
        db_service = get_database_service(datasource_id)

        # 构建状态
        state = {
            "user_query": user_query,
            "user_id": None,
            "datasource_id": datasource_id,
        }

        # 使用 DatabaseService 获取表结构（智能选表）
        state = db_service.get_table_schema(state)

        db_info = state.get("db_info", {})
        if not db_info:
            return "", "PostgreSQL", "postgresql"

        # 获取数据源类型
        datasource_type = "postgresql"
        try:
            from model.datasource_models import Datasource
            from model.db_connection_pool import get_db_pool

            with get_db_pool().get_session() as session:
                ds = (
                    session
                    .query(Datasource)
                    .filter(Datasource.id == datasource_id)
                    .first()
                )
                if ds:
                    datasource_type = ds.type or "postgresql"
        except Exception:
            pass

        # 获取数据库名
        db_name = "database"
        try:
            from common.datasource_util import DatasourceConfigUtil

            with get_db_pool().get_session() as session:
                ds = (
                    session
                    .query(Datasource)
                    .filter(Datasource.id == datasource_id)
                    .first()
                )
                if ds:
                    config = DatasourceConfigUtil.decrypt_config(ds.configuration)
                    database = config.get("database")
                    db_schema = config.get("dbSchema")
                    if (
                        datasource_type
                        in ["pg", "oracle", "sqlServer", "kingbase", "redshift", "dm"]
                        and db_schema
                    ):
                        db_name = db_schema
                    else:
                        db_name = database or db_schema or "database"
        except Exception:
            pass

        # 列值采样：持久化画像（data_profile）缺失的列，运行时采样兜底，
        # 让 LLM 知道列的取值格式（如 city='北京市' 而非 '北京'）
        if db_info:
            try:
                col_samples = _fetch_column_samples(db_info, datasource_id)
                for tname, cols in col_samples.items():
                    table_cols = db_info.get(tname, {}).get("columns", {})
                    for cname, vals in cols.items():
                        if cname in table_cols and not table_cols[cname].get("profile"):
                            table_cols[cname]["samples"] = vals
            except Exception as e:
                logger.warning("列值采样失败（整体跳过）: %s", e)

        # 格式化 schema
        schema_str = format_schema_to_m_schema(
            db_info=db_info,
            db_name=db_name,
            db_type=datasource_type,
        )

        engine_info = get_database_engine_info(datasource_type)

        return schema_str, engine_info, datasource_type

    except Exception as e:
        logger.warning(f"获取 schema 失败: {e}")
        return "", "postgresql"


@ToolRegistry.register_tool("sql_generate")
async def sql_generate(query: str, datasource_id: int, context: dict = None) -> dict:
    """Text-to-SQL：将自然语言问题转为 SQL（不含 RAG 上下文）"""
    return await _sql_generate_internal(query, datasource_id)


async def _sql_generate_internal(
    query: str,
    datasource_id: int,
    terminologies: str = "",
    data_training: str = "",
    history_context: str = "",
) -> dict:
    """Text-to-SQL：将自然语言问题转为 SQL（支持 RAG 上下文）"""
    from datetime import datetime

    from langchain_core.messages import HumanMessage, SystemMessage

    from common.llm_util import get_llm

    start_ts = time.time()

    def elapsed() -> int:
        return int((time.time() - start_ts) * 1000)

    # 获取 schema 信息（缓存模式：小表数数据源用全量 schema 挂 cache_control，
    # 跨请求稳定命中；否则按问题检索裁剪）
    loop = asyncio.get_event_loop()
    use_full_schema = False
    if ENABLE_SCHEMA_CACHE:
        use_full_schema = await loop.run_in_executor(
            _executor, _table_count_ok_for_cache, datasource_id
        )
    if use_full_schema:
        # 空查询 → db_service 直接返回全部 checked 表（不检索、不带 embedding 开销）
        schema_str, engine_info, datasource_type = await loop.run_in_executor(
            _executor, _get_schema_with_retrieval, "", datasource_id
        )
    else:
        schema_str, engine_info, datasource_type = await loop.run_in_executor(
            _executor, _get_schema_with_retrieval, query, datasource_id
        )

    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 加载方言 SQL 模板（引用规则、分页语法、函数差异、正反示例）
    from services.template.loader import TemplateLoader

    sql_tpl = TemplateLoader.load_sql_template(datasource_type)
    tpl = sql_tpl.get("template", {})
    quot_rule = tpl.get("quot_rule", "")
    limit_rule = tpl.get("limit_rule", "")
    other_rule = tpl.get("other_rule", "")
    basic_example = tpl.get("basic_example", "")

    # 多轮上下文段:帮助模型理解"刚才/上次"等指代(开关 MULTI_TURN_CONTEXT 控制)
    history_section = ""
    if history_context:
        history_section = (
            "<Conversation-History>\n"
            "以下是该会话最近的问答记录，用于理解用户问题中的指代（如“刚才/上次/在此基础上”）。"
            "仅作参考，不要重复提问或质疑。\n"
            f"{history_context}\n"
            "</Conversation-History>\n"
        )

    # 构建提示词（PM1：从 yaml/prompts/sql_generate.yaml 加载，改提示词不改代码）
    from services.template.loader import PromptLoader

    sql_prompt = PromptLoader.load_prompt("sql_generate")
    # system 仅含静态内容（缓存友好）；动态检索结果全部进 user 消息
    system_prompt = sql_prompt["system"].format(
        engine_info=engine_info,
        quot_rule=quot_rule,
        limit_rule=limit_rule,
        other_rule=other_rule,
        basic_example=basic_example,
    )
    schema_block = sql_prompt["user_schema"].format(schema_str=schema_str)
    query_block = sql_prompt["user_query"].format(
        terminologies=terminologies,
        data_training=data_training,
        history_section=history_section,
        current_time=current_time,
        query=query,
    )
    if use_full_schema:
        # 缓存块 = system + 全量 M-Schema（需 ≥1024 token）；cache_control 标记在
        # M-Schema 块上，缓存范围 = messages 开头到此块。命中部分按 10% 计费。
        human_content = [
            {
                "type": "text",
                "text": schema_block,
                "cache_control": {"type": "ephemeral"},
            },
            {"type": "text", "text": query_block},
        ]
    else:
        human_content = [
            {"type": "text", "text": schema_block},
            {"type": "text", "text": query_block},
        ]

    # ── SQL 生成（重试 1 次，容忍 LLM 抖动/JSON 解析失败） ──
    max_attempts = 2
    last_error = "SQL生成失败"
    for attempt in range(1, max_attempts + 1):
        try:
            llm = get_llm(temperature=0, timeout=60)  # M2: SQL 生成 60s
            messages = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=human_content),
            ]
            result = await llm.ainvoke(messages)
            content = getattr(result, "content", str(result))

            # 解析 JSON（兼容多种格式）
            parsed = _parse_sql_generation_result(content)
            if parsed and parsed.get("success"):
                sql_text = parsed.get("sql", "").strip()
                if not sql_text:
                    last_error = "生成的 SQL 为空"
                    if attempt < max_attempts:
                        continue
                    break
                return {
                    "success": True,
                    "sql": sql_text,
                    "tables": parsed.get("tables", []),
                    "chart_type": parsed.get(
                        "chart-type", parsed.get("chart_type", "table")
                    ),
                    "elapsed_ms": elapsed(),
                }
            last_error = (
                parsed.get("message", "SQL生成失败") if parsed else "JSON解析失败"
            )
        except Exception as e:
            last_error = str(e)
            logger.warning("SQL 生成第 %d 次尝试失败: %s", attempt, e)
        if attempt < max_attempts:
            logger.info("SQL 生成重试（第 %d 次）", attempt + 1)

    return {
        "success": False,
        "error": last_error,
        "error_type": "llm",
        "elapsed_ms": elapsed(),
    }


def _parse_sql_generation_result(response_content: str) -> dict | None:
    """解析 LLM 返回的 SQL JSON"""
    import json

    response_content = response_content.strip()

    if "```json" in response_content:
        response_content = response_content.split("```json", 1)[1]
    if "```" in response_content:
        response_content = response_content.split("```", 1)[0]
    response_content = response_content.strip()

    try:
        return json.loads(response_content)
    except json.JSONDecodeError:
        pass

    try:

        def fix_sql_field(match):
            prefix = match.group(1)
            sql_content = match.group(2)
            suffix = match.group(3)
            fixed_sql = re.sub(r"\\\s*\n\s*", " ", sql_content)
            return f"{prefix}{fixed_sql}{suffix}"

        fixed_content = re.sub(
            r'("sql"\s*:\s*")(.*?)(")',
            fix_sql_field,
            response_content,
            flags=re.DOTALL,
        )
        return json.loads(fixed_content)
    except Exception:
        pass

    try:
        json_match = re.search(
            r"\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", response_content, re.DOTALL
        )
        if not json_match:
            return None
        extracted_json = json_match.group(0)

        def fix_extracted_sql(match):
            fixed_sql = re.sub(r"\\\s*\n\s*", " ", match.group(2), flags=re.MULTILINE)
            return f"{match.group(1)}{fixed_sql}{match.group(3)}"

        fixed_extracted = re.sub(
            r'("sql"\s*:\s*")(.*?)(")',
            fix_extracted_sql,
            extracted_json,
            flags=re.DOTALL,
        )
        return json.loads(fixed_extracted)
    except Exception:
        return None


@ToolRegistry.register_tool("terminology_search")
async def terminology_search(query: str, datasource_id: int) -> dict:
    """术语表检索"""
    try:
        from services.terminology_retriever import (
            retrieve_terminologies_async,
        )

        formatted_str, raw_list = await retrieve_terminologies_async(
            question=query,
            datasource_id=datasource_id,
            oid=1,
            top_k=5,
        )
        if formatted_str:
            matched_terms = [item["words"] for item in raw_list if item.get("words")]
            matched_term_details = [
                {"words": item["words"], "description": item.get("description", "")}
                for item in raw_list
                if item.get("words")
            ]
            context_str = _format_terminology_context(formatted_str)
            return {
                "matched": True,
                "result": formatted_str,
                "context": context_str,
                "matched_terms": matched_terms,
                "matched_term_details": matched_term_details,
            }
    except Exception as e:
        logger.warning(f"术语表检索失败: {e}")

    return {
        "matched": False,
        "result": None,
        "context": "",
        "matched_terms": [],
        "matched_term_details": [],
    }


@ToolRegistry.register_tool("qa_example_search")
async def qa_example_search(query: str, datasource_id: int) -> dict:
    """Q&A 示例检索"""
    try:
        from services.training_retriever import (
            retrieve_training_examples_async,
        )

        formatted_str, raw_list = await retrieve_training_examples_async(
            question=query,
            datasource_id=datasource_id,
            oid=1,
            top_k=3,
        )
        if formatted_str:
            matched_questions = [
                item["question"] for item in raw_list if item.get("question")
            ]
            context_str = _format_training_context(formatted_str)
            return {
                "matched": True,
                "result": formatted_str,
                "context": context_str,
                "matched_questions": matched_questions,
            }
    except Exception as e:
        logger.warning(f"Q&A 检索失败: {e}")

    return {"matched": False, "result": None, "context": "", "matched_questions": []}


def _format_terminology_context(terminologies: dict) -> str:
    """将术语检索结果格式化为上下文字符串"""
    if not terminologies:
        return ""
    return f"\n\n<terminologies>\n{terminologies}\n</terminologies>"


def _format_training_context(training_result: str) -> str:
    """将 Q&A 示例检索结果格式化为上下文字符串"""
    if not training_result:
        return ""
    return f"\n\n<data_training>\n{training_result}\n</data_training>"
