"""multiAgent - 多 Agent 团队协作框架

基于 LangGraph + LangChain 构建的数据分析团队 Agent 系统。

核心组件：
- Supervisor（领导）：决策、编排、汇总
- Workflow（工作流）：确定性 Pipeline，注册为 Tool
- React Agent（自主决策）：可调用 Workflow 作为工具

目录结构：
- state/          状态定义
- tools/          工具注册
- agents/nodes/   Workflow 节点
- agents/langchain/  React Agent
- workflows/       工作流编排
"""

from multiAgent.state.team_state import TeamState
from multiAgent.workflows.team import (
    create_analysis_workflow,
    create_full_report_workflow,
    create_simple_workflow,
    create_team_workflow,
)

__all__ = [
    "TeamState",
    "create_team_workflow",
    "create_simple_workflow",
    "create_analysis_workflow",
    "create_full_report_workflow",
]
