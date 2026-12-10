import logging
import os
from functools import cache
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

TEMPLATE_DIR = Path(__file__).parent / "yaml"
BASE_TEMPLATE_PATH = TEMPLATE_DIR / "template.yaml"
SQL_TEMPLATES_DIR = TEMPLATE_DIR / "sql_examples"

# 提示词目录（PM1）：可用 env PROMPT_DIR 覆盖，支持 dev/pro 提示词差异
PROMPT_DIR = Path(os.getenv("PROMPT_DIR", str(TEMPLATE_DIR / "prompts")))

DB_TYPE_TO_TEMPLATE_NAME = {
    "postgresql": "PostgreSQL",
    "pg": "PostgreSQL",
    "mysql": "MySQL",
    "oracle": "Oracle",
    "sqlserver": "Microsoft_SQL_Server",
    "mssql": "Microsoft_SQL_Server",
    "clickhouse": "ClickHouse",
    "ck": "ClickHouse",
    "redshift": "AWS_Redshift",
    "elasticsearch": "Elasticsearch",
    "es": "Elasticsearch",
    "starrocks": "StarRocks",
    "doris": "Doris",
    "dm": "DM",
    "kingbase": "Kingbase",
    "excel": "PostgreSQL",
}


@cache
def _load_template_file(file_path: Path) -> dict[str, Any]:
    try:
        with open(file_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"Template file not found at {file_path}")
    except yaml.YAMLError as e:
        raise ValueError(f"Error parsing YAML file {file_path}: {e}")


class TemplateLoader:
    @staticmethod
    def load_base_template() -> dict[str, Any]:
        return _load_template_file(BASE_TEMPLATE_PATH)

    @staticmethod
    def load_sql_template(db_type: str | None = None) -> dict[str, Any]:
        if not db_type:
            db_type = "postgresql"

        db_type_lower = db_type.lower()
        template_name = DB_TYPE_TO_TEMPLATE_NAME.get(db_type_lower, "PostgreSQL")
        template_path = SQL_TEMPLATES_DIR / f"{template_name}.yaml"

        if not template_path.exists():
            logger.warning(
                f"SQL template not found for {db_type}, using PostgreSQL as default"
            )
            template_path = SQL_TEMPLATES_DIR / "PostgreSQL.yaml"

        return _load_template_file(template_path)

    @staticmethod
    def reload_all_templates():
        _load_template_file.cache_clear()
        logger.info("All template caches cleared")

    @staticmethod
    def get_all_sql_template_names() -> list:
        return list(set(DB_TYPE_TO_TEMPLATE_NAME.values()))

class PromptLoader:
    """提示词加载器（PM1）：从 yaml/prompts/*.yaml 加载 SYSTEM 提示词。

    复用 TemplateLoader 的 @cache + reload 模式：
    - load_prompt(name) -> dict：{"name", "version", "system", ["user"]}
    - 文件缺失抛 FileNotFoundError（fail-fast，不静默降级）
    - reload_all_prompts()：清缓存（改提示词后调用）
    """

    _CACHE: dict[str, dict[str, Any]] = {}

    @staticmethod
    def load_prompt(name: str) -> dict[str, Any]:
        """加载提示词 YAML。缺失抛 FileNotFoundError。"""
        if name in PromptLoader._CACHE:
            return PromptLoader._CACHE[name]

        prompt_path = PROMPT_DIR / f"{name}.yaml"
        data = _load_template_file(prompt_path)
        if not isinstance(data, dict) or "system" not in data:
            raise ValueError(f"提示词文件缺少 system 键: {prompt_path}")
        PromptLoader._CACHE[name] = data
        return data

    @staticmethod
    def reload_all_prompts():
        PromptLoader._CACHE.clear()
        _load_template_file.cache_clear()
        logger.info("All prompt caches cleared")
