import logging
import re

logger = logging.getLogger(__name__)

READONLY_SQL_KEYWORDS = {"SELECT", "WITH"}
FORBIDDEN_SQL_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
    "CREATE", "EXEC", "EXECUTE", "CALL", "MERGE",
}


def is_safe_sql(sql: str | None) -> bool:
    """检查 SQL 是否为安全的只读查询"""
    if not sql or not sql.strip():
        return False
    stripped = sql.strip().upper()
    if not any(stripped.startswith(kw) for kw in READONLY_SQL_KEYWORDS):
        return False
    for kw in FORBIDDEN_SQL_KEYWORDS:
        if kw == "SELECT":
            continue
        if re.search(r"\b" + kw + r"\b", stripped):
            return False
    # REPLACE 双义：`REPLACE INTO` 是 DML 语句，`REPLACE(` 是字符串函数（合法只读用法）
    if re.search(r"\bREPLACE\s+INTO\b", stripped):
        return False
    return True
