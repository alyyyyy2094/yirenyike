"""Practice 业务逻辑层 — 题库与做题记录"""

from app.core.account_scope import service_headers
from app.core.unit_of_work import commit_or_flush
import logging
import random
import re
from typing import Optional
from fastapi import HTTPException
from sqlalchemy import select, and_, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.question import Question
from app.models.exercise_record import ExerciseRecord
from app.models.course import Course
from app.models.learning import StudentKnowledgeMastery
from app.services.kg_identity import identity_clause, same_identity
from app.services.learning_result_rules import (
    PASS_SCORE,
    SKIPPED_ANSWER_SENTINEL,
    latest_state,
)
from app.services.kg_node import resolve_graph_node
from app.services.question_lint import lint_question
from app.schemas.practice import (
    QuestionCreate,
    QuestionResponse,
    ExerciseRecordCreate,
    ExerciseRecordResponse,
    ExerciseRecordListResponse,
)

logger = logging.getLogger(__name__)

OBJECTIVE_TYPES = {"single_choice", "multiple_choice", "T_or_F", "choice", "true_false"}
FILL_TYPES = {"Fill_blanks", "fill_Blanks", "fill_blanks"}
QA_TYPES = {"Q_A", "q_a"}
PASS_SCORE = PASS_SCORE
# 跳过落痕哨兵（跳过沉底立项 M1）：未判分行记"已见未做"，抽题池据此沉底；
# 不是作答——不写掌握度/不入错题与复习队列
SKIPPED_ANSWER_SENTINEL = SKIPPED_ANSWER_SENTINEL

# AI 出题草稿入库的题型归一（ai 侧 question_gen 已净化的第二道防线——草稿经前端回传可能被改）
_INGEST_TYPE_ALIASES = {
    "fill_blank": "Fill_blanks", "fill_Blanks": "Fill_blanks", "fill_blanks": "Fill_blanks",
    "T_or_F": "true_false", "choice": "single_choice", "q_a": "Q_A",
}
_INGEST_KNOWN_TYPES = OBJECTIVE_TYPES | FILL_TYPES | QA_TYPES


class QAScoreUnavailableError(RuntimeError):
    """简答题 AI 评分服务不可用（重试后仍失败）——本次提交不落库（失败=未提交）。"""


