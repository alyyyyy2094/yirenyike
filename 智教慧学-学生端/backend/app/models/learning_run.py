"""持续学习任务、受控资源和真实执行证据；原学习账本继续由既有服务更新。"""
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func, text
from app.core.database import Base

# SQLite（内存测试库）不支持 BIGINT 主键自增，方言级回退 INTEGER；PostgreSQL 不受影响
_PK_BIGINT = BigInteger().with_variant(Integer, "sqlite")


class LearningCatalog(Base):
    __tablename__ = "learning_catalogs"
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), primary_key=True)
    kg_id = Column(BigInteger, nullable=False)
    node_name = Column(String(128), nullable=False)
    node_uid = Column(String(160), nullable=False)
    revision = Column(Integer, nullable=False, default=1)


class LearningResource(Base):
    __tablename__ = "learning_resources"
    id = Column(String(64), primary_key=True)
    course_id = Column(BigInteger, ForeignKey("learning_catalogs.course_id"), nullable=False, index=True)
    code = Column(String(80), nullable=False)
    title = Column(String(255), nullable=False)
    kind = Column(String(24), nullable=False)
    scope = Column(String(80), nullable=False)
    version = Column(String(80), nullable=False)
    content = Column(JSON, nullable=False)
    modes = Column(JSON, nullable=False)
    tree_shape_id = Column(String(160), nullable=True)
    difficulty = Column(Integer, nullable=True)
    estimated_minutes = Column(Integer, nullable=False)
    reviewed = Column(Boolean, nullable=False, default=False)
    review_source = Column(String(160), nullable=False)
    __table_args__ = (UniqueConstraint("course_id", "code", name="uq_learning_resource_code"),)


class LearningTopic(Base):
    __tablename__ = "learning_topics"
    course_id = Column(BigInteger, ForeignKey("learning_catalogs.course_id"), primary_key=True)
    scope = Column(String(80), primary_key=True)
    kg_id = Column(BigInteger, nullable=False)
    node_name = Column(String(128), nullable=False)
    node_uid = Column(String(160), nullable=False)
    revision = Column(Integer, nullable=False, default=1)


class LearnerCourseState(Base):
    __tablename__ = "learner_course_states"
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), primary_key=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), primary_key=True)
    evidence_version = Column(Integer, nullable=False, default=0)
    snapshot_version = Column(Integer, nullable=False, default=0)
    personalization = Column(Boolean, nullable=False, default=True)


class LearningGoalContract(Base):
    """已确认目标的合同、锚点和只读路线；任务只引用合同和当前锚点。"""

    __tablename__ = "learning_goal_contracts"
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False, index=True)
    goal_id = Column(String(80), nullable=False)
    version = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default="confirmed")
    outcome = Column(Text, nullable=False)
    contract = Column(JSON, nullable=False)
    anchors = Column(JSON, nullable=False)
    route = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("stu_id", "goal_id", "version", name="uq_learning_goal_contract_version"),
        Index("ix_learning_goal_contracts_owner", "stu_id", "course_id", "updated_at"),
    )


class LearningRun(Base):
    __tablename__ = "learning_runs"
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False, index=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id"), nullable=False)
    goal = Column(Text, nullable=False)
    scope = Column(String(80), nullable=False)
    minutes = Column(Integer, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    goal_version = Column(Integer, nullable=False, default=1)
    status = Column(String(32), nullable=False, default="planning")
    phase = Column(String(40), nullable=False, default="planning")
    kg_id = Column(BigInteger, nullable=False)
    node_name = Column(String(128), nullable=False)
    node_uid = Column(String(160), nullable=False)
    goal_contract_id = Column(
        String(64), ForeignKey("learning_goal_contracts.id", ondelete="SET NULL"), nullable=True, index=True,
    )
    goal_anchor_id = Column(String(64), nullable=True)
    planning_requests = Column(Integer, nullable=False, default=0)
    agent_policy = Column(JSON, nullable=True)
    planning_started_at = Column(DateTime, nullable=True)
    planning_input = Column(JSON, nullable=True)
    proposal = Column(JSON, nullable=True)
    call_record = Column(JSON, nullable=True)
    gaps = Column(JSON, nullable=False, default=list)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class LearningActivity(Base):
    __tablename__ = "learning_activities"
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False, index=True)
    run_id = Column(String(64), ForeignKey("learning_runs.id"), nullable=False, index=True)
    position = Column(Integer, nullable=False)
    resource_id = Column(String(64), ForeignKey("learning_resources.id"), nullable=False)
    resource_version = Column(String(80), nullable=False)
    mode = Column(String(32), nullable=False)
    status = Column(String(24), nullable=False, default="pending")
    __table_args__ = (UniqueConstraint("run_id", "position", name="uq_learning_activity_position"),)


