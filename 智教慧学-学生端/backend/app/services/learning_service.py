"""学习进度只读查询；掌握度统一由做题闭环记账。"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.learning import StudentCourseMastery, StudentKnowledgeMastery
from app.schemas.learning import StudentCourseMasteryResponse, StudentKnowledgeMasteryResponse


class LearningService:
    async def get_student_course_mastery(self, stu_id: int, db: AsyncSession) -> list[StudentCourseMasteryResponse]:
        result = await db.execute(select(StudentCourseMastery).where(StudentCourseMastery.stu_id == stu_id))
        return [StudentCourseMasteryResponse.model_validate(m) for m in result.scalars().all()]

    async def get_student_knowledge_mastery(self, stu_id: int, db: AsyncSession) -> list[StudentKnowledgeMasteryResponse]:
        result = await db.execute(select(StudentKnowledgeMastery).where(StudentKnowledgeMastery.stu_id == stu_id))
        return [StudentKnowledgeMasteryResponse.model_validate(m) for m in result.scalars().all()]