class PracticeService:
    async def create_question(self, data: QuestionCreate, db: AsyncSession) -> QuestionResponse:
        kg_id = await self._get_course_kg_id(data.course_id, db)
        if data.kg_node_name:
            name, uid = await resolve_graph_node(
                kg_id, data.kg_node_name, db, subject="题目",
            )
            if data.kg_node_uid and data.kg_node_uid != uid:
                raise HTTPException(409, "题目知识点 UID 与当前图谱不一致")
            data = data.model_copy(update={"kg_node_name": name, "kg_node_uid": uid})
        question = Question(
            question_description=data.question_description,
            question_answer=data.question_answer,
            question_options=data.question_options,
            option_misconceptions=data.option_misconceptions,
            question_type=data.question_type,
            question_difficulty=data.question_difficulty,
            question_explanation=data.question_explanation,
            course_id=data.course_id,
            kg_id=kg_id,
            kg_node_name=data.kg_node_name,
            kg_node_uid=data.kg_node_uid,
        )
        db.add(question)
        await commit_or_flush(db)
        await db.refresh(question)
        return QuestionResponse.model_validate(question)

    async def ingest_questions(self, db: AsyncSession, items: list, course_id: Optional[int] = None) -> dict:
        """AI 出题草稿确认入库（pending_confirm 落库口，视频笔记出题/覆盖缺口补题共用）。

        服务端二次净化：题型归一白名单（Fill_blanks 等码不对齐会导致提交判分直接
        ValueError）、单选/多选选项-答案一致性、判断题答案白名单、难度 clamp——
        不合格草稿逐题跳过并在 skipped 明牌，不影响同批其他题。课程缺省取首课程
        （与每日一题冷启动同款查询）；kg_id 随课程继承（做题闭环从题继承归属）。
        """
        if course_id is not None:
            course = (await db.execute(
                select(Course).where(Course.course_id == course_id)
            )).scalar_one_or_none()
            if course is None:
                raise ValueError("课程不存在")
        else:
            course = (await db.scalars(
                select(Course).where(Course.course_name == "数据结构").order_by(Course.course_id).limit(1)
            )).first()
            if course is None:
                raise ValueError("尚无课程，无法入库")
        if course.course_name != "数据结构":
            raise ValueError("仅支持数据结构课程")
        from app.services.course_scope import load_scope
        from app.services.question_validation import validate_batch
        course, _, nodes = await load_scope(db, course.course_id, lock=True)
        validation = await validate_batch(db, items, course.course_id)
        ingested, skipped, warnings = 0, [], []
        for idx, item in enumerate(items):
            name = (item.kg_node_name or "").strip() or None
            expected_graph = getattr(item, "kg_id", None)
            expected_uid = getattr(item, "kg_node_uid", None)
            resolver = getattr(nodes, "resolve", None)
            node = resolver(name, expected_uid) if resolver is not None else (
                nodes.get(name) if name else None
            )
            if name and node is None:
                skipped.append({"index": idx, "reason": "invalid_node_identity"})
                continue
            if node is not None:
                name = str(node.get("name") or "").strip() or name
            if name and not (node or {}).get("uid"):
                # 新写入的挂接题必须有稳定 UID；旧图节点需先完成 UID 回填/重建。
                skipped.append({"index": idx, "reason": "missing_node_uid"})
                continue
            if ((expected_graph is not None and expected_graph != course.kg_id)
                    or (expected_uid and node and node.get("uid") and expected_uid != node["uid"])):
                skipped.append({"index": idx, "reason": "stale_graph_identity"})
                continue
            qtype = _INGEST_TYPE_ALIASES.get(item.question_type, item.question_type)
            description = (item.question_description or "").strip()
            answer = (item.question_answer or "").strip()
            if qtype not in _INGEST_KNOWN_TYPES or not description or not answer:
                skipped.append({"index": idx, "reason": "invalid_type_or_empty"})
                continue
            options = item.question_options
            if qtype in ("single_choice", "multiple_choice"):
                if not isinstance(options, list):
                    skipped.append({"index": idx, "reason": "invalid_choice_options"})
                    continue
                options = [str(o).strip() for o in (options or []) if str(o).strip()]
                if len(options) < 2 or not self._letters_in_options(answer, options):
                    skipped.append({"index": idx, "reason": "options_answer_mismatch"})
                    continue
            elif qtype in FILL_TYPES and isinstance(options, dict):
                options = {key: options[key] for key in ('accepted_answers', 'case_sensitive',
                    'keyword_answers', 'match_modes') if key in options}
            else:
                options = None
            if qtype == "true_false" and answer.casefold() not in ("true", "false"):
                skipped.append({"index": idx, "reason": "invalid_tf_answer"})
                continue
            try:
                difficulty = int(item.question_difficulty or 3)
            except (TypeError, ValueError):
                difficulty = 3
            db.add(Question(
                question_description=description[:800],
                question_answer=answer[:400],
                question_options=options,
                option_misconceptions=(item.option_misconceptions
                                       if isinstance(getattr(item, "option_misconceptions", None), dict)
                                       else None),
                question_type=qtype,
                question_difficulty=max(1, min(difficulty, 5)),
                question_explanation=(item.question_explanation or "").strip() or None,
                course_id=course.course_id,
                kg_id=course.kg_id,
                kg_node_name=name or None,
                kg_node_uid=node.get("uid") if node else None,
            ))
            ingested += 1
            # 选项质量 lint（卷题入库规范清理立项 M2）：已入库，提醒随响应透出供前端明牌
            for w in lint_question(qtype, description, options, answer):
                warnings.append({"index": idx, "warning": w})
            check = validation[idx] if idx < len(validation) else {}
            if check.get("status") in {"needs_review", "rejected"}:
                warnings.append({
                    "index": idx,
                    "warning": "独立校验：" + "；".join(check.get("reasons") or []),
                    "validation": check.get("status"),
                })
        await commit_or_flush(db)
        return {"ingested": ingested, "skipped": skipped,
                "warnings": warnings, "validation": validation,
                "course_id": course.course_id}

    @staticmethod
    def _with_misconception(response: ExerciseRecordResponse, question: Question,
                            stu_answer: str) -> ExerciseRecordResponse:
        """错答时按所选选项返回误区假设；只是反馈，不改判分和掌握度。"""
        if response.do_isTrue is not False:
            return response
        mapping = question.option_misconceptions
        if not isinstance(mapping, dict):
            return response
        letters = re.findall(r"[A-Za-z]", (stu_answer or "").upper())
        for letter in letters:
            value = mapping.get(letter) or mapping.get(letter.upper())
            if isinstance(value, dict):
                claim = str(value.get("claim") or value.get("description") or "").strip()
                mid = str(value.get("id") or "").strip() or None
            elif isinstance(value, str):
                claim, mid = value.strip(), None
            else:
                continue
            if claim or mid:
                return response.model_copy(update={
                    "misconception": claim[:300] or None,
                    "misconception_id": mid[:80] if mid else None,
                })
        return response

    @staticmethod
    def _letters_in_options(answer: str, options: list[str]) -> bool:
        """客观题答案字母必须能在选项前缀里找到（"B" ↔ "B. xxx"），防答案悬空"""
        letters = set(re.findall(r"[A-Za-z]", answer.upper()))
        if not letters:
            return False
        option_letters = {
            m.group(1)
            for o in options
            for m in [re.match(r"\s*([A-Za-z])[\.、]?", o)]
            if m
        }
        return letters <= option_letters

    async def list_questions(
        self,
        db: AsyncSession,
        course_id: Optional[int] = None,
        kg_node_name: Optional[str] = None,
        difficulty: Optional[int] = None,
        kg_node_uid: Optional[str] = None,
    ) -> list[QuestionResponse]:
        query = select(Question)
        if course_id is not None:
            query = query.where(Question.course_id == course_id)
        if kg_node_name is not None or kg_node_uid is not None:
            query = query.where(identity_clause(Question, kg_node_name, kg_node_uid))
        if difficulty is not None:
            query = query.where(Question.question_difficulty == difficulty)
        result = await db.execute(query.order_by(Question.question_id))
        questions = result.scalars().all()
        return [QuestionResponse.model_validate(q) for q in questions]

    async def get_question_by_id(self, question_id: int, db: AsyncSession) -> Optional[QuestionResponse]:
        result = await db.execute(select(Question).where(Question.question_id == question_id))
        question = result.scalar_one_or_none()
        if question is None:
            return None
        return QuestionResponse.model_validate(question)

    async def submit_exercise(
        self, stu_id: int, data: ExerciseRecordCreate, db: AsyncSession, *, commit: bool = True, apply_effects: bool = True
    ) -> ExerciseRecordResponse:
        """提交答案并存入 exercise_records，根据题目类型处理 do_score / do_isTrue / iserror_firstly。

        规则（依据 questions.question_type）：
        - single_choice / multiple_choice / T_or_F：do_isTrue 生效（比较答案），do_score 置 null；
        - Fill_blanks：do_score 按空给分（满分/填空总数 × 填对数量），do_isTrue 置 null；
        - Q_A：do_score 由大模型根据题目答案对比学生回答酌情给分（满分 10 分，float），do_isTrue 置 null；
          评分失败重试一次，仍失败抛 QAScoreUnavailableError（接口 503，本次提交不落库——失败=未提交）。

        iserror_firstly（首次作答是否错误）采用历史首次判定：
        - 客观题：首次作答做错为 true；
        - 主观题（Fill_blanks / Q_A）：首次作答得分低于 6 分为 true。
        若该题此前已做过，则保留首次作答时的判定结果，不因本次重做而改变。

        kg_id / kg_node_name 一律从 questions 表继承，不依赖前端传参。
        """
        # 从数据库查询题目信息，获取正确答案与知识点归属
        question_result = await db.execute(
            select(Question).where(Question.question_id == data.question_id)
        )
        question = question_result.scalar_one_or_none()
        if question is None:
            raise ValueError(f"题目不存在: question_id={data.question_id}")

        # 做题记录中的归属信息一律以题库为准，避免前端传参污染闭环。
        course_id = question.course_id
        # 未绑定图的历史题保持未知身份；不能把旧作答/掌握度猜挂到课程当前图。
        kg_id = question.kg_id
        kg_node_name = question.kg_node_name
        kg_node_uid = question.kg_node_uid
        question_type = question.question_type
        question_difficulty = question.question_difficulty
        # P3 过程信号：本次作答是否用了提示/讲解（仅标注，不进 kg_degree）
        assisted = bool((data.hint_level or 0) > 0 or data.used_lecture)

        do_isTrue = None
        do_score = None

        if question_type in OBJECTIVE_TYPES:
            # 客观题：比较学生答案与正确答案，do_isTrue 生效，do_score 置 null
            do_isTrue = self._answers_equal(question.question_answer, data.do_stu_answer, question_type)
            do_score = None
        elif question_type in FILL_TYPES:
            # 填空题：按空给分，do_score 生效，do_isTrue 置 null
            do_score = self._score_fill_blanks(
                question.question_answer, data.do_stu_answer, question.question_options
            )
            do_isTrue = None
        elif question_type in QA_TYPES:
            # 简答题：大模型评分，do_score 生效，do_isTrue 置 null
            do_score = await self._score_qa(
                question.question_description,
                question.question_answer,
                data.do_stu_answer,
            )
            do_isTrue = None
        else:
            raise ValueError(f"不支持的题目类型: {question_type}")

        # 检查是否已存在相同 question_id + stu_id 的记录
        existing_result = await db.execute(
            select(ExerciseRecord).where(
                ExerciseRecord.question_id == data.question_id,
                ExerciseRecord.stu_id == stu_id,
            )
            .order_by(ExerciseRecord.do_id.desc())
            .limit(1)
        )
        existing_record = existing_result.scalar_one_or_none()

        if existing_record:
            # 已存在则更新作答内容和判定结果，但保留首次作答的 iserror_firstly
            existing_record.do_stu_answer = data.do_stu_answer
            existing_record.do_isTrue = do_isTrue
            existing_record.do_score = do_score
            existing_record.kg_id = kg_id
            existing_record.kg_node_name = kg_node_name
            existing_record.kg_node_uid = kg_node_uid or existing_record.kg_node_uid
            existing_record.course_id = course_id
            existing_record.question_type = question_type
            existing_record.question_difficulty = question_difficulty
            existing_record.assisted = assisted
            await commit_or_flush(db) if commit else await db.flush()
            await db.refresh(existing_record)
            if not apply_effects:
                return self._with_misconception(
                    ExerciseRecordResponse.model_validate(existing_record), question, data.do_stu_answer,
                )
            # 更新知识点掌握度（做题闭环）
            await self._update_mastery(
                stu_id=stu_id,
                course_id=course_id,
                kg_id=kg_id,
                kg_node_name=kg_node_name,
                question_type=question_type,
                do_score=do_score,
                do_isTrue=do_isTrue,
                db=db,
                kg_node_uid=kg_node_uid,
                difficulty=question_difficulty,
                assisted=assisted,
                question_id=data.question_id,
            )
            # 入 SM-2 复习队列（P1 巩固闭环）——放在响应序列化之后：
            # enqueue 的唯一约束冲突回滚会使 session 内实例过期，若先入队再序列化
            # 会令 ExerciseRecordResponse 取属性时抛 MissingGreenlet（实测 Q30 重复错答 400）
            response = self._with_misconception(
                ExerciseRecordResponse.model_validate(existing_record), question, data.do_stu_answer,
            )
            await self._enqueue_review(
                stu_id=stu_id,
                question_id=data.question_id,
                kg_node_name=kg_node_name,
                do_isTrue=do_isTrue,
                do_score=do_score,
                db=db,
            )
            await self._invalidate_daily_profile(stu_id=stu_id, db=db)
            return response
        else:
            # 不存在则创建新记录，本次即首次作答，判定 iserror_firstly
            iserror_firstly = self._judge_first_error(
                question_type, do_isTrue, do_score
            )
            record = ExerciseRecord(
                question_id=data.question_id,
                stu_id=stu_id,
                kg_id=kg_id,
                course_id=course_id,
                kg_node_name=kg_node_name,
                kg_node_uid=kg_node_uid,
                question_type=question_type,
                question_difficulty=question_difficulty,
                assisted=assisted,
                do_stu_answer=data.do_stu_answer,
                do_score=do_score,
                do_isTrue=do_isTrue,
                iserror_firstly=iserror_firstly,
            )
            db.add(record)
            await commit_or_flush(db) if commit else await db.flush()
            await db.refresh(record)
            if not apply_effects:
                return self._with_misconception(
                    ExerciseRecordResponse.model_validate(record), question, data.do_stu_answer,
                )
            # 更新知识点掌握度（做题闭环）
            await self._update_mastery(
                stu_id=stu_id,
                course_id=course_id,
                kg_id=kg_id,
                kg_node_name=kg_node_name,
                question_type=question_type,
                do_score=do_score,
                do_isTrue=do_isTrue,
                db=db,
                kg_node_uid=kg_node_uid,
                difficulty=question_difficulty,
                assisted=assisted,
                question_id=data.question_id,
            )
            # 入 SM-2 复习队列（P1 巩固闭环）——同上，先序列化响应再入队
            response = self._with_misconception(
                ExerciseRecordResponse.model_validate(record), question, data.do_stu_answer,
            )
            await self._enqueue_review(
                stu_id=stu_id,
                question_id=data.question_id,
                kg_node_name=kg_node_name,
                do_isTrue=do_isTrue,
                do_score=do_score,
                db=db,
            )
            await self._invalidate_daily_profile(stu_id=stu_id, db=db)
            return response

    @staticmethod
    async def other_ability_problem_exists(
        db: AsyncSession, stu_id: int, course_id: int, question_id: int | None,
        kg_node_uid: str | None, kg_node_name: str | None,
    ) -> bool:
        """同一节点是否已有另一道题的独立做对证据（用于 transfer/steady 判定）。"""
        try:
            if question_id is None:
                return False
            criteria = [
                ExerciseRecord.stu_id == stu_id,
                ExerciseRecord.course_id == course_id,
                ExerciseRecord.question_id != question_id,
                ExerciseRecord.assisted.is_not(True),
                or_(ExerciseRecord.do_isTrue.is_(True), ExerciseRecord.do_score >= PASS_SCORE),
            ]
            if kg_node_uid:
                criteria.append(ExerciseRecord.kg_node_uid == kg_node_uid)
            elif kg_node_name:
                criteria.append(ExerciseRecord.kg_node_name == kg_node_name)
            else:
                return False
            found = await db.scalar(select(ExerciseRecord.do_id).where(*criteria).limit(1))
            return found is not None
        except Exception:
            return False

    async def _update_mastery(
        self,
        stu_id: int,
        course_id: int,
        kg_id: int | None,
        kg_node_name: str | None,
        question_type: str,
        do_score: float | None,
        do_isTrue: bool | None,
        db: AsyncSession,
        kg_node_uid: str | None = None,
        difficulty: int | None = None,
        assisted: bool = False,
        question_id: int | None = None,
    ) -> None:
        """做题提交后更新学生知识点掌握度（闭环：做题→知识点→小节→章节→学科）。

        掌握度更新失败不应阻断做题提交，仅记录日志。
        """
        try:
            from app.services.mastery_service import MasteryService, MasteryIdentityConflictError
            correct = (do_isTrue if isinstance(do_isTrue, bool)
                       else bool(do_score is not None and do_score >= PASS_SCORE))
            different_shape = False
            if not assisted and correct:
                different_shape = await self.other_ability_problem_exists(
                    db, stu_id, course_id, question_id, kg_node_uid, kg_node_name)
            await MasteryService().update_knowledge_mastery(
                stu_id=stu_id,
                course_id=course_id,
                kg_id=kg_id,
                kg_node_name=kg_node_name,
                question_type=question_type,
                do_score=do_score,
                do_isTrue=do_isTrue,
                db=db,
                kg_node_uid=kg_node_uid,
                difficulty=difficulty,
                ability_dimensions=("understand", "operate"),
                ability_assisted=assisted,
                ability_different_shape=different_shape,
                ability_source_id=question_id,
            )
        except MasteryIdentityConflictError:
            logger.warning(
                "[PracticeService] 跳过掌握度更新：既有账本身份冲突 stu_id=%s course_id=%s node=%s",
                stu_id, course_id, kg_node_name,
            )
        except Exception as e:
            logger.error(
                f"[PracticeService] 更新知识点掌握度失败 stu_id={stu_id} "
                f"kg_node_name={kg_node_name}: {e}",
                exc_info=True,
            )

    async def _enqueue_review(
        self,
        stu_id: int,
        question_id: int,
        kg_node_name: str | None,
        do_isTrue: bool | None,
        do_score: float | None,
        db: AsyncSession,
    ) -> None:
        """做题提交后入 SM-2 复习队列（P1 巩固闭环）。

        判错口径与错题一致（客观题 do_isTrue=False；主观题 <6 分）；错题立即到期。
        入队失败不阻断做题提交，仅记录日志。
        """
        try:
            wrong = (do_isTrue is False) or (do_score is not None and do_score < 6)
            from app.services.consolidation_service import ReviewService
            await ReviewService().enqueue(
                stu_id=stu_id,
                db=db,
                question_id=question_id,
                kg_node_name=kg_node_name,
                wrong=wrong,
            )
        except Exception as e:
            logger.error(
                f"[PracticeService] 复习队列入队失败 stu_id={stu_id} "
                f"question_id={question_id}: {e}",
                exc_info=True,
            )

    async def _invalidate_daily_profile(self, stu_id: int, db: AsyncSession) -> None:
        """做题后失效当日画像快照（每日触达答完回刷）：下次拉取惰性重算。

        只失效画像不动作答；失败安静降级不阻断做题提交（与 SM-2 入队同纪律）。
        """
        try:
            from app.services.daily_service import DailyService
            await DailyService().invalidate_today(stu_id, db)
        except Exception as e:
            logger.error(
                f"[PracticeService] 当日画像失效失败 stu_id={stu_id}: {e}",
                exc_info=True,
            )

    async def _get_course_kg_id(self, course_id: int, db: AsyncSession) -> int | None:
        result = await db.execute(select(Course.kg_id).where(Course.course_id == course_id))
        return result.scalar_one_or_none()

    @classmethod
    def _answers_equal(cls, standard_answer: str, stu_answer: str, question_type: str) -> bool:
        if question_type == "multiple_choice":
            return (
                cls._normalize_choice_answer(standard_answer, split_chars=True)
                == cls._normalize_choice_answer(stu_answer, split_chars=True)
            )
        return standard_answer.strip().casefold() == stu_answer.strip().casefold()

    @staticmethod
    def _normalize_choice_answer(answer: str, split_chars: bool = False) -> tuple[str, ...]:
        cleaned = (
            answer.replace("，", ",")
            .replace("、", ",")
            .replace("；", ",")
            .replace(";", ",")
            .replace("|", ",")
            .replace(" ", "")
        )
        if "," in cleaned:
            parts = [part.strip().casefold() for part in cleaned.split(",") if part.strip()]
        elif split_chars:
            parts = [ch.casefold() for ch in cleaned if ch.strip()]
        else:
            parts = [cleaned.casefold()] if cleaned else []
        return tuple(sorted(parts))

    @staticmethod
    def _score_fill_blanks(question_answer: str, stu_answer: str, options=None) -> float:
        """填空题按空给分：得分 =（满分 10 / 填空总数）× 填对数量。

        约定：question_answer 与 do_stu_answer 均用英文逗号 "," 分隔多个空，
        逐空保守归一格式、匹配明确术语别名及题库配置的accepted_answers；
        不自动忽略代码大小写、符号/单位或顺序，空标准答案拒绝判分。
        """
        from app.services.fill_grading import score_fill
        return score_fill(question_answer, stu_answer, options)

    async def _score_qa(
        self, question_description: str, question_answer: str, stu_answer: str
    ) -> float:
        """简答题大模型评分：根据题目答案对比学生回答酌情给分（满分 10 分，float）。

        失败语义（2026-10-09）：调用失败重试一次，仍失败抛 QAScoreUnavailableError，
        本次提交不落库（失败=未提交）——静默落 0 分会污染掌握度与错题账本。
        评分为 0 是有效评分结果（学生答错了），与"评分失败"是两回事。
        """
        import httpx
        from app.core.config import settings

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(trust_env=False, timeout=60.0) as client:
                    resp = await client.post(
                        f"{settings.AI_SERVICE_URL}/analysis/qa_score",
                        headers=service_headers(),
                        json={
                            "question_description": question_description,
                            "question_answer": question_answer,
                            "stu_answer": stu_answer,
                        },
                    )
                    resp.raise_for_status()
                    result = resp.json()
                    import math
                    if not isinstance(result, dict):
                        raise ValueError("评分响应必须是对象")
                    if result.get("reason") in ("评分失败，默认 0 分", "解析失败"):
                        raise ValueError("AI 返回旧版失败占位")
                    score = result.get("score")
                    if isinstance(score, bool) or not isinstance(score, (int, float)):
                        raise ValueError("评分必须是数字")
                    if not math.isfinite(score) or not 0 <= score <= 10:
                        raise ValueError("评分必须在0至10之间且有限")
                    return round(float(score), 2)
            except Exception as e:
                last_error = e
                logger.warning(
                    "[PracticeService] Q_A 大模型评分失败（第 %d 次尝试）: %s", attempt + 1, e
                )
        logger.error(
            "[PracticeService] Q_A 大模型评分重试后仍失败，本次提交按未保存处理: %s",
            last_error,
        )
        raise QAScoreUnavailableError(
            "AI 评分服务暂不可用，本次提交未保存，请稍后重试"
        ) from last_error

    @staticmethod
    def _judge_first_error(
        question_type: str, do_isTrue: bool | None, do_score: float | None
    ) -> bool:
        """判定首次作答是否错误。

        - 客观题：do_isTrue 为 False 即首次做错；
        - 主观题（Fill_blanks / Q_A）：得分低于 6 分为首次做错。
        """
        objective_types = {"single_choice", "multiple_choice", "T_or_F", "choice", "true_false"}
        if question_type in objective_types:
            return do_isTrue is False
        # 主观题：得分低于 6 分为错
        return do_score is not None and do_score < 6.0

    async def get_student_exercise_records(
        self, stu_id: int, db: AsyncSession
    ) -> list[ExerciseRecordListResponse]:
        """获取当前学生的所有做题记录（含题目题干和学科名称），按时间倒序"""
        result = await db.execute(
            select(ExerciseRecord, Question.question_description, Course.course_name)
            .join(Question, ExerciseRecord.question_id == Question.question_id)
            .join(Course, ExerciseRecord.course_id == Course.course_id, isouter=True)
            .where(ExerciseRecord.stu_id == stu_id)
            .order_by(ExerciseRecord.created_at.desc())
        )
        rows = result.all()
        records = []
        for record, question_description, course_name in rows:
            records.append(
                ExerciseRecordListResponse(
                    do_id=record.do_id,
                    question_id=record.question_id,
                    question_description=question_description,
                    course_name=course_name,
                    question_type=record.question_type,
                    question_difficulty=record.question_difficulty,
                    do_stu_answer=record.do_stu_answer,
                    do_score=record.do_score,
                    do_isTrue=record.do_isTrue,
                    kg_node_name=record.kg_node_name,
                    kg_node_uid=record.kg_node_uid,
                    created_at=record.created_at,
                )
            )
        return records

    async def get_student_exercise_records_by_course(
        self, stu_id: int, course_id: int, db: AsyncSession
    ) -> list[ExerciseRecordListResponse]:
        """获取当前学生在指定学科下的做题记录"""
        result = await db.execute(
            select(ExerciseRecord, Question.question_description, Course.course_name)
            .join(Question, ExerciseRecord.question_id == Question.question_id)
            .join(Course, ExerciseRecord.course_id == Course.course_id, isouter=True)
            .where(
                and_(
                    ExerciseRecord.stu_id == stu_id,
                    ExerciseRecord.course_id == course_id,
                )
            )
            .order_by(ExerciseRecord.created_at.desc())
        )
        rows = result.all()
        records = []
        for record, question_description, course_name in rows:
            records.append(
                ExerciseRecordListResponse(
                    do_id=record.do_id,
                    question_id=record.question_id,
                    question_description=question_description,
                    course_name=course_name,
                    question_type=record.question_type,
                    question_difficulty=record.question_difficulty,
                    do_stu_answer=record.do_stu_answer,
                    do_score=record.do_score,
                    do_isTrue=record.do_isTrue,
                    kg_node_name=record.kg_node_name,
                    kg_node_uid=record.kg_node_uid,
                    created_at=record.created_at,
                )
            )
        return records

    async def get_student_wrong_records_by_course(
        self, stu_id: int, course_id: int, db: AsyncSession
    ) -> list[ExerciseRecordListResponse]:
        """获取当前学生在指定学科下的错题记录（仅 do_isTrue=False）"""
        result = await db.execute(
            select(ExerciseRecord, Question.question_description, Course.course_name)
            .join(Question, ExerciseRecord.question_id == Question.question_id)
            .join(Course, ExerciseRecord.course_id == Course.course_id, isouter=True)
            .where(
                and_(
                    ExerciseRecord.stu_id == stu_id,
                    ExerciseRecord.course_id == course_id,
                    self._wrong_record_condition(),
                )
            )
            .order_by(ExerciseRecord.created_at.desc())
        )
        rows = result.all()
        records = []
        for record, question_description, course_name in rows:
            records.append(
                ExerciseRecordListResponse(
                    do_id=record.do_id,
                    question_id=record.question_id,
                    question_description=question_description,
                    course_name=course_name,
                    question_type=record.question_type,
                    question_difficulty=record.question_difficulty,
                    do_stu_answer=record.do_stu_answer,
                    do_score=record.do_score,
                    do_isTrue=record.do_isTrue,
                    kg_node_name=record.kg_node_name,
                    kg_node_uid=record.kg_node_uid,
                    created_at=record.created_at,
                )
            )
        return records

    async def get_student_wrong_records_grouped(
        self, stu_id: int, db: AsyncSession
    ) -> dict:
        """获取当前学生所有错题，按 course_id 分组。

        返回格式：{ course_id: { course_name, records: [...] } }
        """
        result = await db.execute(
            select(ExerciseRecord, Question.question_description, Course.course_name)
            .join(Question, ExerciseRecord.question_id == Question.question_id)
            .join(Course, ExerciseRecord.course_id == Course.course_id, isouter=True)
            .where(
                and_(
                    ExerciseRecord.stu_id == stu_id,
                    self._wrong_record_condition(),
                )
            )
            .order_by(ExerciseRecord.created_at.desc())
        )
        rows = result.all()
        grouped: dict = {}
        for record, question_description, course_name in rows:
            cid = record.course_id
            if cid not in grouped:
                grouped[cid] = {
                    "course_name": course_name or f"学科{cid}",
                    "records": [],
                }
            grouped[cid]["records"].append(
                ExerciseRecordListResponse(
                    do_id=record.do_id,
                    question_id=record.question_id,
                    question_description=question_description,
                    course_name=course_name,
                    question_type=record.question_type,
                    question_difficulty=record.question_difficulty,
                    do_stu_answer=record.do_stu_answer,
                    do_score=record.do_score,
                    do_isTrue=record.do_isTrue,
                    kg_node_name=record.kg_node_name,
                    kg_node_uid=record.kg_node_uid,
                    created_at=record.created_at,
                )
            )
        return grouped

    @staticmethod
    def _wrong_record_condition():
        return or_(
            ExerciseRecord.do_isTrue.is_(False),
            ExerciseRecord.do_score < PASS_SCORE,
        )

    async def get_next_question(
        self,
        stu_id: int,
        course_id: int,
        db: AsyncSession,
        kg_node_names: Optional[list[str]] = None,
        exclude_question_id: Optional[int] = None,
        source_paper_id: Optional[int] = None,
        exclude_question_ids: Optional[list[int]] = None,
        prefer_easy: bool = False,
    ) -> Optional[dict]:
        """刷题流抽题：未做过优先 → 做错可重现 → 跳过沉底，排除已做对
        （2026-10-12 跳过沉底立项修订：跳过有痕后从"未做"档移入独立的沉底档——
        "见过但不想做"的题不再霸占最高优先池；两档之间其余耗尽才落到下一档）。

        Args:
            kg_node_names: 章节下知识点集合（章节模块刷题传入）；空 = 不限知识点
            exclude_question_id: "下一题"时排除刚做过的题
            exclude_question_ids: 本轮已出现题 id 集合（前端 flowRound 承载）
            source_paper_id: 来源试卷过滤（试卷模块刷题传入）；与 kg_node_names 同时给出时取交集

        Returns:
            {"question": QuestionResponse|None, "stats": {total/untouched/wrong/skipped/
            done_right/served_tier}}；question 为 None 表示没有本轮可抽题；
            served_tier 明牌本轮命中的档（untouched/wrong/skipped），耗尽明牌。
        """
        questions, status = await self._practice_scope_and_status(stu_id, course_id, db)
        if source_paper_id is not None:
            questions = [q for q in questions if q.source_paper_id == source_paper_id]
        if kg_node_names:
            names = set(kg_node_names)
            questions = [q for q in questions if q.kg_node_name in names]

        in_scope_ids = {q.question_id for q in questions}
        done_right = sum(1 for qid in in_scope_ids if status.get(qid) == "right")
        wrong_questions = [
            q for q in questions
            if status.get(q.question_id) == "wrong"
        ]
        skipped_questions = [
            q for q in questions
            if status.get(q.question_id) == "skipped"
        ]
        untouched_questions = [q for q in questions if q.question_id not in status]
        seen = {exclude_question_id} | set(exclude_question_ids or [])

        # 候选池四档：未做 → 做错 → 跳过；各档排除当前题与本轮已见后仍空才落到下一档
        def _pick(pool: list) -> Optional:
            pool = [q for q in pool if q.question_id not in seen]
            if prefer_easy and pool:
                # 目标补基础时只调整同档内次序，不跨过未做/错题/跳过档，也不藏题。
                easiest = min(q.question_difficulty for q in pool)
                pool = [q for q in pool if q.question_difficulty == easiest]
            return random.choice(pool) if pool else None

        question = None
        served_tier = "exhausted"
        for tier, pool in (("untouched", untouched_questions),
                           ("wrong", wrong_questions),
                           ("skipped", skipped_questions)):
            question = _pick(pool)
            if question is not None:
                served_tier = tier
                break
        stats = {
            "total": len(questions),
            "untouched": len(untouched_questions),
            "wrong": len(wrong_questions),
            "skipped": len(skipped_questions),
            "done_right": done_right,
            "served_tier": served_tier,
        }
        if question is None:
            reason = 'empty_scope' if not questions else (
                'session_exhausted' if untouched_questions or wrong_questions else 'completed')
            return {"question": None, "stats": stats, "reason_code": reason}
        return {"question": QuestionResponse.model_validate(question), "stats": stats}

    async def skip_question(self, stu_id: int, question_id: int, db: AsyncSession) -> None:
        """跳过落痕（跳过沉底立项 M1）：未判分行记"已见未做"。

        哨兵答案 __skipped__ + 判分双空——_practice_scope_and_status 据此给 skipped 态；
        不写掌握度/不入错题与复习队列（账本单一来源不变，跳过不是作答）。
        """
        q = (await db.execute(
            select(Question).where(Question.question_id == question_id)
        )).scalar_one_or_none()
        if q is None:
            raise HTTPException(404, "题目不存在")
        db.add(ExerciseRecord(
            question_id=q.question_id,
            stu_id=stu_id,
            kg_id=q.kg_id,
            course_id=q.course_id,
            kg_node_name=q.kg_node_name,
            kg_node_uid=q.kg_node_uid,
            question_type=q.question_type,
            question_difficulty=q.question_difficulty,
            do_stu_answer=SKIPPED_ANSWER_SENTINEL,
            do_score=None,
            do_isTrue=None,
            iserror_firstly=None,
        ))
        await commit_or_flush(db)

    async def get_question_status(
        self, stu_id: int, course_id: int, db: AsyncSession
    ) -> dict[int, str]:
        """当前课程图的有效判分：right/wrong；无有效判分不返回键。

        分类题库列表的对错徽标数据源；口径与 get_next_question 一致（最新判分）。
        """
        _, status = await self._practice_scope_and_status(stu_id, course_id, db)
        return status

    async def _practice_scope_and_status(self, stu_id, course_id, db):
        """抽题与徽标复用当前图范围和最新有效判分，不写学习账本。"""
        course = (await db.execute(select(Course).where(Course.course_id == course_id))).scalar_one_or_none()
        if course is None:
            raise HTTPException(404, "课程不存在")
        questions = list((await db.execute(select(Question).where(
            Question.course_id == course_id, Question.kg_id == course.kg_id,
        ))).scalars())
        by_id = {q.question_id: q for q in questions}
        if not by_id:
            return questions, {}
        # 先取登录学生每题最新行，再核对归属；不能回退较旧的匹配记录。
        records = (await db.execute(
            select(ExerciseRecord).where(ExerciseRecord.stu_id == stu_id,
                                         ExerciseRecord.question_id.in_(by_id))
        )).scalars()
        latest = {}
        for r in records:
            prev = latest.get(r.question_id)
            if prev is None or r.do_id > prev.do_id:
                latest[r.question_id] = r
        status = {}
        for qid, r in latest.items():
            state = latest_state(r, by_id[qid])
            if state != "untouched":
                status[qid] = state
        return questions, status

    async def get_random_new_question(
        self, stu_id: int, course_id: int, db: AsyncSession,
        *, allowed_question_ids: list[int] | None = None,
    ) -> Optional[QuestionResponse]:
        """获取指定学科下、不在学生做题记录中的一道题（用于仪表盘"为你推荐"）。

        P1 加权抽题（个性化落地方案 4.1）：按知识点掌握度薄弱加权——
        weight = (1 − 掌握度/5) × random() 取最大，薄弱节点关联题优先；
        无掌握度记录的节点（含未挂接题）按中值 0.5 参与排序，冷启动不偏向也不忽略；
        学生零掌握度记录时全部落中值，行为退化为纯随机（冷启动纪律）。
        """
        # 仅排除本人每题最新且身份有效的判分；未判分或旧身份不堵住当前新题。
        latest_id = select(func.max(ExerciseRecord.do_id)).where(
            ExerciseRecord.stu_id == stu_id,
            ExerciseRecord.question_id == Question.question_id,
        ).correlate(Question).scalar_subquery()
        subquery = (
            select(ExerciseRecord.question_id)
            .join(Question, Question.question_id == ExerciseRecord.question_id)
            .where(
                ExerciseRecord.stu_id == stu_id,
                ExerciseRecord.do_id == latest_id,
                ExerciseRecord.course_id == Question.course_id,
                ExerciseRecord.kg_id.is_not_distinct_from(Question.kg_id),
                or_(
                    and_(ExerciseRecord.kg_node_uid.is_not(None),
                         Question.kg_node_uid.is_not(None),
                         ExerciseRecord.kg_node_uid == Question.kg_node_uid),
                    and_(or_(ExerciseRecord.kg_node_uid.is_(None),
                             Question.kg_node_uid.is_(None)),
                         ExerciseRecord.kg_node_name.is_not_distinct_from(Question.kg_node_name)),
                ),
                or_(ExerciseRecord.do_isTrue.is_not(None), ExerciseRecord.do_score.is_not(None)),
            )
        )
        # P2：掌握度先过时间衰减；SQL 侧只取数据、Python 侧按"薄弱权重×随机"取最大
        # （纯 Python 加权跨 SQLite/PostgreSQL 语义一致，不依赖各库随机/数学函数）
        from app.services.mastery_service import _utcnow, effective_degree
        query = select(
            Question, StudentKnowledgeMastery.kg_degree,
            StudentKnowledgeMastery.answered_count, StudentKnowledgeMastery.last_answered_at,
        )
        if allowed_question_ids is not None:
            query = query.where(Question.question_id.in_(allowed_question_ids))
        rows = (await db.execute(
            query
            .join(Course, Course.course_id == Question.course_id)
            .outerjoin(
                StudentKnowledgeMastery,
                and_(
                    StudentKnowledgeMastery.stu_id == stu_id,
                    StudentKnowledgeMastery.course_id == course_id,
                    StudentKnowledgeMastery.answered_count > 0,
                    or_(StudentKnowledgeMastery.kg_id == Question.kg_id,
                        and_(StudentKnowledgeMastery.kg_id.is_(None), Question.kg_id.is_(None))),
                    or_(
                        and_(StudentKnowledgeMastery.kg_node_uid.is_not(None),
                             Question.kg_node_uid.is_not(None),
                             StudentKnowledgeMastery.kg_node_uid == Question.kg_node_uid),
                        and_(or_(StudentKnowledgeMastery.kg_node_uid.is_(None),
                                 Question.kg_node_uid.is_(None)),
                             StudentKnowledgeMastery.kg_node_name == Question.kg_node_name),
                    ),
                ),
            )
            .where(
                and_(
                    Question.course_id == course_id,
                    Question.question_id.notin_(subquery),
                    or_(Question.kg_id == Course.kg_id,
                        and_(Question.kg_id.is_(None), Course.kg_id.is_(None))),
                )
            )
            # 同权（含冷启动中值）按题号升序确定性打破，避免依赖数据库返回顺序
            .order_by(Question.question_id)
        )).all()
        now = _utcnow()
        question, best_weight = None, -1.0
        for row, degree, answered, last in rows:
            # 无记录按中值 0.5 参与，冷启动退化随机；权重×随机取最大，薄弱节点关联题优先
            norm = (effective_degree(degree, answered, last, now) / 5.0
                    if degree is not None else 0.5)
            weight = (1.0 - norm) * random.random()
            if weight > best_weight:
                question, best_weight = row, weight
        return QuestionResponse.model_validate(question) if question is not None else None

    async def get_random_record_question(
        self, stu_id: int, course_id: int, db: AsyncSession
    ) -> Optional[QuestionResponse]:
        """获取指定学科下、学生做题记录中的随机一道题（用于仪表盘"做题记录"）"""
        result = await db.execute(
            select(Question)
            .join(ExerciseRecord, Question.question_id == ExerciseRecord.question_id)
            .where(
                and_(
                    ExerciseRecord.stu_id == stu_id,
                    Question.course_id == course_id,
                )
            )
            .order_by(func.random())
            .limit(1)
        )
        question = result.scalar_one_or_none()
        if question is None:
            return None
        return QuestionResponse.model_validate(question)

    async def get_question_ids_by_course(
        self, course_id: int, db: AsyncSession
    ) -> list[int]:
        """获取指定学科下所有题目的 ID 列表（用于仪表盘跳转后前后切换）"""
        result = await db.execute(
            select(Question.question_id)
            .where(Question.course_id == course_id)
            .order_by(Question.question_id)
        )
        return [row[0] for row in result.all()]

    async def get_record_question_ids_by_course(
        self, stu_id: int, course_id: int, db: AsyncSession
    ) -> list[int]:
        """获取指定学科下学生做题记录中所有题目的 ID 列表（用于仪表盘做题记录跳转后前后切换）"""
        result = await db.execute(
            select(Question.question_id)
            .join(ExerciseRecord, Question.question_id == ExerciseRecord.question_id)
            .where(
                and_(
                    ExerciseRecord.stu_id == stu_id,
                    Question.course_id == course_id,
                )
            )
            .order_by(Question.question_id)
        )
        return [row[0] for row in result.all()]
