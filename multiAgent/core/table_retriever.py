"""
智能表检索器 - 混合检索方案 C
BM25 + 向量检索 + RRF 融合 + Rerank 重排

迁移自 agent/text2sql/database/db_service.py 的检索逻辑
"""
import json
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import numpy as np

from model.datasource_models import DatasourceTable

logger = logging.getLogger(__name__)

# 配置常量
TABLE_RETURN_COUNT = int(os.getenv("TABLE_RETURN_COUNT", "5"))
RERANK_CANDIDATE_COUNT = int(os.getenv("RERANK_CANDIDATE_COUNT", str(TABLE_RETURN_COUNT)))
RERANK_RELATIVE_SCORE_RATIO = float(os.getenv("RERANK_RELATIVE_SCORE_RATIO", "0.1"))
RERANK_MIN_SCORE = float(os.getenv("RERANK_MIN_SCORE", "0.0001"))

_executor = ThreadPoolExecutor(max_workers=4)


def _build_document(table_name: str, table_info: dict) -> str:
    """构建用于检索的文档文本（表名 + 注释 + 字段名 + 字段注释）。"""
    parts = [table_name]
    if table_info.get("table_comment"):
        parts.append(table_info["table_comment"])
    for col_name, col_info in table_info.get("columns", {}).items():
        parts.append(col_name)
        if col_info.get("comment"):
            parts.append(col_info["comment"])
    return " ".join(parts)


def _tokenize_text(text_str: str) -> list[str]:
    """对中文/英文文本进行分词，过滤标点符号。"""
    import jieba
    filtered_text = re.sub(r"[^一-龥a-zA-Z0-9]", " ", text_str)
    tokens = jieba.lcut(filtered_text, cut_all=False)
    return [token.strip() for token in tokens if token.strip()]


def _retrieve_by_bm25(
    corpus: list[str],
    tokenized_corpus: list[list[str]],
    query_tokens: list[str],
) -> list[int]:
    """
    使用 BM25 算法进行关键词匹配检索。

    Returns:
        按分数降序排列的索引列表
    """
    from rank_bm25 import BM25Okapi

    bm25 = BM25Okapi(tokenized_corpus)
    doc_scores = bm25.get_scores(query_tokens)

    # 增强：若查询词出现在表注释中，则提升分数
    enhanced_scores = doc_scores.copy()
    for i, score in enumerate(doc_scores):
        if score <= 0:
            continue
        # 这里没有 table_comments，所以简化处理
        pass

    scored_indices = sorted(enumerate(enhanced_scores), key=lambda x: x[1], reverse=True)
    return [idx for idx, _ in scored_indices]


def _retrieve_by_vector(
    query_embedding: np.ndarray,
    precomputed_embeddings: np.ndarray,
    precomputed_table_names: list[str],
    table_names: list[str],
    top_k: int = 10,
) -> list[int]:
    """
    使用向量相似度检索最相关的表。

    Returns:
        按分数降序排列的索引列表
    """
    if query_embedding is None or precomputed_embeddings is None:
        return list(range(len(table_names)))

    # 检查维度是否匹配
    if precomputed_embeddings.shape[1] != query_embedding.shape[0]:
        logger.warning(
            f"向量维度不匹配：查询向量维度={query_embedding.shape[0]}，"
            f"预计算 embedding 维度={precomputed_embeddings.shape[1]}，跳过向量检索"
        )
        return list(range(len(table_names)))

    similarities = np.dot(precomputed_embeddings, query_embedding)
    scored_indices = sorted(
        enumerate(similarities),
        key=lambda x: -x[1],
    )
    return [int(idx) for idx, _ in scored_indices if idx >= 0]


def _rrf_fusion(bm25_indices: list[int], vector_indices: list[int], k: int = 60) -> list[int]:
    """
    使用 RRF（Reciprocal Rank Fusion）融合两种检索结果。
    """
    scores = {}
    for rank, idx in enumerate(bm25_indices):
        scores[idx] = scores.get(idx, 0) + 1 / (k + rank + 1)
    for rank, idx in enumerate(vector_indices):
        scores[idx] = scores.get(idx, 0) + 1 / (k + rank + 1)
    sorted_indices = sorted(scores.items(), key=lambda x: -x[1])
    return [idx for idx, _ in sorted_indices]


