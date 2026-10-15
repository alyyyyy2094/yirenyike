"""学习计划服务 — 生成落库 / 当前查询 / 做题自动核销（个性化落地方案方向五）

设计要点：
- 每学科一份 active 计划，新生成使旧 active 转 superseded（可追溯不删除）；
- 计划项挂 kg_node_name 坐标（名字来自掌握度账本出口，红线 6：不引入第二套归一化）；
- 核销纯规则零 LLM：做题钩子按 live 掌握度（kg_degree/5）≥ target 判 done；
- 全部按登录学生行级隔离；钩子失败安静降级不阻断做题（与 SM-2 入队同纪律）。
"""
import asyncio
import logging
import math
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.course import Course
from app.models.learning import StudentKnowledgeMastery
from app.models.plan import LearningPlan, PlanItem
from app.services.mastery_service import MasteryService

logger = logging.getLogger(__name__)

ITEMS_PER_PLAN_MAX = 5
ACTION_NOTE_MAX = 60


def _utcnow() -> datetime:
    """当前 UTC 时间（与时钟约定一致，见 consolidation_service）"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PlanService:
    """学习计划：生成落库、当前查询、做题自动核销。"""

    async def _live_map(self, stu_id, course, db, anchors=None):
        """只读当前图有效账本；复用图谱名字出口与既有 UID 兼容纪律。"""
        if course is None or course.course_name != "数据结构" or course.kg_id is None:
            return {}
        svc = MasteryService()
        graph_name = await svc._get_graph_name(course, db)
        if not graph_name:
            return {}
        try:
            data = await asyncio.wait_for(svc._fetch_graph_data(graph_name), timeout=2.0)
        except TimeoutError:
            return {}
        if not data:
            return {}
        nodes = {}
        for node in data.get("nodes", []):
            nodes.setdefault(node.get("name"), []).append(node)
        rows = (await db.execute(select(StudentKnowledgeMastery).where(
            StudentKnowledgeMastery.stu_id == stu_id,
            StudentKnowledgeMastery.course_id == course.course_id,
            StudentKnowledgeMastery.kg_id == course.kg_id,
            StudentKnowledgeMastery.answered_count > 0,
        ))).scalars().all()
        from app.services.mastery_service import _apply_decay
        now = _utcnow()
        return {m.kg_node_name: _apply_decay(float(m.kg_degree or 0.0),
                                            getattr(m, "last_answered_at", None), now) / 5.0 for m in rows
                if len(nodes.get(m.kg_node_name, [])) == 1
                and (not anchors or not anchors.get(m.kg_node_name)
                     or anchors[m.kg_node_name] == nodes[m.kg_node_name][0].get("uid"))
                and (not m.kg_node_uid or not nodes[m.kg_node_name][0].get("uid")
                     or m.kg_node_uid == nodes[m.kg_node_name][0]["uid"])}

    # ── 生成结果落库（backend ai_gateway 在 ai 成功后调用）──────

    async def save_generated(self, stu_id: int, subjects: list[dict], db: AsyncSession,
                             expected_graph_ids=None, expected_node_uids=None) -> dict:
        """把 ai 学习规划结果落库（只落 status=='ok' 的学科）。

        subjects 为 ai /analysis/learning_plan 的 subjects 列表；每个 subject.plan
        须带 plan_items，后端再核对当前图唯一节点名和有效目标值。旧 active 计划转
        superseded。返回 {plans_saved, items_saved}。
        """
        week_label = _utcnow().strftime("%G-W%V")
        plans_saved = items_saved = 0
        for subj in subjects or []:
            if not isinstance(subj, dict):
                continue
            if subj.get("status") != "ok":
                continue
            course_id = subj.get("course_id")
            plan = subj.get("plan") or {}
            if not course_id:
                continue
            course = (await db.execute(select(Course).where(
                Course.course_id == int(course_id)).with_for_update())).scalar_one_or_none()
            if course is None or course.course_name != "数据结构" or course.kg_id is None:
                continue
            if expected_graph_ids is not None and expected_graph_ids.get(course.course_id) != course.kg_id:
                continue
            if not isinstance(plan, dict):
                continue
            # 生成文本不是身份凭据；校验通过后才替换旧计划。
            svc = MasteryService()
            graph_name = await svc._get_graph_name(course, db)
            try:
                data = (await asyncio.wait_for(svc._fetch_graph_data(graph_name), 2.0)
                        if graph_name else None)
            except TimeoutError:
                data = None
            if not data:
                continue
            names = {}
            for node in data.get("nodes", []):
                names[node.get("name")] = names.get(node.get("name"), 0) + 1
            items = self._sanitize_items(plan.get("plan_items"))
            if not items or any(names.get(item["node"]) != 1 for item in items):
                continue
            current_uids = {node.get("name"): node.get("uid") for node in data.get("nodes", [])}
            if expected_node_uids is not None and any(
                    item["node"] not in expected_node_uids.get(course.course_id, {})
                    or expected_node_uids[course.course_id][item["node"]] != current_uids.get(item["node"])
                    for item in items):
                continue
            live = await self._live_map(stu_id, course, db)
            # 旧 active 计划转 superseded（同学科）
            olds = list((await db.execute(
                select(LearningPlan).where(
                    LearningPlan.stu_id == stu_id,
                    LearningPlan.course_id == int(course_id),
                    LearningPlan.status == "active",
                )
            )).scalars().all())
            for old in olds:
                old.status = "superseded"

            lp = LearningPlan()
            lp.stu_id = stu_id
            lp.course_id = int(course_id)
            lp.kg_id = course.kg_id
            lp.week_label = week_label
            goal = plan.get("overall_goal")
            lp.overall_goal = goal.strip() or None if isinstance(goal, str) else None
            lp.plan_detail = {
                k: plan[k] for k in ("weak_points", "weekly_plan", "priority_focus")
                if plan.get(k)
            } or None
            lp.plan_detail = {**(lp.plan_detail or {}), "_node_uids": {
                node["name"]: node.get("uid") for node in data.get("nodes", [])
                if node.get("name") in {item["node"] for item in items}}}
            db.add(lp)
            await db.flush()  # 取 lp.id

            for item in items:
                pi = PlanItem()
                pi.plan_id = lp.id
                pi.kg_node_name = item["node"]
                pi.current_mastery = live.get(item["node"], 0.0)
                pi.target_mastery = item["target_mastery"]
                pi.actions = item["actions"] or None
                db.add(pi)
                items_saved += 1
            plans_saved += 1
        await db.commit()
        return {"plans_saved": plans_saved, "items_saved": items_saved}

    @staticmethod
    def _sanitize_items(raw_items) -> list[dict]:
        """后端兜底校验（ai 侧已校验过，这里防御性再收一道）"""
        out: list[dict] = []
        if not isinstance(raw_items, list):
            return out
        for raw in raw_items[:ITEMS_PER_PLAN_MAX]:
            if not isinstance(raw, dict):
                continue
            node = raw.get("node")
            if not isinstance(node, str) or not node or len(node) > 128:
                continue
            if any(item["node"] == node for item in out):
                continue
            try:
                target = float(raw.get("target_mastery", 0.7))
            except (TypeError, ValueError):
                continue
            if (isinstance(raw.get("target_mastery"), bool)
                    or not math.isfinite(target) or not 0 <= target <= 1):
                continue
            actions = []
            raw_actions = raw.get("actions")
            for a in (raw_actions if isinstance(raw_actions, list) else [])[:3]:
                if isinstance(a, dict):
                    note = str(a.get("note") or "").strip()[:ACTION_NOTE_MAX]
                    if note:
                        actions.append({"type": str(a.get("type") or "practice")[:16], "note": note})
            out.append({
                "node": node,
                "current_mastery": 0.0,
                "target_mastery": min(1.0, max(0.0, target)),
                "actions": actions,
            })
        return out

    # ── 当前计划查询 ─────────────────────────────────────────

    async def get_current(self, stu_id: int, db: AsyncSession) -> dict:
        """当前 active 计划（含进度与项明细；live_mastery 为账本现值，供展示）。"""
        plans = list((await db.execute(
            select(LearningPlan).where(
                LearningPlan.stu_id == stu_id,
                LearningPlan.status == "active",
            ).order_by(LearningPlan.course_id.asc(), LearningPlan.id.desc())
        )).scalars().all())

        out = []
        for lp in plans:
            items = list((await db.execute(
                select(PlanItem).where(PlanItem.plan_id == lp.id).order_by(PlanItem.id.asc())
            )).scalars().all())
            course = await db.get(Course, lp.course_id)
            # 旧计划保留展示，不把课程换绑后的同名状态嫁接到旧计划。
            live_map = (await self._live_map(stu_id, course, db, (lp.plan_detail or {}).get("_node_uids"))
                        if course and lp.kg_id == course.kg_id else {})

            item_out = []
            done_count = 0
            for it in items:
                if it.status == "done":
                    done_count += 1
                item_out.append({
                    "id": it.id,
                    "kg_node_name": it.kg_node_name,
                    "current_mastery": it.current_mastery,
                    "live_mastery": live_map.get(it.kg_node_name),
                    "target_mastery": it.target_mastery,
                    "actions": it.actions or [],
                    "status": it.status,
                    "done_at": it.done_at.isoformat() if it.done_at else None,
                    "done_reason": it.done_reason,
                })
            out.append({
                "plan_id": lp.id,
                "course_id": lp.course_id,
                "course_name": course.course_name if course else f"课程{lp.course_id}",
                "week_label": lp.week_label,
                "overall_goal": lp.overall_goal,
                "plan_detail": lp.plan_detail,
                "progress": {"total": len(items), "done": done_count},
                "items": item_out,
                "created_at": lp.created_at.isoformat() if lp.created_at else None,
            })
        return {"plans": out}

    # ── 计划项移除（条目可增删纪律）───────────────────────────

    async def delete_item(self, stu_id: int, item_id: int, db: AsyncSession) -> bool:
        item = await db.get(PlanItem, item_id)
        if item is None:
            return False
        plan = await db.get(LearningPlan, item.plan_id)
        if plan is None or plan.stu_id != stu_id:
            return False
        await db.delete(item)
        await db.commit()
        return True

    # ── 做题自动核销（practice_service 钩子调用）──────────────

    async def check_and_complete(self, stu_id: int, course_id: int | None,
                                 kg_node_name: str | None, db: AsyncSession) -> int:
        """做题判分+掌握度更新后核对：pending 项 live 掌握度 ≥ target → done。

        返回本次核销条数；任何异常由调用方兜（钩子安静降级不阻断做题）。
        """
        if not course_id or not kg_node_name:
            return 0
        course = await db.get(Course, int(course_id))
        if course is None or course.kg_id is None:
            return 0
        items = list((await db.execute(
            select(PlanItem)
            .join(LearningPlan, LearningPlan.id == PlanItem.plan_id)
            .where(
                LearningPlan.stu_id == stu_id,
                LearningPlan.course_id == int(course_id),
                LearningPlan.status == "active",
                LearningPlan.kg_id == course.kg_id,
                PlanItem.status == "pending",
                PlanItem.kg_node_name == kg_node_name,
            )
        )).scalars().all())
        if not items:
            return 0

        live = (await self._live_map(stu_id, course, db)).get(kg_node_name)
        if live is None:
            return 0

        done = 0
        for it in items:
            plan = await db.get(LearningPlan, it.plan_id)
            anchored_live = (await self._live_map(stu_id, course, db,
                             (plan.plan_detail or {}).get("_node_uids"))).get(kg_node_name)
            if anchored_live is not None and anchored_live >= it.target_mastery:
                it.status = "done"
                it.done_at = _utcnow()
                it.done_reason = "mastery_reached"
                done += 1
        if done:
            await db.commit()
            logger.info(
                f"[PlanService] 计划项自动核销 {done} 条 stu_id={stu_id} "
                f"kg_node_name={kg_node_name} live={live:.2f}"
            )
        return done

    # ── 上期未完成（注入下一期规划输入）───────────────────────

    async def pending_nodes(self, stu_id: int, db: AsyncSession) -> list[str]:
        """当前 active 计划的 pending 知识点清单（去重，保持序）。"""
        items = list((await db.execute(
            select(PlanItem)
            .join(LearningPlan, LearningPlan.id == PlanItem.plan_id)
            .join(Course, Course.course_id == LearningPlan.course_id)
            .where(
                LearningPlan.stu_id == stu_id,
                LearningPlan.status == "active",
                Course.course_name == "数据结构",
                Course.kg_id.is_not(None),
                LearningPlan.kg_id == Course.kg_id,
                PlanItem.status == "pending",
            ).order_by(PlanItem.id.asc())
        )).scalars().all())
        seen: list[str] = []
        for it in items:
            plan = await db.get(LearningPlan, it.plan_id)
            from app.services.course_scope import load_scope
            try:
                _, _, nodes = await load_scope(db, plan.course_id)
            except (ValueError, RuntimeError):
                continue
            node = nodes.get(it.kg_node_name)
            anchor = (plan.plan_detail or {}).get("_node_uids", {}).get(it.kg_node_name)
            if node is None or (anchor and anchor != node.get("uid")):
                continue
            if it.kg_node_name not in seen:
                seen.append(it.kg_node_name)
        return seen
