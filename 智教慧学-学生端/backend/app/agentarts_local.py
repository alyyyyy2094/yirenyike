"""在工作台容器内启动原学习 Agent，只监听回环，保留流式响应与服务鉴权。"""
import asyncio
from contextlib import asynccontextmanager, nullcontext

from app.core.config import settings


@asynccontextmanager
async def local_agent():
    if not settings.AGENTARTS_WORKSPACE_RUNTIME:
        yield
        return
    import uvicorn
    from pydantic import SecretStr
    from learning_agent.service import create_app
    from learning_agent.settings import ModelSettings

    model = ModelSettings.from_environment()
    if not model.api_key.get_secret_value() or not model.agent_enabled:
        raise RuntimeError("工作台内置学习 Agent 未启用或缺少模型凭据")

    class LocalServer(uvicorn.Server):
        def capture_signals(self):
            # 由端口 8080 的主服务管理退出信号。
            return nullcontext()

    agent = create_app(model, SecretStr(settings.AI_SERVICE_TOKEN))
    server = LocalServer(uvicorn.Config(
        agent, host="127.0.0.1", port=8081, log_config=None, access_log=False,
        timeout_graceful_shutdown=10,
    ))
    task = asyncio.create_task(server.serve(), name="embedded-learning-agent")
    try:
        async with asyncio.timeout(20):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("内置学习 Agent 未能启动")
                await asyncio.sleep(0.03)
        yield
    finally:
        server.should_exit = True
        await task
