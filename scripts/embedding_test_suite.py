"""
embedding 排序结果测试集

测试方法：
  对每个问题计算 query embedding → 与所有表预计算 embedding 做余弦相似度排序
  → 检查期望表是否出现在 top_k 中 → 汇总指标

运行：
  cd /Users/jiang/BdProject/Aix-DB
  PYTHONPATH=. uv run python scripts/embedding_test_suite.py
"""
import json
import logging
from dataclasses import dataclass

import numpy as np
from dotenv import load_dotenv

_CHINESE_STOP_WORDS = frozenset({
    "的", "了", "是", "在", "我", "有", "和", "就", "不", "人", "都", "一",
    "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着",
    "没有", "看", "好", "自己", "这", "他", "她", "它", "们", "那", "些",
    "什么", "怎么", "如何", "哪个", "哪些", "多少", "吗", "啊", "呢", "哦",
    "哈", "呀", "对", "把", "被", "让", "给", "为", "从", "向", "往", "以",
    "与", "关于", "除了", "将", "其", "各", "每", "等", "以及", "或者",
    "还是", "不是", "就是", "但是", "而且", "虽然", "因为", "所以", "如果",
    "可以", "应该", "能够", "需要", "必须", "这个", "那个", "这些", "那些",
    "这里", "那里", "哪里", "？", "，", "。", "、", "！", "？", "；", "：",
    "\"", "'", "（", "）", "(", ")", "-", "_", "/", " ",
})



load_dotenv(".env.dev")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(message)s",
)
logger = logging.getLogger(__name__)


@dataclass
class TestCase:
    question: str
    datasource_id: int
    expected_tables: list[str]
    description: str = ""


TEST_CASES = [
    # ── housekeeping_db (datasource_id=2) ──────────────────────
    TestCase("一共有多少用户？", 2, ["users"], "简单单表计数"),
    TestCase("北京市的用户有多少人？", 2, ["users", "regions"], "JOIN：用户+地区"),
    TestCase("上个月产生了多少订单？", 2, ["orders"], "日期范围过滤"),
    TestCase("哪个地区的订单最多？", 2, ["orders", "regions"], "聚合+JOIN：地区分组"),
    TestCase("所有已完成订单的总金额是多少？", 2, ["orders"], "条件聚合"),
    TestCase("哪个服务的价格最高？", 2, ["services"], "单表排序"),
    TestCase("列出所有员工的姓名和职位", 2, ["employees"], "简单查询"),
    TestCase("每个城市的用户数量是多少？", 2, ["users", "regions"], "聚合+JOIN"),
    TestCase("今天预约的服务有哪些？", 2, ["orders", "services"], "多表关联"),
    TestCase("订单金额最高的用户是谁？", 2, ["orders", "users"], "聚合+多表"),

    # ── book_list (datasource_id=3) ────────────────────────────
    TestCase("鲁迅写了哪些书？", 3, ["books"], "按作者查书"),
    TestCase("查找2020年后出版的计算机类图书", 3, ["books", "clc_classification"], "条件+分类"),
    TestCase("ISBN为978-7-01-021548-6的书名叫什么？", 3, ["books"], "精确匹配ISBN"),
    TestCase("每个用户收藏了多少本书？", 3, ["user_favorites", "users"], "聚合+多表"),
    TestCase("今天网站的访问量是多少？", 3, ["visit_stats"], "统计汇总"),
    TestCase("用户搜索最多的关键词是什么？", 3, ["search_history"], "搜索分析"),
    TestCase("有哪些 I 类的文学图书？", 3, ["books", "clc_classification"], "分类查询"),
    TestCase("哪些书目被收藏次数最多？", 3, ["user_favorites", "books"], "收藏排行"),
    TestCase("所有管理员的列表", 3, ["users"], "角色过滤"),
    TestCase("访问量最高的页面是哪些？", 3, ["page_stats"], "页面统计"),
]


