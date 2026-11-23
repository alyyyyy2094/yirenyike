"""向受服务令牌保护的独立 Agent 发可信委托；模型凭据留在 Agent 环境。"""
import httpx
from fastapi import HTTPException
from app.core.config import settings


class PlanningClient:
    async def choose_learning_tool(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, "工具编排 Agent 尚未配置")
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=35) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip("/") + "/choose-learning-tool",
                    json=payload, headers={"X-Service-Token": settings.AI_SERVICE_TOKEN,
                        "X-Student-ID": payload["context"]["student_id"]})
                if response.status_code in (401, 403):
                    raise HTTPException(response.status_code, "工具编排 Agent 委托鉴权失败，已停止本次建议")
                if response.status_code != 200 or len(response.content) > 100_000:
                    raise ValueError("响应不可用")
                return response.json()
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, "工具编排 Agent 连接失败或响应异常，未采纳任何业务操作") from None

    async def workspace_step(self, student: int, payload: dict) -> dict:
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, "副驾 Agent 尚未配置")
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=12) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip("/") + "/workspace/step",
                    json={**payload, "student_id": str(student)},
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN, "X-Student-ID": str(student)})
                if response.status_code != 200 or len(response.content) > 30_000:
                    raise ValueError
                result = response.json()
                if not isinstance(result, dict) or not isinstance(result.get("decision"), dict):
                    raise ValueError
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, "副驾模型暂不可用；正式学习仍可继续。") from None

    async def route_capability(self, student: int, payload: dict) -> dict:
        """能力路由：一次轻量模型调用，只返回能力 ID/置信度。"""
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, "能力路由 Agent 尚未配置")
        try:
            async with httpx.AsyncClient(
                trust_env=False, follow_redirects=False,
                timeout=settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS,
            ) as client:
                response = await client.post(
                    settings.PLANNING_AGENT_URL.rstrip("/") + "/route-capability",
                    json={**payload, "student_id": str(student)},
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN, "X-Student-ID": str(student)},
                )
                if response.status_code != 200 or len(response.content) > 20_000:
                    raise ValueError
                result = response.json()
                if not isinstance(result, dict) or "capability" not in result:
                    raise ValueError
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, "能力路由暂不可用") from None

    async def teaching_step(self, student: int, payload: dict) -> dict:
        """P4 协调者单步决策；只返回结构化建议，不提交业务命令。"""
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, "教学协调者尚未配置")
        try:
            async with httpx.AsyncClient(
                trust_env=False, follow_redirects=False,
                timeout=settings.TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS,
            ) as client:
                response = await client.post(
                    settings.PLANNING_AGENT_URL.rstrip("/") + "/teaching/step",
                    json={**payload, "student_id": str(student)},
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN, "X-Student-ID": str(student)},
                )
                if response.status_code == 503:
                    raise HTTPException(503, "教学协调者模型暂不可用")
                if response.status_code != 200 or len(response.content) > 80_000:
                    raise ValueError
                result = response.json()
                if not isinstance(result, dict) or not isinstance(result.get("decision"), dict):
                    raise ValueError
                return result
        except HTTPException:
            raise
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, "教学协调者连接失败或响应异常，未采纳任何教学动作") from None

    async def replan_local(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, '局部规划未配置')
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=45) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/')+'/replan-local', json=payload,
                    headers={'X-Service-Token': settings.AI_SERVICE_TOKEN, 'X-Student-ID': payload['context']['student_id']})
                if response.status_code != 200 or len(response.content) > 100_000:
                    raise ValueError('局部规划响应不可用')
                return response.json()
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, '局部规划暂不可用') from None

    async def tutor(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503,'辅导 Agent 尚未配置')
        try:
            async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=45) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/')+'/tutor',json=payload,
                    headers={'X-Service-Token':settings.AI_SERVICE_TOKEN,'X-Student-ID':payload['context']['student_id']})
                if response.status_code != 200 or len(response.content)>100_000:
                    raise ValueError('辅导响应不可用')
                result = response.json()
                if not isinstance(result,dict) or type(result.get('success')) is not bool:
                    raise ValueError('辅导响应格式错误')
                return result
        except (httpx.HTTPError,ValueError,TypeError):
            raise HTTPException(503,'辅导服务暂不可用') from None

    async def understand_goal(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, '目标理解 Agent 尚未配置')
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=90) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/') + '/understand-goal', json=payload,
                    headers={'X-Service-Token': settings.AI_SERVICE_TOKEN,
                             'X-Student-ID': payload['context']['student_id']})
                if response.status_code != 200 or len(response.content) > 400_000:
                    raise ValueError('目标理解响应不可用')
                result = response.json()
                if not isinstance(result, dict) or type(result.get('success')) is not bool:
                    raise ValueError('目标理解响应格式错误')
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, '目标理解服务暂不可用') from None

    async def ask_section(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, '小节问答 Agent 尚未配置')
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=60) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/') + '/ask-section', json=payload,
                    headers={'X-Service-Token': settings.AI_SERVICE_TOKEN,
                             'X-Student-ID': payload['context']['student_id']})
                if response.status_code != 200 or len(response.content) > 100_000:
                    raise ValueError('小节问答响应不可用')
                result = response.json()
                if not isinstance(result, dict) or type(result.get('success')) is not bool:
                    raise ValueError('小节问答响应格式错误')
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, '小节问答服务暂不可用') from None

    async def tutor_section(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, '小节辅导 Agent 尚未配置')
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=60) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/') + '/tutor-section', json=payload,
                    headers={'X-Service-Token': settings.AI_SERVICE_TOKEN,
                             'X-Student-ID': payload['context']['student_id']})
                if response.status_code != 200 or len(response.content) > 100_000:
                    raise ValueError('小节辅导响应不可用')
                result = response.json()
                if not isinstance(result, dict) or type(result.get('success')) is not bool:
                    raise ValueError('小节辅导响应格式错误')
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, '小节辅导服务暂不可用') from None

    async def extract_drawing_intent(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, '绘图助手尚未配置')
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=45) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/') + '/extract-drawing-intent',
                    json=payload, headers={'X-Service-Token': settings.AI_SERVICE_TOKEN,
                                           'X-Student-ID': payload['context']['student_id']})
                if response.status_code != 200 or len(response.content) > 100_000:
                    raise ValueError('绘图提取响应不可用')
                result = response.json()
                if not isinstance(result, dict) or type(result.get('success')) is not bool:
                    raise ValueError('绘图提取响应格式错误')
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, '绘图助手暂不可用') from None

    async def diagnose(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, '诊断 Agent 尚未配置')
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=45) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip('/') + '/diagnose', json=payload,
                    headers={'X-Service-Token': settings.AI_SERVICE_TOKEN, 'X-Student-ID': payload['context']['student_id']})
                if response.status_code != 200 or len(response.content) > 500_000:
                    raise ValueError('诊断响应不可用')
                result = response.json()
                if not isinstance(result, dict) or type(result.get('success')) is not bool:
                    raise ValueError('诊断响应格式错误')
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, '诊断服务暂不可用') from None

    async def plan(self, payload):
        if not settings.PLANNING_AGENT_URL:
            raise HTTPException(503, "规划 Agent 尚未配置")
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=45) as client:
                response = await client.post(settings.PLANNING_AGENT_URL.rstrip("/") + ("/v2/plan" if payload["model_input"]["schema_version"] == "learning-planning-model.v0.2" else "/plan"), json=payload,
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN, "X-Student-ID": payload["context"]["student_id"]})
                if response.status_code != 200 or len(response.content) > 2_000_000:
                    raise ValueError("规划响应不可用")
                result = response.json()
                if not isinstance(result, dict) or type(result.get("success")) is not bool:
                    raise ValueError("规划响应格式错误")
                return result
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(503, "规划服务暂不可用，任务已保存，可稍后重新规划") from None
