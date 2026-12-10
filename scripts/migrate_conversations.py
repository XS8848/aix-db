"""从 t_user_qa_record 迁移会话数据到 t_conversation（幂等）。

用法：uv run python scripts/migrate_conversations.py
- 按 chat_id 去重,取该会话第一条记录作为标题来源,取最后活跃时间。
- 已登记的 chat_id 跳过(ON CONFLICT DO NOTHING),重复执行安全。
- 跳过 chat_id/user_id 为空的记录(无法归属)。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("ENV", "dev")
from config.load_env import load_env  # noqa: E402

load_env()

import psycopg2  # noqa: E402

MIGRATE_SQL = """
WITH first_q AS (
    SELECT DISTINCT ON (chat_id) chat_id, user_id, question, qa_type, datasource_id
    FROM t_user_qa_record
    WHERE chat_id IS NOT NULL AND chat_id != '' AND user_id IS NOT NULL
    ORDER BY chat_id, id
),
last_ts AS (
    SELECT chat_id, MAX(create_time) AS last_active_at
    FROM t_user_qa_record
    WHERE chat_id IS NOT NULL AND chat_id != '' AND user_id IS NOT NULL
    GROUP BY chat_id
)
INSERT INTO t_conversation (chat_id, user_id, title, qa_type, datasource_id, last_active_at)
SELECT f.chat_id,
       f.user_id,
       LEFT(f.question, 50),
       COALESCE(f.qa_type, 'DATABASE_QA'),
       f.datasource_id,
       l.last_active_at
FROM first_q f
JOIN last_ts l ON l.chat_id = f.chat_id
ON CONFLICT (chat_id) DO NOTHING
"""


def main() -> int:
    db_uri = os.getenv("SQLALCHEMY_DATABASE_URI")
    if not db_uri:
        print("SQLALCHEMY_DATABASE_URI 未设置")
        return 2
    try:
        uri = db_uri.replace("postgresql+psycopg2://", "postgresql://").replace(
            "postgresql+psycopg://", "postgresql://"
        )
        conn = psycopg2.connect(uri)
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(MIGRATE_SQL)
        inserted = cur.rowcount
        cur.execute("SELECT COUNT(*) FROM t_conversation")
        row = cur.fetchone()
        total = row[0] if row else 0
        cur.close()
        conn.close()
        print(f"迁移完成:本次新增 {inserted} 个会话,当前共 {total} 个会话")
        return 0
    except Exception as e:
        print(f"迁移失败: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
