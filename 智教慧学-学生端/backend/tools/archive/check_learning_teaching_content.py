"""审核池教学事实离线核对；自动检查与开发侧语义判断分别记录。"""
import argparse
import asyncio
import json
from pathlib import Path
import re
from smoke_learning_run import async_session, engine, solve
from sqlalchemy import select
from app.models.learning_run import LearningResource
from app.services.learning_diagnosis_guidance import diagnosis_choices
from app.services.learning_tutoring_guidance import guidance_choices
from app.schemas.learning_tutoring import check_hint


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding='utf-8')


def check_stack_trace(text):
    """独立执行讲解中的每个入/出栈，逐步核对前后状态和输出。"""
    stack, output = [], []
    def display():
        return '［' + '，'.join(map(str, stack)) + '］（栈底到栈顶）' if stack else '空栈'
    count = 0
    for before, action, number, after, popped in re.findall(
        r'操作前：(.+?)；执行(入栈|出栈) (\d+)；操作后：(.+?)；已出栈：(.+?)。', text):
        assert before == display()
        number = int(number)
        if action == '入栈':
            stack.append(number)
        else:
            assert stack and stack.pop() == number
            output.append(number)
        assert after == display() and popped == ('、'.join(map(str, output)) or '无')
        count += 1
    assert count > 0 and count == text.count('操作前：')


async def audit(path):
    rows = []
    async with async_session() as db:
        resources = (await db.execute(select(LearningResource).where(LearningResource.course_id == 1)
            .order_by(LearningResource.scope, LearningResource.id))).scalars().all()
    assert len(resources) == 25 and all(r.reviewed for r in resources)
    lessons = {r.scope:r for r in resources if r.kind == 'material'}
    for resource in resources:
        if resource.kind != 'question':
            continue
        content, scope = resource.content, resource.scope
        assert solve(content) == content['question_answer']
        source = dict(resource_id=resource.id, title=resource.title, body=content['question_description'], options=content['question_options'])
        material = dict(resource_id=lessons[scope].id, body=lessons[scope].content['body'])
        hints = guidance_choices(scope, 'hints_only', source, [material], None)
        assert len(hints) == 3
        for hint in hints:
            check_hint(hint['text'], source['options'])
            assert hint['citation_resource_ids'] == [material['resource_id']]
            assert all(option.split('. ', 1)[1] not in hint['text'] for option in source['options'])
        rows.append(dict(kind='hints', scope=scope, resource_id=resource.id, choices=hints))
        for answer in 'ABCD':
            receipt = dict(answer=answer, reference_answer=content['question_answer'], correct=answer == content['question_answer'])
            choices = guidance_choices(scope, 'reference_allowed', source, [material], receipt)
            for choice in choices:
                assert choice['citation_resource_ids'] == [resource.id]
                assert f'本次选择 {answer}' in choice['text']
                if scope == 'binary_tree.inorder':
                    sequence = content['question_options']['ABCD'.index(receipt['reference_answer'])].split('. ', 1)[1]
                    assert '完整中序序列为 ' + sequence in choice['text']
                elif choice['choice_id'] == 'trace':
                    check_stack_trace(choice['text'])
            rows.append(dict(kind='explanation', scope=scope, resource_id=resource.id, answer=answer, choices=choices))
            if scope != 'binary_tree.inorder':
                continue
            for assisted in (False, True):
                evidence = dict(evidence_id='fixture:' + resource.id, body=source['body'], options=source['options'],
                                assisted=assisted, **receipt)
                directions = diagnosis_choices(scope, [evidence], evidence['evidence_id'])
                assert [c['choice_id'] for c in directions] == (['collect'] if receipt['correct'] else ['review', 'demonstrate', 'collect'])
                selected = source['options']['ABCD'.index(answer)].split('. ', 1)[1].split()
                expected = source['options']['ABCD'.index(receipt['reference_answer'])].split('. ', 1)[1].split()
                root = re.search(r'根节点为 (\w+)', source['body'])[1]
                for direction in directions:
                    assert f'根节点{root}在所选序列第{selected.index(root)+1}位，在参考序列第{expected.index(root)+1}位' in direction['summary']
                    if receipt['correct']:
                        assert not direction['hypotheses'] and direction['status'] == 'insufficient_evidence'
                    else:
                        diff = next(i for i in range(len(expected)) if selected[i] != expected[i])
                        assert f'首个不同位置为第{diff+1}位：所选{selected[diff]}，参考{expected[diff]}' in direction['summary']
                        assert all(h['supporting_evidence_ids'] == [evidence['evidence_id']] and h['confidence'] == 'low' for h in direction['hypotheses'])
                rows.append(dict(kind='diagnosis', scope=scope, resource_id=resource.id, answer=answer, assisted=assisted, choices=directions))
    report = dict(resources=len(resources), question_resources=sum(r.kind == 'question' for r in resources),
        cases=len(rows), texts=sum(len(row['choices']) for row in rows), kinds={kind:sum(r['kind'] == kind for r in rows)
        for kind in ('hints', 'explanation', 'diagnosis')}, real_model_requests=0,
        automatic_facts_passed=True, semantic_review='见验收中的开发侧逐项判定；自动事实核对不代替语义审查', rows=rows)
    save(path, report)
    print(json.dumps({k:v for k,v in report.items() if k != 'rows'}, ensure_ascii=False))
    return report


async def main(args):
    if args.output.exists():
        raise ValueError('不覆盖旧核对记录')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        await audit(args.output)
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
