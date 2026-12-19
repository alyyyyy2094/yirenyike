"""下一题推荐：只读现有账本，明确理由，不调用模型或创建状态表。"""
from collections import Counter
from fastapi import HTTPException
from sqlalchemy import select, func, or_, and_
from app.models.course import Course
from app.models.question import Question
from app.models.learning import StudentKnowledgeMastery as Mastery
from app.models.exercise_record import ExerciseRecord as Record
from app.services.learning_result_rules import state_from_fields


class RecommendationService:
    async def next_question(self, student_id, course_id, exclude_question_ids, db):
        course = await db.scalar(select(Course).where(Course.course_id == course_id))
        if course is None:
            raise HTTPException(404, "课程不存在")
        if course.course_name != "数据结构":
            raise HTTPException(422, "当前推荐仅支持数据结构课程")

        # 与错题统计相同：先按学生每道题取最大do_id，改对后不重试旧错行。
        ranked = select(
            Record.question_id, Record.do_id, Record.course_id, Record.kg_id,
            Record.kg_node_name, Record.kg_node_uid,
            Record.do_isTrue.label("is_correct"), Record.do_score, Record.do_stu_answer,
            func.row_number().over(partition_by=Record.question_id,
                                   order_by=Record.do_id.desc()).label("rank"),
        ).where(Record.stu_id == student_id).subquery()
        latest = select(ranked).where(ranked.c.rank == 1).subquery()

        # 名字来自既有题库出口，保持现行主键；不推测别名或迁移旧图身份。
        same_graph = or_(Mastery.kg_id == Question.kg_id,
                         and_(Mastery.kg_id.is_(None), Question.kg_id.is_(None)))
        compatible_uid = or_(Mastery.kg_node_uid.is_(None), Question.kg_node_uid.is_(None),
                             Mastery.kg_node_uid == Question.kg_node_uid)
        graph_filter = Question.kg_id == course.kg_id if course.kg_id is not None else Question.kg_id.is_(None)
        rows = (await db.execute(select(
            Question, Mastery.kg_degree, Mastery.answered_count, Mastery.last_answered_at,
            latest.c.do_id, latest.c.course_id, latest.c.kg_id, latest.c.kg_node_name,
            latest.c.kg_node_uid, latest.c.is_correct, latest.c.do_score,
            latest.c.do_stu_answer,
        ).outerjoin(Mastery, and_(
            Mastery.stu_id == student_id, Mastery.course_id == Question.course_id,
            Mastery.kg_node_name == Question.kg_node_name, Mastery.answered_count > 0,
            same_graph, compatible_uid,
        )).outerjoin(latest, latest.c.question_id == Question.question_id).where(
            Question.course_id == course_id, graph_filter,
        ))).all()
        from app.services.mastery_service import _utcnow, effective_degree
        now = _utcnow()
        candidates = []
        wrong_by_node = Counter()
        for (q, degree, count, last, record_id, record_course, record_graph, record_node,
             record_uid, correct, score, answer) in rows:
            # 与刷题流一致：最新行身份有效才算已见；跳过独立成档，不当未做或错题。
            state = state_from_fields(
                record_id, record_course, record_graph, record_node, record_uid,
                correct, score, answer, q,
            )
            wrong = state == "wrong"
            if wrong and q.kg_node_name:
                wrong_by_node[q.kg_node_name] += 1
            candidates.append({"question": q,
                               "mastery": round(effective_degree(
                                   degree, count, last, now,
                               ) / 5, 2) if degree is not None else None,
                               "count": int(count or 0), "state": state, "seen": state != "untouched",
                               "wrong": wrong})

        def empty(status, code, reason):
            return {"course_id": course_id, "status": status, "mode": "none",
                    "reason_code": code, "reason": reason, "question": None, "evidence": {}}

        if not candidates:
            return empty("empty", "no_questions", "当前课程图谱范围内没有题目，请先补充题库。")
        excluded = set(exclude_question_ids)
        available = [c for c in candidates if c["question"].question_id not in excluded]
        if not available:
            return empty("exhausted", "all_excluded", "本次练习已排除所有可用题目，可以结束本轮或补充题库。")

        def rank(c):
            mastery = c["mastery"]
            weak = mastery is not None and mastery < .3
            wrong_count = wrong_by_node[c["question"].kg_node_name]
            # 稳定规则排序便于解释和验收；不是随机概率或学术推荐模型。
            return (0 if weak else 1 if wrong_count else 2,
                    mastery if mastery is not None else .5, -wrong_count,
                    c["question"].question_difficulty, c["question"].question_id)

        fresh = [c for c in available if c["state"] == "untouched"]
        if fresh:
            chosen = min(fresh, key=rank)
            mode = "new"
            if chosen["mastery"] is not None and chosen["mastery"] < .3:
                code, reason = "weak_new", "该知识点已有作答记录且处于薄弱档，先练一道未做题。"
            elif wrong_by_node[chosen["question"].kg_node_name]:
                code, reason = "mistake_new", "该知识点还有当前错题，推荐另一道未做题巩固。"
            else:
                code, reason = "new_question", "推荐一道未做题继续学习；没有可靠记录时不推断薄弱。"
        else:
            retries = [c for c in available if c["state"] == "wrong"]
            if retries:
                chosen = min(retries, key=rank)
                mode, code = "retry", "wrong_retry"
                reason = "可用未做题已用完，建议重做这道仍然答错的题；已改对的题不会进入此项。"
            else:
                skipped = [c for c in available if c["state"] == "skipped"]
                if not skipped:
                    return empty("exhausted", "completed", "没有可用未做题、当前错题或跳过题，请补充题库或结束本轮。")
                chosen = min(skipped, key=rank)
                mode, code = "retry", "skipped_retry"
                reason = "可用未做题和当前错题已用完，建议回顾之前跳过的题；跳过不计入作答与正确统计。"

        mastery = chosen["mastery"]
        return {"course_id": course_id, "status": "ready", "mode": mode, "reason_code": code,
                "reason": reason, "question": chosen["question"],
                "evidence": {"mastery": round(mastery, 2) if mastery is not None else None,
                             "answered_count": chosen["count"],
                             "current_wrong_question_count": wrong_by_node[chosen["question"].kg_node_name]}}
