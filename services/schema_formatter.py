import logging
from typing import Any

logger = logging.getLogger(__name__)

NEED_SCHEMA_TYPES = ["sqlServer", "pg", "oracle", "dm", "redshift", "kingbase"]


def format_schema_to_m_schema(
    db_info: dict[str, dict[str, Any]],
    db_name: str = "database",
    db_type: str = "mysql",
) -> str:
    if not db_info:
        return ""

    schema_str = f"【DB_ID】 {db_name}\n【Schema】\n"

    for table_name, table_info in db_info.items():
        if db_type.lower() == "oracle":
            display_table_name = table_name.upper()
        else:
            display_table_name = table_name
        if db_type.lower() in NEED_SCHEMA_TYPES:
            schema_table = f"# Table: {db_name}.{display_table_name}"
        else:
            schema_table = f"# Table: {display_table_name}"

        table_comment = table_info.get("table_comment", "").strip()
        if table_comment:
            schema_table += f", {table_comment}"

        schema_table += "\n[\n"

        columns = table_info.get("columns", {})
        if columns:
            field_list = []
            for column_name, column_info in columns.items():
                display_column_name = (
                    column_name.upper() if db_type.lower() == "oracle" else column_name
                )
                column_type = column_info.get("type", "VARCHAR")
                column_comment = column_info.get("comment", "").strip()
                samples = column_info.get("samples") or []
                profile = column_info.get("profile") or {}

                desc_parts = []
                if column_comment:
                    desc_parts.append(column_comment)

                # 持久化列画像（column_profiler 分析结果）优先，运行时采样兜底
                profile_type = profile.get("profile_type")
                if profile_type == "categorical":
                    vals = profile.get("values") or []
                    if vals:
                        desc_parts.append("数据:" + "/".join(str(v) for v in vals))
                elif profile_type == "numeric":
                    min_v, max_v = profile.get("min"), profile.get("max")
                    if min_v is not None and max_v is not None:
                        if str(min_v) == str(max_v):
                            desc_parts.append(f"数据:{min_v}")
                        else:
                            desc_parts.append(f"数据范围:{min_v}~{max_v}")
                elif profile_type == "random":
                    sample = profile.get("sample") or []
                    if sample:
                        desc_parts.append("数据样例:" + "/".join(str(s) for s in sample))
                    if profile.get("distinct_count") is not None:
                        desc_parts.append(f"去重值:{profile['distinct_count']}")
                else:
                    # 无画像（未分析/敏感/空列）时回退到运行时采样
                    if samples:
                        desc_parts.append(
                            "数据样例:" + "/".join(str(s) for s in samples)
                        )

                if desc_parts:
                    field_list.append(
                        f"({display_column_name}:{column_type}, {', '.join(desc_parts)})"
                    )
                else:
                    field_list.append(f"({display_column_name}:{column_type})")

            schema_table += ",\n".join(field_list)

        schema_table += "\n]\n"

        foreign_keys = table_info.get("foreign_keys") or []
        if foreign_keys:
            for fk in foreign_keys:
                schema_table += f"{fk}\n"

        schema_str += schema_table

    return schema_str


def get_database_engine_info(
    db_type: str,
    db_version: str | None = None,
) -> str:
    db_type_map = {
        "mysql": "MySQL",
        "pg": "PostgreSQL",
        "postgresql": "PostgreSQL",
        "oracle": "Oracle",
        "sqlserver": "Microsoft SQL Server",
        "mssql": "Microsoft SQL Server",
        "ck": "ClickHouse",
        "clickhouse": "ClickHouse",
        "redshift": "AWS Redshift",
        "elasticsearch": "Elasticsearch",
        "es": "Elasticsearch",
        "starrocks": "StarRocks",
        "doris": "Apache Doris",
        "dm": "DM",
        "kingbase": "Kingbase",
    }

    engine_name = db_type_map.get(db_type.lower(), "MySQL")

    if db_version:
        return f"{engine_name} {db_version}"
    else:
        default_versions = {
            "MySQL": "8.0",
            "PostgreSQL": "17.6",
            "Oracle": "19c",
            "Microsoft SQL Server": "2019",
            "ClickHouse": "24.0",
        }
        version = default_versions.get(engine_name, "")
        return f"{engine_name} {version}" if version else engine_name