def get_table_embeddings(datasource_id: int):
    from model.db_connection_pool import get_db_pool
    from model.datasource_models import DatasourceTable, DatasourceField

    result = []
    with get_db_pool().get_session() as session:
        tables = (
            session.query(DatasourceTable)
            .filter(
                DatasourceTable.ds_id == datasource_id,
                DatasourceTable.checked == True,
                DatasourceTable.embedding.isnot(None),
                DatasourceTable.embedding != "",
            )
            .all()
        )
        for t in tables:
            vec = json.loads(t.embedding)
            arr = np.array(vec, dtype=np.float32)
            n = np.linalg.norm(arr)
            if n > 0:
                arr = arr / n
            table_comment = t.custom_comment or t.table_comment or ""

            # 同时获取字段信息，使 BM25 文档与生产环境一致
            fields = (
                session.query(DatasourceField)
                .filter(
                    DatasourceField.table_id == t.id,
                    DatasourceField.checked == True,
                )
                .order_by(DatasourceField.field_index or 0)
                .all()
            )
            field_info = {}
            for f in fields:
                field_comment = f.custom_comment or f.field_comment or ""
                field_info[f.field_name] = {"comment": field_comment}

            result.append((t.table_name, arr, table_comment, field_info))
    return result


def compute_query_embedding(query: str) -> np.ndarray | None:
    from common.local_embedding import generate_embedding_local_sync

    vec = generate_embedding_local_sync(query)
    if not vec:
        return None
    arr = np.array(vec, dtype=np.float32)
    n = np.linalg.norm(arr)
    if n > 0:
        arr = arr / n
    return arr


def _build_doc(table_name: str, table_info: dict) -> str:
    """与 db_service._build_document 保持一致"""
    parts = [table_name]
    if table_info.get("table_comment"):
        parts.append(table_info["table_comment"])
    for col_name, col_info in table_info.get("columns", {}).items():
        parts.append(col_name)
        if col_info.get("comment"):
            parts.append(col_info["comment"])
    return " ".join(parts)


def run_test(ds_id: int, tables: list) -> list[dict]:
    from rank_bm25 import BM25Okapi
    import jieba

    # 构建 table_info（含字段信息，与 db_service._fetch_all_table_info 一致）
    table_info = {
        name: {"columns": fields, "table_comment": comment}
        for name, _, comment, fields in tables
    }

    # 预构建 BM25 corpuses（所有查询共享）
    all_corpus = {}
    try:
        corpus = [
            _build_doc(name, {"columns": table_info[name]["columns"], "table_comment": table_info[name]["table_comment"]})
            for name, _, _, _ in tables
        ]
        tokenized_corpus = [list(jieba.cut(d)) for d in corpus]
        bm25_index = BM25Okapi(tokenized_corpus)
        all_corpus["index"] = bm25_index
        all_corpus["tokenized"] = tokenized_corpus
    except Exception:
        pass

    # 缓存表名称列表和名称到索引的映射
    tnames = [t[0] for t in tables]
    tname_to_idx = {t[0]: i for i, t in enumerate(tables)}

    results = []
    for tc in TEST_CASES:
        if tc.datasource_id != ds_id:
            continue

        # ── 向量检索 ──
        qvec = compute_query_embedding(tc.question)
        if qvec is None:
            results.append({"question": tc.question, "error": "query embedding failed", "pass": False})
            continue

        vec_scores = {}
        for tname, tvec, _, _ in tables:
            vec_scores[tname] = float(np.dot(tvec, qvec))

        # ── BM25 检索 ──
        bm25_scores = {}
        if "index" in all_corpus:
            try:
                bm25 = all_corpus["index"]
                query_tokens = [t for t in jieba.cut(tc.question) if t not in _CHINESE_STOP_WORDS]
                raw = bm25.get_scores(query_tokens)
                for name, _, _, _ in tables:
                    bm25_scores[name] = float(raw[tname_to_idx[name]])
            except Exception:
                bm25_scores = {name: 0.0 for name, _, _, _ in tables}
        else:
            bm25_scores = {name: 0.0 for name, _, _, _ in tables}

        # ── 加权分数融合 ──
        ALPHA_VEC = 0.7
        ALPHA_BM25 = 0.3
        bm25_vals = list(bm25_scores.values()) if bm25_scores else [0.0]
        bm25_min = min(bm25_vals)
        bm25_max = max(bm25_vals)
        has_bm25 = bm25_max > bm25_min

        fused = {}
        for tname, _, _, _ in tables:
            v = max(0.0, vec_scores.get(tname, 0.0))
            if has_bm25:
                b = (bm25_scores[tname] - bm25_min) / (bm25_max - bm25_min)
            else:
                b = 0.0
            fused[tname] = ALPHA_VEC * v + ALPHA_BM25 * b

        final = sorted(tables, key=lambda x: (-fused[x[0]], 0))

        top5 = [n[0] for n in final[:5]]
        top3 = top5[:3]
        expected = tc.expected_tables
        top1_ok = top3[0] == expected[0] if top3 else False
        all_in_top3 = all(e in top3 for e in expected)
        all_in_top5 = all(e in top5 for e in expected)

        results.append({
            "question": tc.question,
            "description": tc.description,
            "expected": expected,
            "top5": top5,
            "top1_ok": top1_ok,
            "all_in_top3": all_in_top3,
            "all_in_top5": all_in_top5,
            "details": [(n[0], round(fused[n[0]], 4)) for n in final],
            "vec_scores": {n[0]: round(vec_scores[n[0]], 4) for n in final[:5]},
            "bm25_scores": {n[0]: round(bm25_scores[n[0]], 4) for n in final[:5]},
        })
    return results


