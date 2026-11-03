"""统一的最小个人事实投影；旧覆盖式账本只表示当前记录，不能证明完整历史。"""
from sqlalchemy import select
from app.core.account_scope import visible
from app.models import ExerciseRecord, Question
from app.services.learning_catalog import digest


async def planning_facts(db, run, personalization):
    facts = [dict(id="scope:boundary", text=f"本次仅覆盖当前图中的“{run.node_name}”，不代表整章或全课程掌握。"),
             dict(id="evidence:limits", text="独立新题证明仅覆盖受控资源池；旧题库展示和帮助历史不完整，普通练习记录可能覆盖重做，不能据此证明长期掌握。")]
    fingerprint = []
    if personalization:
        rows = (await db.execute(select(ExerciseRecord.do_id, ExerciseRecord.question_id, ExerciseRecord.do_isTrue,
                ExerciseRecord.assisted, ExerciseRecord.do_score).join(Question, Question.question_id == ExerciseRecord.question_id)
            .where(ExerciseRecord.stu_id == run.stu_id, ExerciseRecord.course_id == run.course_id,
                   ExerciseRecord.kg_id == run.kg_id, ExerciseRecord.kg_node_name == run.node_name,
                   Question.course_id == run.course_id, Question.kg_id == run.kg_id,
                   Question.kg_node_name == run.node_name, Question.kg_node_uid == run.node_uid,
                   Question.question_type == "single_choice", visible(Question, run.stu_id))
            .order_by(ExerciseRecord.do_id.desc()).limit(101))).all()
        fingerprint = [list(r) for r in rows]
        usable = [r for r in rows[:100] if r.do_isTrue is not None]
        if usable:
            facts.append(dict(id="personal:records", text=f"本专题最近最多100条当前选择题记录：有效判分{len(usable)}条，正确{sum(r.do_isTrue is True for r in usable)}条，标记使用帮助{sum(r.assisted is True for r in usable)}条，帮助状态未知{sum(r.assisted is None for r in usable)}条。仅为已有记录摘要，不能推断具体误区。"))
        else:
            facts.append(dict(id="personal:cold_start", text="本专题尚无可用的本人判分记录；按冷启动安排，不能推断薄弱或已掌握。"))
        if len(rows) > 100:
            facts.append(dict(id="personal:truncated", text="个人作答读取已截断为最近100条，不是完整历史。"))
    else:
        facts.append(dict(id="preference:disabled", text="已关闭个性化，本次不读取或注入可选个人作答摘要；曝光和帮助仍用于独立验证准入。"))
    return facts, "sha256:" + digest(dict(personalization=personalization, facts=facts, records=fingerprint))
