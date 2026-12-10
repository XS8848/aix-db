"""技能创建工具：让 Agent 将对话中的查询/分析模式沉淀为可复用技能。

两阶段流程（创建前需用户确认，规避 React Agent 无跨请求记忆的限制）：
1. confirm=false（默认）：保存为草稿（enabled=false，技能中心不可见），
   返回完整草案，Agent 必须向用户复述并请求确认；
2. 用户确认后：Agent 再次调用，传相同 name + confirm=true，启用同名草稿。
"""

import logging

from multiAgent.context import _user_id_ctx
from multiAgent.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

_VALID_STEP_NAMES = {
    "sql_fetcher",
    "analyst",
    "chart_tool",
    "reporter",
    "sql_execute",
    "sql_generate",
    "terminology_search",
    "qa_example_search",
}


def _normalize_steps(steps) -> tuple[list | None, str | None]:
    """归一化并校验 steps，返回 (steps, error)。"""
    if not isinstance(steps, list) or not steps:
        return None, "steps 必须是非空列表"
    normalized = []
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            return None, f"步骤 {i} 必须为对象"
        name = s.get("name")
        if name not in _VALID_STEP_NAMES:
            return None, (
                f"步骤 {i} 节点非法：{name}，允许值 {sorted(_VALID_STEP_NAMES)}"
            )
        task = str(s.get("task", "")).strip()
        if not task:
            return None, f"步骤 {i} 缺少任务描述"
        try:
            pg = int(s.get("parallel_group", 0))
        except (TypeError, ValueError):
            pg = 0
        if pg < 0:
            pg = 0
        normalized.append({"name": name, "task": task, "parallel_group": pg})
    return normalized, None


@ToolRegistry.register_tool("create_skill")
async def create_skill(
    name: str,
    display_name: str = "",
    description: str = "",
    steps: list | None = None,
    confirm: bool = False,
) -> dict:
    """创建技能：把对话中的查询/分析模式沉淀为可复用技能模板。

    何时调用：用户要求"沉淀为技能/保存为技能/把以上记录做成技能/创建技能"时。

    两阶段确认流程（必须遵守）：
    1. 第一次调用（confirm 不传或 false）：保存为草稿（未启用，技能中心不可见），
       返回完整技能草案。你必须把草案的【名称/展示名/描述/每一步骤】完整复述给用户，
       并询问"是否确认创建该技能"。
    2. 用户明确确认后：再次调用本工具，传【相同的 name】且 confirm=true，启用该技能。

    参数说明：
    - name: 唯一英文标识（如 order_amount_query），不能与已有技能重名
    - display_name: 中文展示名称
    - description: 技能用途说明
    - steps: 步骤列表，每项 {"name": 节点, "task": 任务描述, "parallel_group": 并行组}。
      节点限定：sql_fetcher(取数) / analyst(数据分析) / chart_tool(图表) / reporter(报告)。
      任务描述中用 {query} 代替用户未来的提问（如"查询{query}对应城市的订单总额"），
      不要写死当前问题的具体值；parallel_group 同组并行、不同组顺序（0=第一批）。
    - confirm: false=保存草稿(默认) / true=用户确认后启用

    返回: {"success": true, "skill_id": ..., "name": ..., "display_name": ...,
           "steps": [...], "status": "draft"|"enabled", "message": ...}
    """
    from multiAgent.skills.registry import SkillRegistry

    user_id = _user_id_ctx.get()

    # 确认阶段不校验 steps（用户确认时无需再传步骤，按 name 启用同名草稿）
    if confirm:
        skill_id, cerr = SkillRegistry.confirm_skill(name, user_id)
        if cerr:
            return {"success": False, "error": cerr}
        return {
            "success": True,
            "skill_id": skill_id,
            "name": name,
            "status": "enabled",
            "message": f"技能「{name}」已确认启用",
        }

    normalized, err = _normalize_steps(steps)
    if err:
        return {"success": False, "error": err}

    skill_id, serr = SkillRegistry.save_skill(
        name=name,
        display_name=display_name,
        description=description or "",
        steps=normalized,
        user_id=user_id,
        enabled=False,
    )
    if serr:
        return {"success": False, "error": serr}
    return {
        "success": True,
        "skill_id": skill_id,
        "name": name,
        "display_name": display_name,
        "steps": normalized,
        "status": "draft",
        "message": (
            "技能草稿已保存（未启用）。请向用户复述以下内容并请求确认："
            f"名称={name}，展示名={display_name}，描述={description or '无'}，"
            f"步骤={normalized}。用户确认后调用 create_skill(name='{name}', confirm=true)。"
        ),
    }
