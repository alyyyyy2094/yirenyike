"""旧工作台副驾兼容层；仅保留 /workspace/copilot 到阶段 3 删除。"""
from app.services.learning_workspace_checkpoint import CheckpointTurn as CopilotTurn, WorkspaceCheckpoint


class WorkspaceCopilot(WorkspaceCheckpoint):
    """兼容旧路由；新代码直接使用 WorkspaceCheckpoint。"""


__all__ = ["CopilotTurn", "WorkspaceCopilot"]
