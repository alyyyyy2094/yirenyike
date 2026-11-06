"""复习项与计划项来源完整HTTP：真实AI图路由/AGE、完整后端/真实Agent、回环规划替身。"""
import argparse
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from check_learning_skill_source import SkillLab
from check_learning_stuck_source import JWT_SECRET, save
from _learning_http_fixture import TOKEN
from app.core.config import settings
from app.models import ReviewItem
from app.models.plan import LearningPlan, PlanItem


class PersonalLab(SkillLab):
    async def setup(self):
        await super().setup()
        async with self.factory() as db:
            now = datetime.now(timezone.utc).replace(tzinfo=None)
            self.review_node = ReviewItem(stu_id=101, target_type='node', kg_node_name='中序遍历', due_date=now)
            self.review_question = ReviewItem(stu_id=101, target_type='question', question_id=500,
                kg_node_name=None, due_date=now)
            self.review_other = ReviewItem(stu_id=102, target_type='node', kg_node_name='中序遍历', due_date=now)
            self.review_outside = ReviewItem(stu_id=101, target_type='node', kg_node_name='原中序目标', due_date=now)
            self.review_unknown = ReviewItem(stu_id=101, target_type='node', kg_node_name='不存在的知识点', due_date=now)
            plan = LearningPlan(stu_id=101, course_id=10, kg_id=20, week_label='2026-W45', status='active')
            done_plan = LearningPlan(stu_id=101, course_id=10, kg_id=20, week_label='2026-W45', status='active')
            stale_plan = LearningPlan(stu_id=101, course_id=10, kg_id=20, week_label='2026-W45', status='superseded')
            db.add_all([self.review_node, self.review_question, self.review_other, self.review_outside,
                        self.review_unknown, plan, done_plan, stale_plan])
            await db.flush()
            self.plan_item = PlanItem(plan_id=plan.id, kg_node_name='栈', current_mastery=0.1,
                target_mastery=0.7, status='pending')
            self.plan_done = PlanItem(plan_id=done_plan.id, kg_node_name='栈', current_mastery=0.1,
                target_mastery=0.7, status='done', done_reason='mastery_reached')
            self.plan_stale = PlanItem(plan_id=stale_plan.id, kg_node_name='栈', current_mastery=0.1,
                target_mastery=0.7, status='pending')
            db.add_all([self.plan_item, self.plan_done, self.plan_stale])
            await db.commit()
            keys = ('review_node', 'review_question', 'review_other', 'review_outside', 'review_unknown',
                    'plan_item', 'plan_done', 'plan_stale')
            for key in keys:
                await db.refresh(getattr(self, key))
            self.ids = {key: getattr(self, key).id for key in keys}

    async def draft_review(self, item_id, student=101, status=200):
        return await self.call('GET', f'/learning/sources/review-items/{item_id}', status=status, student=student)

    async def draft_plan(self, item_id, student=101, status=200):
        return await self.call('GET', f'/learning/sources/plan-items/{item_id}', status=status, student=student)

    async def create_from(self, draft):
        body = dict(request_id=str(uuid4()), course_id=draft['course_id'], goal=draft['goal'], scope=draft['scope'],
                    scope_confirmed=True, minutes=120, source=draft['source'])
        run = await self.call('POST', '/learning/runs', body)
        assert run['status'] == 'awaiting_confirmation', run
        assert await self.call('POST', '/learning/runs', body) == run
        return run

    async def checks(self):
        ids = self.ids
        review_draft = await self.draft_review(ids['review_node'])
        question_draft = await self.draft_review(ids['review_question'])
        plan_draft = await self.draft_plan(ids['plan_item'])
        self.report.update(review_draft=review_draft, question_draft=question_draft, plan_draft=plan_draft)
        assert review_draft['source']['kind'] == 'review_item' and review_draft['node_name'] == '中序遍历'
        assert question_draft['node_name'] == '栈'
        assert plan_draft['source']['kind'] == 'plan_item' and plan_draft['node_name'] == '栈'
        # 他人、未接入专题、未知名字与已完成/旧计划都必须在模型预留前拒绝。
        await self.draft_review(ids['review_other'], status=404)
        await self.draft_review(ids['review_outside'], status=409)
        await self.draft_review(ids['review_unknown'], status=422)
        await self.draft_plan(ids['plan_done'], status=409)
        await self.draft_plan(ids['plan_stale'], status=409)
        assert self.gate.model_calls == {}, '只读来源不得调用模型'

        before = await self.ledger()
        review_run = await self.create_from(review_draft)
        assert review_run['source']['kind'] == 'review_item' and not review_run['source']['can_resolve']
        await self.call('GET', f'/learning/runs/{review_run["id"]}', status=404, student=102)
        review_run = await self.control(review_run, 'confirm')
        review_run = await self.finish(review_run)
        assert review_run['status'] == 'completed' and review_run['source']['state'] == 'available'
        await self.call('POST', f'/learning/runs/{review_run["id"]}/source/resolve',
            self.command(review_run, confirmed=True), status=409)
        after = await self.ledger()
        assert after['review_grade_log'] == before['review_grade_log'], '任务完成不得代评分'
        self.report.update(review_completed=review_run, ledger_review=after)

        # 未采纳任务遇到复习项身份变化：只读显示 changed，确认/重规划被拒且不新增模型请求。
        pending = await self.create_from(review_draft)
        async with self.factory() as db:
            row = await db.get(ReviewItem, ids['review_node'])
            row.kg_node_name = '栈'
            await db.commit()
        changed = await self.call('GET', f'/learning/runs/{pending["id"]}')
        assert changed['source']['state'] == 'changed'
        calls = dict(self.gate.model_calls)
        for action in ('confirm', 'replan'):
            await self.call('POST', f'/learning/runs/{pending["id"]}/commands',
                self.command(changed, action=action,
                    decision_id=changed['proposal']['decision_id'] if changed['proposal'] else None), status=409)
        assert self.gate.model_calls == calls
        self.report['changed_source'] = changed['source']

        plan_run = await self.create_from(plan_draft)
        assert plan_run['source']['kind'] == 'plan_item' and not plan_run['source']['can_resolve']
        plan_run = await self.control(plan_run, 'confirm')
        plan_run = await self.finish(plan_run)
        async with self.factory() as db:
            row = await db.get(PlanItem, ids['plan_item'])
            row.status, row.done_reason = 'done', 'mastery_reached'
            await db.commit()
        resolved = await self.call('GET', f'/learning/runs/{plan_run["id"]}')
        assert resolved['source']['state'] == 'resolved'
        self.report.update(plan_resolved=resolved['source'], ledger=await self.ledger(), passed=True)


async def main(args):
    if args.evidence.exists():
        raise ValueError('使用新的证据目录，不覆盖旧场景')
    args.evidence.mkdir(parents=True)
    settings.JWT_SECRET_KEY, settings.AI_SERVICE_TOKEN = JWT_SECRET, TOKEN
    lab = PersonalLab(args.evidence)
    try:
        await lab.setup()
        await lab.checks()
    finally:
        lab.report.update(model_stub_http_calls=lab.gate.model_calls,
            backend_agent_http_calls=lab.gate.proxy_calls, http=lab.http_events, processes=lab.process_meta)
        save(lab.path / 'report.json', lab.report)
        await lab.cleanup()
    print('复习项/计划项来源完整HTTP通过；随机AGE/schema和自有进程清理，业务摘要不变，真实模型0次。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True, type=Path)
    asyncio.run(main(parser.parse_args()))