class LearningExposure(Base):
    __tablename__ = "learning_exposures"
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), primary_key=True)
    resource_id = Column(String(64), ForeignKey("learning_resources.id"), primary_key=True)
    activity_id = Column(String(64), ForeignKey("learning_activities.id"), nullable=False)
    helped = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())


class LearningPreviewExposure(Base):
    """讨论/自测/回执预览的结构曝光；只保存签名，不保存题面或答案。"""
    __tablename__ = "learning_preview_exposures"
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False, index=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False, index=True)
    source_kind = Column(String(24), nullable=False)
    source_id = Column(String(80), nullable=True)
    section_uid = Column(String(160), nullable=True)
    resource_id = Column(String(64), ForeignKey("learning_resources.id", ondelete="SET NULL"), nullable=True)
    variant_signature = Column(String(200), nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "source_kind IN ('discussion_preview','coaching_preview','self_test_preview','runtime_preview')",
            name="ck_learning_preview_source",
        ),
        UniqueConstraint("stu_id", "course_id", "source_kind", "source_id", "variant_signature",
                         name="uq_learning_preview_exposure"),
        Index("ix_learning_preview_exposures_student", "stu_id", "course_id", "created_at"),
    )


class LearningAttempt(Base):
    __tablename__ = "learning_attempts"
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), nullable=False, index=True)
    run_id = Column(String(64), ForeignKey("learning_runs.id"), nullable=False, index=True)
    activity_id = Column(String(64), ForeignKey("learning_activities.id"), nullable=False, unique=True)
    resource_id = Column(String(64), ForeignKey("learning_resources.id"), nullable=False)
    resource_version = Column(String(80), nullable=False)
    question_id = Column(BigInteger, ForeignKey("questions.question_id"), nullable=True)
    exercise_record_id = Column(BigInteger, ForeignKey("exercise_records.do_id"), nullable=True)
    answer = Column(Text, nullable=True)
    correct = Column(Boolean, nullable=True)
    score = Column(Float, nullable=True)
    assisted = Column(Boolean, nullable=False, default=False)
    status = Column(String(24), nullable=False, default="open")
    effects = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    submitted_at = Column(DateTime, nullable=True)


class LearningCoachingTurn(Base):
    __tablename__ = "learning_coaching_turns"
    attempt_id = Column(String(64), ForeignKey("learning_attempts.id", ondelete="CASCADE"), primary_key=True)
    request_id = Column(String(36), primary_key=True)
    position = Column(Integer, nullable=False)
    message = Column(Text, nullable=False)
    result = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    __table_args__ = (UniqueConstraint("attempt_id", "position", name="uq_learning_coaching_position"),)


class LearningDiscussionTurn(Base):
    __tablename__ = "learning_discussion_turns"
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), primary_key=True)
    request_id = Column(String(36), primary_key=True)
    message = Column(Text, nullable=False)
    result = Column(JSON, nullable=False)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    __table_args__ = (Index("ix_learning_discussion_history", "stu_id", "course_id", "created_at"),)


class LearningWorkspaceContext(Base):
    __tablename__ = "learning_workspace_contexts"
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), primary_key=True)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), primary_key=True)
    goal_session_id = Column(String(64), ForeignKey("learning_goal_sessions.id", ondelete="SET NULL"))
    run_id = Column(String(64), ForeignKey("learning_runs.id", ondelete="SET NULL"))
    attempt_id = Column(String(64), ForeignKey("learning_attempts.id", ondelete="SET NULL"))
    artifacts = Column(JSON, nullable=False, default=list)
    # 教学运行时 P4：跨回合教学状态（目标、约束、证据、假设、策略与预算）。
    teaching_state = Column(JSON, nullable=True)
    teaching_version = Column(Integer, nullable=False, default=0, server_default="0")
    teaching_schema_version = Column(String(80), nullable=True)
    # 教学运行时 P3：课程级会话的事件序号、输入版本与跨进程租约。
    revision = Column(Integer, nullable=False, default=0, server_default="0")
    last_event_seq = Column(Integer, nullable=False, default=0, server_default="0")
    event_floor = Column(Integer, nullable=False, default=0, server_default="0")
    lease_owner = Column(String(80), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())


