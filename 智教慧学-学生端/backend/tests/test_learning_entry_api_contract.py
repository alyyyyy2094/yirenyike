"""目录、来源与目标合同读端点的 OpenAPI 契约；只读 schema，不连接数据库。"""
from app.main import app


def _schema(path: str, method: str = "get") -> dict:
    return app.openapi()["paths"][path][method]["responses"]["200"]["content"]["application/json"]["schema"]


def _ref(schema: dict) -> str:
    return schema["$ref"].rsplit("/", 1)[-1]


def test_entry_read_endpoints_declare_response_models():
    catalogs = _schema("/api/learning/catalogs")
    assert catalogs["type"] == "array"
    assert _ref(catalogs["items"]) == "LearningCatalogRead"
    assert _ref(_schema("/api/learning/catalogs/{course_id}/readiness")) == "LearningCatalogReadiness"
    for path in (
        "/api/learning/sources/stuck-points/{source_id}",
        "/api/learning/sources/skill-tree",
        "/api/learning/sources/review-items/{item_id}",
        "/api/learning/sources/operation-records/{record_id}",
    ):
        assert _ref(_schema(path)) == "LearningSourceDraft", path
    assert _ref(_schema("/api/learning/goals/sessions/{session_id}")) == "GoalSession"
    assert _ref(_schema("/api/learning/goals/sessions/{session_id}/route")) == "ConfirmedGoalRoute"
    assert _ref(_schema("/api/learning/goals/contracts/current")) == "LearningGoalContractRead"
    assert _ref(_schema("/api/learning/goals/contracts/{goal_id}")) == "LearningGoalContractRead"
    assert _ref(_schema("/api/learning/goals/resolve", "post")) == "GoalResolutionRead"
    assert _ref(_schema("/api/learning/goals/understand", "post")) == "GoalUnderstanding"
    assert _ref(_schema("/api/learning/goals/contracts/{goal_id}/route-proposal", "post")) == "GoalRoute"
    assert _ref(_schema("/api/learning/targets/resolve", "post")) == "TargetResolution"


def test_review_and_diagnosis_endpoints_declare_response_models():
    assert _ref(_schema("/api/learning/runs/{run_id}/workspace-coaching")) == "CoachingTurnList"
    diagnoses = _schema("/api/learning/attempts/{attempt_id}/diagnosis")
    assert diagnoses["type"] == "array"
    assert _ref(diagnoses["items"]) == "LearningRunDiagnosis"
    assert _ref(_schema("/api/learning/activities/{activity_id}/review")) == "ActivityReviewRead"
    assert _ref(_schema("/api/learning/sections/tutor")) == "SectionTutoringHistory"
    assert _ref(_schema("/api/learning/examples/resolve", "post")) == "ResolveDrawingResult"
    assert _ref(_schema("/api/learning/attempts/{attempt_id}/explain", "post")) == "AttemptExplanationRead"


def test_memory_evidence_and_progress_endpoints_declare_response_models():
    assert _ref(_schema("/api/learning/evidence/snapshot")) == "EvidenceSnapshot"
    assert _ref(_schema("/api/learning/memory-anchors")) == "MemoryAnchorRegistry"
    assert _ref(_schema("/api/learning/memory-coverage")) == "MemoryCoverage"
    assert _ref(_schema("/api/learning/memory-nodes")) == "MemoryNodeList"
    assert _ref(_schema("/api/learning/mastery/evidence")) == "MasteryEvidence"
    assert _ref(_schema("/api/learning/progress")) == "LearningProgress"
    dashboard = _schema("/api/learning/dashboard-progress")
    assert dashboard["type"] == "object"
    assert dashboard["additionalProperties"]["type"] == "number"


