"""应用配置 — 从环境变量加载"""

import json
from pathlib import Path
from typing import Annotated, Literal

# 支持从环境变量或.env文件读取字符串形式的DEBUG配置，兼容多种常用真假标识格式并自动转换为布尔值
from pydantic import field_validator, Field, SecretStr
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# 项目根目录（本文件位于 backend/app/core/，向上三级到根目录）
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent


class Settings(BaseSettings):
    # 应用
    APP_NAME: str = "一人一课 Backend"
    DEBUG: bool = False
    DOCUMENT_UPLOAD_MAX_MB: int = Field(default=200, ge=1)
    OCR_UPLOAD_MAX_FILES: int = Field(default=5, ge=1)
    OCR_UPLOAD_TOTAL_MB: int = Field(default=500, ge=1)
    OCR_PDF_BATCH_PAGES: int = Field(default=20, ge=1, le=100)

    # 掌握度（P2 时间衰减；经验参数，可调）
    MASTERY_DECAY_HALF_LIFE_DAYS: float = Field(default=30.0, gt=0)
    MASTERY_DECAY_FLOOR: float = Field(default=1.5, ge=0, le=5)

    # 数据库
    DATABASE_URL: str = "postgresql+asyncpg://chuma:chuma@localhost:5432/chuma"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    # 原卷需长期对照时指定持久目录；空值兼容既有临时上传目录。
    EXAM_UPLOAD_DIR: str = ""

    # JWT
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 小时

    # AI 服务
    AI_SERVICE_URL: str
    AI_SERVICE_TOKEN: str  # 必须与 ai/app/config.py 中的 SERVICE_TOKEN 一致
    PLANNING_AGENT_URL: str = "http://127.0.0.1:8081"
    # 与 Agent 的 PLANNING_SIGNING_SECRET 一致；留空时只发送服务令牌。
    PLANNING_AGENT_SIGNING_SECRET: SecretStr = SecretStr("")
    # 必须大于 Agent 内部模型超时（默认 30 秒），否则后端会先放弃并重试。
    PLANNING_AGENT_TIMEOUT_SECONDS: int = Field(default=45, ge=5, le=180)
    PLANNING_AGENT_CONNECT_TIMEOUT_SECONDS: float = Field(default=5.0, ge=0.5, le=30)

    # 兼容历史配置与任务快照；2026-11-18 起不再据此限制学习交互次数。
    LEARNING_AGENT_TOTAL_LIMIT: int = Field(default=24, ge=1, le=200)
    LEARNING_AGENT_DAILY_MODEL_LIMIT: int = Field(default=0, ge=0, le=10000)
    LEARNING_AGENT_PLANNING_LIMIT: int = Field(default=4, ge=1, le=50)
    LEARNING_AGENT_DIAGNOSIS_LIMIT: int = Field(default=4, ge=1, le=50)
    LEARNING_AGENT_TUTORING_LIMIT: int = Field(default=16, ge=1, le=100)
    LEARNING_AGENT_DIAGNOSIS_ATTEMPT_LIMIT: int = Field(default=2, ge=1, le=20)
    LEARNING_AGENT_TUTORING_ACTIVITY_LIMIT: int = Field(default=6, ge=1, le=30)
    SECTION_ASK_DAILY_LIMIT: int = Field(default=12, ge=1, le=100)
    SECTION_ASK_SECTION_LIMIT: int = Field(default=6, ge=1, le=50)
    GOAL_SESSION_TURN_LIMIT: int = Field(default=6, ge=1, le=20)
    GOAL_SESSION_DAILY_TURN_LIMIT: int = Field(default=12, ge=1, le=100)
    GOAL_CAPABILITY_MODE: Literal["off", "pilot", "course"] = "course"

    # 教学运行时 P3：持久只读骨架。worker 随 API 启动；多实例靠数据库租约互斥。
    TEACHING_RUNTIME_WORKER_ENABLED: bool = True
    TEACHING_RUNTIME_WORKER_INTERVAL_SECONDS: float = Field(default=1.0, ge=0.2, le=30)
    TEACHING_RUNTIME_LEASE_SECONDS: float = Field(default=30.0, ge=5, le=600)
    TEACHING_RUNTIME_EVENT_RETENTION_DAYS: int = Field(default=30, ge=1, le=3650)
    TEACHING_RUNTIME_TURN_RETENTION_DAYS: int = Field(default=7, ge=1, le=3650)
    TEACHING_RUNTIME_SNAPSHOT_MAX_BYTES: int = Field(default=65536, ge=4096, le=1048576)
    TEACHING_RUNTIME_FOLLOW_TIMEOUT_SECONDS: int = Field(default=90, ge=5, le=600)
    # P3 默认关闭自由文本模型步；只读显式动作不依赖模型。P4 再打开教学策略。
    TEACHING_RUNTIME_MODEL_STEP_ENABLED: bool = False
    # P4：协调者、教学状态与按需专家。总开关关闭时回到 P3 只读回执。
    TEACHING_RUNTIME_TEACHING_ENABLED: bool = False
    # 全课程带练默认用固定题，影子和主动选题仅在原双专题记录或对照。
    TEACHING_RUNTIME_CHECKPOINT_PILOT: Literal["off", "fixed", "shadow", "active"] = "fixed"
    TEACHING_RUNTIME_COORDINATOR_MODEL_CALLS: int = Field(default=3, ge=1, le=8)
    TEACHING_RUNTIME_EXPERT_CALLS: int = Field(default=1, ge=0, le=3)
    TEACHING_RUNTIME_TOOL_CALLS: int = Field(default=4, ge=0, le=10)
    TEACHING_RUNTIME_STEP_LIMIT: int = Field(default=5, ge=1, le=12)
    TEACHING_RUNTIME_TURN_TIMEOUT_SECONDS: int = Field(default=45, ge=5, le=300)
    # 协调者/专家超时必须大于 Agent 模型超时（默认 30 秒），避免提前断开后重复计费。
    TEACHING_RUNTIME_COORDINATOR_TIMEOUT_SECONDS: int = Field(default=40, ge=5, le=180)
    TEACHING_RUNTIME_EXPERT_TIMEOUT_SECONDS: int = Field(default=40, ge=5, le=180)
    TEACHING_RUNTIME_TOOL_TIMEOUT_SECONDS: int = Field(default=20, ge=2, le=120)
    # 协调者上下文预算（估算 token）；超限时按字段优先级裁剪，不阻断教学。
    TEACHING_RUNTIME_CONTEXT_TOKENS: int = Field(default=12000, ge=2000, le=60000)
    TEACHING_RUNTIME_TEACHING_STATE_MAX_BYTES: int = Field(default=65536, ge=4096, le=1048576)
    # Capability 层：显式能力/LLM 路由/等待选项；关闭时全部回落 tutor。
    TEACHING_RUNTIME_CAPABILITIES_ENABLED: bool = True
    TEACHING_RUNTIME_ONLINE_SEARCH_ENABLED: bool = True
    TEACHING_RUNTIME_BRAVE_SEARCH_KEY: SecretStr = SecretStr("")
    # P5：显式正式命令适配；默认关闭，关闭时 formal 命令返回 WRITE_NOT_ENABLED。
    TEACHING_RUNTIME_FORMAL_COMMANDS_ENABLED: bool = False
    # 仅测试/单请求验证使用：接收后同步执行，不创建后台任务。
    TEACHING_RUNTIME_INLINE_RUN: bool = False
    # P8：按会话稳定分桶灰度。100 表示全部使用最高已启用版本，0 表示全部回退 P3。
    TEACHING_RUNTIME_CANARY_PERCENT: int = Field(default=100, ge=0, le=100)
    TEACHING_RUNTIME_CANARY_SALT: str = "teaching-runtime-p8"
    # P8：排空期间只拒绝新回合/等待恢复，不中断已受理执行与后台恢复。
    TEACHING_RUNTIME_DRAIN_ENABLED: bool = False

    # Apache AGE（知识图谱图数据库）
    AGE_HOST: str
    AGE_PORT: int
    AGE_DB: str
    AGE_USER: str
    AGE_PASSWORD: str
    AGE_GRAPH_NAME: str

    # 服务间认证（兼容 ai/ 的 SERVICE_TOKEN 字段名）
    SERVICE_TOKEN: str

    # CORS
    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:5173", "http://localhost:80"]

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug_flag(cls, value):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "debug", "dev", "development"}:
                return True
            if normalized in {"0", "false", "no", "off", "release", "prod", "production"}:
                return False
        return value

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        """兼容 .env 的逗号列表与 JSON 列表，避免部署时因格式不同启动失败。"""
        if not isinstance(value, str):
            return value
        text = value.strip()
        if not text:
            return []
        if text.startswith("["):
            return json.loads(text)
        return [item.strip() for item in text.split(",") if item.strip()]

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        extra="ignore"
    )