class LearningCommand(Base):
    __tablename__ = "learning_commands"
    stu_id = Column(BigInteger, ForeignKey("students.stu_id"), primary_key=True)
    request_id = Column(String(100), primary_key=True)
    run_id = Column(String(64), ForeignKey("learning_runs.id"), nullable=False)
    kind = Column(String(100), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    result = Column(JSON, nullable=False, default=dict)


class LearningDiagnosis(Base):
    __tablename__ = 'learning_diagnoses'
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    run_id = Column(String(64), ForeignKey('learning_runs.id'), nullable=False, index=True)
    attempt_id = Column(String(64), ForeignKey('learning_attempts.id'), nullable=False, index=True)
    status = Column(String(24), nullable=False)
    evidence_digest = Column(String(64), nullable=False)
    model_reserved = Column(Boolean, nullable=False, default=False)
    model_input = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    call_record = Column(JSON, nullable=True)
    error_code = Column(String(80), nullable=True)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)


class LearningTutoring(Base):
    __tablename__ = 'learning_tutorings'
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    run_id = Column(String(64), ForeignKey('learning_runs.id'), nullable=False, index=True)
    activity_id = Column(String(64), ForeignKey('learning_activities.id'), nullable=False, index=True)
    attempt_id = Column(String(64), ForeignKey('learning_attempts.id'), nullable=True)
    target_kind = Column(String(24), nullable=False)
    request_kind = Column(String(24), nullable=False)
    student_question = Column(Text, nullable=False)
    answer_permission = Column(String(24), nullable=False)
    evidence_digest = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False)
    model_reserved = Column(Boolean, nullable=False, default=False)
    model_input = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    call_record = Column(JSON, nullable=True)
    error_code = Column(String(80), nullable=True)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    __table_args__ = (CheckConstraint("target_kind IN ('current_activity','submitted_attempt') AND request_kind IN ('hint','explanation') AND (target_kind != 'submitted_attempt' OR (attempt_id IS NOT NULL AND request_kind = 'explanation'))", name='ck_tutoring_target'),)


class LearningAgentCall(Base):
    """仅保存模型调用占用及审计，不是学习结论账本。"""
    __tablename__ = 'learning_agent_calls'
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    run_id = Column(String(64), ForeignKey('learning_runs.id'), nullable=False, index=True)
    role = Column(String(24), nullable=False)
    call_key = Column(String(160), nullable=False)
    source = Column(String(24), nullable=False)
    status = Column(String(24), nullable=False)
    usage = Column(JSON, nullable=True)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint('run_id', 'call_key', name='uq_agent_call_key'),
        CheckConstraint("role IN ('planning','diagnosis','tutoring')", name='ck_agent_call_role'))


class LearningAgentDecision(Base):
    __tablename__ = 'learning_agent_decisions'
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    run_id = Column(String(64), ForeignKey('learning_runs.id'), nullable=False, index=True)
    trigger_key = Column(String(64), nullable=False)
    evidence_ids = Column(JSON, nullable=False)
    task_version = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False)
    diagnosis_id = Column(String(64), ForeignKey('learning_diagnoses.id'), nullable=True)
    proposal = Column(JSON, nullable=True)
    basis_digest = Column(String(64), nullable=True)
    return_activity_id = Column(String(64), nullable=True)
    error_code = Column(String(80), nullable=True)
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    __table_args__ = (UniqueConstraint('run_id', 'trigger_key', name='uq_agent_decision_trigger'),)


class LearningSectionAsk(Base):
    """章节级自由问答/完整辅导：独立预算、幂等请求与模型调用审计。"""
    __tablename__ = 'learning_section_asks'
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    course_id = Column(BigInteger, ForeignKey('courses.course_id'), nullable=False)
    section_uid = Column(String(160), nullable=False, index=True)
    request_id = Column(String(100), nullable=False)
    question = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default='pending')
    mode = Column(String(16), nullable=False, default='ask', server_default='ask')
    intent = Column(String(16), nullable=False, default='question', server_default='question')
    reply_to_id = Column(String(64), nullable=True)
    model_reserved = Column(Boolean, nullable=False, default=False)
    evidence_digest = Column(String(64), nullable=False)
    model_input = Column(JSON, nullable=True)
    result = Column(JSON, nullable=True)
    call_record = Column(JSON, nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)
    __table_args__ = (
        UniqueConstraint('stu_id', 'request_id', name='uq_section_ask_request'),
        CheckConstraint("status IN ('pending','completed','failed','deferred')", name='ck_section_ask_status'),
        CheckConstraint("mode IN ('ask','tutor')", name='ck_section_ask_mode'),
        CheckConstraint("intent IN ('question','errors')", name='ck_section_ask_intent'),
        Index('ix_learning_section_asks_stu_section_created', 'stu_id', 'section_uid', 'created_at'),
    )


