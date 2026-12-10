"""
技能管理API
"""

import logging
from pathlib import Path

from sanic import Blueprint, Request
from sanic_ext import openapi

from common.exception import MyException
from common.param_parser import parse_params
from common.res_decorator import async_json_resp
from common.token_decorator import check_token
from constants.code_enum import SysCodeEnum
from model.schemas import BaseResponse, get_schema

logger = logging.getLogger(__name__)

bp = Blueprint("skillService", url_prefix="/system/skill")


def parse_skill_markdown(file_path: Path) -> dict:
    """解析 SKILL.md 文件，提取 front matter 中的 name 和 description"""
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()

        # 解析 YAML front matter
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                front_matter = parts[1].strip()
                # 简单解析 YAML
                name = None
                description = None

                for line in front_matter.split("\n"):
                    line = line.strip()
                    if line.startswith("name:"):
                        name = line.split(":", 1)[1].strip().strip('"').strip("'")
                    elif line.startswith("description:"):
                        description = (
                            line.split(":", 1)[1].strip().strip('"').strip("'")
                        )

                return {
                    "name": name or file_path.parent.name,
                    "description": description or "",
                }
    except Exception as e:
        logger.error(f"解析技能文件失败 {file_path}: {e}")

    # 如果解析失败，返回默认值
    return {"name": file_path.parent.name, "description": ""}


@bp.get("/list")
@openapi.summary("获取技能列表")
@openapi.description("获取深度问数技能列表")
@openapi.tag("技能管理")
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="获取成功",
)
@check_token
@async_json_resp
async def get_skill_list(request: Request):
    """获取技能列表"""
    try:
        # 获取项目根目录
        current_file = Path(__file__)
        project_root = current_file.parent.parent
        skills_dir = project_root / "agent" / "deepagent" / "skills"

        skills = []

        if skills_dir.exists() and skills_dir.is_dir():
            # 遍历 skills 目录下的所有子目录
            for skill_dir in skills_dir.iterdir():
                if skill_dir.is_dir():
                    skill_file = skill_dir / "SKILL.md"
                    if skill_file.exists():
                        skill_info = parse_skill_markdown(skill_file)
                        skills.append(skill_info)

        # 按名称排序
        skills.sort(key=lambda x: x["name"])

        return skills
    except Exception as e:
        logger.error(f"获取技能列表失败: {e}", exc_info=True)
        raise


# ==================== 技能 CRUD（S3：用户创建/查看/修改/删除自己的技能） ====================


def _get_user_id(request: Request) -> int | None:
    """从 token 解析用户 ID（check_token 已写入 request.ctx.user_payload）。

    JWT payload 中 id 为 str（生成时 str(user_id)），Python 层比较（如
    created_by != user_id）必须统一转 int，否则 int != str 恒成立。
    """
    payload = getattr(request.ctx, "user_payload", None) or {}
    raw = payload.get("id")
    try:
        return int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _is_admin_user(request: Request) -> bool:
    from common.permission_util import is_admin

    user_id = _get_user_id(request)
    return is_admin(user_id) if user_id else False


def _raise_param(msg: str):
    raise MyException(SysCodeEnum.PARAM_ERROR, msg)


@bp.post("")
@openapi.summary("创建技能")
@openapi.description("用户创建自己的技能模板（steps 与 execution_plan 格式一致）")
@openapi.tag("技能管理")
@openapi.body(
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="技能创建请求",
    required=True,
)
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="创建成功，返回 skill_id",
)
@check_token
@async_json_resp
@parse_params
async def create_skill(request: Request, body):
    """创建技能"""
    from multiAgent.skills.registry import SkillRegistry

    steps = [s.model_dump() for s in body.steps]
    skill_id, err = SkillRegistry.save_skill(
        name=body.name,
        display_name=body.display_name,
        description=body.description,
        steps=steps,
        user_id=_get_user_id(request),
    )
    if err:
        _raise_param(err)
    return {"skill_id": skill_id}


@bp.get("")
@openapi.summary("获取技能列表")
@openapi.description("返回系统内置 + 用户自己的技能列表")
@openapi.tag("技能管理")
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="技能列表",
)
@check_token
@async_json_resp
async def list_skills(request: Request):
    """获取技能列表（内置 + 自己的）"""
    from multiAgent.skills.registry import SkillRegistry

    return SkillRegistry.list_skills(_get_user_id(request))


@bp.get("/<skill_id:int>")
@openapi.summary("获取技能详情")
@openapi.description("返回技能详情（含 steps）；内置或本人或 admin 可访问")
@openapi.tag("技能管理")
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="技能详情",
)
@check_token
@async_json_resp
async def get_skill_detail(request: Request, skill_id: int):
    """获取技能详情"""
    from multiAgent.skills.registry import SkillRegistry

    skill = SkillRegistry.get_skill(skill_id)
    if not skill:
        raise MyException(SysCodeEnum.PARAM_ERROR, "技能不存在")
    user_id = _get_user_id(request)
    if (
        skill["created_by"] != 0
        and skill["created_by"] != user_id
        and not _is_admin_user(request)
    ):
        _raise_param("无权限访问该技能")
    return skill


@bp.put("/<skill_id:int>")
@openapi.summary("更新技能")
@openapi.description("更新技能（仅创建者或 admin；内置技能禁改），version 自动 +1")
@openapi.tag("技能管理")
@openapi.body(
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="技能更新请求",
    required=True,
)
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="更新成功",
)
@check_token
@async_json_resp
@parse_params
async def update_skill(request: Request, skill_id: int, body):
    """更新技能"""
    from multiAgent.skills.registry import SkillRegistry

    steps = [s.model_dump() for s in body.steps] if body.steps is not None else None
    updated, err = SkillRegistry.update_skill(
        skill_id=skill_id,
        user_id=_get_user_id(request),
        name=body.name,
        display_name=body.display_name,
        description=body.description,
        steps=steps,
        enabled=body.enabled,
    )
    if err:
        raise MyException(SysCodeEnum.PARAM_ERROR, err)
    return updated


@bp.delete("/<skill_id:int>")
@openapi.summary("删除技能")
@openapi.description("删除技能（仅创建者或 admin；内置技能返回 400）")
@openapi.tag("技能管理")
@openapi.response(
    200,
    {
        "application/json": {
            "schema": get_schema(BaseResponse),
        }
    },
    description="删除成功",
)
@check_token
@async_json_resp
async def delete_skill(request: Request, skill_id: int):
    """删除技能"""
    from multiAgent.skills.registry import SkillRegistry

    ok, err = SkillRegistry.delete_skill(skill_id, _get_user_id(request))
    if not ok:
        raise MyException(SysCodeEnum.PARAM_ERROR, err or "删除技能失败")
    return {"deleted": skill_id}
