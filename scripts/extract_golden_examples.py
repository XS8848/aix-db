"""从 golden 评估的通过用例中提取 SQL 示例候选。

用途：替代 langmem 自动沉淀——由人审核评估中验证过的高质量 SQL，
再通过前端「SQL 示例库」界面（t_data_training）录入，作为 Q&A 示例检索的素材。

用法：
    uv run python scripts/extract_golden_examples.py \
        [--report evals/reports/dialog_golden_fast_v3.json] \
        [--output evals/reports/sql_example_candidates.json]

前置条件：
- 评估需带 GOLDEN_EVAL_TOKEN 运行（dialog_golden_eval.py），
  否则通过用例的 SQL 不会落库（t_user_qa_record），本脚本提取 0 条。

说明：
- 只提取 status=passed 且 sql_statement 非空的用例；
- SQL 从 t_user_qa_record 按 golden 会话（chat_id = golden-{case_id}）取最近一条；
- 输出为候选清单，人工审核后录入示例库（避免错误 SQL 沉淀）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("ENV", "dev")
from config.load_env import load_env  # noqa: E402

load_env()

DEFAULT_REPORT = ROOT / "evals" / "reports" / "dialog_golden_fast_v3.json"
DEFAULT_OUTPUT = ROOT / "evals" / "reports" / "sql_example_candidates.json"


def _fetch_sql(chat_id: str) -> tuple[str | None, str | None]:
    """从 t_user_qa_record 取该 golden 会话最近一条 sql_statement 与问题。"""
    try:
        import psycopg2

        uri = os.getenv("SQLALCHEMY_DATABASE_URI", "").replace(
            "postgresql+psycopg2://", "postgresql://"
        ).replace("postgresql+psycopg://", "postgresql://")
        conn = psycopg2.connect(uri)
        cur = conn.cursor()
        cur.execute(
            "SELECT question, sql_statement FROM t_user_qa_record "
            "WHERE chat_id = %s AND sql_statement IS NOT NULL AND sql_statement != '' "
            "ORDER BY id DESC LIMIT 1",
            (chat_id,),
        )
        row = cur.fetchone()
        cur.close()
        conn.close()
        return (row[0], row[1]) if row else (None, None)
    except Exception as e:
        print(f"  查询 {chat_id} 失败: {e}", file=sys.stderr)
        return (None, None)


def main() -> int:
    parser = argparse.ArgumentParser(description="提取 golden 评估通过用例的 SQL 候选")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    if not args.report.exists():
        print(f"报告不存在: {args.report}")
        return 2

    with args.report.open(encoding="utf-8") as f:
        report = json.load(f)

    results = report.get("results", [])
    candidates = []
    for r in results:
        if r.get("status") != "passed":
            continue
        case_id = r.get("case_id", "")
        question, sql = _fetch_sql(f"golden-{case_id}")
        if not sql:
            continue
        candidates.append(
            {
                "case_id": case_id,
                "question": question or r.get("query", ""),
                "sql": sql,
                "datasource_id": r.get("datasource_id"),
                "status": "pending_review",
            }
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(candidates, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"报告 {args.report.name}: 通过 {len(results)} 例中提取候选 {len(candidates)} 条 -> {args.output}"
    )
    for c in candidates[:10]:
        print(f"  - [{c['case_id']}] {c['question'][:30]} | {c['sql'][:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
