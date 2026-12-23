"""应用配置 — 从环境变量加载"""

import logging
from pathlib import Path
from typing import Annotated, Literal

# 支持从环境变量或.env文件读取字符串形式的DEBUG配置，兼容多种常用真假标识格式并自动转换为布尔值
from pydantic import field_validator, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# 项目根目录（本文件位于 backend/app/core/，向上三级到根目录）
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent

logger = logging.getLogger(__name__)

MIN_SECRET_LENGTH = 32
WEAK_SECRET_VALUES = {
    "",
    "change-me-in-production",
    "changeme",
    "secret",
    "password",
    "dev",
    "test",
}
WEAK_SECRET_PREFIXES = ("change-me", "dev-only-", "replace-with-")


def is_strong_secret(value: str | None, min_length: int = MIN_SECRET_LENGTH) -> bool:
    """生产密钥最低要求：非空、足够长、不是公开示例占位。"""
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    if len(normalized) < min_length:
        return False
    if normalized in WEAK_SECRET_VALUES:
        return False
    return not normalized.startswith(WEAK_SECRET_PREFIXES)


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

    # 学习地基：默认开启；关闭只停新过程记录/有效时间/能力/错误规则运行时写入。
    LEARNING_FOUNDATION_ENABLED: bool = True
    LEARNING_PROCESS_IDLE_SECONDS: int = Field(default=60, ge=1, le=600)
    LEARNING_EFFECTIVE_TIME_CAP_SECONDS: int = Field(default=600, ge=1, le=3600)

    # 数据库
    DATABASE_URL: str = "postgresql+asyncpg://chuma:chuma@localhost:5432/chuma"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # AgentArts 竞赛学生网页：默认关闭，仅比赛演示环境显式开启。
    # API Key 只能放服务端环境变量，禁止下发浏览器或写入仓库。
    AGENTARTS_DEMO_ENABLED: bool = False
    AGENTARTS_WORKSPACE_INVOKE_URL: str = ""
    AGENTARTS_WORKSPACE_API_KEY: SecretStr = SecretStr("")
    AGENTARTS_WORKSPACE_RUNTIME: bool = False
    AGENTARTS_WORKSPACE_SESSION_PREFIX: str = Field(
        default="workspace-exec1-u", pattern=r"^[A-Za-z0-9-]{1,32}$",
    )
    AGENTARTS_TIMEOUT_SECONDS: float = Field(default=120.0, ge=5, le=300)

    # 图快照：按 KgGraph 版本缓存 AI 全量图，普通学情读取不再每次拉全图。
    GRAPH_SNAPSHOT_CACHE_ENABLED: bool = True
    GRAPH_SNAPSHOT_TTL_SECONDS: int = Field(default=900, ge=1, le=86400)
    GRAPH_SNAPSHOT_STALE_SECONDS: int = Field(default=604800, ge=60, le=2592000)
    GRAPH_SNAPSHOT_TIMEOUT_SECONDS: float = Field(default=2.0, gt=0, le=30)

    # 原卷需长期对照时指定持久目录；空值兼容既有临时上传目录。
    EXAM_UPLOAD_DIR: str = ""

    # 写入口幂等：生产默认要求 Idempotency-Key；过渡期可显式放开旧客户端。
    ALLOW_LEGACY_WRITE_WITHOUT_RECEIPT: bool = False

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
    # 先修诊断：off=关闭；shadow=只计算记录不展示；on=展示并允许建议前置检查。
    # 2026-12-18 PR2 试点验收通过后默认打开；设置 off 可一键回退。
    TEACHING_RUNTIME_PREREQUISITE_DIAGNOSIS: Literal["off", "shadow", "on"] = "on"
    # 开放式互动图示：仅在 on 时生成展示；shadow 只记录；默认关闭。
    TEACHING_RUNTIME_GENERATED_VISUALS: Literal["off", "shadow", "on"] = "off"
    # W14 实验路由：a=当前多阶段默认；b/c 仅显式实验接线使用，默认不切换。
    VISUAL_EXPERIMENT_ROUTE: Literal["a", "b", "c"] = "a"
    TEACHING_RUNTIME_GENERATED_VISUAL_AUTO_ENABLED: bool = True
    TEACHING_RUNTIME_GENERATED_VISUAL_MAX_HTML_BYTES: int = Field(default=24576, ge=1024, le=65536)
    TEACHING_RUNTIME_GENERATED_VISUAL_MAX_PER_TURN: int = Field(default=2, ge=0, le=10)
    TEACHING_RUNTIME_GENERATED_VISUAL_MAX_AUTO_PER_ANSWER: int = Field(default=1, ge=0, le=5)
    TEACHING_RUNTIME_GENERATED_VISUAL_TIMEOUT_SECONDS: float = Field(default=60, ge=5, le=300)
    TEACHING_RUNTIME_GENERATED_VISUAL_TOTAL_TIMEOUT_SECONDS: float = Field(default=120, ge=5, le=600)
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
    TEACHING_RUNTIME_CONTEXT_ENRICHMENT_ENABLED: bool = True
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

    # Apache AGE 连接由 ai 服务独占（ai/app/config.py 与 ai/app/db/dsn.py），
    # backend 只经 HTTP 网关访问，不再声明 AGE_* 字段。

    # 服务间认证（兼容 ai/ 的 SERVICE_TOKEN 字段名）
    SERVICE_TOKEN: str

    # CORS：支持 JSON 数组或逗号分隔（NoDecode 阻止 pydantic-settings 先按 JSON 解码）
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:8008",
        "http://127.0.0.1:8008",
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                import json
                return json.loads(raw)
            return [item.strip() for item in raw.split(",") if item.strip()]
        return value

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

    @model_validator(mode="after")
    def validate_security_defaults(self):
        """启动自检：生产环境拒绝空/短/公开占位密钥；DEBUG 仅允许占位并告警。"""
        if not self.AI_SERVICE_URL.strip():
            raise ValueError("AI_SERVICE_URL 不能为空")
        secret_fields = ("JWT_SECRET_KEY", "AI_SERVICE_TOKEN", "SERVICE_TOKEN")
        empty = [name for name in secret_fields if not getattr(self, name).strip()]
        if empty:
            raise ValueError(
                f"{', '.join(empty)} 不能为空；请复制 .env.example 并替换为随机密钥"
            )
        weak = self.weak_secret_fields()
        if not self.DEBUG and weak:
            raise ValueError(
                f"{', '.join(weak)} 仍是开发占位或长度不足 {MIN_SECRET_LENGTH} 位；"
                "生产环境请用 `openssl rand -hex 32` 重新生成，"
                "本地开发可显式设置 DEBUG=true"
            )
        for name in weak:
            logger.warning(
                "%s 仍为开发占位或长度不足；DEBUG=true 仅限本机开发，"
                "生产环境会拒绝启动", name,
            )
        return self

    def weak_secret_fields(self) -> list[str]:
        return [
            name for name in ("JWT_SECRET_KEY", "AI_SERVICE_TOKEN", "SERVICE_TOKEN")
            if not is_strong_secret(getattr(self, name))
        ]

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        extra="ignore"
    )

settings = Settings()