class LearningGoalSession(Base):
    """目标澄清会话：原始目标、当前状态与最新理解结果；不写学习账本。"""
    __tablename__ = 'learning_goal_sessions'
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    course_id = Column(BigInteger, ForeignKey('courses.course_id'), nullable=False)
    request_id = Column(String(100), nullable=False)
    original_goal = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default='clarify')
    current_turn = Column(Integer, nullable=False, default=0)
    result = Column(JSON, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint('stu_id', 'request_id', name='uq_goal_session_request'),
        CheckConstraint("status IN ('intent','clarify','reject','failed')", name='ck_goal_session_status'),
    )


class LearningGoalSessionTurn(Base):
    """目标澄清会话的单轮追问/回答与模型审计；失败也保留额度占用。"""
    __tablename__ = 'learning_goal_session_turns'
    id = Column(String(64), primary_key=True)
    session_id = Column(String(64), ForeignKey('learning_goal_sessions.id'), nullable=False, index=True)
    stu_id = Column(BigInteger, ForeignKey('students.stu_id'), nullable=False, index=True)
    request_id = Column(String(100), nullable=False)
    turn_index = Column(Integer, nullable=False)
    question = Column(Text, nullable=False, default='')
    answer = Column(Text, nullable=False, default='')
    status = Column(String(24), nullable=False, default='pending')
    model_reserved = Column(Boolean, nullable=False, default=False)
    result = Column(JSON, nullable=True)
    call_record = Column(JSON, nullable=True)
    error_code = Column(String(80), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    finished_at = Column(DateTime, nullable=True)
    __table_args__ = (
        UniqueConstraint('stu_id', 'request_id', name='uq_goal_turn_request'),
        UniqueConstraint('session_id', 'turn_index', name='uq_goal_turn_index'),
        CheckConstraint("status IN ('pending','completed','failed')", name='ck_goal_turn_status'),
        Index('ix_learning_goal_session_turns_stu_created', 'stu_id', 'created_at'),
    )

class LearningStrategyAttempt(Base):
    """教学策略尝试：记录策略、支架/提示等级、结果和证据引用。

    只用于教学策略归因，不写掌握度、不改变判分和正式账本。
    """
    __tablename__ = "learning_strategy_attempts"
    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    # 迁移 056：记录本次尝试所属正式任务；历史行留空，删除任务时只清理能精确归属的行。
    run_id = Column(String(64), nullable=True, index=True)
    anchor_id = Column(String(64), nullable=True)
    section_uid = Column(String(160), nullable=True)
    strategy = Column(String(40), nullable=False)
    scaffold_level = Column(Integer, nullable=False, default=0, server_default="0")
    hint_rung = Column(Integer, nullable=False, default=0, server_default="0")
    outcome = Column(String(40), nullable=False, default="", server_default="")
    evidence_ref = Column(String(160), nullable=False, default="", server_default="")
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    __table_args__ = (
        CheckConstraint("scaffold_level >= 0 AND scaffold_level <= 5", name="ck_strategy_attempt_scaffold"),
        CheckConstraint("hint_rung >= 0 AND hint_rung <= 5", name="ck_strategy_attempt_rung"),
        Index("ix_learning_strategy_attempts_owner", "stu_id", "course_id", "created_at"),
        Index("ix_learning_strategy_attempts_anchor", "stu_id", "anchor_id", "created_at"),
    )


class LearningWeaknessContest(Base):
    """学生对弱点画像的异议；只记录争议并安排核验，不直接改证据。"""
    __tablename__ = "learning_weakness_contests"
    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    weakness_id = Column(String(80), nullable=False)
    section_uid = Column(String(160), nullable=True)
    claim = Column(Text, nullable=False, default="", server_default="")
    reason = Column(Text, nullable=False, default="", server_default="")
    status = Column(String(20), nullable=False, default="open", server_default="open")
    resolution = Column(String(40), nullable=False, default="", server_default="")
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint("status IN ('open','verified','upheld','rejected')", name="ck_weakness_contest_status"),
        Index("ix_learning_weakness_contests_owner", "stu_id", "course_id", "created_at"),
        Index("ix_learning_weakness_contests_weakness", "stu_id", "weakness_id"),
    )


