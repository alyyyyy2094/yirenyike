"""从现有答题记录汇总错题，不新增状态表或调用大模型。"""
from sqlalchemy import select, func, or_, and_
from app.models.exercise_record import ExerciseRecord
from app.models.question import Question

# 误区归纳的明细上限：单人场景当前错题通常几十道，超长截断防 prompt 膨胀
INSIGHT_DETAIL_LIMIT = 40
INSIGHT_TEXT_MAX_CHARS = 200


class MistakeService:
    async def wrong_details(self, student_id, db, course_id=None, limit=INSIGHT_DETAIL_LIMIT):
        """当前错题明细（误区归纳的数据源）——口径与 patterns 完全一致：
        每道题取 do_id 最大行，再按当前判分确定错误。返回 (details, truncated)。
        truncated=True 表示明细达到上限、可能未含全部错题。
        """
        ranked = select(
            ExerciseRecord.do_id.label("record_id"),
            func.row_number().over(partition_by=ExerciseRecord.question_id,
                                   order_by=ExerciseRecord.do_id.desc()).label("rank"),
        ).where(ExerciseRecord.stu_id == student_id).subquery()
        query = (
            select(ExerciseRecord)
            .join(ranked, ranked.c.record_id == ExerciseRecord.do_id)
            # 外连接：题库缺题的历史记录不因 join 失配被静默丢弃（patterns 不 join 不受影响）
            .join(Question, Question.question_id == ExerciseRecord.question_id, isouter=True)
            .where(
                ranked.c.rank == 1,
                or_(ExerciseRecord.do_isTrue.is_(False),
                    and_(ExerciseRecord.do_isTrue.is_(None), ExerciseRecord.do_score < 6.0)),
            )
            .order_by(ExerciseRecord.do_id.desc())
            .limit(limit)
        )
        if course_id is not None:
            query = query.where(ExerciseRecord.course_id == course_id)
        records = (await db.scalars(query)).all()
        truncated = len(records) >= limit
        # 第二步批量取题干与标准答案（题目文本不随做题记录变化）
        questions: dict = {}
        question_ids = [r.question_id for r in records]
        if question_ids:
            q_query = select(Question).where(Question.question_id.in_(question_ids))
            questions = {q.question_id: q for q in (await db.scalars(q_query)).all()}
        details = [
            {
                "node_name": record.kg_node_name or "",
                "question_type": record.question_type or "unknown",
                "question_description": (questions.get(record.question_id).question_description
                                         if questions.get(record.question_id) else "")[:INSIGHT_TEXT_MAX_CHARS],
                "stu_answer": (record.do_stu_answer or "")[:INSIGHT_TEXT_MAX_CHARS],
                "question_answer": (questions.get(record.question_id).question_answer
                                    if questions.get(record.question_id) else "")[:INSIGHT_TEXT_MAX_CHARS],
            }
            for record in records
        ]
        return details, truncated

    async def patterns(self, student_id, db, course_id=None, limit=100):
        # 重做会更新原行；兼容历史重复行，先取学生每道题 do_id 最大的记录。
        ranked = select(
            ExerciseRecord.do_id.label("record_id"),
            func.row_number().over(partition_by=ExerciseRecord.question_id,
                                   order_by=ExerciseRecord.do_id.desc()).label("rank"),
        ).where(ExerciseRecord.stu_id == student_id).subquery()
        query = select(ExerciseRecord).join(ranked, ranked.c.record_id == ExerciseRecord.do_id).where(
            ranked.c.rank == 1,
            or_(ExerciseRecord.do_isTrue.is_(False),
                and_(ExerciseRecord.do_isTrue.is_(None), ExerciseRecord.do_score < 6.0)),
        )
        if course_id is not None:
            query = query.where(ExerciseRecord.course_id == course_id)
        rows = (await db.execute(query)).scalars().all()
        groups = {}
        for record in rows:
            # 保留记录中的既有名字与图身份；不跨图/课程合并同名节点。
            key = (record.course_id, record.kg_id, record.kg_node_name)
            group = groups.setdefault(key, {
                "course_id": record.course_id, "kg_id": record.kg_id,
                "node_name": record.kg_node_name, "wrong_question_count": 0,
                "question_type_counts": {}, "last_recorded_at": None,
            })
            group["wrong_question_count"] += 1
            kind = record.question_type or "unknown"
            group["question_type_counts"][kind] = group["question_type_counts"].get(kind, 0) + 1
            if record.created_at is not None:
                previous = group["last_recorded_at"]
                if previous is None or record.created_at > previous:
                    group["last_recorded_at"] = record.created_at
        items = list(groups.values())
        items.sort(key=lambda item: (-item["wrong_question_count"], item["course_id"] or 0,
                                     item["kg_id"] or 0, item["node_name"] or ""))
        for item in items:
            name = item["node_name"] or "未关联知识点"
            kind, count = sorted(item["question_type_counts"].items(), key=lambda pair: (-pair[1], pair[0]))[0]
            item["summary"] = (f"{name}：当前有 {item['wrong_question_count']} 道错题；"
                               f"其中 {kind} 题型有 {count} 道。建议优先复习并核对这些题目。")
        return {"total_wrong_questions": len(rows), "total_patterns": len(items), "items": items[:limit]}
