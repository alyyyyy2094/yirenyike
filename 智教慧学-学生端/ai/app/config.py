"""AI 引擎配置

所有敏感配置和部署相关值均从 .env 文件读取。
本文件只提供空默认值和类型声明，不包含任何真实密钥或地址。
"""
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# 项目根目录（本文件位于 ai/app/，向上两级到根目录）
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    # Redis（任务队列 + 缓存）
    REDIS_URL: str = ""

    # 后台任务 worker 是否随 API 进程内嵌启动（默认内嵌，向后兼容）。
    # 置 false 时 API 进程不再消费队列，须另起独立进程消费：
    #   python -m app.tasks.worker
    # 进程隔离后，OCR/建图等重任务与在线问答各在独立事件循环，互不阻塞。
    EMBED_WORKER: bool = True

    # 后端服务地址
    BACKEND_URL: str = ""

    # 每日生成学习记忆保留清理计划并告警；不自动执行，审批后由维护者执行。
    LEARNING_MEMORY_MAINTENANCE_ENABLED: bool = True

    # 远程大模型 API
    REMOTE_MODEL_API_KEY: str = ""
    REMOTE_MODEL_BASE_URL: str = ""
    REMOTE_MODEL_NAME: str = ""

    # DeepSeek 深度解答模型
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = ""
    DEEPSEEK_MODEL_NAME: str = ""

    # 服务间认证（backend → ai）；必填且至少 32 位，干净环境缺失时直接拒绝启动。
    SERVICE_TOKEN: str

    @field_validator("SERVICE_TOKEN")
    @classmethod
    def validate_service_token(cls, value: str) -> str:
        if len(value.strip()) < 32:
            raise ValueError(
                "SERVICE_TOKEN 至少 32 位；请复制 .env.example 并用 "
                "`openssl rand -hex 32` 生成，且与 backend 的 AI_SERVICE_TOKEN 一致"
            )
        return value

    # 知识图谱
    KG_DATA_DIR: str = "data/kg"
    KG_MODEL_API_KEY: str = ""
    KG_MODEL_BASE_URL: str = ""
    KG_MODEL_NAME: str = ""
    KG_PRUNING_ENABLED: bool = True  # 知识图谱后处理剪枝总开关
    CONTENT_GATE_ENABLED: bool = True  # 建图内容相关性门禁（改善项 5）：非学科内容终止构建；LLM 失败安静放行
    KG_EXTRACT_CONCURRENCY: int = 4  # 知识点抽取并发度（改善项 1 顺手收益）：逐 chunk 串行改并发，整本教材建图提速
    CONTENT_GATE_MAX_CHARS: int = 2000  # 门禁送审的文档前缀长度
    KG_MERGE_SUMMARY_ENABLED: bool = True  # 追加合并描述 LLM 融合摘要总开关（失败自动回退纯追加）
    KG_MERGE_SUMMARY_MAX_NODES: int = 8  # 单次合并确认最多做 LLM 融合的节点数，其余回退纯追加

    # 期末急救 · 试卷挂接：语义降级命中的最低置信度，低于此值挂接置空进人工确认
    RESCUE_LINK_MIN_CONFIDENCE: float = 0.5

    # OCR 文档解析
    # 解析后端：pipeline = 本地 CPU 模型（无需独立服务，慢但零显存要求）；
    # vlm-http-client = 外部 VLM 服务（OCR_VLM_URL，需 6GB+ 显存的 vllm）
    # 默认 pipeline，与 .env.example / 部署指南一致（单人本地部署无需 GPU）
    OCR_BACKEND: str = "pipeline"
    EXAM_VISUAL_OCR_ENABLED: bool = False  # 试卷按原页视觉转录，复用已有VIDEO_VL配置；失败不静默降级
    EXAM_NUMERIC_OCR_COMMAND: list[str] = []  # 可选本地Tesseract命令前缀，空=不启用数字交叉核验
    OCR_VLM_URL: str = ""
    OCR_OUTPUT_DIR: str = "data/ocr_output"
    OCR_TASK_RETENTION_SECONDS: int = 86400
    OCR_MAX_CONCURRENT: int = 2
    DOCUMENT_UPLOAD_MAX_MB: int = Field(default=200, ge=1)
    OCR_UPLOAD_MAX_FILES: int = Field(default=5, ge=1)
    OCR_UPLOAD_TOTAL_MB: int = Field(default=500, ge=1)
    OCR_PDF_BATCH_PAGES: int = Field(default=20, ge=1, le=100)

    # Apache AGE
    AGE_HOST: str = ""
    AGE_PORT: int = 5432
    AGE_DB: str = ""
    AGE_USER: str = ""
    AGE_PASSWORD: str = ""
    AGE_GRAPH_NAME: str = ""

    # MCP 联网搜索
    MCP_SEARCH_URL: str = ""
    MCP_SEARCH_TOKEN: str = ""
    MCP_SERVER_URLS: str = ""  # 逗号分隔的 MCP Server URL 列表，自动遍历连接
    MCP_PROXY: str = ""

    # MCP 数据库服务 (FastMCP SSE)
    MCP_DB_URL: str = ""

    # 视频导入（B 站字幕拉取）：完整 Cookie 头（至少 SESSDATA=...；AI 字幕必须登录态，
    # 留空则仅人工字幕视频可用）。惰性读取，改 .env 重启服务生效
    BILIBILI_COOKIE: str = ""
    # yt-dlp 代理（YouTube 等需代理环境的平台；留空走 yt-dlp 默认语义）
    YTDLP_PROXY: str = ""
    # 音频转写兜底模型档（faster-whisper：tiny/base/small...；默认 base，中文效果与速度平衡）
    WHISPER_MODEL_SIZE: str = "base"
    # whisper 模型下载根目录（首次使用自动下载，HF 镜像由 HF_ENDPOINT 控制）
    WHISPER_DOWNLOAD_ROOT: Path = Path("data/models/whisper")

    # 视频理解多模态模型（OpenAI 兼容 VL：如 qwen-vl-plus / glm-4v-flash；deepseek 纯文本不可用）。
    # 三项任一为空 = 视频理解不可用（capabilities 明牌，前端开关禁用），其余功能不受影响
    VIDEO_VL_API_KEY: str = ""
    VIDEO_VL_BASE_URL: str = ""
    VIDEO_VL_MODEL_NAME: str = ""

    # BGE 嵌入模型（2026-10-05 起用轻量版 bge-small-zh-v1.5，512 维；换模型需同步 BGE_M3_DIM）
    BGE_M3_URL: str = ""
    BGE_M3_DIM: int = 512
    BGE_M3_MODEL_NAME: str = "bge-small-zh-v1.5"  # 服务端模型标识（OpenAI 兼容请求体用）

    # BGE-Reranker 重排序模型（本地未部署，RAG 第三阶段自动降级）
    BGE_RERANKER_URL: str = ""
    BGE_RERANKER_MODEL_NAME: str = "bge-reranker-v2-m3"

    # pgvector DSN（留空则从 AGE 配置自动构建）
    PGVECTOR_DSN: str = ""

    # RAG Pipeline 三阶段参数
    RAG_VECTOR_TOP_K: int = 30
    RAG_FUSION_TOP_K: int = 15
    RAG_RERANKER_TOP_K: int = 5
    # 图信号融合增益系数：score = cosine × (1 + α × degree_factor − β × hub_factor)
    # 2026-12-01 27 概念事实卡评估：α=0.3 的度增益把核心证据挤出前列，
    # 默认关闭增益；仍保留参数供其他课程/查询集复评。
    RAG_FUSION_ALPHA: float = 0.0
    # 枢纽惩罚系数：β>0 时降低高度实体的排序优势；默认 0.1 为温和惩罚，
    # 评估中不损失 hit@3/hit@5，只小幅降低 top-5 平均度因子。
    RAG_HUB_PENALTY_ALPHA: float = 0.1
    # 个人相关度系数（个性化方向三 3.2 薄弱加权检索）：
    # 融合分再乘个人因子——薄弱(≤0.8) 1 + α×(1−掌握度) 前移、已掌握(>0.8) 阻尼 0.7 后移；
    # α=0 或无画像/无命中实体时因子恒 1，行为与未加权完全一致（冷启动纪律）
    RAG_PERSONAL_ALPHA: float = 0.3

    def get_mcp_server_urls(self) -> list[str]:
        """返回所有待连接的 MCP Server URL 列表

        从 MCP_SERVER_URLS（逗号分隔）解析。
        """
        if not self.MCP_SERVER_URLS:
            return []
        urls = [u.strip() for u in self.MCP_SERVER_URLS.split(",") if u.strip()]
        # 去重保序
        seen: set[str] = set()
        return [u for u in urls if not (u in seen or seen.add(u))]

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        extra="ignore"
    )

settings = Settings()


def validate_startup_config() -> None:
    """启动自检：服务令牌必须存在且足够长；不在日志中输出令牌。"""
    token = settings.SERVICE_TOKEN.strip()
    if not token:
        raise RuntimeError("SERVICE_TOKEN 不能为空；AI 服务只接受带服务令牌的 backend 请求")
    if len(token) < 32:
        raise RuntimeError("SERVICE_TOKEN 长度必须至少 32 字符")



def get_pgvector_dsn() -> str:
    """返回 pgvector 连接 DSN

    优先使用 PGVECTOR_DSN，否则从 AGE 配置自动构建。
    因为 AGE 和 document_chunks 在同一个 PostgreSQL 实例中。
    """
    if settings.PGVECTOR_DSN:
        return settings.PGVECTOR_DSN
    return (
        f"postgresql://{settings.AGE_USER}:{settings.AGE_PASSWORD}"
        f"@{settings.AGE_HOST}:{settings.AGE_PORT}/{settings.AGE_DB}"
    )
