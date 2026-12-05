"""活动进入、作答、求助、补练与结果读取。"""
from __future__ import annotations
from app.core.unit_of_work import checkpoint_or_commit

import re
from fastapi import HTTPException
from sqlalchemy import select
from app.models.learning_run import (LearningResource, LearningActivity, LearningExposure, LearningAttempt)
from app.models.question import Question
from app.schemas.practice import ExerciseRecordCreate
from app.services.learning_checkpoint_coaching import (CAPABILITY_METHODS, checkpoint_issue, checkpoint_method, checkpoint_preview)
from app.services.learning_inorder_recall import exposed_review_resources
from app.services.learning_topics import policy_for, variant
from app.services.learning_tool_access import require_answer_tool_access
from app.services.learning_general_resources import (exposed_rule_variants)
from app.services.learning_practice_warmups import practice_warmup
from app.services.learning_two_evidence import evidence_of, review_after_miss, variant_practice
from app.services.learning_verification_rules import exposed_checkpoint_structure
from app.services.learning_reading_guide import reading_body, reading_guide, repair_reading_focus
from app.services.learning_external_exercises import publish_exercise, queue_deviation
from app.services.learning_focus_guides import current_study_links, study_review_point
from app.services.practice_service import PracticeService
from app.services.learning_run.common import EFFECTS, now, uid
from app.services.learning_focus_guides import focus_guide
from app.services.learning_goal_capabilities import FOCUS_BY_ID
from app.services.learning_preview_exposure import record_preview_exposure
from app.services.learning_section_rules import huffman_worked_example


