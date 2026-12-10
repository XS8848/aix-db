"""技能注册表：t_skill 表的进程级访问层（S1）。

技能 = 用户可创建、保存、复用、执行的流程模板（取数/分析步骤的有序编排）。
步骤格式与 TeamState.execution_plan 一致：
    {"name": "<agent>", "task": "<任务>", "parallel_group": <int>}
name 取值限定 {"sql_fetcher", "analyst", "chart_tool", "reporter"}（当前图已注册节点）；
task 支持 {query} 占位符，执行时用请求 user_query 替换。
"""

import json
import logging
from datetime import datetime

from model.db_models import TSkill

logger = logging.getLogger(__name__)

# 技能步骤允许的节点名（supervisor.py 已注册的图节点 + 工具级节点）
# 工具级节点：sql_execute 的 task 作为 SQL 模板（支持 {query} 占位符）；
# sql_generate / terminology_search / qa_example_search 的 task 作为 query 参数。
VALID_STEP_NAMES = {
    "sql_fetcher",
    "analyst",
    "chart_tool",
    "reporter",
    "sql_execute",
    "sql_generate",
    "terminology_search",
    "qa_example_search",
}

# 内置种子技能（created_by=0，禁删）
BUILTIN_SKILLS = [
    {
        "name": "quick_fetch",
        "display_name": "快速取数",
        "description": "按自然语言问题直接取数，返回查询结果表格",
        "steps": [
            {"name": "sql_fetcher", "task": "{query}", "parallel_group": 0},
        ],
    },
    {
        "name": "data_insight",
        "display_name": "数据洞察",
        "description": "取数后进行 STDC 框架分析（关键指标/趋势/核心洞察/业务建议）",
        "steps": [
            {"name": "sql_fetcher", "task": "{query}", "parallel_group": 0},
            {
                "name": "analyst",
                "task": "{query} 请按 STDC 框架（关键指标/趋势/核心洞察/业务建议）输出分析",
                "parallel_group": 0,
            },
        ],
    },
]


