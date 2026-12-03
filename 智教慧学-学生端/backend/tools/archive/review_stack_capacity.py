"""显式预览/应用教材单句勘误；锁定身份与旧版本，不更新学生历史。"""
import argparse
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
os.environ['DEBUG'] = 'false'
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.core.database import async_session, engine
from sqlalchemy import select
from app.models import Question
from app.models.learning_run import LearningResource, LearningTopic, LearningRun, LearningActivity, LearningTutoring
from app.services.learning_catalog import digest, resource_version, verify_catalog
from app.services.course_scope import load_scope
from app.services.stack_resources import install_stack, reviewed_stack_pack, REVIEW_SOURCE

OLD = '3. **链栈**：用链式存储实现，规定所有操作在表头进行（头插法进栈），不存在栈满上溢问题。'
NEW = '3. **链栈**：用链式存储实现，规定所有操作在表头进行（头插法进栈），不受固定数组容量限制；节点空间按需分配，仍可能因内存不足而分配失败，入栈时须处理分配失败。'


def lesson():
    source = Path(__file__).resolve().parents[3] / 'corpus/数据结构教材.md'
    return source.read_text(encoding='utf-8').split('### 3.1 栈的定义与实现', 1)[1].split('### 3.2', 1)[0].strip()


def values(row):
    return {c.name: deepcopy(getattr(row, c.name)) for c in row.__table__.columns}


async def resources(db, course_id):
    rows = (await db.execute(select(LearningResource).where(LearningResource.course_id == course_id)
        .order_by(LearningResource.id).with_for_update())).scalars().all()
    return {r.id: values(r) for r in rows}


async def history(db, course_id):
    result = {}
    for model in (LearningRun, LearningActivity, LearningTutoring):
        query = select(model).where(model.course_id == course_id) if model is LearningRun else select(model).join(
            LearningRun, model.run_id == LearningRun.id).where(LearningRun.course_id == course_id)
        rows = (await db.execute(query.order_by(model.id))).scalars().all()
        result[model.__tablename__] = dict(count=len(rows), digest=digest(json.loads(json.dumps([values(r) for r in rows], default=str))))
    return result


async def review(db, course_id, node_uid, expected_version, corrected, apply=False):
    # 与现有安装器共用课程锁，再锁专题及全池资源；不暴露浏览器写入口。
    await load_scope(db, course_id, lock=True)
    topic = (await db.execute(select(LearningTopic).where(LearningTopic.course_id == course_id,
        LearningTopic.scope == 'stack.lifo').with_for_update())).scalar_one()
    await verify_catalog(db, course_id, 'stack.lifo')
    if topic.node_uid != node_uid:
        raise ValueError('专题能力身份不符')
    before = await resources(db, course_id)
    materials = [r for r in before.values() if r['scope'] == 'stack.lifo' and r['kind'] == 'material']
    if len(before) != 25 or len(materials) != 1:
        raise ValueError('只允许既有25份审核池中的单份栈资料')
    current = materials[0]
    if current['code'] != 'stack-reading-v1' or current['review_source'] != REVIEW_SOURCE or not current['reviewed']:
        raise ValueError('原资料审核身份不符')
    if corrected.count(NEW) != 1 or OLD in corrected:
        raise ValueError('勘误正文不符合已审单句')
    original = corrected.replace(NEW, OLD)
    old = LearningResource(**deepcopy(current))
    old.content = dict(body=original, source=dict(kind='repository_textbook', section='3.1 栈的定义与实现', digest=digest(original)))
    old.version = resource_version(old)
    if old.version != expected_version:
        raise ValueError('预期旧版本不符，不更新独立变化')
    old_values = values(old)
    target = LearningResource(**deepcopy(current))
    target.content = dict(body=corrected, source=dict(kind='repository_textbook', section='3.1 栈的定义与实现', digest=digest(corrected)))
    target.version = resource_version(target)
    if current not in (old_values, values(target)):
        raise ValueError('当前资料不是已归档原版或本次精确修订版')
    source_row = next(r for r in before.values() if r['code'] == 'stack-bank-practice-v1')
    question_id = source_row['content']['source']['question_id']
    question = await db.get(Question, question_id)
    pack = reviewed_stack_pack(corrected, question)
    changes = []
    for item in pack:
        actual = next(r for r in before.values() if r['code'] == item['code'])
        expected = LearningResource(id=actual['id'], course_id=course_id, scope='stack.lifo', review_source=REVIEW_SOURCE, **item)
        if not actual['reviewed'] or resource_version(LearningResource(**actual)) != actual['version']:
            raise ValueError('资源池有未审核或摘要不符的独立变化')
        if actual['version'] != resource_version(expected):
            changes.append(actual['id'])
    if changes not in ([], [current['id']]):
        raise ValueError('预览涉及其他资源，不批量覆盖')
    active = (await db.execute(select(LearningRun.id).where(LearningRun.course_id == course_id,
        LearningRun.scope == 'stack.lifo', LearningRun.status.notin_(('completed', 'ended'))))).scalars().all()
    prior_history = await history(db, course_id)
    report = dict(before=before, target=values(target), changes=changes, active_run_count=len(active),
                  topic_revision_before=topic.revision, history_before=prior_history, applied=False)
    if apply:
        if active:
            raise ValueError('仍有未结束栈任务，保留原资料，先处理任务引用')
        revision = topic.revision
        result = await install_stack(db, course_id, node_uid, corrected, question_id)
        after = await resources(db, course_id)
        assert [key for key in before if before[key] != after[key]] == changes
        assert after[current['id']] == values(target)
        assert result['changed'] == len(changes) and result['catalog_version'] == revision + bool(changes)
        assert await history(db, course_id) == prior_history, '不得改写原任务、活动或回答'
        report.update(applied=True, after=after, result=result, history_after=prior_history)
    return report


async def main(args):
    if args.output.exists() or args.output.with_suffix('.applied.json').exists():
        raise ValueError('输出已存在，不覆盖原审校证据')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with async_session() as db:
            # 应用前另存完整预览；失败也可追溯旧资源、版本及历史摘要。
            preview = await review(db, args.course_id, args.node_uid, args.expected_version, lesson())
            args.output.write_text(json.dumps(preview, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
            result = await review(db, args.course_id, args.node_uid, args.expected_version, lesson(), True) if args.apply else preview
            if args.apply:
                args.output.with_suffix('.applied.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
            print(json.dumps(dict(changed=len(result['changes']), active_runs=result['active_run_count'], applied=result['applied']), ensure_ascii=False))
    finally:
        await engine.dispose()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--course-id', type=int, required=True)
    parser.add_argument('--node-uid', required=True)
    parser.add_argument('--expected-version', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    asyncio.run(main(parser.parse_args()))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
