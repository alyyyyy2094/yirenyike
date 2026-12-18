"""ORM 模型包 — 导入所有模型以注册到 Base.metadata"""

# 已有模型
from app.models.kg_graph import KgGraph  # noqa: F401
from app.models.user import Student  # noqa: F401

# 新增模型
from app.models.course import Course  # noqa: F401
from app.models.question import Question  # noqa: F401
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery  # noqa: F401
from app.models.exercise_record import ExerciseRecord  # noqa: F401
from app.models.stuck_point import StuckPoint  # noqa: F401
from app.models.source_document import SourceDocument  # noqa: F401
from app.models.personal_attachment import PersonalKgAttachment  # noqa: F401
from app.models.exam import ExamPaper, ExamQuestion  # noqa: F401
from app.models.consolidation import (
    ReviewGradeLog,
    ReviewItem,
    StuckPoint,
    UserPreference,
)  # noqa: F401
from app.models.daily import DailyProfile, DailyQuestion  # noqa: F401
from app.models.video_note import VideoNote  # noqa: F401
from app.models.study_time import StudyTimeLog  # noqa: F401
from app.models.learning_process_event import LearningProcessEvent  # noqa: F401
from app.models.ability_mastery import StudentAbilityMastery  # noqa: F401
from app.models.account_task import AccountTask  # noqa: F401
from app.models.mistake_pattern import MistakePattern  # noqa: F401
from app.models.learning_run import (LearningAgentCall, LearningAgentDecision, LearningTutoring, LearningDiagnosis, LearningTopic, LearningCatalog, LearningResource, LearnerCourseState, LearningGoalContract, LearningRun,
                                     LearningActivity, LearningExposure, LearningAttempt, LearningCommand,
                                     LearningSectionAsk, LearningGoalSession, LearningGoalSessionTurn,
                                     LearningReflection, LearningStrategyAttempt, LearningWeaknessContest,
                                     LearningMemoryNode)  # noqa: F401
from app.models.study_plan import LearningStudyPlan, LearningStudyPlanStep  # noqa: F401
from app.models.learning_route_verification import LearningRouteVerification  # noqa: F401
from app.models.learning_receipt import LearningReceipt, LearningReviewExposure  # noqa: F401
from app.models.teaching_runtime import (  # noqa: F401
    LearningEvent,
    LearningExecution,
    LearningExpertCall,
    LearningTurn,
    LearningTurnEffect,
)
