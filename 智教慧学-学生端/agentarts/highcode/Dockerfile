# 构建上下文为 agentarts/：同时带入 highcode 代码与 47 节知识库。
FROM docker.1ms.run/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY highcode/requirements.txt ./
RUN pip install --no-cache-dir -i https://repo.huaweicloud.com/repository/pypi/simple -r requirements.txt

COPY highcode/*.py ./
COPY kb ./kb

EXPOSE 8080

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