class SkillRegistry:
    """技能注册表（t_skill 表访问层）"""

    @staticmethod
    def _validate_steps(steps) -> str | None:
        """校验步骤列表，返回错误信息；合法返回 None。"""
        if not isinstance(steps, list) or not steps:
            return "步骤不能为空"
        for s in steps:
            if not isinstance(s, dict):
                return "步骤格式错误：必须为对象"
            name = s.get("name")
            if name not in VALID_STEP_NAMES:
                return f"步骤节点非法：{name}，允许值 {sorted(VALID_STEP_NAMES)}"
            task = s.get("task", "")
            if not isinstance(task, str) or not task.strip():
                return f"步骤 {name} 缺少 task 任务描述"
            pg = s.get("parallel_group")
            if not isinstance(pg, int) or isinstance(pg, bool) or pg < 0:
                return f"步骤 {name} 的 parallel_group 必须为非负整数"
        return None

    @classmethod
    def list_skills(cls, user_id: int | None) -> list[dict]:
        """返回可见技能列表：系统内置（created_by=0）+ 用户自己的。"""
        from model.db_connection_pool import get_db_pool

        with get_db_pool().get_session() as session:
            query = session.query(TSkill).filter(TSkill.enabled.is_(True))
            if user_id:
                query = query.filter((TSkill.created_by == 0) | (TSkill.created_by == user_id))
            else:
                query = query.filter(TSkill.created_by == 0)
            rows = query.order_by(TSkill.id.asc()).all()
            return [
                {
                    "id": s.id,
                    "name": s.name,
                    "display_name": s.display_name,
                    "description": s.description or "",
                    "created_by": s.created_by,
                    "version": s.version,
                    "updated_at": s.updated_at.isoformat() if s.updated_at else "",
                }
                for s in rows
            ]

    @classmethod
    def confirm_skill(
        cls,
        name: str,
        user_id: int | None = None,
    ) -> tuple[int | None, str | None]:
        """确认启用同名技能草稿（Agent 创建技能需用户确认流程的第二阶段）。

        仅草稿创建者本人或 admin 可确认；同名已启用时幂等返回成功。
        """
        from common.permission_util import is_admin
        from model.db_connection_pool import get_db_pool

        if not name or not name.strip():
            return None, "技能名称不能为空"
        try:
            with get_db_pool().get_session() as session:
                skill = (
                    session.query(TSkill)
                    .filter(TSkill.name == name.strip())
                    .first()
                )
                if not skill:
                    return None, f"未找到同名技能草稿：{name}"
                if skill.enabled:
                    return skill.id, None
                if skill.created_by != (user_id or 0) and not is_admin(user_id):
                    return None, "无权确认该技能草稿"
                skill.enabled = True
                skill.updated_at = datetime.now()
                session.commit()
                return skill.id, None
        except Exception as e:
            logger.error("确认技能失败: %s", e, exc_info=True)
            return None, f"确认技能失败：{e}"

    @classmethod
    def get_skill(cls, skill_id: int) -> dict | None:
        """返回技能详情（含 steps 解析结果）；不存在返回 None。"""
        from model.db_connection_pool import get_db_pool

        with get_db_pool().get_session() as session:
            s = session.query(TSkill).filter(TSkill.id == skill_id).first()
            if not s:
                return None
            steps = []
            try:
                steps = json.loads(s.steps or "[]")
            except (json.JSONDecodeError, TypeError):
                steps = []
            return {
                "id": s.id,
                "name": s.name,
                "display_name": s.display_name,
                "description": s.description or "",
                "steps": steps,
                "created_by": s.created_by,
                "enabled": s.enabled,
                "version": s.version,
                "updated_at": s.updated_at.isoformat() if s.updated_at else "",
            }

    @classmethod
    def save_skill(
        cls,
        name: str,
        display_name: str,
        description: str,
        steps: list,
        user_id: int | None,
        enabled: bool = True,
    ) -> tuple[int | None, str | None]:
        """创建技能。校验失败返回 (None, error)；成功返回 (skill_id, None)。

        enabled=False 时保存为草稿（技能中心不可见），供"Agent 创建技能
        需用户确认"流程使用（confirm_skill 启用）。
        """
        err = cls._validate_steps(steps)
        if err:
            return None, err
        if not name or not name.strip():
            return None, "技能名称不能为空"
        if not display_name or not display_name.strip():
            return None, "展示名称不能为空"

        from model.db_connection_pool import get_db_pool

        try:
            with get_db_pool().get_session() as session:
                exists = (
                    session.query(TSkill)
                    .filter(TSkill.name == name.strip())
                    .first()
                )
                if exists:
                    return None, f"技能名称已存在：{name}"
                skill = TSkill(
                    name=name.strip(),
                    display_name=display_name.strip(),
                    description=description or "",
                    steps=json.dumps(steps, ensure_ascii=False),
                    created_by=user_id or 0,
                    enabled=enabled,
                    version=1,
                    updated_at=datetime.now(),
                )
                session.add(skill)
                session.flush()
                skill_id = skill.id
            return skill_id, None
        except Exception as e:
            logger.error("保存技能失败: %s", e, exc_info=True)
            return None, f"保存技能失败：{e}"

    @classmethod
    def delete_skill(cls, skill_id: int, user_id: int | None) -> tuple[bool, str | None]:
        """删除技能：仅创建者或 admin；内置技能（created_by=0）禁删。"""
        from common.permission_util import is_admin
        from model.db_connection_pool import get_db_pool

        with get_db_pool().get_session() as session:
            s = session.query(TSkill).filter(TSkill.id == skill_id).first()
            if not s:
                return False, "技能不存在"
            if s.created_by == 0:
                return False, "系统内置技能不可删除"
            if not (s.created_by == user_id or is_admin(user_id)):
                return False, "无权限删除该技能"
            session.delete(s)
            return True, None

    @classmethod
    def update_skill(
        cls,
        skill_id: int,
        user_id: int | None,
        name: str | None = None,
        display_name: str | None = None,
        description: str | None = None,
        steps: list | None = None,
        enabled: bool | None = None,
    ) -> tuple[dict | None, str | None]:
        """更新技能：仅创建者或 admin；内置技能（created_by=0）禁改。

        任何变更都会 version += 1。返回 (更新后详情, None) 或 (None, error)。
        """
        from common.permission_util import is_admin
        from model.db_connection_pool import get_db_pool

        if steps is not None:
            err = cls._validate_steps(steps)
            if err:
                return None, err

        with get_db_pool().get_session() as session:
            s = session.query(TSkill).filter(TSkill.id == skill_id).first()
            if not s:
                return None, "技能不存在"
            if s.created_by == 0:
                return None, "系统内置技能不可修改"
            if not (s.created_by == user_id or is_admin(user_id)):
                return None, "无权限修改该技能"

            changed = False
            if name is not None and name.strip() and name.strip() != s.name:
                exists = (
                    session.query(TSkill)
                    .filter(TSkill.name == name.strip(), TSkill.id != skill_id)
                    .first()
                )
                if exists:
                    return None, f"技能名称已存在：{name}"
                s.name = name.strip()
                changed = True
            if display_name is not None and display_name.strip() and display_name.strip() != s.display_name:
                s.display_name = display_name.strip()
                changed = True
            if description is not None and description != s.description:
                s.description = description or ""
                changed = True
            if steps is not None:
                steps_json = json.dumps(steps, ensure_ascii=False)
                if steps_json != s.steps:
                    s.steps = steps_json
                    changed = True
            if enabled is not None and enabled != s.enabled:
                s.enabled = enabled
                changed = True
            if changed:
                s.version = (s.version or 1) + 1
                s.updated_at = datetime.now()

            return (
                {
                    "id": s.id,
                    "name": s.name,
                    "display_name": s.display_name,
                    "description": s.description or "",
                    "created_by": s.created_by,
                    "enabled": s.enabled,
                    "version": s.version,
                    "updated_at": s.updated_at.isoformat() if s.updated_at else "",
                },
                None,
            )

    @classmethod
    def get_skill_steps(cls, skill_id: int) -> list[dict] | None:
        """返回启用的技能步骤列表；技能不存在或已停用返回 None。"""
        from model.db_connection_pool import get_db_pool

        with get_db_pool().get_session() as session:
            s = (
                session.query(TSkill)
                .filter(TSkill.id == skill_id, TSkill.enabled.is_(True))
                .first()
            )
            if not s:
                return None
            try:
                steps = json.loads(s.steps or "[]")
            except (json.JSONDecodeError, TypeError):
                return None
            return steps if isinstance(steps, list) else None

    @classmethod
    def seed_default_skills(cls) -> None:
        """t_skill 空表时插入内置技能（幂等，重复执行安全）。"""
        from model.db_connection_pool import get_db_pool

        try:
            with get_db_pool().get_session() as session:
                count = session.query(TSkill).count()
                if count > 0:
                    return
                for item in BUILTIN_SKILLS:
                    skill = TSkill(
                        name=item["name"],
                        display_name=item["display_name"],
                        description=item["description"],
                        steps=json.dumps(item["steps"], ensure_ascii=False),
                        created_by=0,
                        enabled=True,
                        version=1,
                        updated_at=datetime.now(),
                    )
                    session.add(skill)
                logger.info("技能种子数据已插入：%d 个内置技能", len(BUILTIN_SKILLS))
        except Exception as e:
            logger.error("技能种子数据插入失败（表可能未创建）: %s", e)