settings = Settings()


def jwt_secret_is_secure() -> bool:
    """JWT 密钥是否可用于签名/委托；默认占位值永远拒绝。"""
    value = settings.JWT_SECRET_KEY.strip()
    return value != "change-me-in-production" and len(value) >= 32


def _service_token_is_secure(value: str) -> bool:
    return len(value.strip()) >= 32 and "change-me" not in value.casefold()


def validate_startup_config() -> None:
    """启动自检：只校验跨服务一致性，不连接数据库，不打印密钥。"""
    if not settings.AI_SERVICE_TOKEN.strip():
        raise RuntimeError("AI_SERVICE_TOKEN 不能为空；它必须与 ai/.env 的 SERVICE_TOKEN 一致")
    if not settings.SERVICE_TOKEN.strip():
        raise RuntimeError("SERVICE_TOKEN 不能为空；backend 与 ai 必须使用同一个服务令牌")
    if settings.AI_SERVICE_TOKEN != settings.SERVICE_TOKEN:
        raise RuntimeError("AI_SERVICE_TOKEN 与 SERVICE_TOKEN 必须一致，否则 backend→ai 网关会全部 403")
    if not settings.CORS_ORIGINS:
        raise RuntimeError("CORS_ORIGINS 不能为空；本地默认 http://localhost:8008")
    if settings.JWT_SECRET_KEY.strip() == "change-me-in-production":
        raise RuntimeError("JWT_SECRET_KEY 不能使用默认占位值，请设置至少 32 字符的随机密钥")
    if not settings.DEBUG:
        if len(settings.JWT_SECRET_KEY.strip()) < 32:
            raise RuntimeError("生产环境 JWT_SECRET_KEY 长度必须至少 32 字符")
        if not _service_token_is_secure(settings.AI_SERVICE_TOKEN) \
                or not _service_token_is_secure(settings.SERVICE_TOKEN):
            raise RuntimeError("生产环境 AI_SERVICE_TOKEN/SERVICE_TOKEN 长度必须至少 32 字符，且不能使用占位值")
