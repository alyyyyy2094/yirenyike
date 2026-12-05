"""Practice Pydantic 请求/响应模型"""
from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel
from app.schemas.learning_receipt import WriteReceiptOut


class QuestionCreate(BaseModel):
    question_description: str
    question_answer: str
    question_options: Optional[Any] = None
    option_misconceptions: Optional[Any] = None
    question_type: str
    question_difficulty: int
    question_explanation: Optional[str] = None
    course_id: int
    kg_node_name: Optional[str] = None
    # 稳定节点 UID（来自图谱节点查询接口的 n.uid），与 kg_node_name 双写
    kg_node_uid: Optional[str] = None


class QuestionResponse(BaseModel):
    question_id: int
    kg_id: Optional[int] = None
    question_description: str
    question_answer: str
    question_options: Optional[Any] = None
    option_misconceptions: Optional[Any] = None
    question_type: str
    question_difficulty: int
    question_explanation: Optional[str] = None
    course_id: int
    kg_node_name: Optional[str] = None
    kg_node_uid: Optional[str] = None
    # 期末急救 M3：来源试卷（exam_papers.id）；NULL=常规题库题（分类题库的来源筛选用）
    source_paper_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    class Config:
        from_attributes = True


class ExerciseRecordCreate(BaseModel):
    question_id: int
    course_id: int
    kg_node_name: Optional[str] = None
    question_type: str
    question_difficulty: int
    do_stu_answer: str
    # P3 过程信号：本题作答时用过的最高提示级别 / 是否看过讲解；仅标注不进 kg_degree
    hint_level: Optional[int] = None
    used_lecture: Optional[bool] = None


class ExerciseRecordResponse(BaseModel):
    do_id: int
    question_id: int
    stu_id: int
    kg_id: Optional[int] = None
    course_id: Optional[int] = None
    kg_node_name: Optional[str] = None
    kg_node_uid: Optional[str] = None
    question_type: Optional[str] = None
    question_difficulty: Optional[int] = None
    do_stu_answer: str
    do_score: Optional[float] = None
    do_isTrue: Optional[bool] = None
    iserror_firstly: Optional[bool] = None
    assisted: Optional[bool] = None
    # 错答时按所选干扰项返回误区假设；不给答案、不改判分。
    misconception: Optional[str] = None
    misconception_id: Optional[str] = None
    created_at: datetime
    class Config:
        from_attributes = True


class ExerciseSubmissionResponse(ExerciseRecordResponse):
    receipt: WriteReceiptOut | None = None


class ExerciseRecordListResponse(BaseModel):
    """做题记录列表响应（含题目题干和学科名称）"""
    do_id: int
    question_id: int
    question_description: str
    course_name: Optional[str] = None
    question_type: Optional[str] = None
    question_difficulty: Optional[int] = None
    do_stu_answer: str
    do_score: Optional[float] = None
    do_isTrue: Optional[bool] = None
    kg_node_name: Optional[str] = None
    kg_node_uid: Optional[str] = None
    assisted: Optional[bool] = None
    created_at: datetime
    class Config:
        from_attributes = True