def test_memory_and_strategy_read_endpoints_declare_response_models():
    assert _ref(_schema("/api/learning/learning-memory")) == "LearningMemoryRead"
    assert _ref(_schema("/api/learning/strategy-attempts")) == "StrategyAttemptList"
    assert _ref(_schema("/api/learning/strategy-attribution")) == "StrategyAttribution"
    assert _ref(_schema("/api/learning/strategy-attribution/long-term")) == "StrategyLongTermAttribution"
    assert _ref(_schema("/api/learning/workspace/runtime/teaching-state")) == "RuntimeTeachingState"


def test_method_and_catalog_read_endpoints_declare_response_models():
    assert _ref(_schema("/api/learning/methods")) == "MethodList"
    assert _ref(_schema("/api/learning/methods/{method}")) == "MethodDetail"
    assert _ref(_schema("/api/learning/evaluation-methods")) == "EvaluationCatalog"
    assert _ref(_schema("/api/learning/micro-topics")) == "MicroTopicCatalog"
    assert _ref(_schema("/api/learning/evidence/diagnostic-topics")) == "DiagnosticTopicList"


def test_example_review_and_receipt_read_endpoints_declare_response_models():
    assert _ref(_schema("/api/learning/examples")) == "ExampleList"
    assert _ref(_schema("/api/learning/examples/random")) == "ExampleDetail"
    assert _ref(_schema("/api/learning/examples/{example_id}")) == "ExampleDetail"
    assert _ref(_schema("/api/review/{item_id}/study")) == "ReviewStudyRead"
    assert _ref(_schema("/api/learning/receipts/{request_id}")) == "LearningReceiptRead"


def test_remaining_read_endpoints_declare_response_models():
    expected = {
        "/api/auth/me": "CurrentUser",
        "/api/daily/today": "DailyToday",
        "/api/knowledge/graphs/{graph_id}/stats": "GraphStats",
        "/api/internal/learning-memory/maintenance/status": "DynamicJSON",
        "/api/ocr/limits": "OcrLimits",
        "/api/ocr/tasks/{task_id}": "DynamicJSON",
        "/api/kg/build/status/{task_id}": "DynamicJSON",
        "/api/kg/build/quality/{kg_graph_id}": "KgBuildQuality",
        "/api/kg/build/result/{task_id}": "DynamicJSON",
        "/api/kg/merge/preview/{task_id}": "DynamicJSON",
        "/api/materials": "MaterialList",
        "/api/materials/{material_id}": "MaterialDetail",
        "/api/exam/papers/status/{task_id}": "DynamicJSON",
        "/api/video/capabilities": "DynamicJSON",
        "/api/video/notes": "VideoNoteList",
        "/api/video/notes/status/{task_id}": "VideoNoteSummary",
        "/api/practice/coverage": "PracticeCoverage",
        "/api/practice/questions/{question_id}/calibration": "PracticeQuestionCalibration",
        "/api/practice/calibration": "PracticeCalibration",
        "/api/practice/next-question": "PracticeNextQuestion",
        "/api/practice/question-status": "PracticeQuestionStatus",
        "/api/practice/dashboard/new-question": "PracticeDashboardQuestion",
        "/api/practice/dashboard/record-question": "PracticeDashboardQuestion",
        "/api/learning/assistant/turns/{request_id}": "DynamicJSON",
        "/api/learning/mastery/hierarchy": "DynamicJSON",
    }
    for path, name in expected.items():
        assert _ref(_schema(path)) == name, path
    grouped = _schema("/api/practice/wrong-records/grouped")
    assert grouped["type"] == "object"
    assert _ref(grouped["additionalProperties"]) == "PracticeWrongGroup"


def test_entry_schemas_keep_expected_fields():
    schemas = app.openapi()["components"]["schemas"]
    assert {"source", "course_id", "scope", "node_name", "goal"} <= set(
        schemas["LearningSourceDraft"]["properties"])
    assert {"course_id", "catalog_version", "scope_label", "completion_policy"} <= set(
        schemas["LearningCatalogRead"]["properties"])
    assert {"id", "goal_id", "version", "contract", "anchors", "route"} <= set(
        schemas["LearningGoalContractRead"]["properties"])
