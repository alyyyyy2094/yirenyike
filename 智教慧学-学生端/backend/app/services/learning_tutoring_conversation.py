"""仅从本人同目标已校验回答构造有界前文，不接受客户端聊天正文。"""
from fastapi import HTTPException
from sqlalchemy import select
from app.models.learning_run import LearningTutoring
from app.schemas.learning_tutoring import check_hint, check_tutoring_text


async def parent_for(db, run, activity, attempt, permission, record_id):
    row = (await db.execute(select(LearningTutoring).where(LearningTutoring.id == record_id,
        LearningTutoring.stu_id == run.stu_id, LearningTutoring.run_id == run.id)
        .execution_options(populate_existing=True))).scalars().first()
    if (row is None or row.activity_id != activity.id or row.attempt_id != (attempt.id if attempt else None) or
        row.answer_permission != permission or row.target_kind != ('submitted_attempt' if permission == 'reference_allowed' else 'current_activity') or
        row.status != 'completed' or not row.result):
        raise HTTPException(409, '只能继续本人同一活动、同一次作答及相同权限下已保存的回答')
    return row


async def conversation(db, run, activity, attempt, values, record_id, knowledge):
    turns, visited, size = [], set(), 0
    while record_id and len(turns) < 3:
        if record_id in visited:
            raise HTTPException(409, '追问前文记录异常，请重新读取任务')
        visited.add(record_id)
        row = await parent_for(db, run, activity, attempt, values['answer_permission'], record_id)
        stored = row.model_input or {}
        source = stored.get('model_input', {})
        if any(source.get(k) != values.get(k) for k in ('source', 'materials', 'receipt', 'answer_permission', 'target_kind', 'target_id')):
            raise HTTPException(409, '追问前文的内容或回执已变化，请核对后独立提问')
        snapshot = stored.get('knowledge_snapshot')
        if snapshot is not None:
            try:
                await knowledge.validate(db, run, snapshot)
            except ValueError:
                raise HTTPException(409, '追问前文的补充资料内容或权限已变化') from None
        elif source.get('supplementary_sources'):
            raise HTTPException(409, '追问前文缺少可复核的来源快照')
        text, supplement = row.result['text'], row.result.get('supplementary_text', '')
        check_tutoring_text(text)
        check_tutoring_text(supplement)
        if values['answer_permission'] == 'hints_only':
            check_hint(text, values['source']['options'])
            if supplement:
                raise HTTPException(409, '未提交题的前文不能夹带补充答案')
        turn = dict(student_question=row.student_question, text=text, supplementary_text=supplement,
            answer_permission=row.answer_permission, reference_answer_included=bool(source.get('receipt')))
        length = len(row.student_question) + len(text) + len(supplement)
        if size + length > 12000:
            break
        turns.append(turn)
        size += length
        record_id = stored.get('reply_to_id')
    return list(reversed(turns))