def print_report(results: list[dict]):
    total = len(results)
    top1_pass = sum(1 for r in results if r.get("top1_ok"))
    top3_pass = sum(1 for r in results if r.get("all_in_top3"))
    top5_pass = sum(1 for r in results if r.get("all_in_top5"))

    print()
    print("=" * 90)
    print("  测试报告")
    print("=" * 90)
    print(f"  总用例: {total}")
    print(f"  首表命中:  {top1_pass}/{total} ({top1_pass/total*100:.1f}%)")
    print(f"  Top-3 全中: {top3_pass}/{total} ({top3_pass/total*100:.1f}%)")
    print(f"  Top-5 全中: {top5_pass}/{total} ({top5_pass/total*100:.1f}%)")
    print()

    for i, r in enumerate(results, 1):
        icon = "✅" if r.get("top1_ok") else "❌"
        desc = r.get("description", "")
        print(f"  {icon} #{i:2d} [{desc:12s}] {r['question']}")
        print(f"       期望: {r['expected']}")
        top5_names = [n for n, _ in r.get("details", [])[:5]]
        print(f"       Top5: {top5_names}")
        if r.get("details"):
            scores_str = ", ".join(f"{n}:{s:.3f}" for n, s in r["details"][:5])
            print(f"      融合:  {scores_str}")
        if r.get("vec_scores"):
            vs = ", ".join(f"{k}:{v:.3f}" for k, v in r["vec_scores"].items())
            print(f"       向量: {vs}")
        if r.get("bm25_scores"):
            bs = ", ".join(f"{k}:{v:.3f}" for k, v in r["bm25_scores"].items())
            print(f"       BM25: {bs}")
        print()


def main():
    for ds_id in [2, 3]:
        ds_name = "housekeeping_db" if ds_id == 2 else "book_list"
        print(f"\n{'=' * 90}")
        print(f"  数据源: {ds_name} (#{ds_id})")
        print(f"{'=' * 90}")

        tables = get_table_embeddings(ds_id)
        if not tables:
            logger.warning("  ⚠️ 没有找到该数据源的 embedding，跳过")
            continue

        print(f"  共 {len(tables)} 张表: {[t[0] for t in tables]}")
        results = run_test(ds_id, tables)
        print_report(results)


if __name__ == "__main__":
    main()