class LearningRunAttemptMixin:
    async def enter(self, db, student, activity_id, body):
        run, activity, prior, fingerprint = await self._activity_command(db, student, activity_id, "enter", body)
        resource = await self._resource(db, run, activity)
        if not prior:
            exposure = await db.get(LearningExposure, (student, resource.id))
            planning = run.planning_input or {}
            scoped_rule = (planning.get("goal_capability") or {}).get("capability_id")
            cross_mode_seen = False
            if activity.mode == "independent_check" and (
                planning.get("general_method") or planning.get("study_points") or scoped_rule in FOCUS_BY_ID
                or policy_for(run).get("capability_id") in CAPABILITY_METHODS
            ):
                seen = await exposed_rule_variants(db, student, run.course_id, except_activity=activity.id)
                cross_mode_seen = (variant(resource) in seen
                                   or exposed_checkpoint_structure(resource.content.get("source"), seen))
            review_seen = resource.id in await exposed_review_resources(db, student, run.course_id)
            if activity.mode == "independent_check" and (review_seen or cross_mode_seen or (exposure and exposure.activity_id != activity.id)):
                activity.status = "replaced"
                await self._replacement(db, run, activity)
                await self._advance(db, run)
                run.version += 1
                self._save_command(db, student, run, "enter:" + activity_id, body, fingerprint, replaced=True)
                await checkpoint_or_commit(db)
                return {"run": await self.read(db, student, run.id), "content": None, "notice": "该题已在其他活动中看过，已重新选择验证题"}
            if exposure is None:
                db.add(LearningExposure(stu_id=student, resource_id=resource.id, activity_id=activity.id, helped=False))
                state = await self._state(db, student, run.course_id)
                state.evidence_version += 1
                state.snapshot_version += 1
            if resource.kind == "question":
                attempt = (await db.execute(select(LearningAttempt).where(LearningAttempt.activity_id == activity.id,
                           LearningAttempt.stu_id == student))).scalars().first()
                if attempt is None:
                    db.add(LearningAttempt(id=uid(), stu_id=student, run_id=run.id, activity_id=activity.id,
                           resource_id=resource.id, resource_version=resource.version, status="open", assisted=False, effects={}))
            activity.status = "in_progress"
            run.version += 1
            self._save_command(db, student, run, "enter:" + activity_id, body, fingerprint)
            await checkpoint_or_commit(db)
        elif prior.result.get("replaced"):
            return {"run": await self.read(db, student, run.id), "content": None, "notice": "该活动已换为新题"}
        # 任何内容发出前，首次曝光事务已经提交；独立题绝不附答案、解析或提示。
        content = self._reading_content(run, activity, resource) if resource.kind == "material" else self._question_content(activity, resource)
        if activity.mode == "practice" and (warmup := practice_warmup(run)):
            if not any(item.mode == "practice" and item.position < activity.position
                       for item in await self._activities(db, run)):
                content["practice_warmup"] = warmup
        if review := self._checkpoint_review(run, await self._activities(db, run), activity):
            content["checkpoint_review"] = review
        return {"run": await self.read(db, student, run.id), "content": content, "notice": ""}

    async def review_activity(self, db, student, activity_id):
        """回看已读材料和已提交回执，与当前任务执行分开。"""
        await self._lock_student(db, student)
        activity = await self._owned_activity(db, student, activity_id)
        run = await self._run(db, student, activity.run_id)
        await require_answer_tool_access(db, student)
        if activity.mode == "learn" and activity.status == "completed":
            resource = await self._resource(db, run, activity)
            return {"kind": "reading", "content": self._reading_content(run, activity, resource)}

        attempt = await db.scalar(select(LearningAttempt).where(
            LearningAttempt.stu_id == student, LearningAttempt.run_id == run.id,
            LearningAttempt.activity_id == activity.id, LearningAttempt.status.in_(("graded", "synced")),
        ))
        if attempt is None:
            raise HTTPException(409, "完成阅读或提交作答后才能回看这一步。")
        result = {"kind": "answer", "receipt": self._receipt(attempt), "student_answer": attempt.answer}
        try:
            resource = await self._resource(db, run, activity)
        except HTTPException as error:
            if error.status_code != 409:
                raise
            return {**result, "notice": "原题资料已变更，仍可查看当时提交的答案和结果。"}
        if resource.id != attempt.resource_id or resource.version != attempt.resource_version:
            return {**result, "notice": "原题资料已变更，仍可查看当时提交的答案和结果。"}
        feedback = self._general_diagnosis(resource, attempt)
        return {**result, "content": self._question_content(activity, resource, reviewed=True),
                "student_answer": feedback["student_answer_text"], "correct_answer": feedback["correct_answer_text"],
                "explanation": feedback["explanation"]}

    async def acknowledge(self, db, student, activity_id, body):
        run, activity, prior, fingerprint = await self._activity_command(db, student, activity_id, "acknowledge", body)
        if not prior:
            if activity.mode != "learn" or activity.status != "in_progress":
                raise HTTPException(409, "请先阅读当前学习资料")
            await self._resource(db, run, activity)
            activity.status = "completed"
            run.version += 1
            await self._advance(db, run)
            self._save_command(db, student, run, "acknowledge:" + activity_id, body, fingerprint)
            await checkpoint_or_commit(db)
        return await self.read(db, student, run.id)

    async def help(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        prior, fingerprint = await self._command(db, student, run.id, "help:" + attempt_id, body)
        resource = await self._resource(db, run, activity)
        if not prior:
            self._version(run, body.expected_version)
            current = await self._current(db, run)
            if run.status != "active" or attempt.status != "open" or current is None or current.id != activity.id:
                raise HTTPException(409, "此尝试当前不能请求提示")
            exposure = await db.get(LearningExposure, (student, resource.id))
            if exposure is None:
                raise HTTPException(409, "请先进入此活动")
            attempt.assisted, exposure.helped = True, True
            state = await self._state(db, student, run.course_id)
            state.evidence_version += 1
            state.snapshot_version += 1
            run.version += 1
            self._save_command(db, student, run, "help:" + attempt_id, body, fingerprint)
            await checkpoint_or_commit(db)
        hint = resource.content["hint"]
        if resource.review_source == "general-bank-v2026-11-08":
            # 旧题库的 hint 实际上可能是完整解析，练习中的提示只引导找条件。
            hint = "先找出题目限定的结构、输入和要求的结果，再用对应规则逐项检查。提交后可以查看完整推导。"
        return {"run": await self.read(db, student, run.id), "hint": hint}

    async def submit(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        prior, fingerprint = await self._command(db, student, run.id, "submit:" + attempt_id, body)
        if not prior:
            self._version(run, body.expected_version)
            current = await self._current(db, run)
            if run.status != "active" or attempt.status != "open" or current is None or current.id != activity.id:
                raise HTTPException(409, "当前尝试不能重复提交或越过活动顺序")
            await self._catalog(db, run)
            resource = await self._resource(db, run, activity)
            answer = body.answer.strip().upper()
            fields = resource.content.get("answer_fields")
            if fields:
                answers = [part.strip() for part in answer.split(",")]
                exercise = resource.content.get("external_exercise") or {}
                form = exercise.get("form")
                if form == "circular_trace":
                    if len(answers) != len(fields) or any(not re.fullmatch(r"[0-9]", part) for part in answers):
                        raise HTTPException(422, "请为每个检查点填写三个 0 到 9 的整数")
                elif form == "tree_order":
                    nodes = {node["id"] for node in resource.content["diagram"]["nodes"]}
                    if len(answers) != len(nodes) or set(answers) != nodes:
                        raise HTTPException(422, "请按访问顺序填写所有节点，每个节点一次")
                elif resource.content.get("field_input") == "integer":
                    if len(answers) != len(fields) or any(not re.fullmatch(r"[0-9]{1,2}", part) for part in answers):
                        raise HTTPException(422, "请为每个检查值填写一个 0 到 99 的整数")
                    answers = [str(int(part)) for part in answers]
                    reasons = (resource.content.get("quick_partition_verification") or {}).get("reasons")
                    if reasons and answers[-1] not in reasons:
                        raise HTTPException(422, "请选择一个有效的停位依据")
                elif len(answers) != len(fields) or any(not re.fullmatch(r"[01]{1,16}", part) for part in answers):
                    raise HTTPException(422, "请为每个字符填写一串由 0 和 1 组成的编码")
                answer = ",".join(answers)
            elif answer not in ("A", "B", "C", "D"):
                raise HTTPException(422, "请选择一个有效选项")
            prior_question = (await db.execute(select(LearningAttempt.question_id).where(LearningAttempt.stu_id == student,
                LearningAttempt.resource_id == resource.id, LearningAttempt.question_id.is_not(None)).limit(1))).scalar_one_or_none()
            question = await db.get(Question, prior_question) if prior_question else None
            if question is None:
                question = Question(**{key: resource.content[key] for key in ("question_description", "question_options", "question_answer", "question_type", "question_explanation")},
                    question_difficulty=resource.difficulty, course_id=run.course_id, kg_id=run.kg_id, kg_node_name=run.node_name,
                    kg_node_uid=run.node_uid, owner_id=student, is_public=False)
                db.add(question)
                await db.flush()
            elif any(getattr(question, key) != resource.content[key] for key in ("question_description", "question_options", "question_answer", "question_type", "question_explanation")) or (question.kg_id, question.kg_node_uid) != (run.kg_id, run.node_uid):
                raise HTTPException(409, "原题身份或内容已变化，不能使用过期题目判分")
            # 题目只在首次提交时进入本人题库；此前所有展示都经受控资源口并已记录曝光。
            exposure = await db.get(LearningExposure, (student, resource.id))
            assisted = attempt.assisted or exposure.helped
            data = ExerciseRecordCreate(question_id=question.question_id, course_id=run.course_id, question_type=question.question_type,
                question_difficulty=question.question_difficulty, do_stu_answer=answer, hint_level=1 if assisted else 0, used_lecture=False)
            record = await PracticeService().submit_exercise(student, data, db, commit=False, apply_effects=False)
            attempt.question_id, attempt.exercise_record_id = question.question_id, record.do_id
            correct = record.do_score == 10.0 if fields else record.do_isTrue
            attempt.answer, attempt.correct, attempt.score, attempt.assisted = answer, correct, record.do_score, assisted
            attempt.status, attempt.submitted_at = "graded", now()
            attempt.effects = {"answer_saved": "success", "grading": "success", **{name: "pending" for name in EFFECTS}}
            run.version += 1
            run.phase = "sync_pending"
            state = await self._state(db, student, run.course_id)
            state.evidence_version += 1
            state.snapshot_version += 1
            self._save_command(db, student, run, "submit:" + attempt_id, body, fingerprint, attempt_id=attempt.id)
            await checkpoint_or_commit(db)
        await self.recover(db, student, attempt_id)
        return await self.attempt_result(db, student, attempt_id)

    async def replace_assisted_check(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        kind = "replace:" + attempt_id
        prior, fingerprint = await self._command(db, student, run.id, kind, body)
        if not prior:
            self._version(run, body.expected_version)
            current = await self._current(db, run)
            if (run.status != "active" or current is None or current.id != activity.id
                    or activity.mode != "independent_check" or attempt.status != "open" or not attempt.assisted):
                raise HTTPException(409, "只有当前已使用帮助的独立验证题可以直接换题")
            await self._catalog(db, run)
            activity.status = attempt.status = "replaced"
            await self._replacement(db, run, activity)
            await self._advance(db, run)
            run.version += 1
            self._save_command(db, student, run, kind, body, fingerprint, attempt_id=attempt.id)
            await checkpoint_or_commit(db)
        return await self.read(db, student, run.id)

    async def attempt_result(self, db, student, attempt_id):
        attempt, run, activity = await self._attempt(db, student, attempt_id)
        result = {"run": await self.read(db, student, run.id), "receipt": self._receipt(attempt)}
        if attempt.status in ("graded", "synced"):
            resource = await db.get(LearningResource, activity.resource_id)
            result["explanation"] = resource.content["question_explanation"] if resource and resource.version == attempt.resource_version else "原资源已更新，保留当次判分回执"
            if resource is not None and resource.version == attempt.resource_version and self._is_general(run):
                diagnosis = self._general_diagnosis(resource, attempt)
                if attempt.correct is False:
                    method = checkpoint_method(resource.content)
                    issue = checkpoint_issue(resource.content, attempt.answer) if method else None
                    skill = issue.skill if issue else ""
                    quick_check = resource.content.get("quick_partition_verification")
                    if quick_check:
                        method = "quick_partition"
                        missing = review_after_miss(resource.content, attempt.answer)["missing"]
                        if quick_check["form"] == "bounds":
                            skill = "high_stop"
                        elif missing == "枢轴归位下标":
                            skill = "pivot_index"
                    point = study_review_point(
                        (run.planning_input or {}).get("study_points", []), resource.content,
                        attempt.answer or "",
                    )
                    if point:
                        diagnosis["study_point"] = point
                    if skill or point:
                        for reading in reversed(await self._activities(db, run)):
                            if reading.mode != "learn" or reading.status != "completed" or reading.position >= activity.position:
                                continue
                            try:
                                material = await self._resource(db, run, reading)
                            except HTTPException as exc:
                                if exc.status_code != 409:
                                    raise
                                continue
                            focus = repair_reading_focus(reading_guide(run, material), method or "",
                                                         skill, (point or {}).get("id", ""))
                            if focus:
                                diagnosis["reading_review"] = {"activity_id": reading.id, "focus_id": focus}
                                break
                    if activity.mode == "independent_check" and (evidence_of(resource.content)
                                                                 or resource.content.get("quick_partition_verification")):
                        review = review_after_miss(resource.content, attempt.answer)
                        if issue is not None:
                            review.update(missing=issue.label, chosen=issue.selected,
                                          expected=str(issue.expected))
                        excluded = {item.content.get("variant_id") for item in await self._run_resources(db, run)
                                    if item.content.get("variant_id")}
                        if method and issue and method != "quick_partition":
                            try:
                                preview, hint, correct = checkpoint_preview(
                                    method, issue, f"{attempt.id}:review", content=resource.content, excluded=excluded)
                                options = [item["text"] for item in preview["options"]]
                                correct_text = next(item["text"] for item in preview["options"]
                                                    if item["value"] == correct)
                                review["practice"] = {
                                    "question": preview["question"], "options": options,
                                    "correct": correct_text, "explanation": hint,
                                    "variant_id": preview.get("variant_id"),
                                }
                            except (KeyError, ValueError):
                                pass
                        if not review.get("practice") and not issue:
                            try:
                                review["practice"] = variant_practice(
                                    resource.content, str(policy_for(run).get("capability_id") or ""),
                                    str((run.planning_input or {}).get("general_method") or ""),
                                    f"{attempt.id}:review", excluded,
                                )
                            except ValueError:
                                pass
                        if practice := review.get("practice"):
                            if signature := practice.pop("variant_id", None):

                                exposure = await record_preview_exposure(
                                    db, student=student, course_id=run.course_id, source_kind="coaching_preview",
                                    source_id=attempt.id, variant_signature=signature,
                                )
                                if exposure is None:
                                    review.pop("practice")
                                else:
                                    await checkpoint_or_commit(db)
                        diagnosis["verification_review"] = review
                        if resource.content.get("quick_partition_verification"):
                            diagnosis["quick_verification_review"] = review
                result["diagnosis"] = diagnosis
            if activity.mode == "practice" and attempt.correct is False and attempt.status == "synced":
                result["can_retry_practice"] = bool(await self._practice_reserve(db, run, activity))
        return result

    async def warmup_check(self, db, student, activity_id, body):
        """核对练习前热身；答错时在正式练习后追加一次同目标练习。"""
        run, activity, prior, fingerprint = await self._activity_command(
            db, student, activity_id, "warmup-check", body)
        if prior:
            return {"run": await self.read(db, student, run.id), **(prior.result or {})}
        if activity.mode != "practice":
            raise HTTPException(409, "热身自测只属于练习活动")
        warmup = practice_warmup(run)
        if warmup is None:
            raise HTTPException(409, "本题没有热身自测")
        if body.answer not in warmup["options"]:
            raise HTTPException(422, "热身答案不在选项内")
        correct = body.answer == warmup["correct"]
        planning = run.planning_input or {}
        retry_created = False
        if correct:
            message = "热身判断正确，继续当前练习。"
        elif planning.get("warmup_retry"):
            message = "本次任务已经用过热身补练，继续当前练习。"
        else:
            reserve = await self._warmup_reserve(db, run, activity)
            if reserve is None:
                run.planning_input = {**planning, "warmup_retry": {
                    "activity_id": activity.id, "inserted_id": None, "at": now().isoformat(),
                }}
                message = "这次热身答错了，但当前没有可用的同类新题，先继续当前练习。"
            else:
                await self._catalog(db, run)
                await self._validate_bound_resource(db, run, reserve)
                position = activity.position + 1
                for item in reversed(await self._activities(db, run)):
                    if item.position >= position:
                        item.position += 1
                        await db.flush()
                inserted = LearningActivity(
                    id=uid(), stu_id=student, run_id=run.id, position=position,
                    resource_id=reserve.id, resource_version=reserve.version,
                    mode="practice", status="pending",
                )
                db.add(inserted)
                await db.flush()
                run.planning_input = {**planning, "warmup_retry": {
                    "activity_id": activity.id, "inserted_id": inserted.id, "at": now().isoformat(),
                }}
                retry_created = True
                message = "热身答错了，已在当前练习后加练一道同目标题；先完成当前练习。"
        run.version += 1
        payload = {
            "warmup": {"correct": correct, "retry_created": retry_created, "message": message},
            "notice": message,
        }
        self._save_command(db, student, run, "warmup-check:" + activity.id, body, fingerprint, **payload)
        await checkpoint_or_commit(db)
        return {"run": await self.read(db, student, run.id), **payload}

    async def retry_practice(self, db, student, attempt_id, body):
        await self._lock_student(db, student)
        attempt, run, activity = await self._attempt(db, student, attempt_id, True)
        kind = "retry-practice:" + attempt_id
        prior, fingerprint = await self._command(db, student, run.id, kind, body)
        if not prior:
            self._version(run, body.expected_version)
            reserve = (await self._practice_reserve(db, run, activity)
                       if activity.mode == "practice" and attempt.status == "synced" and attempt.correct is False else None)
            if reserve is None:
                raise HTTPException(409, "这次作答已不能追加补练，请继续当前安排")
            await self._catalog(db, run)
            await self._validate_bound_resource(db, run, reserve)
            await self._focus_pending_checks(db, run, activity, attempt, reserve)
            for item in reversed(await self._activities(db, run)):
                if item.position > activity.position:
                    item.position += 1
                    await db.flush()
            db.add(LearningActivity(id=uid(), stu_id=student, run_id=run.id, position=activity.position + 1,
                resource_id=reserve.id, resource_version=reserve.version, mode="practice", status="pending"))
            run.version += 1
            self._save_command(db, student, run, kind, body, fingerprint)
            await checkpoint_or_commit(db)
        return await self.read(db, student, run.id)

    async def explain_general(self, db, student, attempt_id):
        """通用任务的规则讲解：只对已提交作答返回受控资源说明，不调用模型。"""
        attempt, run, activity = await self._attempt(db, student, attempt_id)
        if not self._is_general(run):
            raise HTTPException(409, "旧双专题请使用原辅导入口")
        if attempt.status not in ("graded", "synced"):
            raise HTTPException(409, "请先提交本题，再查看规则讲解")
        resource = await db.get(LearningResource, activity.resource_id)
        if resource is None or resource.version != attempt.resource_version:
            raise HTTPException(409, "当前资源已更新，不能使用过期内容讲解")
        content = resource.content or {}
        return {
            "attempt_id": attempt.id,
            "activity_id": activity.id,
            "explanation": content.get("question_explanation", ""),
            "hint": content.get("hint", ""),
            "method": content.get("hint", ""),
            "source": content.get("source", {}),
        }

    @staticmethod
    def _reading_content(run, activity, resource):
        guide = reading_guide(run, resource)
        content = dict(body=reading_body(run, resource), reading_guide=guide)
        if activity.position == 0 and not guide.get("prediction") and (check := practice_warmup(run)):
            content["reading_check"] = check
        if (run.planning_input or {}).get("general_method") == "huffman_code":
            content["worked_example"] = huffman_worked_example(run.id)
        if resource.content.get("source", {}).get("anchor", {}).get("role") == "primary":
            focus_id = ((run.planning_input or {}).get("goal_capability") or {}).get("capability_id")
            if guide := focus_guide(focus_id):
                content["public_guide"] = guide
        study_points = (run.planning_input or {}).get("study_points")
        if activity.position == 0 and study_points:
            content["study_points"] = current_study_links(study_points)
        return content

    @staticmethod
    def _question_content(activity, resource, *, reviewed=False):
        content = {"question_description": resource.content["question_description"],
                   "question_options": resource.content["question_options"]}
        if resource.content.get("answer_fields"):
            content["answer_fields"] = resource.content["answer_fields"]
            content["diagram"] = resource.content.get("diagram")
            if resource.content.get("field_input") == "integer":
                content["field_input"] = "integer"
        if resource.content.get("external_exercise"):
            content["external_exercise"] = publish_exercise(
                resource.content["external_exercise"], include_links=reviewed or activity.mode != "independent_check")
        if activity.mode == "practice" and (partition := resource.content.get("quick_partition_practice")):
            content["quick_partition_practice"] = {
                "values": partition["values"], "instructions": partition["instructions"],
            }
        if activity.mode == "independent_check" and (verification := resource.content.get("quick_partition_verification")):
            content["quick_partition_verification"] = verification
        if activity.mode == "independent_check" and (evidence := evidence_of(resource.content)):
            content["verification_evidence"] = evidence
        return content

    @staticmethod
    def _general_diagnosis(resource, attempt):
        """通用任务的确定性规则诊断；不调用模型，不替代教学审校。"""
        content = resource.content or {}
        focus = "wrong" if attempt.correct is False else ("assisted" if attempt.assisted else "correct")
        options = content.get("question_options") or {}
        fields = content.get("answer_fields") or []
        reasons = (content.get("quick_partition_verification") or {}).get("reasons") or {}
        def display(answer):
            if not answer:
                return answer
            if fields:
                return "；".join(f"{label} = {reasons.get(value, value) if label == fields[-1] else value}"
                               for label, value in zip(fields, answer.split(",")))
            if isinstance(options, dict):
                return options.get(answer, answer)
            if isinstance(options, list) and answer in ("A", "B", "C", "D") and len(options) > ord(answer) - ord("A"):
                return re.sub(r"^\s*[A-D][.、:)：]\s*", "", options[ord(answer) - ord("A")])
            return answer
        exercise = content.get("external_exercise") or {}
        deviation = (queue_deviation(content, attempt.answer or "")
                     if attempt.correct is False and exercise.get("form") == "circular_trace" else None)
        checkpoint = (checkpoint_issue(content, attempt.answer)
                      if attempt.correct is False else None)
        if checkpoint:
            deviation = checkpoint.label, str(checkpoint.expected), checkpoint.selected
        return {
            "kind": "rule_variant",
            "focus": focus,
            "student_answer": attempt.answer,
            "correct_answer": content.get("question_answer"),
            "student_answer_text": display(attempt.answer),
            "correct_answer_text": display(content.get("question_answer")),
            "question": content.get("question_description"),
            "diagram": content.get("diagram"),
            "path_feedback": LearningRunAttemptMixin._path_feedback(content, attempt),
            "checkpoint_deviation": dict(zip(("label", "expected", "chosen"), deviation)) if deviation else None,
            "assisted": bool(attempt.assisted),
            "method": checkpoint.hint if checkpoint else content.get("hint", ""),
            "explanation": content.get("question_explanation", ""),
            "source": content.get("source", {}),
            "next_action": "review_rule" if focus != "correct" else "continue",
        }

    @staticmethod
    def _path_feedback(content, attempt):
        instance = (content.get("source") or {}).get("instance") or {}
        codes = instance.get("codes", {})
        return [
            {"label": char, "chosen": answer, "expected": codes[char]}
            for char, answer in zip(content.get("answer_fields", []), (attempt.answer or "").split(","))
            if char in codes and answer != codes[char]
        ]

    async def _practice_reserve(self, db, run, activity):
        """只有刚做错的练习、还没打开下一活动时，可以插入一次已绑定的补练。"""
        planning = run.planning_input or {}
        reserve_id = planning.get("practice_reserve_id")
        if run.status != "active" or not reserve_id:
            return None
        activities = await self._activities(db, run)
        current = next((item for item in activities if item.status in ("pending", "in_progress")), None)
        if (not current or current.status != "pending" or current.position != activity.position + 1
                or any(item.resource_id == reserve_id for item in activities)):
            return None
        row = next((resource for resource in await self._run_resources(db, run)
                    if resource.id == reserve_id and "practice" in resource.modes), None)
        if row and (await db.get(LearningExposure, (run.stu_id, row.id))
                    or variant(row) in await exposed_rule_variants(db, run.stu_id, run.course_id)):
            return None
        return row

    async def _warmup_reserve(self, db, run, activity):
        """热身补练复用正式错后补练的候选；同一任务最多插入一次。"""
        planning = run.planning_input or {}
        reserve_id = planning.get("practice_reserve_id")
        if not reserve_id:
            return None
        if any(item.resource_id == reserve_id for item in await self._activities(db, run)):
            return None
        row = next((resource for resource in await self._run_resources(db, run)
                    if resource.id == reserve_id and "practice" in resource.modes), None)
        if row and (await db.get(LearningExposure, (run.stu_id, row.id))
                    or variant(row) in await exposed_rule_variants(db, run.stu_id, run.course_id)):
            return None
        return row
