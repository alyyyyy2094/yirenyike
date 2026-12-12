FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1
WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.lock .
RUN pip wheel --wheel-dir /wheels -r requirements.lock

FROM python:3.12-slim AS app_base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system app \
    && useradd --system --gid app --home-dir /app app

COPY --from=builder /wheels /wheels
COPY requirements.lock .
RUN pip install --no-index --find-links=/wheels -r requirements.lock \
    && rm -rf /wheels

COPY --chown=app:app app ./app
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app alembic.ini .

USER app

# AgentArts 复用原教学运行时和学习 Agent，按云端协议接收请求。
FROM app_base AS agentarts-workspace
# 使用同仓库的学习 Agent 构建上下文，仅复制包源码与提示词。
COPY --from=agent-source --chown=app:app /*.py ./learning_agent/
COPY --from=agent-source --chown=app:app /prompts/*.py /prompts/*.yaml ./learning_agent/prompts/
COPY --from=agent-source --chown=app:app /roles/*.py ./learning_agent/roles/

ENV AGENTARTS_WORKSPACE_RUNTIME=true
EXPOSE 8080
CMD ["uvicorn", "app.agentarts_entrypoint:app", "--host", "0.0.0.0", "--port", "8080"]

FROM app_base AS backend

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

# /metrics 是进程内计数。默认每个容器只开 1 个 worker，保证 Prometheus 抓到的
# 就是该容器全部请求；横向扩容请增加副本并逐个抓取。WEB_CONCURRENCY>1 时
# /metrics 只反映处理该次抓取的 worker，不能当作多 worker 聚合。
ENV WEB_CONCURRENCY=1
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY}"]
