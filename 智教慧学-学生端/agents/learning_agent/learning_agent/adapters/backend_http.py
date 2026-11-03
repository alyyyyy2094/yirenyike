"""经学生 JWT 读取既有事实接口，不接收客户端自选学生 ID，不伪造采纳版本。"""
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr, ValidationError

from ..execution import ExecutionBudget
from ..shared import RoleRejected, TrustedContext
from .backend_rows import BackendRows


@dataclass(frozen=True)
class HttpBackendReadPort:
    base_url: str
    token: SecretStr = field(repr=False)
    budget: ExecutionBudget = field(repr=False)
    client: httpx.AsyncClient | None = field(default=None, repr=False)

    async def read(self, context: TrustedContext) -> BackendRows:
        parts = urlsplit(self.base_url)
        if parts.username or parts.password or parts.query or parts.fragment or not parts.hostname:
            raise RoleRejected("SOURCE_CONFIG_INVALID", "数据服务地址不允许包含凭据或查询参数")
        if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost", "::1")):
            raise RoleRejected("SOURCE_CONFIG_INVALID", "数据服务必须使用 HTTPS 或本机回环 HTTP")
        if not self.token.get_secret_value() or not context.course_id.isascii() or not context.course_id.isdecimal() or int(context.course_id) <= 0:
            raise RoleRejected("SOURCE_CONFIG_INVALID", "缺少学生令牌或有效课程")
        self.budget.before_tool(context)
        owned = self.client is None
        client = self.client or httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False)
        try:
            response = await client.get(self.base_url.rstrip("/") + "/api/learning/agent-facts",
                                        params={"course_id": context.course_id},
                                        headers={"Authorization": "Bearer " + self.token.get_secret_value()},
                                        follow_redirects=False, timeout=15)
            if response.status_code != 200:
                raise RoleRejected("SOURCE_UNAVAILABLE", "数据服务未返回可读取事实")
            if len(response.content) > 2_000_000:
                raise RoleRejected("SOURCE_RESPONSE_INVALID", "事实响应超过容量限制")
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("schema_version") != "learning-source.v0.1" or payload.get("adoption_ready") is not False:
                raise RoleRejected("SOURCE_RESPONSE_INVALID", "事实接口版本或准备状态不符合约定")
            rows = BackendRows.model_validate(payload["rows"])
            if rows.based_on is not None or rows.binding is not None or rows.metadata:
                raise RoleRejected("SOURCE_RESPONSE_INVALID", "未版本化事实口不能声明任务采纳依据或资源准入")
            if str(rows.history.student_id) != context.student_id or str(rows.course.course_id) != context.course_id:
                raise RoleRejected("SCOPE_DENIED", "数据服务令牌对应账号或课程与可信委托不一致")
            return rows
        except (httpx.HTTPError, ValueError, KeyError, TypeError, ValidationError):
            raise RoleRejected("SOURCE_UNAVAILABLE", "事实读取失败，未用空历史替代") from None
        finally:
            if owned:
                await client.aclose()
