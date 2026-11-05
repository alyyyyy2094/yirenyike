"""栈诊断的可复算事实、教学能力拆分及不计分核验；不推断真实思路。"""
from sqlalchemy import select
from app.models import StudentKnowledgeMastery
from app.models.stuck_point import StuckPoint
from app.models.mistake_pattern import MistakePattern
from app.models.learning_run import LearnerCourseState
from app.services.learning_tutoring_guidance import stack_explanation, _options, _sequence, _permutation_trace, _state
import re


SKILLS = {
    'stack_top': ('栈顶与后进先出', '先能按约定方向读取线性序列，再区分栈顶/栈底；出栈只能取栈顶。'),
    'state_tracking': ('操作前后状态追踪', '需要先识别栈顶，再逐步执行删除或插入；前一步的操作后状态是下一步的操作前状态。'),
    'sequence_feasibility': ('合法出栈的条件', '需要结合栈顶和状态追踪；目标元素被其他元素压住时，不能越过栈顶直接取出。'),
}


def teaching_summary(context):
    """事实摘要只来自已核对观察和核验，受助状态不参与错因判断。"""
    text = context['observation']
    assessment = context.get('assessment')
    if assessment:
        titles = {s['skill_id']: s['title'] for s in context['skills']}
        text += ' 本次小核验：' + '；'.join(titles[s['skill_id']] + ('答对' if s['correct'] else '答错')
                                          for s in assessment['skills']) + '。'
    return text + ' 这些结果仅用于确定下一步核验重点，不能确定本题错因或长期掌握程度。'


def _probe(skill, question, options, expected, seed):
    offset = seed % len(options)
    options = options[offset:] + options[:offset]
    return dict(id=skill, skill_id=skill, question=question, options=[dict(value=k, text=v) for k,v in zip('ABCD', options)],
        expected='ABCD'[options.index(expected)], explanation=expected)


def stack_context(evidence):
    focus = evidence[-1]
    stack_explanation(focus, focus)
    options = _options(focus)
    selected, expected = options[focus['answer']], options[focus['reference_answer']]
    explicit = re.fullmatch(r'初始栈为空，依次执行：(.+)。请选择实际出栈顺序。', focus['body'])
    skills = ['stack_top', 'state_tracking']
    if explicit:
        values = list(dict.fromkeys(int(v) for v in re.findall(r'入栈 (\d+)', explicit[1])))
        different = next((i for i,(a,b) in enumerate(zip(selected,expected)) if a != b), None)
        observation = f'本次选择{focus["answer"]}（{"、".join(map(str,selected))}），参考{focus["reference_answer"]}（{"、".join(map(str,expected))}）。'
        if different is not None:
            observation += f'首个不同的出栈位置为第{different+1}次：所选{selected[different]}，参考{expected[different]}。'
        observation += '这只是输出差异，不能证明学生逐步操作的原因。'
    else:
        match = re.fullmatch(r'设元素 (.+) 依次进栈（进栈与出栈可交替进行），下列出栈序列中不可能得到的是？', focus['body'])
        values = _sequence(match[1])
        possible, _, _ = _permutation_trace(values, selected)
        observation = f'题目要求选择不可能的序列；本次选择{focus["answer"]}，该项模拟' + ('可以完成。' if possible else '不能完成。')
        observation += f'参考为{focus["reference_answer"]}；' + _permutation_trace(values,expected)[2]
        observation += '需要区分审题、栈顶约束与状态追踪，不能由选项确定原因。'
        skills.append('sequence_feasibility')
    if len(values) < 2:
        raise ValueError('本轮核验需要至少两个不同元素')
    a,b = values[:2]
    c = max(values) + 1
    checks = [
        _probe('stack_top', f'只核验栈顶：当前栈{_state([a,b])}，执行一次出栈，取出的元素是什么？',
            [str(b),str(a),'没有元素','仅凭此状态无法确定'],str(b),a+b),
        _probe('state_tracking', f'当前栈{_state([a,b])}。先出栈一次，再入栈{c}；操作后的栈是什么？',
            [_state([a,c]),_state([a,b,c]),_state([c]),_state([a,b])],_state([a,c]),b),
    ]
    if 'sequence_feasibility' in skills:
        correct = f'不能直接取{b}，它被栈顶{c}压住'
        checks.append(_probe('sequence_feasibility',f'当前栈{_state([a,b,c])}，下一目标是{b}。能否跳过栈顶直接取出它？',
            [correct,f'可以直接取{b}',f'继续入栈就能直接取{b}','当前栈为空'],correct,c))
    context = dict(schema_version='stack-teaching.v1', observation=observation,
        skills=[dict(skill_id=k,title=SKILLS[k][0],prerequisite=SKILLS[k][1]) for k in skills],
        background=['没有额外本人背景记录；相关前置能力仍需核验。'], assessment=None)
    return context, checks


