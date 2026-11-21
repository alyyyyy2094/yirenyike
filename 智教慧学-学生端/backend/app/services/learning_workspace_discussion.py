"""用审核导读和可复算变式承接工作台的开放讲解。"""
import re
import unicodedata
from datetime import timezone
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import select

from app.models.learning_run import LearningDiscussionTurn
from app.services.learning_focus_guides import study_points
from app.services.learning_goal_capabilities import METHOD_IDS
from app.services.learning_preview_exposure import preview_signature, record_preview_exposure
from app.services.learning_receipt_coaching import CoachingMessage
from app.services.learning_run_service import LearningRunService, now
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_traversal_diagnosis import traversal_preview
from app.services.learning_workspace_sections import (DiscussionSection, course_index, readable_section, resolve_section,
                                                     section_directory, section_preview, visible_sources)


HISTORY_LIMIT = 48
_SUBJECTS = {
    "bfs_marking": re.compile(r"入队(?:时)?标记|重复入队|入队去重|\bBFS\b|广度优先", re.I),
    "inorder": re.compile(r"中序|左根右"),
}
_EXPLAIN = re.compile(r"讲|解释|为什么|为何|为啥|怎么|如何|不懂|没懂|是什么意思|提示")
_PRACTICE = re.compile(r"变式|变体|出题|考我|(?:给我|再给|再来|来|出|练)(?:我|一)?(?:道|个)?(?:新|练习)?题")
_NO_PRACTICE = re.compile(r"(?:别|不要|不用|先不|暂不)(?:再)?(?:出题|做?变式|练习|考我|给(?:我)?(?:一)?(?:道|个)?(?:新|练习)?题)")
_FORMAL = re.compile(r"^(?:请|帮我|带我|我想|我要|可以)?\s*(?:正式学|开始学|复习|学习|正式练习|独立验证)|确认正式")
_CONTINUES = re.compile(
    r"^(?:那|再|请|可以|能不能|具体|接下来|这道题|这题|原理)?\s*"
    r"(?:怎么(?:推|做|解|想|看)|如何(?:推|做|解)|为什么|为何|为啥|(?:给我)?(?:一点)?提示(?:一下)?|"
    r"再讲(?:一遍|一下)(?:原理)?|(?:具体)?(?:例子|例题|解法|步骤)|举个例子|(?:我)?(?:还是)?(?:不懂|没懂))(?:吗|呢|吧)?[?。! ]*$"
)
_MORE_PRACTICE = re.compile(
    r"^(?:请|那)?\s*(?:再给我|给我|给|再来|来|出|再出|做|练|换题|考我)(?:再)?"
    r"(?:一)?(?:道|个)?(?:新|练习)?(?:题|变式)?(?:吗|呢|吧)?[?。! ]*$"
)
_ANSWER = re.compile(r"^变式(?:我)?选\s*([A-D])[。！! ]*$", re.I)
_BARE_SCOPE = re.compile(r"^(?:请|能不能|先)?(?:讲讲|讲一下|解释一下|介绍一下)\s*(?:排序|查找|数据结构)[。！!？? ]*$")


def _shortest_guide(section):
    if not section.name.startswith("6.5 "):
        return ""
    if section.method == "dijkstra":
        return ("**Dijkstra 怎么做**\n\n适用：单源、边权非负。起点 dist=0，其余为 ∞。"
                "每轮选未确定且 dist 最小的点 u，再对每条邻边做 dist[v]=min(dist[v],dist[u]+w)。"
                "更新时把前驱记为 u；最后从终点沿前驱倒推路径。\n\n"
                "例如有向边 A→B=4、A→C=1、C→B=2、B→D=1、C→D=5，起点 A。"
                "确定 A 后 B=4、C=1；确定 C 后 B=min(4,1+2)=3、D=6；"
                "确定 B 后 D=min(6,3+1)=4。最短路径 A→C→B→D，长度 4。"
                "负权边不能使用这个确定规则。")
    if section.method in ("floyd", "floyd_each"):
        return ("**Floyd 怎么做**\n\n适用：多源最短路。初始化对角线为 0、直连边为权值、无边为 ∞。"
                "按固定顶点顺序，外层枚举中间点 k，逐轮用 D[i,j]=min(D[i,j],D[i,k]+D[k,j]) 更新。"
                "例如 A→B=4、A→C=1、C→B=2，允许经过 C 后 D[A,B]=min(4,1+2)=3。"
                "路径为 A→C→B；若最终某个 D[v,v]<0，则有负环，不能给出有限最短路。")
    if section.focus:
        return ("**无权图最短路怎么做**\n\n先确认每条边按 1 计。BFS 起点距离为 0，首次发现邻点 v 时"
                "记录 dist[v]=dist[u]+1、前驱为 u，并立即标记入队。沿前驱逆推得到路径。"
                "例如无向边 A-B、A-C、B-D、C-D，从 A 出发先得到 B、C 的距离 1，"
                "再由 B 首次发现 D，距离为 2，路径 A→B→D。若邻点顺序改变，等长路径可能不同，距离不变。"
                "边权不同时不能把 BFS 的边数当作加权最短距离。")
    return ("**先判断题型**\n\n无权图的单源最短路用 BFS；非负带权图的单源最短路可用 Dijkstra；"
            "所有点对的最短路可用 Floyd。最小生成树求的是连通所有点的总权，不能替代最短路径。"
            "请指定算法、方向、边权和起点，我可以逐轮计算并画出带权图。")


