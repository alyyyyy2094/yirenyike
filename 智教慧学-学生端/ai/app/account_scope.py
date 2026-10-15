"""仅信任服务间认证后由业务网关注入的账号，传播到检索和任务。"""
from contextvars import ContextVar

current_student: ContextVar[int | None] = ContextVar('service_student', default=None)
