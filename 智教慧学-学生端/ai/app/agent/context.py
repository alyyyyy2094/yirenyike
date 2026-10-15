"""Agent 工具环境上下文 — 通过 contextvars 在线程/协程间传递教材过滤参数"""

from contextvars import ContextVar
from app.schemas.preferences import ChatPreferences

current_kg_graph_ids: ContextVar[list[int]] = ContextVar("kg_graph_ids", default=[])
current_graph_names: ContextVar[list[str]] = ContextVar("graph_names", default=[])
current_reader_profile: ContextVar[dict] = ContextVar("reader_profile", default={})
current_stuck_points: ContextVar[list[dict]] = ContextVar("stuck_points", default=[])
current_mistake_patterns: ContextVar[list[dict]] = ContextVar("mistake_patterns", default=[])
current_preferences: ContextVar[ChatPreferences | None] = ContextVar("preferences", default=None)
