"""multiAgent 工作流执行服务"""

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import date, datetime
from typing import Any

from constants.code_enum import DataTypeEnum
from multiAgent.context import (
    _datasource_id_ctx,
    _sse_emitter_ctx,
    _think_log_ctx,
    _user_id_ctx,
)

logger = logging.getLogger(__name__)

# ── 全局并发背压：限制同时运行的 agent 工作流数量（默认 8） ──
# 防止高并发请求打爆 LLM API 配额与数据库连接池
_agent_semaphore: asyncio.Semaphore | None = None
_agent_semaphore_lock = asyncio.Lock()

# ── SC1：每数据源并发配额（默认 4）：单数据源突发不挤占其他数据源 ──
_per_datasource_semaphores: dict[int, asyncio.Semaphore] = {}
_per_datasource_lock = asyncio.Lock()


def _get_datasource_semaphore(datasource_id: int | None) -> asyncio.Semaphore | None:
    """按数据源获取信号量（懒初始化；无数据源时返回 None 跳过）。"""
    if not datasource_id:
        return None
    sem = _per_datasource_semaphores.get(datasource_id)
    if sem is not None:
        return sem
    # 进程级并发下字典竞争：用独立锁保护懒初始化
    import threading

    with threading.Lock():
        sem = _per_datasource_semaphores.get(datasource_id)
        if sem is None:
            sem = asyncio.Semaphore(
                int(os.getenv("MAX_CONCURRENT_PER_DATASOURCE", "4"))
            )
            _per_datasource_semaphores[datasource_id] = sem
    return sem

# ── 图级超时（L1）：整图执行硬上限（秒），不再依赖 Sanic RESPONSE_TIMEOUT 兜底 ──
AGENT_GRAPH_TIMEOUT = int(os.getenv("AGENT_GRAPH_TIMEOUT", "180"))


def _get_agent_semaphore() -> asyncio.Semaphore:
    """懒初始化全局信号量（进程级，多 worker 各自独立）"""
    global _agent_semaphore
    if _agent_semaphore is None:
        _agent_semaphore = asyncio.Semaphore(
            int(os.getenv("MAX_CONCURRENT_AGENTS", "8"))
        )
    return _agent_semaphore


# ── 运行中任务注册表：task_id → asyncio.Task，供 stop_chat 取消 ──
_running_tasks: dict[str, asyncio.Task] = {}
_running_tasks_lock = asyncio.Lock()


async def register_task(task_id: str, task: asyncio.Task) -> None:
    async with _running_tasks_lock:
        _running_tasks[task_id] = task


async def unregister_task(task_id: str) -> None:
    async with _running_tasks_lock:
        _running_tasks.pop(task_id, None)


async def cancel_task(task_id: str) -> bool:
    """取消指定任务。返回是否找到并已发起取消。"""
    async with _running_tasks_lock:
        task = _running_tasks.get(task_id)
    if task is None or task.done():
        return False
    task.cancel()
    return True


class DateTimeEncoder(json.JSONEncoder):
    """自定义 JSON 编码器，处理 datetime 和 date 对象"""

    def default(self, obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, date):
            return obj.isoformat()
        if hasattr(obj, "__str__"):
            return str(obj)
        return super().default(obj)


def safe_json_dumps(obj, **kwargs):
    """安全的 JSON dumps，捕获序列化错误"""
    try:
        return json.dumps(obj, ensure_ascii=False, cls=DateTimeEncoder, **kwargs)
    except (TypeError, ValueError) as e:
        logger.warning("JSON serialization error, falling back to str: %s", e)
        # 尝试将整个对象转为字符串
        try:
            return json.dumps(
                {"error": "serialization_error", "message": str(obj)},
                ensure_ascii=False,
            )
        except Exception:
            return json.dumps({"error": "serialization_error"}, ensure_ascii=False)


class SqlResultAdapter:
    """
    适配器：将 multi-agent 的 dict 格式 results["sql_fetcher"]
    转换为 ResultPersistence / add_user_record 期望的属性风格对象
    """

    def __init__(self, sql_data: dict):
        self.sql = sql_data.get("sql", "")
        self.rows = sql_data.get("rows", [])
        self.columns = sql_data.get("columns", [])
        self.row_count = sql_data.get("row_count", 0)
        self.data = self.rows  # 属性别名，供 build_sql_result_bus_data 使用
        self.generated_sql = self.sql
        self.summary = (
            f"查询结果：{self.row_count} 条记录"
            if self.row_count > 0
            else "查询结果：0 条记录"
        )
        self.diagnostics = {}


