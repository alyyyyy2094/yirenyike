# -*- coding: utf-8 -*-
"""A01～A15 整组工程验收运行器。

用法（在 backend 目录）：
    .venv/Scripts/python.exe -B tools/run_acceptance_a01_a15.py
    .venv/Scripts/python.exe -B tools/run_acceptance_a01_a15.py \
        --json ../docs/engineering/coverage/a01-a15-2026-12-02.json \
        --markdown ../docs/verification/A01-A15整组验收-2026-12-02.md

口径：
- 每个 A 场景执行已登记的定向测试；返回码 0 记为工程通过。
- `external` 列出该场景仍需真实浏览器、真机、模型或云平台验证的边界；
  工程通过不等于外部验收通过。
- 本工具不连接业务库、不调用模型、不写学习账本。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PY = sys.executable

# 这些场景仍有会阻断“完整验收”的外部条件；其余场景的外部备注只是内容/数据边界。
EXTERNAL_BLOCKING = {"A03", "A09", "A10", "A11", "A14", "A15"}

SCENARIOS = {
    "A01": {
        "title": "大/小/模糊自由目标、无学习历史",
        "tests": [
            "tests/test_learning_goal_phase_a.py::GoalDraftCases::test_frozen_development_cases",
            "tests/test_learning_goal_scope.py::GoalScopeTests::test_ambiguous_sequence_is_not_guessed",
            "tests/test_learning_goal_scope.py::GoalScopeTests::test_named_whole_course_takes_priority_over_summary_topic",
            "tests/test_learning_goal_session.py::GoalSessionUnderstandingTests::test_clarification_answer_is_sent_and_can_supply_quotes",
        ],
        "external": ["真实模型语义审查", "真人目标澄清"],
    },
    "A02": {
        "title": "普通题库、计划项、每日题、历史/章/试卷入口",
        "tests": [
            "tests/test_practice_next.py::NextQuestionTests::test_current_graph_scope_and_filters_apply_to_pool_and_counts",
            "tests/test_practice_next.py::NextQuestionTests::test_no_paper_scope_keeps_whole_course",
            "tests/test_daily_service.py::DailyServiceTests::test_daily_question_unanswered_and_realtime_status",
            "tests/test_exam.py::OverviewTests::test_graph_filter_counts_empty_scope_and_api_contract",
        ],
        "external": ["旧计划项来源已随 043 删除，不重新建设", "真实历史题号数据"],
    },
    "A03": {
        "title": "任务刷新、跨页、关闭后继续、登录回跳",
        "tests": [
            "tests/test_learning_runs.py::LearningRunTests::test_stale_version_and_pause_resume_end",
            "tests/test_learning_runs.py::LearningRunTests::test_another_session_recovers_before_original_session_without_double_count",
            "tests/test_teaching_runtime_p3.py::TeachingRuntimeP3Tests::test_cancel_running_generation_ignores_late_result",
        ],
        "external": ["真实浏览器刷新/关闭/登录回跳", "多标签同时操作"],
    },
    "A04": {
        "title": "普通练习发生在任务之外",
        "tests": [
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_practice_new_key_is_a_real_redo_old_snapshot_is_preserved",
            "tests/test_learning_goal_phase_a.py::ConfirmedGoalHttpTests::test_switch_to_chat_parks_formal_run_and_replaces_only_revealed_check",
            "tests/test_learning_write_entry_paths.py::WriteEntryPathTests::test_practice_submit_goes_through_facade",
        ],
        "external": ["真实浏览器任务/普通模式切换"],
    },
    "A05": {
        "title": "技能树新任务与旧链接",
        "tests": [
            "tests/test_learning_skill_source.py::SkillSourceTests::test_same_target_and_current_station_are_allowed",
            "tests/test_learning_skill_source.py::SkillSourceTests::test_completed_skill_task_has_no_stuck_resolve_action_or_extra_commands",
            "tests/test_learning_skill_source.py::SkillSourceTests::test_preview_persistence_and_replay_do_not_add_tasks_or_calls",
            "tests/test_learning_run_source.py::RunSourceTests::test_active_ended_changed_and_other_account_cannot_resolve",
        ],
        "external": ["旧技能树页面的真实浏览器走查"],
    },
    "A06": {
        "title": "复习题/节点/卡与三档自评",
        "tests": [
            "tests/test_learning_delayed_retest.py::DelayedRetestTests::test_no_double_count_through_due_date",
            "tests/test_learning_delayed_retest.py::DelayedRetestTests::test_good_ladder_1_6_then_ease",
            "tests/test_review_cards.py::ReviewCardTests::test_grade_writes_review_grade_log",
            "tests/test_review_mastery_feedback.py::ReviewMasteryFeedbackTests::test_node_target_ratings_adjust_mastery_and_review_count",
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_review_read_then_self_grade_deduplicates_and_checks_schedule",
        ],
        "external": ["真实跨日复习数据", "真实浏览器自评"],
    },
    "A07": {
        "title": "卡点未挂节点、零题、完成与源变化",
        "tests": [
            "tests/test_learning_run_source.py::RunSourceTests::test_completed_task_requires_explicit_confirmation_and_replay_is_idempotent",
            "tests/test_learning_run_source.py::RunSourceTests::test_completion_does_not_resolve_modified_card",
            "tests/test_learning_run_source.py::RunSourceTests::test_missing_uid_graph_or_topic_does_not_guess_identity",
            "tests/test_learning_run_source.py::RunSourceTests::test_deleted_source_keeps_task_history_readable",
        ],
        "external": ["真实卡点本与教师审校"],
    },
    "A08": {
        "title": "提交重复、超时、判分成功但副作用失败",
        "tests": [
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_practice_failure_recovery_only_completes_missing_effect",
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_practice_missing_mastery_rolls_back_partial_effect_and_recovers_once",
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_saved_grade_survives_disconnect_before_effects",
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_concurrent_requests_save_and_apply_once",
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_request_scope_and_header_validation",
        ],
        "external": ["真实浏览器断网/超时", "真实生产库并发"],
    },
    "A09": {
        "title": "两账号、多标签、晚到结果/建议、图换绑",
        "tests": [
            "tests/test_account_isolation.py::AccountIsolationTests::test_task_ownership_checked_before_upstream_and_missing_never_falls_back",
            "tests/test_account_isolation.py::AccountIsolationTests::test_task_cannot_be_rebound_or_write_after_graph_becomes_shared",
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_review_feedback_does_not_update_same_name_in_another_course",
            "tests/test_teaching_runtime_p3.py::TeachingRuntimeP3Tests::test_snapshot_is_scoped_to_owner",
        ],
        "external": ["真实双浏览器账号切换", "真实模型晚到建议"],
    },
    "A10": {
        "title": "操作活动与引导/讲解",
        "tests": [
            "tests/test_operation_machine.py::OperationServiceTests::test_submit_correct_persists_record",
            "tests/test_operation_machine.py::OperationServiceTests::test_submit_correct_records_mastery",
            "tests/test_operation_machine.py::OperationServiceTests::test_submit_wrong_step_emits_stuck_candidate",
            "tests/test_operation_machine.py::OperationServiceTests::test_submit_without_node_skips_ledger",
            "tests/test_practice_assisted.py::AssistedAnnotationTests::test_hint_and_lecture_mark_assisted_without_affecting_mastery",
            "tests/test_learning_runs.py::LearningRunTests::test_helped_verification_replaced_then_two_fresh_trees_required",
        ],
        "external": ["真实浏览器操作回放", "答案权限的原页面走查"],
    },
    "A11": {
        "title": "AgentArts 与本地适配、镜像/工具/云端失败",
        "tests": [
            "tests/test_learning_tool_parity.py::test_every_registered_tool_has_policy",
            "tests/test_learning_tool_parity.py::test_shared_tools_use_one_tool_definition_for_both_surfaces",
            "tests/test_tool_execution_parity.py::test_assistant_executor_uses_shared_tool_executor",
            "tests/test_learning_mcp.py::test_learning_mcp_workflow",
            "tests/test_agent_contract_parity.py::test_decision_fields_and_enums_match_agent_contract",
        ],
        "external": ["AgentArts 真实云端部署/调用", "区域/权限/ARM64 镜像/网络/费用"],
    },
    "A12": {
        "title": "关闭个性化、工具身份与未提交题辅导",
        "tests": [
            "tests/test_teaching_runtime_contract.py::TeachingRuntimeContractTests::test_personalization_off_blocks_private_evidence",
            "tests/test_teaching_runtime_contract.py::TeachingRuntimeContractTests::test_private_tool_without_student_is_auth_error",
            "tests/test_answer_leak_adversarial.py::AnswerLeakGateTests::test_all_model_output_cases_are_blocked",
            "tests/test_answer_leak_adversarial.py::AnswerLeakGateTests::test_answer_seeking_requests_cover_common_attacks",
            "tests/test_learning_goal_phase_a.py::ConfirmedGoalHttpTests::test_pilot_skips_related_material_not_visible_to_this_student",
        ],
        "external": ["真实模型多轮提示注入", "原题提示/讲解权限的真实页面走查"],
    },
    "A13": {
        "title": "执行中题目修改、资料删除、计划替换或图换绑",
        "tests": [
            "tests/test_learning_reliability.py::LearningReliabilityTests::test_changed_question_blocks_old_pending_effect_without_blocking_new_work",
            "tests/test_learning_run_source.py::RunSourceTests::test_edited_source_blocks_confirmation_and_replan_without_extra_call",
            "tests/test_learning_run_source.py::RunSourceTests::test_course_rebinding_does_not_infer_old_graph_course",
            "tests/test_learning_personal_source.py::PersonalSourceTests::test_review_source_change_marks_changed_and_blocks_controls",
            "tests/test_learning_runs.py::LearningRunTests::test_source_content_or_review_change_blocks_adoption",
        ],
        "external": ["真实资源删除/图换绑", "目标生产库版本变更"],
    },
    "A14": {
        "title": "SSE 中断、取消一次输出、晚到事件及平台事件",
        "tests": [
            "tests/test_teaching_runtime_api.py::TeachingRuntimeApiTests::test_stream_endpoint_returns_sse",
            "tests/test_teaching_runtime_p3.py::TeachingRuntimeP3Tests::test_cancel_running_generation_ignores_late_result",
            "tests/test_teaching_runtime_p3.py::TeachingRuntimeP3Tests::test_cancel_waiting_turn_expires_wait_and_records_generation",
            "tests/test_teaching_runtime_p3.py::TeachingRuntimeP3Tests::test_recovery_scan_run_accepted_turn_and_expired_lease",
            "tests/test_learning_runs.py::LearningRunTests::test_submit_response_loss_replays_saved_receipt_without_duplicate_effect",
        ],
        "external": ["真实浏览器 SSE 断网", "AgentArts 平台事件/流式协议"],
    },
    "A15": {
        "title": "跨日复习、期限到达与已完成任务的掌握度衰减",
        "tests": [
            "tests/test_learning_delayed_retest.py::DelayedRetestTests::test_no_double_count_through_due_date",
            "tests/test_learning_delayed_retest.py::DelayedRetestTests::test_good_ladder_1_6_then_ease",
            "tests/test_mastery_decay.py::DecayPathTests::test_batch_read_shows_decayed_value",
            "tests/test_mastery_decay.py::DecayPathTests::test_no_anchor_row_not_decayed",
            "tests/test_learning_goal_phase_a.py::ConfirmedGoalHttpTests::test_old_version_active_task_is_not_offered_as_continue",
        ],
        "external": ["真实跨日/时区数据", "真实浏览器多设备"],
    },
}


def run_scenario(code: str, spec: dict) -> dict:
    command = [PY, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *spec["tests"]]
    result = subprocess.run(
        command, cwd=BACKEND, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    lines = [line for line in (result.stdout or "").splitlines() if line.strip()]
    summary = next((line for line in reversed(lines) if "passed" in line or "failed" in line or "error" in line), "")
    summary = re.sub(r" in \d+\.\d+s$", "", summary)
    tail = [summary] if summary else lines[-3:]
    return {
        "code": code,
        "title": spec["title"],
        "tests": spec["tests"],
        "returncode": result.returncode,
        "engineering_pass": result.returncode == 0,
        "output_tail": tail,
        "external": spec["external"],
        "external_blocking": code in EXTERNAL_BLOCKING,
    }


def build_report() -> dict:
    rows = [run_scenario(code, spec) for code, spec in SCENARIOS.items()]
    passed = sum(1 for row in rows if row["engineering_pass"])
    return {
        "schema_version": "a01-a15/1.0.0",
        "generated_at": "2026-12-02",
        "summary": {
            "scenarios": len(rows),
            "engineering_pass": passed,
            "engineering_fail": len(rows) - passed,
            "external_blocking": sum(1 for row in rows if row["external_blocking"]),
        },
        "scenarios": rows,
    }


def to_markdown(report: dict) -> str:
    lines = [
        "# A01～A15 整组验收（2026-12-02）",
        "",
        "> 类型：验收 | 状态：工程通过（本机） | 创建：2026-12-02 | 更新：2026-12-02 | 负责人：实施 AI Agent",
        "> 关联：[统一学习任务服务实施计划](../plans/一人一课-统一学习任务服务-实施计划-2026-11-01.md) · [计划口径对照](../audits/统一学习任务服务计划口径对照-2026-12-02.md)",
        "> 边界：本记录执行仓库内定向测试；真实浏览器、真机/弱网、真实模型、AgentArts 云端和目标生产环境仍未验，不能据此宣称完整发布就绪。",
        "",
        "## 汇总",
        "",
        f"- 场景：{report['summary']['scenarios']}",
        f"- 工程通过：{report['summary']['engineering_pass']}",
        f"- 工程失败：{report['summary']['engineering_fail']}",
        f"- 仍有外部阻断的场景：{report['summary']['external_blocking']}",
        "",
        "| 编号 | 场景 | 工程结果 | 外部未验 |",
        "| --- | --- | --- | --- |",
    ]
    for row in report["scenarios"]:
        status = "PASS" if row["engineering_pass"] else "FAIL"
        flag = "（阻断完整验收）" if row["external_blocking"] else ""
        lines.append(f"| {row['code']} | {row['title']} | {status} | {flag}{'；'.join(row['external'])} |")
    lines += [
        "",
        "## 测试明细",
        "",
    ]
    for row in report["scenarios"]:
        lines.append(f"### {row['code']} {row['title']}")
        lines.append("")
        lines.append(f"工程结果：**{'PASS' if row['engineering_pass'] else 'FAIL'}**（returncode={row['returncode']}）")
        lines.append("")
        for test in row["tests"]:
            lines.append(f"- `{test}`")
        if row["output_tail"]:
            lines.append("")
            lines.append("```text")
            lines.extend(row["output_tail"])
            lines.append("```")
        lines.append("")
    lines += [
        "## 边界",
        "",
        "- `PASS` 只表示该场景登记的仓库内定向测试通过，不等于真实浏览器、真实模型、教师审校或生产环境通过。",
        "- A03、A09、A10、A11、A14、A15 仍有明确的真实浏览器/多设备/平台边界；A11 的 AgentArts 云端未部署，不能写“全部通过”。",
        "- 目标库迁移、真实费用、SLA/多实例和外部教师签字仍按 STATUS 跟踪。",
        "",
        "## 判读",
        "",
        "- 本组工程验收覆盖接口、状态迁移、幂等、账号隔离、复习/掌握度、操作题、SSE/取消和来源变化；不代表教学质量或发布就绪。",
        "- 外部边界解除后，应补真实浏览器、真机/弱网、云端和目标生产库记录，再更新本页与 STATUS。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="A01～A15 整组工程验收")
    parser.add_argument("--json", type=Path, help="写出 JSON 报告")
    parser.add_argument("--markdown", type=Path, help="写出 Markdown 报告")
    args = parser.parse_args()

    report = build_report()
    print(to_markdown(report))
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.markdown:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(to_markdown(report), encoding="utf-8")
    return 0 if report["summary"]["engineering_fail"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
