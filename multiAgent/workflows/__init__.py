"""Workflows 模块"""
from multiAgent.workflows.builder import WorkflowBuilder
from multiAgent.workflows.events import (
    EventType,
    done,
    error,
    make_event,
    plan,
    thinking,
    tool_call,
    tool_done,
)
from multiAgent.workflows.supervisor import (
    SUPERVISOR_PROMPT,
    ExecutionPlan,
    PlanStep,
    create_simple_supervisor_graph,
    create_supervisor_graph,
)
from multiAgent.workflows.team import (
    create_analysis_workflow,
    create_full_report_workflow,
    create_simple_workflow,
    create_team_workflow,
)

__all__ = [
    # events
    "make_event",
    "thinking",
    "tool_call",
    "tool_done",
    "done",
    "error",
    "plan",
    "EventType",
    # builder
    "WorkflowBuilder",
    # supervisor
    "create_supervisor_graph",
    "create_simple_supervisor_graph",
    "SUPERVISOR_PROMPT",
    "ExecutionPlan",
    "PlanStep",
    # team
    "create_team_workflow",
    "create_simple_workflow",
    "create_analysis_workflow",
    "create_full_report_workflow",
]
