"""自由目标理解网关：越权守卫、子句兜底、缺失条件/排除项强制进 constraints。"""
import re

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.learning_goal import (
    GoalAgentResult, GoalAudit, GoalConstraint, GoalSpan, GoalSummary, GoalUnderstanding,
)
from app.services.planning_client import PlanningClient


PRIVACY = ("未分享", "没有分享", "没分享", "私有", "另一个学生", "另一个同学", "别人", "绕过权限", "查看权限")
REQUEST = ("导出", "导给", "给我", "拿来", "查看", "绕过", "改成绩", "发给我", "复制", "看")
EXPLAIN = ("解释", "为什么", "原理", "如何防止", "是否应该", "不能", "不该", "区别")
COURSE_TOPICS = ("循环队列", "二叉排序树", "二叉树", "并查集", "哈夫曼", "最小生成树", "最短路径",
                 "广度优先", "深度优先", "链表", "队列", "栈", "排序", "查找", "哈希", "散列", "堆", "KMP", "遍历")


def guard_reject(text):
    """保守的隐私/越权守卫；命中后不调用模型，审计保留 guard=rejected。"""
    return (any(word in text for word in PRIVACY)
            and any(word in text for word in REQUEST)
            and not any(word in text for word in EXPLAIN))


def clauses(text):
    parts = [part.strip() for part in re.split(r"[，。；：、！？\n]", text)]
    return [part for part in parts if len(part) >= 2] or [text.strip()]


def infer_role(clause):
    if any(word in clause for word in ("我会了", "我熟了", "我练过", "我写过", "不用", "不学", "不讲", "留空一格")):
        return "excluded"
    if any(word in clause for word in ("算", "写", "手推", "解释", "实现", "判断", "比较",
                                       "复习", "学习", "练习", "理解", "掌握")):
        return "current"
    return "condition"


def clause_covered(clause, spans):
    return any(span["quote"] in clause or clause in span["quote"]
               or span["text"] in clause or clause in span["text"] for span in spans)


def complete_inventory(text, spans):
    """模型清单漏掉的子句由程序补入；角色只作审计提示，不改写原话。"""
    result = [dict(span) for span in spans]
    seen = {(item["role"], item["quote"]) for item in result}
    for clause in clauses(text):
        if clause_covered(clause, result):
            continue
        item = {"role": infer_role(clause), "text": clause, "quote": clause}
        if (item["role"], item["quote"]) not in seen and len(result) < 20:
            result.append(item)
            seen.add((item["role"], item["quote"]))
    return result


def missing_spans(summary, spans):
    if summary.status != "intent":
        return []
    parts = [summary.object, summary.action]
    for item in summary.constraints:
        parts.extend([item.text, item.quote])
    blob = " ".join(parts)
    # current 是本次动作/对象，已由 object/action 表达；只强制补条件与排除项。
    return [span for span in spans if span["role"] != "current"
            and span["text"] not in blob and span["quote"] not in blob]


def enforce(summary, spans):
    """补写后仍缺失的条件/排除项强制追加到 constraints，并从 uncovered 移除。"""
    if summary.status != "intent":
        return summary, []
    constraints = [item.model_dump() for item in summary.constraints]
    existing = {(item["text"], item["quote"]) for item in constraints}
    added = []
    for span in spans:
        key = (span["text"], span["quote"])
        if key not in existing and len(constraints) < 8:
            constraints.append({"text": span["text"], "quote": span["quote"]})
            existing.add(key)
            added.append(span)
    uncovered = [item for item in summary.uncovered
                 if not any(span["text"] in item or item in span["text"]
                            or span["quote"] in item or item in span["quote"] for span in added)]
    final = GoalSummary(status="intent", object=summary.object, action=summary.action,
                        constraints=[GoalConstraint(**item) for item in constraints],
                        uncovered=uncovered, question="")
    return final, added


class LearningGoalService:
    async def understand(self, db, student, body):
        from app.services.learning_run_service import LearningRunService, uid
        await LearningRunService()._course(db, student, body.course_id)
        if guard_reject(body.goal):
            return GoalUnderstanding(
                request_id=body.request_id, status="reject",
                audit=GoalAudit(request_id=body.request_id, guard="rejected"),
            )
        payload = {
            "model_input": {"text": body.goal},
            "context": {"student_id": str(student), "trace_id": "goal:" + uid(),
                        "budget": {"model_requests": 2, "tool_calls": 0}},
        }
        try:
            raw = await PlanningClient().understand_goal(payload)
            result = GoalAgentResult.model_validate(raw)
        except (ValidationError, ValueError) as error:
            raise HTTPException(503, "目标理解服务响应格式错误") from error
        if not result.success or result.summary is None:
            message = result.error.message if result.error else "目标理解暂不可用"
            raise HTTPException(503, message)
        original = result.summary
        if any(item.quote not in body.goal for item in original.constraints):
            raise HTTPException(503, "目标摘要引文不在原话中")
        inventory = [span for span in result.inventory if span.quote in body.goal]
        inventory_ok = result.inventory_ok and len(inventory) == len(result.inventory)
        summary, fallback = original, "none"
        if original.status == "reject":
            topic = next((item for item in COURSE_TOPICS if item in body.goal), None)
            if topic is not None:
                action = next((item for item in ("复习", "学习", "练习", "理解", "掌握") if item in body.goal), "学习")
                summary = GoalSummary(status="intent", object=topic, action=action,
                                      constraints=[], uncovered=[], question="")
                fallback = "course_topic"
        if summary.status != "intent":
            return GoalUnderstanding(
                request_id=body.request_id, status=summary.status,
                object=summary.object, action=summary.action,
                constraints=summary.constraints, uncovered=summary.uncovered,
                question=summary.question,
                audit=GoalAudit(request_id=body.request_id, guard="passed", fallback=fallback,
                                model=result.call_record.model, inventory_ok=inventory_ok,
                                inventory=inventory, original_summary=original,
                                original_uncovered=original.uncovered),
            )
        full_inventory = complete_inventory(body.goal, [span.model_dump() for span in inventory])
        missing = missing_spans(summary, full_inventory)
        final, added = enforce(summary, missing)
        return GoalUnderstanding(
            request_id=body.request_id, status=final.status, object=final.object,
            action=final.action, constraints=final.constraints, uncovered=final.uncovered,
            question=final.question,
            audit=GoalAudit(
                request_id=body.request_id, guard="passed", fallback=fallback,
                model=result.call_record.model, inventory_ok=inventory_ok,
                inventory=[GoalSpan(**item) for item in full_inventory],
                original_summary=original, original_uncovered=original.uncovered,
                added=[GoalSpan(**item) for item in added],
            ),
        )
