# 国内网络适配：基础镜像走 daocloud 源（docker.io 直连不通），pip 走清华，HuggingFace 走 hf-mirror
FROM docker.m.daocloud.io/library/python:3.11-slim

# 国内网络适配：pip 走清华镜像，HuggingFace 走 hf-mirror（模型下载用）
ENV PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    HF_ENDPOINT=https://hf-mirror.com \
    PYTHONUNBUFFERED=1

WORKDIR /app

# torch 单独先装 CPU 版（pypi 默认包捆绑 CUDA，体积差 10 倍）
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .

EXPOSE 8010