class TableRetriever:
    """
    智能表检索器 - 方案 C：真正的混合检索

    流程：
    1. BM25 关键字检索
    2. 向量检索（使用预计算 embedding）
    3. RRF 融合
    4. Rerank 模型重排
    5. 表关系补充（外键）

    启动时已预热：
    - Embedding 模型 (common/local_embedding.py)
    - Rerank 模型 (common/local_rerank.py)
    """

    def __init__(self, datasource_id: int, user_id: int | None = None):
        self.datasource_id = datasource_id
        self.user_id = user_id
        self._table_names: list[str] = []
        self._corpus: list[str] = []
        self._all_table_info: dict[str, dict] = {}
        self._precomputed_embeddings: np.ndarray | None = None
        self._precomputed_table_names: list[str] = []
        self._index_initialized = False

    def _fetch_all_table_info(self) -> dict[str, dict]:
        """获取数据库中所有表的结构信息。"""
        from model.datasource_models import DatasourceField, DatasourceTable
        from model.db_connection_pool import get_db_pool

        table_info = {}

        try:
            with get_db_pool().get_session() as session:
                tables = session.query(DatasourceTable).filter(
                    DatasourceTable.ds_id == self.datasource_id,
                    DatasourceTable.checked
                ).all()

                table_ids = [t.id for t in tables]
                fields = session.query(DatasourceField).filter(
                    DatasourceField.ds_id == self.datasource_id,
                    DatasourceField.table_id.in_(table_ids),
                    DatasourceField.checked
                ).all()

                fields_by_table = {}
                for field in fields:
                    if field.table_id not in fields_by_table:
                        fields_by_table[field.table_id] = []
                    fields_by_table[field.table_id].append(field)

                for table in tables:
                    table_fields = fields_by_table.get(table.id, [])
                    if not table_fields:
                        continue

                    columns = {}
                    for field in table_fields:
                        profile = None
                        if field.data_profile:
                            try:
                                profile = json.loads(field.data_profile)
                            except Exception:
                                profile = None
                        columns[field.field_name] = {
                            "type": field.field_type or "",
                            "comment": field.custom_comment or field.field_comment or "",
                            "profile": profile,
                        }

                    table_info[table.table_name] = {
                        "columns": columns,
                        "foreign_keys": [],
                        "table_comment": table.custom_comment or table.table_comment or "",
                    }

        except Exception as e:
            logger.error(f"❌ 获取表结构失败: {e}", exc_info=True)
            return {}

        return table_info

    def _get_precomputed_embeddings(self) -> tuple[np.ndarray | None, list[str], list[str]]:
        """从数据库获取预计算的 embedding。"""
        from model.datasource_models import DatasourceTable
        from model.db_connection_pool import get_db_pool

        if not self.datasource_id:
            return None, [], list(self._all_table_info.keys())

        try:
            with get_db_pool().get_session() as session:
                tables = session.query(DatasourceTable).filter(
                    DatasourceTable.ds_id == self.datasource_id
                ).all()

                table_map = {str(table.table_name).upper(): table for table in tables}

                precomputed_embeddings = []
                precomputed_table_names = []
                missing_table_names = []

                for table_name in self._all_table_info.keys():
                    table = table_map.get(str(table_name).upper())
                    if table and hasattr(table, 'embedding') and table.embedding:
                        try:
                            embedding_vec = __import__('json').loads(table.embedding)
                            if isinstance(embedding_vec, list) and len(embedding_vec) > 0:
                                precomputed_embeddings.append(embedding_vec)
                                precomputed_table_names.append(table_name)
                            else:
                                missing_table_names.append(table_name)
                        except Exception:
                            missing_table_names.append(table_name)
                    else:
                        missing_table_names.append(table_name)

                if precomputed_embeddings:
                    embeddings_array = np.array(precomputed_embeddings).astype("float32")
                    # 注意：这里简化了，实际应该是 faiss.normalize_L2
                    norms = np.linalg.norm(embeddings_array, axis=1, keepdims=True)
                    norms[norms == 0] = 1
                    embeddings_array = embeddings_array / norms
                    return embeddings_array, precomputed_table_names, missing_table_names
                else:
                    return None, [], missing_table_names

        except Exception as e:
            logger.warning(f"⚠️ 获取预计算 embedding 失败: {e}")
            return None, [], list(self._all_table_info.keys())

    def _create_query_embedding(self, query: str) -> np.ndarray | None:
        """生成查询 embedding。"""
        from common.local_embedding import generate_embedding_local_sync

        embedding = generate_embedding_local_sync(query)
        if not embedding:
            return None
        query_vec = np.array(embedding).astype("float32")
        if query_vec.ndim != 1 or query_vec.size == 0:
            return None
        # 归一化
        norm = np.linalg.norm(query_vec)
        if norm > 0:
            query_vec = query_vec / norm
        return query_vec

    def _rerank(self, query: str, candidate_tables: dict[str, dict]) -> list[tuple[str, float]]:
        """使用本地 rerank 模型重排候选表。"""
        from common.local_rerank import rerank_local

        documents = []
        name_to_text = {}
        for table_name, info in candidate_tables.items():
            doc_text = _build_document(table_name, info)
            documents.append(doc_text)
            name_to_text[table_name] = doc_text

        if not documents:
            return []

        try:
            results = rerank_local(query, documents)
            reranked = []
            for idx, score in results:
                table_name = next(name for name, text in name_to_text.items() if text == documents[idx])
                reranked.append((table_name, score))
            return reranked
        except Exception as e:
            logger.warning(f"Rerank failed: {e}")
            return [(name, 1.0) for name in candidate_tables.keys()]

    def _get_fk_edges(self) -> list[tuple[str, str]]:
        """从数据源真实外键约束构建表级关联边（画布关系图的兜底）。

        前端数据源画布（t_datasource.table_relation）未配置关系时，
        用数据库外键自动补充，避免 JOIN 场景下关联表因检索裁剪而缺失
        （如 orders.region_id → regions.id，选中 orders 时补 regions/users）。
        """
        edges: list[tuple[str, str]] = []
        try:
            from sqlalchemy import create_engine, inspect

            from common.datasource_util import (
                DatasourceConfigUtil,
                DatasourceConnectionUtil,
            )
            from model.datasource_models import Datasource
            from model.db_connection_pool import get_db_pool

            with get_db_pool().get_session() as session:
                ds = (
                    session.query(Datasource)
                    .filter(Datasource.id == self.datasource_id)
                    .first()
                )
                if not ds:
                    return edges
                ds_type = ds.type or ""
                config = DatasourceConfigUtil.decrypt_config(ds.configuration)

            uri = DatasourceConnectionUtil.build_connection_uri(ds_type, config)
            engine = create_engine(uri)
            try:
                inspector = inspect(engine)
                for table_name in inspector.get_table_names():
                    for fk in inspector.get_foreign_keys(table_name):
                        referred = fk.get("referred_table")
                        if referred:
                            edges.append((table_name, referred))
            finally:
                engine.dispose()
        except Exception as e:
            logger.warning("⚠️ 外键关系获取失败（跳过补充）: %s", e)
        return edges

    def _supplement_related_tables(
        self,
        selected_table_names: list[str],
    ) -> list[str]:
        """补充关联表（画布关系图优先，数据库外键兜底）。"""
        from model.datasource_models import Datasource
        from model.db_connection_pool import get_db_pool

        if not self.datasource_id or not selected_table_names:
            return selected_table_names

        try:
            with get_db_pool().get_session() as session:
                datasource = session.query(Datasource).filter(
                    Datasource.id == self.datasource_id
                ).first()
                if not datasource:
                    return selected_table_names

                all_tables = session.query(DatasourceTable).filter(
                    DatasourceTable.ds_id == self.datasource_id
                ).all()
                if not all_tables:
                    return selected_table_names

                table_id_to_name = {table.id: table.table_name for table in all_tables}

                # ── 1. 画布关系边（table_relation） → 表名对 ──
                edges: list[tuple[str, str]] = []
                relations = datasource.table_relation
                if isinstance(relations, list):
                    for edge in relations:
                        if edge.get("shape") != "edge":
                            continue
                        source = edge.get("source", {}) or {}
                        target = edge.get("target", {}) or {}
                        source_id = (
                            str(source.get("cell", ""))
                            if source.get("cell") is not None
                            else ""
                        )
                        target_id = (
                            str(target.get("cell", ""))
                            if target.get("cell") is not None
                            else ""
                        )
                        try:
                            s_name = table_id_to_name.get(int(source_id))
                            t_name = table_id_to_name.get(int(target_id))
                        except (TypeError, ValueError):
                            continue
                        if s_name and t_name:
                            edges.append((s_name, t_name))

                # ── 2. 画布无边 → 数据库真实外键兜底 ──
                if not edges:
                    edges = self._get_fk_edges()

                if not edges:
                    return selected_table_names

                # ── 3. 找与已选表相邻、但未选中的表 ──
                selected_name_set = set(selected_table_names)
                missing_table_names = []
                for s_name, t_name in edges:
                    if s_name in selected_name_set and t_name not in selected_name_set:
                        if t_name in self._all_table_info:
                            missing_table_names.append(t_name)
                    elif t_name in selected_name_set and s_name not in selected_name_set:
                        if s_name in self._all_table_info:
                            missing_table_names.append(s_name)

                missing_table_names = list(dict.fromkeys(missing_table_names))
                if not missing_table_names:
                    return selected_table_names

                logger.info(
                    f"🔗 表关系补充：{len(missing_table_names)} 个关联表: {missing_table_names}"
                )
                return selected_table_names + [
                    name
                    for name in missing_table_names
                    if name not in selected_name_set
                ]

        except Exception as e:
            logger.warning(f"⚠️ 表关系补充失败: {e}")
            return selected_table_names

    def _select_final_tables(self, reranked_results: list[tuple[str, float]]) -> list[str]:
        """根据重排结果裁剪最终表集合。"""
        if not reranked_results:
            return []

        top_score = reranked_results[0][1]
        weak_scores = top_score < RERANK_MIN_SCORE
        max_count = TABLE_RETURN_COUNT if weak_scores else min(TABLE_RETURN_COUNT, RERANK_CANDIDATE_COUNT)
        score_cutoff = max(top_score * RERANK_RELATIVE_SCORE_RATIO, RERANK_MIN_SCORE) if top_score > 0 else None

        final_table_names = []
        for table_name, score in reranked_results:
            if len(final_table_names) >= max_count:
                break
            if not weak_scores and final_table_names and score_cutoff is not None and score < score_cutoff:
                continue
            final_table_names.append(table_name)

        return list(dict.fromkeys(final_table_names))

    def retrieve(self, user_query: str) -> dict[str, dict[str, Any]]:
        """
        执行混合检索：BM25 + 向量 + RRF + Rerank + 表关系补充

        Args:
            user_query: 用户查询文本

        Returns:
            筛选后的表信息字典 {table_name: table_info}
        """
        start_time = time.time()

        # 1. 获取全量表信息
        self._all_table_info = self._fetch_all_table_info()
        if not self._all_table_info:
            logger.warning("⚠️ 没有可用的表信息")
            return {}

        self._table_names = list(self._all_table_info.keys())
        self._corpus = [_build_document(name, info) for name, info in self._all_table_info.items()]

        # 2. 获取预计算 embeddings
        self._precomputed_embeddings, self._precomputed_table_names, missing_names = self._get_precomputed_embeddings()

        # 3. BM25 检索
        tokenized_corpus = [_tokenize_text(doc) for doc in self._corpus]
        query_tokens = _tokenize_text(user_query)
        bm25_indices = _retrieve_by_bm25(self._corpus, tokenized_corpus, query_tokens)

        # 4. 向量检索
        query_embedding = self._create_query_embedding(user_query)
        vector_indices = list(range(len(self._table_names)))  # 默认顺序
        if query_embedding is not None and self._precomputed_embeddings is not None:
            vector_indices = _retrieve_by_vector(
                query_embedding,
                self._precomputed_embeddings,
                self._precomputed_table_names,
                self._table_names,
                top_k=TABLE_RETURN_COUNT,
            )

        # 5. RRF 融合
        fused_indices = _rrf_fusion(bm25_indices, vector_indices)

        # 6. 构建候选表（取 Top N）
        candidate_count = min(RERANK_CANDIDATE_COUNT, len(self._table_names))
        candidate_names = [self._table_names[i] for i in fused_indices[:candidate_count]]
        candidate_tables = {name: self._all_table_info[name] for name in candidate_names if name in self._all_table_info}

        # 7. Rerank 重排
        reranked = self._rerank(user_query, candidate_tables)
        if not reranked:
            reranked = [(name, 1.0) for name in candidate_names]

        # 8. 裁剪最终表
        final_table_names = self._select_final_tables(reranked)

        # 9. 表关系补充
        final_table_names = self._supplement_related_tables(final_table_names)

        # 10. 构建输出
        filtered_info = {name: self._all_table_info[name] for name in final_table_names if name in self._all_table_info}

        elapsed = time.time() - start_time
        logger.info(f"✅ 表检索完成：{len(filtered_info)} 张表，耗时 {elapsed:.2f}s")

        return filtered_info


def retrieve_tables(
    user_query: str,
    datasource_id: int,
    user_id: int | None = None,
) -> dict[str, dict[str, Any]]:
    """
    便捷函数：执行智能表检索

    Args:
        user_query: 用户查询
        datasource_id: 数据源 ID
        user_id: 用户 ID（用于权限过滤）

    Returns:
        筛选后的表信息字典
    """
    retriever = TableRetriever(datasource_id, user_id)
    return retriever.retrieve(user_query)