class DiscussionMessage(CoachingMessage):
    course_id: int = Field(gt=0, lt=2**63, strict=True)
    preview_id: UUID | None = None


def _view(row):
    return {"id": row.request_id, "message": row.message,
            "created_at": row.created_at.replace(tzinfo=timezone.utc).isoformat(),
            **{key: value for key, value in row.result.items() if not key.startswith("_")}}


def _explanation(topic):
    track, point_id = ("bfs", "discovery") if topic == "bfs_marking" else ("tree", "tree_trace")
    point = study_points(track, point_id)[0]
    rule = "中序按「左子树 → 当前节点 → 右子树」访问。" if topic == "inorder" else ""
    return rule + point["key_point"] + "\n\n" + point["example"], {
        "title": point["source_title"], "url": point["url"],
    }


class WorkspaceDiscussion:
    def __init__(self):
        self.control = LearningRunService()

    def _history(self, student, course_id):
        return (select(LearningDiscussionTurn).where(LearningDiscussionTurn.stu_id == student,
                LearningDiscussionTurn.course_id == course_id).order_by(LearningDiscussionTurn.created_at.desc(),
                LearningDiscussionTurn.request_id.desc()))

    async def sections(self, db, student, course_id):
        await self.control._course(db, student, course_id)
        return {"sections": section_directory(await course_index(db, course_id))}

    async def read(self, db, student, course_id):
        await self.control._lock_student(db, student)
        course = await self.control._course(db, student, course_id)
        await require_answer_tool_access(db, student)
        turns = (await db.execute(self._history(student, course_id).limit(HISTORY_LIMIT))).scalars().all()
        preview_id = turns[0].result["active_preview"] if turns else None
        if preview_id and not any(turn.request_id == preview_id for turn in turns):
            preview = await db.get(LearningDiscussionTurn, (student, course_id, preview_id))
            if preview:
                turns = [*turns[:HISTORY_LIMIT - 1], preview]
        chunk_ids = {chunk_id for turn in turns if (chunk_id := turn.result["source"].get("chunk_id")) is not None}
        visible = await visible_sources(db, course, student, chunk_ids)
        return {"turns": [_view(turn) for turn in reversed(turns)
                          if turn.result["source"].get("chunk_id") in visible | {None}]}

    async def reply(self, db, student, body, *, context_section=None):
        await self.control._lock_student(db, student)
        course = await self.control._course(db, student, body.course_id)
        await require_answer_tool_access(db, student)
        request_id = str(body.request_id)
        preview_id = str(body.preview_id) if body.preview_id else None
        key = (student, body.course_id, request_id)
        existing = await db.get(LearningDiscussionTurn, key)
        if existing is not None:
            if existing.message != body.message or existing.result.get("_input_preview") != preview_id:
                raise HTTPException(409, "请求标识已用于另一条消息。")
            chunk_id = existing.result["source"].get("chunk_id")
            if chunk_id is not None and not await visible_sources(db, course, student, {chunk_id}):
                raise HTTPException(409, "这条讲解的教材来源已不可访问。")
            return {"handled": True, "turn": _view(existing)}

        text = unicodedata.normalize("NFKC", body.message)
        latest = (await db.execute(self._history(student, body.course_id).limit(1))).scalars().first()
        subjects = [topic for topic, pattern in _SUBJECTS.items() if pattern.search(text)]
        asks, practice = bool(_EXPLAIN.search(text) or _CONTINUES.fullmatch(text)), bool(_PRACTICE.search(text) and not _NO_PRACTICE.search(text))
        option = _ANSWER.fullmatch(text)
        if preview_id and not option:
            raise HTTPException(422, "请从变式中选择一个选项。")
        if preview_id and (not latest or latest.result["active_preview"] != preview_id):
            raise HTTPException(409, "这道变式已切换，请回到当前变式。")
        if _FORMAL.search(text) or _BARE_SCOPE.fullmatch(text) or not (asks or practice or option):
            return {"handled": False}
        follow_up = bool(option or _CONTINUES.fullmatch(text) or (practice and _MORE_PRACTICE.fullmatch(text)))
        section = None
        if context_section and re.match(r"^(?:本节|这节|这个方法|这一步|这里)", text):
            section, clarification = resolve_section(await course_index(db, body.course_id), body.course_id, "讲讲 " + context_section)
            if not section:
                return {"handled": True, "reply": clarification or "原任务的确认范围已不可定位，请核对任务后再问。"}
            follow_up = False
        elif follow_up and latest:
            topic = latest.result["topic"]
            if target := latest.result.get("section"):
                index = await course_index(db, body.course_id)
                if (index.nodes_by_uid.get(target["uid"]) or {}).get("name") != target["name"]:
                    raise HTTPException(409, "课程小节已变更，请重新选择小节。")
                section = DiscussionSection(target["uid"], target["name"], target["method"], target["focus"])
        elif not follow_up:
            section, clarification = resolve_section(await course_index(db, body.course_id), body.course_id, text)
            if clarification:
                return {"handled": True, "reply": clarification}
        if not section and not subjects and context_section and (not latest or not follow_up) and re.fullmatch(
                r"(?:本节|这节|这个方法|这一步|这里)?(?:的)?(?:具体)?(?:怎么做|怎么解|怎么推|如何解题|解法|举个例子)[吗呢？?。! ]*", text):
            section, clarification = resolve_section(await course_index(db, body.course_id), body.course_id, "讲讲 " + context_section)
            if clarification:
                return {"handled": True, "reply": clarification}
        if len(subjects) > 1 and not follow_up:
            return {"handled": True, "reply": "这条消息提到了多个方法。请先选一个具体对象。"}
        if section and section.method in {"bfs", "inorder"} and subjects and not follow_up:
            section = None
        if section:
            topic = f"section:{section.uid}:{section.method}:{section.focus}"
        elif subjects:
            topic = subjects[0]
        elif latest and follow_up:
            topic = latest.result["topic"]
        elif not latest and (practice or option):
            return {"handled": True, "reply": "想练哪个小节？可以从课程目录选择，也可以说「给我一道中序遍历题」。"}
        else:
            return {"handled": False}

        active = latest.result.get("active_preview") if latest and latest.result["topic"] == topic else None
        material = await readable_section(db, course, student, section) if section else _explanation(topic)
        if material is None:
            return {"handled": True, "reply": f"{section.name} 暂无你可以访问的匹配教材。请检查课程资料后重试。"}
        explanation, source = material
        guide = _shortest_guide(section) if section else ""
        definition_only = re.search(r"定义|是什么|概念", text) and not re.search(r"怎么|如何|步骤|例|解法|推|计算", text)
        worked = None
        if section and asks and not active and not definition_only:
            if guide:
                explanation = guide + "\n\n" + explanation
            elif section.can_practice and not practice:
                worked = await section_preview(db, body.course_id, student, section, request_id, worked=True)
                if worked:
                    explanation = worked[1]["walkthrough"] + "\n\n" + explanation
        result = {"topic": topic, "reply": explanation, "source": source,
                  "active_preview": active, "_input_preview": preview_id}
        if worked:
            # 与自测共用曝光记录；已讲解的规则变式不能再充当正式独立验证。
            result["_practice"] = worked[1]
        if section:
            result["section"] = section.snapshot()
            base = section.capability.capability_id
            result["_capability_id"] = (METHOD_IDS.get(section.method, f"{base}:{section.method}")
                                        if section.method else base)
        if active and follow_up:
            original = await db.get(LearningDiscussionTurn, (student, body.course_id, active))
            chunk_id = original.result["source"].get("chunk_id")
            if chunk_id is not None and not await visible_sources(db, course, student, {chunk_id}):
                raise HTTPException(409, "这道变式的教材来源已不可访问，请重新选题。")
        if option:
            if not active:
                raise HTTPException(409, "这道变式已切换，请回到当前变式。")
            prompt = original.result["_practice"]
            result["reply"] = ("变式答对了。" if option[1].upper() == prompt["answer"]
                               else "这个选项还不对。" + prompt["hint"])
        elif practice:
            if section and not section.can_practice:
                preview = None
                result["reply"] += "\n\n当前工作台只提供这个方法的教材摘读，暂无与它匹配的自测。"
            elif section:
                preview = await section_preview(db, body.course_id, student, section, request_id)
                if not preview:
                    result["reply"] += "\n\n可用变式需要留给正式独立验证，当前没有可分配的自测题。"
            else:
                question, hint, answer = traversal_preview("bfs" if topic == "bfs_marking" else "tree",
                                                           request_id, discovery=topic == "bfs_marking")
                # 结构签名进入曝光集合；答案只留在私有字段，由 _view 在返回前剥离。
                signature = preview_signature(str(question.get("question") or ""))
                preview = question, {"hint": hint, "answer": answer, "variant_id": signature}
                await record_preview_exposure(
                    db, student=student, course_id=body.course_id,
                    source_kind="discussion_preview", source_id=request_id,
                    section_uid=section.uid if section else None,
                    variant_signature=signature,
                )
            if preview:
                result.update(active_preview=request_id, preview=preview[0], _practice=preview[1])
            if preview and not asks and not section:
                result["reply"] = "先试这道变式。选完可以接着问该怎么推。"
        elif active and follow_up and not re.search(r"原理|刚才.{0,4}规则|再讲", text):
            result["reply"] = original.result["_practice"]["hint"]
        else:
            result["active_preview"] = None

        row = LearningDiscussionTurn(stu_id=student, course_id=body.course_id, request_id=request_id,
                                     message=body.message, result=result, created_at=now())
        db.add(row)
        response = _view(row)
        await db.commit()
        return {"handled": True, "turn": response}
