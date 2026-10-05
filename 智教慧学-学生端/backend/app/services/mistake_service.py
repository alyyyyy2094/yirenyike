"""从现有答题记录汇总错题，不新增状态表或调用大模型。"""
from sqlalchemy import select, func, or_, and_
from app.models.exercise_record import ExerciseRecord


class MistakeService:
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