class LearningMemoryNode(Base):
    """Trace Memory 生命周期节点：证据/事实/抽象，支持失效、替代和删除。

    只存需要跨会话保留和纠正的记忆节点；会话摘要仍由回合派生。
    检查点粒度使用 section_uid + method + detail_key；node_uid 只做图谱展示关联。
    """
    __tablename__ = "learning_memory_nodes"
    id = Column(String(64), primary_key=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    node_type = Column(String(16), nullable=False)
    claim = Column(Text, nullable=False)
    source_ref = Column(String(160), nullable=False, default="", server_default="")
    confidence = Column(String(16), nullable=False, default="low", server_default="low")
    anchor_level = Column(String(16), nullable=False, default="course", server_default="course")
    section_uid = Column(String(160), nullable=True)
    method = Column(String(40), nullable=True)
    detail_key = Column(String(120), nullable=True)
    node_uid = Column(String(160), nullable=True)
    evidence_refs = Column(JSON, nullable=True)
    valid_from = Column(DateTime, nullable=True)
    valid_to = Column(DateTime, nullable=True)
    status = Column(String(16), nullable=False, default="active", server_default="active")
    supersedes_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    updated_at = Column(DateTime, nullable=False, server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint("node_type IN ('evidence','fact','abstract')", name="ck_memory_node_type"),
        CheckConstraint("status IN ('active','superseded','deleted')", name="ck_memory_node_status"),
        CheckConstraint("confidence IN ('low','medium','high')", name="ck_memory_node_confidence"),
        CheckConstraint(
            "anchor_level IN ('course','section','method','checkpoint','micro_topic','node')",
            name="ck_memory_anchor_level",
        ),
        Index("ix_learning_memory_nodes_owner", "stu_id", "course_id", "updated_at"),
        Index("ix_learning_memory_nodes_anchor", "stu_id", "course_id", "section_uid", "method", "detail_key"),
        Index("ix_learning_memory_nodes_node", "stu_id", "course_id", "node_uid"),
        Index(
            "uq_learning_memory_nodes_active_claim",
            "stu_id", "course_id", "section_uid", "method", "detail_key", "node_type",
            unique=True,
            postgresql_where=text(
                "status = 'active' AND node_type IN ('fact','abstract') "
                "AND section_uid IS NOT NULL AND method IS NOT NULL AND detail_key IS NOT NULL"
            ),
            sqlite_where=text(
                "status = 'active' AND node_type IN ('fact','abstract') "
                "AND section_uid IS NOT NULL AND method IS NOT NULL AND detail_key IS NOT NULL"
            ),
        ),
    )

class LearningReflection(Base):
    """SRL 反思记录：任务前/中/后由学生主动写，系统给确定性反馈。

    只用于教学策略回流，不写掌握度、不改变判分和正式账本。
    """
    __tablename__ = "learning_reflections"
    id = Column(_PK_BIGINT, primary_key=True, autoincrement=True)
    stu_id = Column(BigInteger, ForeignKey("students.stu_id", ondelete="CASCADE"), nullable=False)
    course_id = Column(BigInteger, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    run_id = Column(String(64), nullable=True)
    section_uid = Column(String(160), nullable=True)
    phase = Column(String(16), nullable=False)
    prompt = Column(Text, nullable=False, default="", server_default="")
    response = Column(Text, nullable=False)
    feedback = Column(JSON, nullable=False, default=dict)
    self_rating = Column(Integer, nullable=True)
    created_at = Column(DateTime, nullable=False, server_default=func.now())
    __table_args__ = (
        CheckConstraint("phase IN ('before','during','after')", name="ck_reflection_phase"),
        CheckConstraint("self_rating IS NULL OR (self_rating >= 1 AND self_rating <= 5)",
                        name="ck_reflection_self_rating"),
        Index("ix_learning_reflections_owner", "stu_id", "course_id", "created_at"),
        Index("ix_learning_reflections_run", "stu_id", "run_id", "created_at"),
    )