async def personal_background(db, run):
    state = await db.get(LearnerCourseState,(run.stu_id,run.course_id),populate_existing=True)
    if not state or not state.personalization:
        return ['个性化未开启，不读取可选的本人掌握度、卡点或共性记录。']
    background = []
    mastery = (await db.execute(select(StudentKnowledgeMastery).where(StudentKnowledgeMastery.stu_id==run.stu_id,
        StudentKnowledgeMastery.course_id==run.course_id,StudentKnowledgeMastery.kg_id==run.kg_id,
        StudentKnowledgeMastery.kg_node_uid==run.node_uid))).scalars().first()
    if mastery and mastery.answered_count:
        background.append(f'当前本人同节点累计统计：作答{mastery.answered_count}次、正确{mastery.correct_count}次；这是聚合背景，不能反推本题原因或具体子能力。')
    for model,status,label in ((StuckPoint,'open','本人开放卡点自述'),(MistakePattern,'active','本人已有共性记录')):
        query = select(model).where(model.stu_id==run.stu_id,model.kg_id==run.kg_id,model.kg_node_uid==run.node_uid,model.status==status)
        if model is MistakePattern:
            query=query.where(model.course_id==run.course_id)
        rows=(await db.execute(query.order_by(model.id.desc()).limit(2))).scalars().all()
        background += [label+'（软证据，未核验）：'+r.description[:240] for r in rows]
    return background or ['没有可用的本人背景记录；不能据此判断前置知识薄弱。']


def public_checks(checks):
    return [{k:v for k,v in check.items() if k not in ('expected','explanation')} for check in checks]


def assess_checks(checks, answers):
    results=[]
    for check in checks:
        correct=answers[check['id']]==check['expected']
        results.append(dict(skill_id=check['skill_id'],correct=correct,answer=answers[check['id']],
            feedback=('本次核验回答正确。' if correct else '本次核验回答与操作结果不一致。')+'正确结果：'+check['explanation']))
    passed={r['skill_id']:r['correct'] for r in results}
    if not passed['stack_top']:
        summary='先核验栈顶概念：本次栈顶小问题未通过，应先明确哪一端可操作，再追踪连续操作。'
        suggestion='先用两个元素画出栈底和栈顶，口述一次出栈取走谁，再进入逐步操作表。'
    elif not passed['state_tracking']:
        summary='本次栈顶识别正确，但操作后状态小问题未通过；优先核验状态更新，而不是重复栈顶定义。'
        suggestion='把“操作前、操作、操作后”列成三栏；出栈先删除原栈顶，再把新元素压入，用更新后的栈进入下一步。'
    elif passed.get('sequence_feasibility') is False:
        summary='本次栈顶和状态小问题通过，合法出栈限制仍需核验；重点检查被压住的目标能否直接取出。'
        suggestion='对下一目标与当前栈顶逐项比较；目标在栈内但不在栈顶时，先说明为何不能直接取出。'
    else:
        summary='本组小问题均回答正确，暂不支持概念或状态追踪困难；原错答也可能与审题或操作失误有关。'
        suggestion='返回原活动继续独立验证；这组短核验不计分，也不证明长期掌握。'
    return dict(summary=summary,suggestion=suggestion,skills=results)