class MultiAgentRequest:
    """multiAgent 请求处理服务类"""

    async def exec_query(self, res, req_obj=None, token=None):
        """执行多 Agent 工作流（全局背压 + 每数据源配额，SC1）"""
        sem = _get_agent_semaphore()
        # 从请求体解析数据源（若未提供则从 req_obj 提取）
        datasource_id = None
        if req_obj and isinstance(req_obj, dict):
            datasource_id = req_obj.get("datasource_id")
        ds_sem = _get_datasource_semaphore(datasource_id)

        await sem.acquire()
        if ds_sem is not None:
            await ds_sem.acquire()
        try:
            return await self._exec_query_inner(res, req_obj, token)
        finally:
            if ds_sem is not None:
                ds_sem.release()
            sem.release()

    async def _exec_query_inner(self, res, req_obj=None, token=None):
        """执行多 Agent 工作流（核心逻辑）"""
        task_id = None
        try:
            from multiAgent.state.team_state import TeamState
            from multiAgent.workflows.team import create_team_workflow

            if req_obj is None:
                req_body_content = res.request.body
                body_str = req_body_content.decode("utf-8")
                req_obj = json.loads(body_str)

            logger.info("multiAgent query: %s", safe_json_dumps(req_obj))

            # ── 效率观测埋点：端到端耗时 + 工具调用计数 ──────────────
            from multiAgent.tools.registry import (
                get_tool_call_count,
                reset_tool_call_count,
            )

            start_ts = time.time()
            reset_tool_call_count()  # 注册表层计数真实工具调用（含 React Agent 内部）

            user_query = req_obj.get("query", "")
            datasource_id = req_obj.get("datasource_id")
            chat_id = req_obj.get("chat_id")
            qa_type = req_obj.get("qa_type")
            uuid_str = req_obj.get("uuid") or str(uuid.uuid4())
            file_list = req_obj.get("file_list") or {}
            action = req_obj.get("action", "")
            skill_id = req_obj.get("skill_id")

            # ── SC2：请求级 trace_id 注入，日志按 uuid 贯穿 request→graph→node→tool ──
            from multiAgent.context import _trace_id_ctx

            _trace_id_ctx.set(uuid_str)

            # 解析当前用户（供 followup 上下文恢复与多轮历史注入）
            user_id = None
            if token:
                from services.user_service import decode_jwt_token

                decoded = await decode_jwt_token(token)
                if isinstance(decoded, dict):
                    user_id = decoded.get("id")
            _user_id_ctx.set(user_id)

            # ── 用户触发的后续操作（报告） ──────────────────────
            if action == "generate_report":
                await self._exec_followup_action(
                    res,
                    action=action,
                    chat_id=chat_id,
                    datasource_id=datasource_id,
                    token=token,
                    uuid_str=uuid_str,
                    user_id=user_id,
                )
                return None

            think_log: list[dict] = []
            _think_log_ctx.set(think_log)
            _datasource_id_ctx.set(datasource_id)

            # 定义 SSE 实时发送函数，注入到 state 供节点使用
            async def emit_event(event: dict):
                # think 事件 → 持久化到 think_log（供后续 DB 存储）
                if event.get("type") == "think":
                    think_log.append({
                        "agent": event["agent"],
                        "message": event["message"],
                    })
                sse_data = _format_event_for_sse(event)
                if sse_data:
                    await res.write(f"data: {safe_json_dumps(sse_data)}\n\n")

            _sse_emitter_ctx.set(emit_event)

            # ── 注册运行中任务（供 stop_chat 取消） + 下发 task_id ──
            task_id = uuid_str
            current_task = asyncio.current_task()
            if current_task:
                await register_task(task_id, current_task)
            await res.write(
                "data: "
                + safe_json_dumps({
                    "data": {"task_id": task_id},
                    "dataType": DataTypeEnum.TASK_ID.value[0],
                })
                + "\n\n"
            )

            # ── 多轮上下文（开关 MULTI_TURN_CONTEXT，默认关闭） ──
            # 加载该会话最近几轮问答摘要，注入 state 供 SQL 生成理解指代
            history_context = ""
            if os.getenv("MULTI_TURN_CONTEXT", "false").lower() in ("true", "1", "yes"):
                history_context = await self._load_history_context(chat_id, user_id)

            initial_state = TeamState(
                user_query=user_query,
                datasource_id=datasource_id,
                user_id=user_id,
                results={},
                execution_plan=[],
                current_step=0,
                events=[],
                errors=[],
                metadata={},
                history_context=history_context,
            )

            # ── 技能模式（S2）：请求带 skill_id 时按技能步骤执行，跳过 supervisor 决策 ──
            if skill_id is not None:
                from multiAgent.skills.registry import SkillRegistry
                from multiAgent.workflows.events import plan as plan_event
                from multiAgent.workflows.team import create_skill_graph

                skill = SkillRegistry.get_skill(skill_id)
                steps = SkillRegistry.get_skill_steps(skill_id)
                if not skill or not steps or not skill.get("enabled", True):
                    # SSE 输出错误并结束，不执行
                    await res.write(
                        "data: "
                        + safe_json_dumps({
                            "data": {
                                "messageType": "continue",
                                "content": "[ERROR] 技能不存在或已停用",
                            },
                            "dataType": DataTypeEnum.ANSWER.value[0],
                        })
                        + "\n\n"
                    )
                    await self._res_end(res)
                    return None

                skill_steps = [
                    {
                        "name": s["name"],
                        "task": s["task"].replace("{query}", user_query),
                        "parallel_group": s["parallel_group"],
                    }
                    for s in steps
                ]
                initial_state["execution_plan"] = skill_steps
                initial_state["current_step"] = 0
                # 技能模式无 supervisor 节点承载 plan 事件（astream 默认 updates 模式，
                # initial_state 注入的 events 不会输出），故用 emit_fn 直发 SSE
                display_name = skill.get("display_name", skill.get("name", ""))
                plan_event(
                    f"技能·{display_name}",
                    f"按技能 {display_name} 执行 {len(skill_steps)} 个步骤",
                    data={"steps": skill_steps},
                    emit_fn=emit_event,
                )
                workflow = create_skill_graph()
            else:
                use_llm_router = os.getenv("USE_LLM_ROUTER", "false").lower() in (
                    "true",
                    "1",
                    "yes",
                )
                workflow = create_team_workflow(use_llm_router=use_llm_router)

            # ── Langfuse 追踪：会话级关联（langfuse 3.x OTel 版） ──
            # metadata 特殊键 langfuse_session_id/langfuse_tags → trace session/tags；
            # 正常对话按 chat_id 聚合多轮；评估请求按 eval_case_id 聚合并打 eval 标签
            from common.langfuse_setup import get_langfuse_handler

            handler = get_langfuse_handler()
            eval_case_id = req_obj.get("eval_case_id") or ""
            chat_id_trace = req_obj.get("chat_id") or ""
            trace_metadata: dict = {
                "user_query": user_query,
                "datasource_id": datasource_id,
            }
            # ── PM2：提示词版本追踪（按本次请求实际用到的提示词组装） ──
            try:
                from services.template.loader import PromptLoader

                prompt_names = ["analyst", "supervisor"]
                if skill_id is not None:
                    prompt_names = ["analyst"]
                prompt_versions = {}
                for pname in prompt_names:
                    prompt_versions[pname] = str(
                        PromptLoader.load_prompt(pname).get("version", "?")
                    )
                prompt_versions["sql_generate"] = str(
                    PromptLoader.load_prompt("sql_generate").get("version", "?")
                )
                trace_metadata["prompt_versions"] = prompt_versions
            except Exception as prompt_err:
                logger.warning("提示词版本组装失败: %s", prompt_err)
            if eval_case_id:
                trace_metadata["langfuse_session_id"] = eval_case_id
                trace_metadata["langfuse_tags"] = ["eval"]
                trace_metadata["eval_case_id"] = eval_case_id
            elif chat_id_trace:
                trace_metadata["langfuse_session_id"] = chat_id_trace
                trace_metadata["langfuse_tags"] = ["chat"]
            config: dict = {}
            if handler:
                config["callbacks"] = [handler]
            if trace_metadata:
                config["metadata"] = trace_metadata

            # checkpoint 按会话隔离：thread_id = chat_id（无则用消息 uuid）
            config["configurable"] = {"thread_id": chat_id or uuid_str}

            # ── 图级超时（L1）：整图有硬上限，不再依赖 Sanic 兜底 ──
            # astream 是异步生成器，wait_for 需要包一层收集协程
            try:
                accumulated_results = await asyncio.wait_for(
                    self._stream_workflow(
                        workflow=workflow,
                        initial_state=initial_state,
                        config=config,
                        res=res,
                    ),
                    timeout=AGENT_GRAPH_TIMEOUT,
                )
            except TimeoutError:
                logger.error(
                    "Agent 工作流执行超时（>%ss），uuid=%s", AGENT_GRAPH_TIMEOUT, uuid_str
                )
                # 超时：发 error 事件 + 写 t_user_qa_record（error 记录）再 _res_end
                from multiAgent.workflows.events import error as error_event

                error_event(
                    "项目负责人",
                    f"执行超时（超过 {AGENT_GRAPH_TIMEOUT} 秒未完成），已终止",
                    emit_fn=emit_event,
                )
                try:
                    from constants.code_enum import IntentEnum
                    from services.user_service import UserQaRecord, add_user_record

                    await add_user_record(
                        UserQaRecord(
                            uuid_str=uuid_str,
                            chat_id=chat_id,
                            question=user_query,
                            to2_answer=[
                                f"**执行超时**\n\n本次请求超过 {AGENT_GRAPH_TIMEOUT} 秒未完成，已终止。"
                            ],
                            to4_answer={},
                            qa_type=qa_type or IntentEnum.DATABASE_QA.value[0],
                            user_token=token,
                            file_list=file_list or {},
                            datasource_id=datasource_id,
                            sql_statement="",
                            t16_think=json.dumps(think_log, ensure_ascii=False)
                            if think_log
                            else "",
                            duration_ms=int((time.time() - start_ts) * 1000),
                        )
                    )
                except Exception as save_err:
                    logger.error("超时记录保存失败: %s", save_err, exc_info=True)
                await self._res_end(res)
                return None

            # ── 工作流结束后，保存问答记录 ───────────────────────────────
            if accumulated_results and token:
                await self._save_user_record(
                    accumulated_results=accumulated_results,
                    think_log=think_log,
                    user_query=user_query,
                    chat_id=chat_id,
                    user_token=token,
                    uuid_str=uuid_str,
                    qa_type=qa_type,
                    datasource_id=datasource_id,
                    file_list=file_list,
                    response=res,
                    duration_ms=int((time.time() - start_ts) * 1000),
                    tool_call_count=get_tool_call_count(),
                )

            return None

        except Exception as e:
            logger.error("Error in multiAgent: %s", e, exc_info=True)
            return {"error": str(e)}
        finally:
            if task_id:
                await unregister_task(task_id)

    async def _stream_workflow(
        self,
        workflow,
        initial_state,
        config,
        res,
    ) -> dict:
        """运行 workflow.astream 并推送 SSE，返回累积的 results。

        提取为独立协程以便 asyncio.wait_for 施加图级超时（L1）。
        """
        seen_events = set()
        accumulated_results: dict[str, Any] = {}
        async for state in workflow.astream(initial_state, config=config):
            # state 是一个包含所有状态的字典
            if not isinstance(state, dict):
                continue

            # 提取 results 和 events（支持嵌套在节点名下的结构）
            results = None
            events_list = []

            # 检查根级别的 results 和 events
            had_root_results = "results" in state
            had_root_events = "events" in state
            if had_root_results:
                results = state["results"]
            if had_root_events:
                events_list = state["events"]

            # 检查嵌套在节点名下的结构。只在根级别没有时回退到嵌套提取，
            # 避免 stream_mode="values" 下根级别已有全量数据时重复追加。
            for node_key in [
                "supervisor",
                "sql_fetcher",
                "analyst",
                "reporter",
                "advance",
            ]:
                if node_key in state:
                    node_data = state[node_key]
                    if isinstance(node_data, dict):
                        if "results" in node_data and results is None:
                            results = node_data["results"]
                        if "events" in node_data and not had_root_events:
                            events_list.extend(node_data.get("events", []))

            # 处理 events（去重）
            for event in events_list:
                event_id = f"{event.get('type')}_{event.get('message', '')[:30]}"
                if event_id not in seen_events:
                    seen_events.add(event_id)
                    sse_data = _format_event_for_sse(event)
                    if sse_data:
                        await res.write(f"data: {safe_json_dumps(sse_data)}\n\n")

            # 处理 results（只发送新增节点 key）
            # values 模式下每次 yield 都是累积全量 state，若整包重发会导致
            # 同一节点的 t02/t04 在后续 super-step 中重复推送（回答区域重复）
            if results:
                new_results = {
                    k: v for k, v in results.items() if k not in accumulated_results
                }
                if new_results:
                    accumulated_results = {**accumulated_results, **new_results}
                    sse_messages = _format_results_for_sse(new_results)
                    for sse_msg in sse_messages:
                        await res.write(f"data: {safe_json_dumps(sse_msg)}\n\n")
                # 如果有 sql_fetcher 结果（或 analyst 内嵌的 sql_result），发送自然语言摘要
                sql_data = results.get("sql_fetcher", {})
                if not sql_data:
                    analyst_data = results.get("analyst", {})
                    if isinstance(analyst_data, dict):
                        sql_data = analyst_data.get("sql_result", {})
                # 空结果也发摘要（"查询结果：0 条记录"），避免前端无反馈
                # 评估发现：0 行时若不发 t02，用户看不到任何响应
                if sql_data and not sql_data.get("error"):
                    adapter = SqlResultAdapter(sql_data)
                    if adapter.summary:
                        t02_message = {
                            "data": {
                                "messageType": "continue",
                                "content": adapter.summary,
                            },
                            "dataType": DataTypeEnum.ANSWER.value[0],
                        }
                        await res.write(f"data: {safe_json_dumps(t02_message)}\n\n")

        return accumulated_results

    async def _save_user_record(
        self,
        accumulated_results: dict,
        think_log: list,
        user_query: str,
        chat_id,
        user_token: str,
        uuid_str: str,
        qa_type: str,
        datasource_id,
        file_list: dict,
        response,
        duration_ms: int = None,
        tool_call_count: int = None,
    ) -> None:
        """保存用户问答记录到 t_user_qa_record 表"""
        try:
            from constants.code_enum import IntentEnum
            from services.user_service import UserQaRecord, add_user_record

            # 直接使用 astream 循环中累积的全量 results，包含所有节点的输出
            results = accumulated_results

            # ── 构造 to2_answer（纯文本列表） ──────────────────────────
            # 与 ResultPersistence.save() 的 answer_parts 逻辑一致
            to2_answer: list[str] = []

            # sql_data 可能来自 sql_fetcher 节点，也可能内嵌在 analyst.sql_result 中
            sql_data = results.get("sql_fetcher", {})
            if not sql_data:
                analyst_data = results.get("analyst", {})
                if isinstance(analyst_data, dict):
                    sql_data = analyst_data.get("sql_result", {})

            if sql_data and not sql_data.get("error"):
                sql_adapter = SqlResultAdapter(sql_data)
                if sql_adapter.summary:
                    to2_answer.append(sql_adapter.summary)

            analyst_data = results.get("analyst", {})
            if analyst_data and not analyst_data.get("error"):
                analysis_text = analyst_data.get("analysis", "")
                if analysis_text:
                    to2_answer.append(f"**分析结论**\n\n{analysis_text}")

            reporter_data = results.get("reporter", {})
            if reporter_data and not reporter_data.get("error"):
                report_text = reporter_data.get("report", "")
                if report_text:
                    to2_answer.append(report_text)

            # ── 构造 to4_answer（业务数据字典） ────────────────────────
            to4_answer: dict[str, Any] = {}

            # temp01 表格数据 — 依赖 sql_data
            if sql_data and not sql_data.get("error"):
                sql_adapter = SqlResultAdapter(sql_data)
                to4_answer["data"] = {
                    "type": "sql_result",
                    "template_code": "temp01",
                    "columns": sql_adapter.columns,
                    "data": sql_adapter.rows[:100],
                    "row_count": sql_adapter.row_count,
                    "summary": sql_adapter.summary,
                    "sql_statement": sql_adapter.sql,
                }
                to4_answer["dataType"] = DataTypeEnum.BUS_DATA.value[0]

            # _context 独立持久化 — 不受 sql_data 影响，确保 charts 始终入库
            context: dict = {}
            if sql_data:
                context["sql_fetcher"] = sql_data
            if analyst_data:
                context["analyst"] = analyst_data
                charts = analyst_data.get("charts", [])
                if charts:
                    context["charts"] = charts
                sql_queries = analyst_data.get("sql_queries", [])
                if sql_queries:
                    context["sql_queries"] = sql_queries
            if context:
                to4_answer["_context"] = context

            # ── 构造 sql_statement（优先使用 analyst 收集的完整 SQL 列表） ──
            sql_queries = analyst_data.get("sql_queries", []) if analyst_data else []
            if sql_queries:
                sql_statement = "\n\n".join(
                    f"-- {i}. {q['question']}\n{q['sql']}"
                    for i, q in enumerate(sql_queries, 1)
                    if q.get("sql")
                )
            else:
                sql_statement = sql_data.get("sql", "") if sql_data else ""

            # ── 插入数据库 ───────────────────────────────────────────
            record_id = await add_user_record(
                UserQaRecord(
                    uuid_str=uuid_str,
                    chat_id=chat_id,
                    question=user_query,
                    to2_answer=to2_answer,
                    to4_answer=to4_answer,
                    qa_type=qa_type or IntentEnum.DATABASE_QA.value[0],
                    user_token=user_token,
                    file_list=file_list or {},
                    datasource_id=datasource_id,
                    sql_statement=sql_statement,
                    t16_think=json.dumps(think_log, ensure_ascii=False)
                    if think_log
                    else "",
                    duration_ms=duration_ms,
                    tool_call_count=tool_call_count,
                    error_type=_extract_error_type(results),
                )
            )

            # ── 将 record_id 写回 SSE 流 ───────────────────────────────
            if record_id:
                await response.write(
                    "data: "
                    + json.dumps(
                        {
                            "data": {"record_id": record_id},
                            "dataType": DataTypeEnum.RECORD_ID.value[0],
                        },
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                logger.info("multiAgent 保存问答记录成功，record_id=%s", record_id)

            # ── C3：异步记录用户偏好（AGENT_MEMORY_ENABLED=true 时生效） ──
            try:
                from common.agent_memory import (
                    AGENT_MEMORY_ENABLED,
                    remember_query_preferences,
                )
                from multiAgent.context import _user_id_ctx

                ctx_user_id = _user_id_ctx.get()
                if AGENT_MEMORY_ENABLED and ctx_user_id and datasource_id:
                    asyncio.create_task(
                        remember_query_preferences(ctx_user_id, datasource_id, user_query)
                    )
            except Exception as mem_err:
                logger.warning("记录用户偏好失败: %s", mem_err)

        except Exception as e:
            logger.error("保存数据问答记录失败: %s", e, exc_info=True)

    async def _load_context_from_db(
        self, chat_id: str, user_id: int | None = None
    ) -> dict:
        """从 t_user_qa_record 恢复最近的上下文。

        查询该 chat_id 最新一条包含 to4_answer._context 的记录，
        恢复 user_query 和 results 供 reporter 使用。
        按 user_id 过滤归属,防止越权恢复他人会话上下文。
        """
        try:
            from sqlalchemy import text

            from model.db_connection_pool import get_db_pool

            def _sync_query():
                pool = get_db_pool()
                with pool.get_session() as session:
                    sql = text(
                        "SELECT question, to4_answer FROM t_user_qa_record "
                        "WHERE chat_id = :chat_id AND user_id = :user_id "
                        "AND to4_answer IS NOT NULL AND to4_answer != '{}' "
                        "ORDER BY id DESC LIMIT 1"
                    )
                    result = session.execute(
                        sql, {"chat_id": chat_id, "user_id": user_id}
                    ).fetchone()
                    if not result:
                        return {}

                    question = result[0]
                    to4_str = result[1]
                    to4 = json.loads(to4_str) if isinstance(to4_str, str) else to4_str
                    context = to4.get("_context", {}) if isinstance(to4, dict) else {}

                    return {
                        "user_query": question,
                        "results": {
                            "sql_fetcher": context.get("sql_fetcher", {}),
                            "analyst": context.get("analyst", {}),
                        },
                    }

            return await asyncio.to_thread(_sync_query)
        except Exception as e:
            logger.error("加载上下文失败: %s", e, exc_info=True)
            return {}

    @staticmethod
    def _summarize_history_answer(to2_str, to4_str) -> str:
        """从历史记录提取结果摘要。

        优先取 to4._context.sql_fetcher 的 SQL + 前 3 行数据样例,
        让模型能理解"刚才的结果"具体内容;再兜底到 to4.data.summary / to2 文本。
        """
        parts: list[str] = []

        def _parse(value):
            try:
                return json.loads(value) if isinstance(value, str) else value
            except Exception:
                return None

        # 1. to4._context.sql_fetcher: SQL + 数据样例
        to4 = _parse(to4_str)
        if isinstance(to4, dict):
            ctx = to4.get("_context")
            if isinstance(ctx, dict):
                sql_data = ctx.get("sql_fetcher")
                if isinstance(sql_data, dict):
                    sql = sql_data.get("sql")
                    if sql:
                        parts.append(f"SQL: {sql}")
                    rows = sql_data.get("rows") or []
                    cols = sql_data.get("columns") or []
                    if rows:
                        sample = rows[:3]
                        if cols and isinstance(sample[0], dict):
                            rendered = [
                                " | ".join(str(r.get(c, "")) for c in cols)
                                for r in sample
                            ]
                        else:
                            rendered = [str(r) for r in sample]
                        total = sql_data.get("row_count", len(rows))
                        suffix = f" 等共 {total} 行" if len(rows) > 3 else ""
                        parts.append(f"结果: {'; '.join(rendered)}{suffix}")

        # 2. 兜底:to4.data.summary
        if not parts and isinstance(to4, dict):
            data = to4.get("data")
            if isinstance(data, dict) and data.get("summary"):
                parts.append(str(data["summary"])[:200])

        # 3. 兜底:to2 文本
        if not parts:
            to2 = _parse(to2_str)
            if isinstance(to2, dict):
                data = to2.get("data")
                if isinstance(data, dict) and data.get("content"):
                    parts.append(str(data["content"])[:200])

        return "; ".join(parts) if parts else "(无摘要)"

    async def _load_history_context(
        self, chat_id: str, user_id: int | None, limit: int = 3
    ) -> str:
        """加载会话历史，组装为多轮上下文文本（C1 滚动压缩）。

        近 limit 轮（默认 3）保留原文摘要（_summarize_history_answer），
        更早轮次改为 LLM 单次摘要合并（3-5 条要点），压缩结果缓存进
        最新记录的 `_context.history_summary`，避免每轮重复压缩。
        token 预算：HISTORY_CONTEXT_MAX_CHARS（默认 4000），超限丢最旧。

        仅当 chat_id 与 user_id 均有效时返回;供 SQL 生成理解"刚才/上次"等指代。
        """
        if not chat_id or not user_id:
            return ""
        try:
            from sqlalchemy import text

            from model.db_connection_pool import get_db_pool

            lookback = int(os.getenv("HISTORY_CONTEXT_ROUNDS", "10"))
            if lookback < limit:
                lookback = limit

            def _sync_query():
                pool = get_db_pool()
                with pool.get_session() as session:
                    rows = session.execute(
                        text(
                            "SELECT id, question, to2_answer, to4_answer FROM t_user_qa_record "
                            "WHERE chat_id = :chat_id AND user_id = :user_id "
                            "AND question IS NOT NULL AND question != '' "
                            "ORDER BY id DESC LIMIT :limit"
                        ),
                        {"chat_id": chat_id, "user_id": user_id, "limit": lookback},
                    ).fetchall()
                    return rows

            rows = await asyncio.to_thread(_sync_query)
            if not rows:
                return ""
            rows = list(reversed(rows))  # 旧 → 新

            # ── 更早轮（rows[:-limit]）：LLM 摘要合并，带缓存 ──
            older = rows[:-limit]
            older_summary = ""
            if older:
                cached = await self._read_history_summary(chat_id, user_id)
                if cached:
                    older_summary = cached
                else:
                    older_summary = await self._compress_history_rounds(older)
                    if older_summary:
                        # 异步写回缓存，不阻塞主流程
                        asyncio.create_task(
                            self._write_history_summary(chat_id, user_id, older_summary)
                        )

            # ── 近 limit 轮：原文摘要（保留指代细节） ──
            lines = []
            if older_summary:
                lines.append(f"历史摘要：{older_summary}")
            for i, row in enumerate(rows[-limit:], 1):
                summary = self._summarize_history_answer(row[2], row[3])
                lines.append(f"{i}. 用户：{row[1]}\n   结果：{summary}")
            history_text = "\n".join(lines)

            # token 预算：超限丢最旧（保留最新部分）
            max_chars = int(os.getenv("HISTORY_CONTEXT_MAX_CHARS", "4000"))
            if len(history_text) > max_chars:
                history_text = history_text[-max_chars:]
            return history_text
        except Exception as e:
            logger.error("加载会话历史失败: %s", e, exc_info=True)
            return ""

    async def _compress_history_rounds(self, rows: list) -> str:
        """LLM 将更早轮问答压缩为 3-5 条要点（temperature=0，单次调用）。

        失败静默降级为空串（主流程只回退到近几轮原文，不中断）。
        """
        try:
            from langchain_core.messages import HumanMessage, SystemMessage

            from common.llm_util import get_llm

            content = "\n".join(
                f"{i}. 用户：{r[1]}\n   结果：{self._summarize_history_answer(r[2], r[3])}"
                for i, r in enumerate(rows, 1)
            )
            llm = get_llm(temperature=0)
            resp = await asyncio.wait_for(
                llm.ainvoke([
                    SystemMessage(
                        content=(
                            "把以下多轮问答记录压缩为 3-5 条要点。"
                            "保留关键数字、结论和业务事实，丢弃寒暄与过程。"
                            "只输出要点，不要解释。"
                        )
                    ),
                    HumanMessage(content=content),
                ]),
                timeout=60,
            )
            text = getattr(resp, "content", str(resp))
            return str(text).strip()[:800]
        except Exception as e:
            logger.warning("历史轮次压缩失败，降级为原文: %s", e)
            return ""

    async def _read_history_summary(self, chat_id: str, user_id: int) -> str:
        """读取最新一条记录的 _context.history_summary 缓存。"""
        try:
            from sqlalchemy import text

            from model.db_connection_pool import get_db_pool

            def _sync():
                pool = get_db_pool()
                with pool.get_session() as session:
                    row = session.execute(
                        text(
                            "SELECT to4_answer FROM t_user_qa_record "
                            "WHERE chat_id = :chat_id AND user_id = :user_id "
                            "AND to4_answer IS NOT NULL AND to4_answer != '' "
                            "ORDER BY id DESC LIMIT 1"
                        ),
                        {"chat_id": chat_id, "user_id": user_id},
                    ).fetchone()
                    if not row:
                        return ""
                    to4 = json.loads(row[0]) if isinstance(row[0], str) else (row[0] or {})
                    ctx = to4.get("_context", {}) if isinstance(to4, dict) else {}
                    if isinstance(ctx, dict):
                        return str(ctx.get("history_summary", "") or "")
                    return ""

            return await asyncio.to_thread(_sync)
        except Exception as e:
            logger.warning("读取历史摘要缓存失败: %s", e)
            return ""

    async def _write_history_summary(
        self, chat_id: str, user_id: int, summary: str
    ) -> None:
        """将压缩摘要写回最新一条记录的 _context.history_summary（合并保留原 _context）。"""
        try:
            from sqlalchemy import text

            from model.db_connection_pool import get_db_pool

            def _sync():
                pool = get_db_pool()
                with pool.get_session() as session:
                    row = session.execute(
                        text(
                            "SELECT id, to4_answer FROM t_user_qa_record "
                            "WHERE chat_id = :chat_id AND user_id = :user_id "
                            "ORDER BY id DESC LIMIT 1"
                        ),
                        {"chat_id": chat_id, "user_id": user_id},
                    ).fetchone()
                    if not row:
                        return
                    to4 = json.loads(row[1]) if isinstance(row[1], str) else (row[1] or {})
                    if not isinstance(to4, dict):
                        to4 = {}
                    ctx = to4.get("_context", {})
                    if not isinstance(ctx, dict):
                        ctx = {}
                    ctx["history_summary"] = summary
                    to4["_context"] = ctx
                    session.execute(
                        text("UPDATE t_user_qa_record SET to4_answer = :t WHERE id = :id"),
                        {"t": json.dumps(to4, ensure_ascii=False), "id": row[0]},
                    )

            await asyncio.to_thread(_sync)
        except Exception as e:
            logger.warning("写回历史摘要缓存失败: %s", e)

    async def _exec_followup_action(
        self, res, action: str, chat_id, datasource_id, token, uuid_str, user_id=None
    ):
        """执行用户触发的后续操作（报告/预测），从 DB 恢复上下文后运行对应 Agent。"""
        context = await self._load_context_from_db(chat_id, user_id)
        if not context:
            await res.write(
                "data: "
                + safe_json_dumps({
                    "data": {
                        "messageType": "continue",
                        "content": "[ERROR] 未找到可用的上下文，请先进行一次取数或分析。",
                    },
                    "dataType": DataTypeEnum.ANSWER.value[0],
                })
                + "\n\n"
            )
            await self._res_end(res)
            return

        from multiAgent.state.team_state import TeamState

        user_query = context.get("user_query", "")
        results = context.get("results", {})

        # ── 设置 SSE 上下文（与 exec_query 主路径一致） ──
        think_log: list[dict] = []
        _think_log_ctx.set(think_log)
        _datasource_id_ctx.set(datasource_id)
        _user_id_ctx.set(user_id)

        async def emit_event(event: dict):
            if event.get("type") == "think":
                think_log.append({"agent": event["agent"], "message": event["message"]})
            sse_data = _format_event_for_sse(event)
            if sse_data:
                await res.write(f"data: {safe_json_dumps(sse_data)}\n\n")

        _sse_emitter_ctx.set(emit_event)

        state = TeamState(
            user_query=user_query,
            datasource_id=datasource_id,
            user_id=user_id,
            results=results,
            execution_plan=[],
            current_step=0,
            events=[],
            errors=[],
            metadata={},
            history_context="",
        )

        if action == "generate_report":
            from multiAgent.agents.langchain.reporter import reporter_node

            node_result = await reporter_node(state)

            # SSE 发送 events（进度提示）+ results（报告内容）
            for event in node_result.get("events", []):
                sse_data = _format_event_for_sse(event)
                if sse_data:
                    await res.write(f"data: {safe_json_dumps(sse_data)}\n\n")
            for sse_msg in _format_results_for_sse(node_result.get("results", {})):
                await res.write(f"data: {safe_json_dumps(sse_msg)}\n\n")

            # 保存独立的问答记录
            if token:
                from services.user_service import UserQaRecord, add_user_record

                report_data = node_result.get("results", {}).get("reporter", {})
                report_text = report_data.get("report", "")
                to2 = [f"**详细报告**\n\n{report_text}"] if report_text else []
                await add_user_record(
                    UserQaRecord(
                        uuid_str=uuid_str,
                        chat_id=chat_id,
                        question=user_query,
                        to2_answer=to2,
                        to4_answer={},
                        qa_type="DATABASE_QA",
                        user_token=token,
                        datasource_id=datasource_id,
                        sql_statement="",
                        t16_think=json.dumps(think_log, ensure_ascii=False)
                        if think_log
                        else "",
                    )
                )

        await self._res_end(res)

    @staticmethod
    async def _res_end(res):
        await res.write(
            "data:"
            + safe_json_dumps({
                "data": "DONE",
                "dataType": DataTypeEnum.STREAM_END.value[0],
            })
            + "\n\n"
        )


def _extract_error_type(results: dict) -> str | None:
    """从累积结果中提取首个错误类型（L3：错误分类落库）。

    按 sql_fetcher → analyst → reporter 顺序取第一个 error_type。
    """
    for key in ("sql_fetcher", "analyst", "reporter"):
        data = results.get(key, {})
        if isinstance(data, dict) and data.get("error"):
            et = data.get("error_type")
            if et in ("llm", "db", "parse", "permission", "timeout", "unknown"):
                return et
            return "unknown"
    return None


def _format_event_for_sse(event: dict) -> dict | None:
    """将事件格式化为前端 SSE 格式"""
    event_type = event.get("type", "")
    agent = event.get("agent", "")
    message = event.get("message", "")
    data = event.get("data", {})
    ts = event.get("ts")  # 事件时间戳（效率/回放观测，前端忽略未知字段）

    if event_type == "think":
        # think 事件 → t16，前端思考框内显示
        return {
            "data": {
                "type": "llm_thinking",
                "agent": agent,
                "message": message,
            },
            "dataType": DataTypeEnum.LLM_THINKING.value[0],
            "ts": ts,
        }
    elif event_type == "thinking":
        # thinking 事件显示在星星旁边（step_progress）
        return {
            "data": {
                "type": "step_progress",
                "step": agent,
                "stepName": message,
                "status": "start",
                "progressId": f"{agent}_thinking",
            },
            "dataType": DataTypeEnum.STEP_PROGRESS.value[0],
            "ts": ts,
        }
    elif event_type in ("tool_call", "tool_done", "plan"):
        return {
            "data": {
                "type": "step_progress",
                "step": agent,
                "stepName": message,
                "status": "start" if event_type == "tool_call" else "complete",
                "progressId": f"{agent}_{data.get('source', 'unknown')}",
            },
            "dataType": DataTypeEnum.STEP_PROGRESS.value[0],
            "ts": ts,
        }
    elif event_type == "done":
        # done 事件应该显示在星星旁边（step_progress），而不是消息中
        return {
            "data": {
                "type": "step_progress",
                "step": agent,
                "stepName": message,
                "status": "complete",
                "progressId": f"{agent}_{data.get('source', 'unknown')}",
            },
            "dataType": DataTypeEnum.STEP_PROGRESS.value[0],
            "ts": ts,
        }
    elif event_type == "error":
        return {
            "data": {
                "messageType": "continue",
                "content": _friendly_error_message(message),
            },
            "dataType": DataTypeEnum.ANSWER.value[0],
            "ts": ts,
        }
    return None


def _friendly_error_message(message: str) -> str:
    """把技术性错误转为用户可读的友好提示。

    技术细节（如"M-Schema中缺少地区表"）保留在思考框 t16 中，
    回答区域只展示友好文案，避免把内部错误直接暴露给用户。
    """
    msg = message or ""
    if any(k in msg for k in ("权限", "无权", "denied", "permission", "Permission")):
        return "抱歉，当前账号没有权限查询这部分数据，请联系管理员开通权限。"
    if any(k in msg for k in ("超时", "timeout", "Timeout")):
        return "查询超时，请稍后重试。"
    if any(k in msg for k in ("SQL 生成失败", "M-Schema", "JSON解析", "schema", "Schema")):
        return "抱歉，暂时无法理解您的查询，请尝试换个问法，或联系管理员完善数据源配置。"
    if any(k in msg for k in ("SQL 执行失败", "连接", "connection", "数据库", "database")):
        return "数据查询暂时不可用，请稍后重试或联系管理员。"
    return "抱歉，暂时无法获取该数据，请稍后重试或联系管理员。"


def _format_results_for_sse(results: dict) -> list[dict]:
    """将结果格式化为前端 SSE 消息列表（支持一个结果产生多条 SSE 消息）。

    analyst 返回 {"analysis": "...", "sql_result": {...}} 时，
    先后产生 t04（表格）和 t02（分析文本）两条消息。
    """
    messages = []

    # ── 1. 业务数据（表格/图表） ────────────────────────────
    sql_data = results.get("sql_fetcher")
    # analyst 可能内嵌了 sql_result（当 analyst 自己调 sql_fetcher 时）
    if not sql_data:
        analyst_data = results.get("analyst", {})
        if isinstance(analyst_data, dict):
            sql_data = analyst_data.get("sql_result")

    # 工具级技能节点（sql_execute 等）：结果含 rows/columns 时按表格展示
    for key, tool_result in results.items():
        if not key.startswith("tool:"):
            continue
        if isinstance(tool_result, dict) and "rows" in tool_result and not tool_result.get("error"):
            messages.append({
                "data": {
                    "type": "sql_result",
                    "template_code": "temp01",
                    "columns": tool_result.get("columns", []),
                    "data": tool_result.get("rows", [])[:100],
                    "row_count": tool_result.get("row_count", 0),
                    "sql_statement": tool_result.get("sql", ""),
                },
                "dataType": DataTypeEnum.BUS_DATA.value[0],
            })

    if sql_data and ("rows" in sql_data or "sql" in sql_data):
        # 处理可能的嵌套结构
        if "sql_fetcher" in sql_data:
            sql_data = sql_data["sql_fetcher"]
        messages.append({
            "data": {
                "type": "sql_result",
                "template_code": "temp01",
                "columns": sql_data.get("columns", []),
                "data": sql_data.get("rows", [])[:100],
                "row_count": sql_data.get("row_count", 0),
                "sql_statement": sql_data.get("sql", ""),
            },
            "dataType": DataTypeEnum.BUS_DATA.value[0],
        })

    # ── 1.5 图表（chart_tool 生成的可视化，覆盖表格视图） ──
    charts = results.get("analyst", {}).get("charts", [])
    # 取 analyst 收集的所有 sql_fetcher 调用（问题 + SQL）
    analyst_data = results.get("analyst", {})
    sql_queries = (
        analyst_data.get("sql_queries", []) if isinstance(analyst_data, dict) else []
    )
    formatted_sqls = (
        "\n\n".join(
            f"-- {i}. {q['question']}\n{q['sql']}"
            for i, q in enumerate(sql_queries, 1)
            if q.get("sql")
        )
        if sql_queries
        else ""
    )
    sql_statement = formatted_sqls or (sql_data.get("sql", "") if sql_data else "")
    for chart in charts:
        tc = chart.get("template_code", "")
        if tc in ("temp02", "temp03", "temp04"):
            messages.append({
                "data": {
                    "type": "sql_result",
                    "template_code": tc,
                    "columns": chart.get("columns", []),
                    "data": chart.get("data", [])[:100],
                    "axis": chart.get("axis"),
                    "title": chart.get("title"),
                    "sql_statement": chart.get("sql_statement") or sql_statement,
                },
                "dataType": DataTypeEnum.BUS_DATA.value[0],
            })

    # ── 2. 分析文本 ──────────────────────────────────────────
    if "analyst" in results:
        analysis = results["analyst"].get("analysis", "")
        if analysis:
            messages.append({
                "data": {
                    "messageType": "continue",
                    "content": f"**分析结论**\n\n{analysis}",
                },
                "dataType": DataTypeEnum.ANSWER.value[0],
            })

    # ── 3. 报告文本 ──────────────────────────────────────────
    if "reporter" in results:
        report = results["reporter"].get("report", "")
        if report:
            messages.append({
                "data": {
                    "type": "final_report",
                    "content": report,
                },
                "dataType": DataTypeEnum.BUS_DATA.value[0],
            })

    return messages


_multi_agent_request: MultiAgentRequest | None = None


def get_multi_agent_request() -> MultiAgentRequest:
    global _multi_agent_request
    if _multi_agent_request is None:
        _multi_agent_request = MultiAgentRequest()
    return _multi_agent_request
