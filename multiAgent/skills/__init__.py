"""技能系统：用户可创建、保存、复用、执行的流程模板。

技能步骤格式与 TeamState.execution_plan 完全一致，直接复用 supervisor 图的
route_next_group / Send / advance 执行骨架，无需新执行引擎。
"""

from multiAgent.skills.registry import SkillRegistry

__all__ = ["SkillRegistry"]
