"""
DatabaseService 封装
提供数据源连接管理、智能表检索、SQL 执行等功能
直接复用 agent/text2sql/database/db_service.py 的核心逻辑
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class DatabaseServiceWrapper:
    """
    DatabaseService 封装类
    提供数据源连接、schema 获取、SQL 执行等能力
    """

    def __init__(self, datasource_id: int):
        """初始化 DatabaseService"""
        from services.db_service import DatabaseService

        self._service = DatabaseService(datasource_id)
        self._datasource_id = datasource_id

    def get_datasource_id(self) -> int:
        """获取数据源 ID"""
        return self._datasource_id

    def get_table_schema(self, state: dict[str, Any]) -> dict[str, Any]:
        """
        获取表结构（智能选表，ST1：检索链路对齐为方案 C 混合检索）

        优先使用 TableRetriever（BM25 + 向量 + RRF + Rerank + 表关系补充），
        embedding 缺失或检索失败时回退到原 DatabaseService 路径。

        Args:
            state: 包含 user_query, user_id 等信息的状态

        Returns:
            更新后的状态，包含 db_info（筛选后的表信息）
        """
        user_query = (state.get("user_query") or "").strip()
        user_id = state.get("user_id")
        try:
            from multiAgent.core.table_retriever import TableRetriever

            retriever = TableRetriever(self._datasource_id, user_id)
            filtered = retriever.retrieve(user_query)
            if filtered:
                state["db_info"] = filtered
                state["db_info_contains_related_tables"] = True
                state["retrieval_diagnostics"] = {
                    "retrieval_strategy": "bm25_rrf_rerank",
                    "selected_tables": list(filtered.keys()),
                }
                return state
            logger.warning("TableRetriever 返回空（可能 embedding 缺失），回退原路径")
        except Exception as e:
            logger.warning("TableRetriever 检索失败，回退原路径: %s", e)

        # 回退：原 SQLBot-style 检索路径
        return self._service.get_table_schema(state)

    def execute_sql(self, state: dict[str, Any]) -> dict[str, Any]:
        """
        执行 SQL
        内部调用 DatabaseService.execute_sql()

        Args:
            state: 包含 generated_sql 等信息的状态

        Returns:
            更新后的状态，包含 execution_result
        """
        return self._service.execute_sql(state)

    def execute_raw_sql(self, sql: str) -> dict[str, Any]:
        """
        直接执行 SQL 并返回结果

        Args:
            sql: SQL 语句

        Returns:
            {"success": bool, "data": list, "error": str}
        """
        from services.text2sql_state import ExecutionResult

        # 构建临时状态
        temp_state = {
            "generated_sql": sql,
            "filtered_sql": None,
        }
        result_state = self.execute_sql(temp_state)
        execution_result = result_state.get(
            "execution_result", ExecutionResult(success=False, error="No result")
        )

        if execution_result.success:
            return {
                "success": True,
                "data": execution_result.data or [],
                "error": None,
            }
        else:
            return {
                "success": False,
                "data": [],
                "error": execution_result.error,
            }


# 全局缓存
_db_service_cache: dict[int, DatabaseServiceWrapper] = {}


def get_database_service(datasource_id: int) -> DatabaseServiceWrapper:
    """
    获取 DatabaseService 单例（按数据源缓存）

    Args:
        datasource_id: 数据源 ID

    Returns:
        DatabaseServiceWrapper 实例
    """
    if datasource_id not in _db_service_cache:
        _db_service_cache[datasource_id] = DatabaseServiceWrapper(datasource_id)
    return _db_service_cache[datasource_id]
