# 学习 Agent 运行镜像。构建上下文为 agents/learning_agent。
# 模型与服务令牌只通过工程外配置文件/环境注入，不进入镜像。
ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ARG PLANNING_BUILD_ID=unknown

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PLANNING_BUILD_ID=${PLANNING_BUILD_ID} \
    PLANNING_AGENT_HOST=0.0.0.0

WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY learning_agent ./learning_agent

EXPOSE 8081

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8081/health', timeout=3)"

# 运行前把 planning.env 挂载到 /run/secrets/planning.env；不要把凭据打进镜像。
ENTRYPOINT ["python", "-B", "-m", "learning_agent.service"]
CMD ["--env-file", "/run/secrets/planning.env", "--host", "0.0.0.0", "--port", "8081"]
