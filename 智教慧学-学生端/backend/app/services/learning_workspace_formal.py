"""工作台讨论转正式学习：只返回已有任务或待确认目标，不创建任务。"""
from sqlalchemy import select

from app.models.learning_run import LearningRun
from app.services.learning_capabilities import capability_for_section
from app.services.learning_chapter_service import ACTIVE_RUN_STATUSES, RunSnapshot
from app.services.learning_course_status_service import method_progress
from app.services.learning_run_service import LearningRunService
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_topics import policy_for

GOALS = {"bfs": "复习 6.3 图的广度优先遍历（BFS），完成独立验证",
         "circular_queue": "复习 3.3 循环队列计数器，完成独立验证",
         "tree_inorder": "复习 5.3 二叉树的中序遍历，完成独立验证"}
_FORMAL_METHODS = {"bfs": ("6.3 图的遍历", "bfs"), "tree_inorder": ("5.3 二叉树的遍历", "inorder")}


class WorkspaceFormal:
    def __init__(self):
        self.control = LearningRunService()

    async def proposal(self, db, student, course_id, algorithm):
        """按本人未结束任务返回 resume/confirm_goal；不适用的算法返回 None。"""
        await require_answer_tool_access(db, student)
        if not isinstance(algorithm, str) or algorithm not in GOALS:
            return None
        rows = (await db.execute(select(LearningRun).where(
            LearningRun.stu_id == student, LearningRun.course_id == course_id,
            LearningRun.status.in_(ACTIVE_RUN_STATUSES),
        ).order_by(LearningRun.updated_at.desc()).limit(50))).scalars().all()
        for run in rows:
            inputs = run.planning_input or {}
            if algorithm in _FORMAL_METHODS:
                section, method = _FORMAL_METHODS[algorithm]
                anchor = inputs.get("goal_capability") or {}
                section_uid = anchor.get("section_uid") or ""
                snapshot = RunSnapshot(str(run.id), run.scope, run.status, run.node_uid,
                                       run.node_name, inputs, run.updated_at)
                verified_match = any(
                    item.method == method and item.progress.run_id == run.id
                    for item in method_progress(section_uid, capability_for_section(section), [snapshot])
                )
                if not verified_match:
                    continue
                await self.control._catalog(db, run)
            elif not run.scope.startswith("node:") or policy_for(run).get("capability_id") != "queue.circular_counter":
                continue
            else:
                await self.control._catalog(db, run)
            return {"kind": "resume", "run_id": run.id, "goal": run.goal}
        return {"kind": "confirm_goal", "goal": GOALS[algorithm]}
