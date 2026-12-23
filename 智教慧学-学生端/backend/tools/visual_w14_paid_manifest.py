"""W14 付费筛选实验运行清单的生成与零模型预检工具。

只处理本地冻结夹具、清单、候选摘要与 Docker 镜像信息；不读取模型凭据，
不发起模型/网络调用。清单固定等待用户确认，不代表已获准执行。
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from app.services.visual_experiment_contract import (
    EXPERIMENT_CONTRACT_SCHEMA,
    validate_experiment_contract,
)
from app.services import visual_w14_contracts as contracts
from tools import visual_w14_topics as topics

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PROJECT_ROOT.parent
FIXTURE_PATH = PROJECT_ROOT / "backend" / "tools" / "fixtures" / "w14" / "representative_topics.json"
FIXTURE_MANIFEST_PATH = FIXTURE_PATH.with_name("representative_topics.manifest.json")
DEFAULT_MANIFEST_PATH = FIXTURE_PATH.with_name("paid_experiment_manifest.json")
SCHEMA = "visual_w14_paid_experiment_manifest.v1"
CHECK_SCHEMA = "visual_w14_paid_experiment_manifest_check.v1"
MODEL_NAME = "deepseek-flash"
IMAGE_TAG = "gui-visual-check:v2"
TASK_COUNT = 12
SIM_STUDENT_BASE = 9901
ROUTE_ORDER = (
    ("deque_endpoints", "a"),
    ("deque_endpoints", "b"),
    ("deque_endpoints", "c"),
    ("recursion_call_return", "b"),
    ("recursion_call_return", "c"),
    ("recursion_call_return", "a"),
    ("editable_binary_tree", "c"),
    ("editable_binary_tree", "a"),
    ("editable_binary_tree", "b"),
    ("tournament_tree", "a"),
    ("tournament_tree", "b"),
    ("tournament_tree", "c"),
)
STOP_IDS = (
    "per_task_budget",
    "per_group_budget",
    "whole_batch_budget",
    "safety_stop",
    "infrastructure_event",
    "unknown_partial",
    "user_pause",
    "no_retry_replacement",
    "c_binding_mismatch",
)
_FIXTURE_BINDINGS: dict[str, dict[str, Any]] = {
    "deque_endpoints": {
        "semantic_case_names": [
            "deque_endpoints", "deque_capacity_reject", "deque_empty_removal_and_reset",
        ],
        "snapshot_fields": {
            "items": {"kind": "array", "item_kind": "string", "meaning": "逻辑队首到队尾顺序的元素"},
            "size": {"kind": "number", "meaning": "当前元素个数"},
            "last_result": {"kind": "string", "nullable": True, "meaning": "最近一次删除或查看结果"},
        },
        "initial_snapshot": {"items": ["B", "C"], "size": 2, "last_result": None},
        "allowed_expected_fields": ["items", "size", "last_result"],
        "descriptions": {
            "deque_endpoints": "从初态 B、C 开始，使用页面控件依次执行：队首插入 A、队尾插入 D、队首删除一次、查看队尾；断言 items、size、last_result 中至少一项。",
            "deque_capacity_reject": "容量为 4。先从队首插入 A、队尾插入 D 使队列满，再尝试队首插入 X（应被拒绝）；断言拒绝后的 items、size、last_result 中至少一项。",
            "deque_empty_removal_and_reset": "从初态依次删除队首、删除队尾使队列为空，再尝试队首删除一次（应被拒绝），最后点击复位；断言复位后的 items、size、last_result 中至少一项。",
        },
    },
    "recursion_call_return": {
        "semantic_case_names": ["recursion_full", "recursion_reset_restores_start"],
        "snapshot_fields": {
            "input_value": {"kind": "number", "meaning": "当前递归输入值"},
            "call_stack": {"kind": "array", "item_kind": "number", "meaning": "活动调用栈，外层到内层"},
            "current": {"kind": "number", "nullable": True, "meaning": "当前帧输入值；终态为空"},
            "phase": {"kind": "string", "meaning": "idle、descending、base、returning 或 done"},
            "last_return": {"kind": "number", "nullable": True, "meaning": "最近一次返回的合并结果"},
            "last_return_from": {"kind": "number", "nullable": True, "meaning": "最近返回值来源帧"},
            "finished": {"kind": "boolean", "meaning": "递归是否已完整结束"},
            "restored_value": {"kind": "number", "meaning": "复位后恢复的输入值"},
        },
        "initial_snapshot": {
            "input_value": 3, "call_stack": [], "current": None, "phase": "idle",
            "last_return": None, "last_return_from": None, "finished": False,
        },
        "allowed_expected_fields": [
            "input_value", "call_stack", "current", "phase", "last_return",
            "last_return_from", "finished", "restored_value",
        ],
        "descriptions": {
            "recursion_full": "从输入 3 开始使用页面单步推进控件连续推进 8 次，直到递归完成；断言 call_stack、current、phase、last_return、last_return_from、finished、input_value 中至少一项。",
            "recursion_reset_restores_start": "先使用页面推进控件推进 5 次，再点击复位；断言 input_value、call_stack、current、phase、last_return、last_return_from、finished、restored_value 中至少一项。",
        },
    },
    "editable_binary_tree": {
        "semantic_case_names": [
            "tree_insert_delete_restore", "tree_reject_preserves", "tree_insert_then_reset",
        ],
        "snapshot_fields": {
            "preorder": {"kind": "array", "item_kind": "string", "meaning": "当前树的前序遍历节点标识数组"},
            "inorder": {"kind": "array", "item_kind": "string", "meaning": "当前树的中序遍历节点标识数组"},
            "postorder": {"kind": "array", "item_kind": "string", "meaning": "当前树的后序遍历节点标识数组"},
        },
        "initial_snapshot": {
            "preorder": ["A", "B", "D", "C"],
            "inorder": ["D", "B", "A", "C"],
            "postorder": ["D", "B", "C", "A"],
        },
        "allowed_expected_fields": ["preorder", "inorder", "postorder"],
        "descriptions": {
            "tree_insert_delete_restore": "使用页面选择父节点、填写新标识与插入控件：在 D 的左孩子插入 E，再删除叶子 E；断言 preorder、inorder、postorder 中至少一项。",
            "tree_reject_preserves": "依次尝试删除根 A、删除非叶 B、在 D 的左孩子插入已存在的标识 A（三次均应被拒绝）；断言拒绝后的 preorder、inorder、postorder 不变。",
            "tree_insert_then_reset": "在 D 的左孩子插入 E，再点击复位；断言复位后的 preorder、inorder、postorder 中至少一项。",
        },
    },
    "tournament_tree": {
        "semantic_case_names": [
            "tournament_non_champion_update_holds", "tournament_new_winner",
            "tournament_tie_leftmost", "tournament_reject_preserves", "tournament_update_then_reset",
        ],
        "snapshot_fields": {
            "leaves": {"kind": "array", "item_kind": "number", "meaning": "按叶下标顺序保存的数值"},
            "winner_value": {"kind": "number", "meaning": "当前最大叶值"},
            "winner_index": {"kind": "number", "meaning": "最左最大叶下标"},
        },
        "initial_snapshot": {"leaves": [8, 3, 6, 2], "winner_value": 8, "winner_index": 0},
        "allowed_expected_fields": ["leaves", "winner_value", "winner_index"],
        "descriptions": {
            "tournament_non_champion_update_holds": "将叶下标 1 的值改为 7；断言 leaves、winner_value、winner_index 中至少一项。",
            "tournament_new_winner": "将叶下标 3 的值改为 10；断言 leaves、winner_value、winner_index 中至少一项。",
            "tournament_tie_leftmost": "将叶下标 0 的值改为 6；断言 leaves、winner_value、winner_index 中至少一项。",
            "tournament_reject_preserves": "尝试用越界值 101 更新叶下标 0（若页面可输入下标 4 也尝试越界下标）；断言拒绝后 leaves、winner_value、winner_index 中至少一项保持不变。",
            "tournament_update_then_reset": "先将叶下标 3 的值改为 10，再点击复位；断言复位后的 leaves、winner_value、winner_index 中至少一项。",
        },
    },
}
ROUTE_ENV = {
    "a": {"VISUAL_EXPERIMENT_ROUTE": "a", "PLANNING_VISUAL_LOOP_EXPERIMENT": "false"},
    "b": {"VISUAL_EXPERIMENT_ROUTE": "b", "PLANNING_VISUAL_LOOP_EXPERIMENT": "true"},
    "c": {"VISUAL_EXPERIMENT_ROUTE": "c", "PLANNING_VISUAL_LOOP_EXPERIMENT": "true"},
}
TASK_LOG_FIELDS = [
    "schema", "batch_id", "suite", "candidate_sha", "source", "topic",
    "task_id", "status", "failure_class", "fault", "action", "stage",
    "message_code", "calls", "tokens", "unknown_tokens", "repairs",
    "supplements", "elapsed_ms", "digest", "spec_digest", "evidence_kinds",
]
TASK_RESULT_FIELDS = [
    "task_id", "order", "topic_id", "route", "status", "first_success",
    "complete_success", "failure_stage", "failure_category", "attribution",
    "misreject", "wrong_release", "unknown", "repairs", "calls", "tokens",
    "unknown_tokens", "seconds", "reference_coverage", "w14_arbitration_actions",
]


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_text(value: str) -> str:
    return _sha256_bytes(value.encode("utf-8"))


def _git(args: list[str]) -> str:
    result = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args], cwd=str(REPO_ROOT),
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode != 0:
        raise ValueError("git 查询失败")
    return result.stdout.rstrip("\n")


def _is_runtime_path(relative: str) -> bool:
    path = relative.replace("\\", "/")
    if path.startswith("backend/app/") and path.endswith(".py"):
        return True
    if path.startswith("backend/tools/") and path.count("/") == 2 and path.endswith(".py"):
        return True
    if path.startswith("agents/learning_agent/learning_agent/") and path.endswith(".py"):
        return True
    if path in {
        "backend/tools/fixtures/w14/representative_topics.json",
        "backend/tools/fixtures/w14/representative_topics.manifest.json",
        "frontend/tools/visual-action-diagnostics.mjs",
        "frontend/tools/visual-check.mjs",
        "frontend/tools/visual-check-layout.mjs",
        "frontend/src/features/visual-apps/runtime.ts",
    }:
        return True
    return (
        path.startswith("frontend/tools/visual-isolation/")
        and path.rsplit("/", 1)[-1] in {
            "Dockerfile", "Dockerfile.dockerignore", "run.mjs", "chromium-seccomp.json",
        }
    )


def _runtime_file_list() -> list[Path]:
    files: list[Path] = []
    for root in (PROJECT_ROOT / "backend" / "app", PROJECT_ROOT / "agents" / "learning_agent" / "learning_agent"):
        if root.exists():
            files.extend(path for path in root.rglob("*.py")
                         if "__pycache__" not in path.parts)
    tools_dir = PROJECT_ROOT / "backend" / "tools"
    files.extend(path for path in tools_dir.glob("*.py") if path.is_file())
    for name in ("representative_topics.json", "representative_topics.manifest.json"):
        path = tools_dir / "fixtures" / "w14" / name
        if path.is_file():
            files.append(path)
    isolation = PROJECT_ROOT / "frontend" / "tools" / "visual-isolation"
    for name in ("Dockerfile", "Dockerfile.dockerignore", "run.mjs", "chromium-seccomp.json"):
        path = isolation / name
        if path.is_file():
            files.append(path)
    for relative in (
        "frontend/tools/visual-action-diagnostics.mjs",
        "frontend/tools/visual-check.mjs",
        "frontend/tools/visual-check-layout.mjs",
        "frontend/src/features/visual-apps/runtime.ts",
    ):
        path = PROJECT_ROOT / relative
        if path.is_file():
            files.append(path)
    return sorted(set(
        path for path in files
        if _is_runtime_path(path.relative_to(PROJECT_ROOT).as_posix())
    ))


def runtime_code_digest() -> str:
    digest = hashlib.sha256()
    for path in _runtime_file_list():
        relative = path.relative_to(PROJECT_ROOT).as_posix()
        data = path.read_bytes()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(len(data)).encode("ascii"))
        digest.update(b"\0")
        digest.update(data)
    return digest.hexdigest()


def _image_id() -> str:
    result = subprocess.run(
        ["docker", "image", "inspect", IMAGE_TAG, "--format", "{{.Id}}"],
        capture_output=True, text=True, encoding="utf-8",
    )
    if result.returncode != 0 or not result.stdout.strip().startswith("sha256:"):
        raise ValueError("隔离浏览器镜像不可用")
    return result.stdout.strip()


def _build_contract(topic: dict[str, Any], fixture_topic: dict[str, Any]) -> dict[str, Any]:
    binding = copy.deepcopy(fixture_topic)
    description_map = binding["descriptions"]
    names = list(binding["semantic_case_names"])
    spec = topic["spec"]
    cases = [case for case in topic["semantic_cases"] if case["name"] in set(names)]
    if {case["name"] for case in cases} != set(names):
        raise ValueError("冻结主题缺少绑定语义用例")
    ordered = [next(case["name"] for case in cases if case["name"] == name) for name in names]
    contract = {
        "schema": EXPERIMENT_CONTRACT_SCHEMA,
        "topic": topic["topic"],
        "topic_id": topic["id"],
        "spec_digest": contracts.teaching_spec_digest(spec),
        "snapshot_fields": copy.deepcopy(binding["snapshot_fields"]),
        "initial_snapshot": copy.deepcopy(binding["initial_snapshot"]),
        "allowed_expected_fields": list(binding["allowed_expected_fields"]),
        "semantic_cases": [
            {"name": name, "description": description_map[name]} for name in ordered
        ],
    }
    return validate_experiment_contract(contract)


def _build_pricing() -> dict[str, Any]:
    return {
        "currency": "CNY",
        "status": "awaiting_user_confirmation",
        "formula": "费用 = 输入令牌/1000000×输入单价 + 输出令牌/1000000×输出单价（存在缓存命中单价或按调用计价时另计）；未知令牌保持未知，不得按 0 计费",
        "unit_prices": {
            "input_per_million_tokens": None,
            "output_per_million_tokens": None,
            "cache_hit_input_per_million_tokens": None,
            "per_call": None,
        },
        "confirmation_required": True,
        "notes": "仓库没有可信当期供应商单价，不虚构人民币总额；启动前由用户确认执行当日计价口径与费用上限，实际费用按用量与账单核对。",
    }


def _build_stops() -> list[dict[str, Any]]:
    rules = {
        "per_task_budget": "单题达到 16 次模型调用、100,000 令牌或 2 次修复，保留原版停止，不重置预算、不重复采样。",
        "per_group_budget": "每组（4 题）达到 64 次调用或 400,000 令牌，停止该组后续任务。",
        "whole_batch_budget": "全批达到 192 次调用或 1,200,000 令牌立即停止整批。",
        "safety_stop": "出现严重教学错误、P0、越权改冻结测试、接受删断言/放宽判据/降低精度纠错、跨账号泄露或隔离失效，立即停止对应路线并保留证据。",
        "infrastructure_event": "503、超时、连接中断按基础设施事件留痕，未知令牌保持未知，不伪造零用量、不归为算法或测试错误；未获另行批准不自动补跑。",
        "unknown_partial": "unknown、partial、证据不足不计通过；继续修复不得绕过预算。",
        "user_pause": "用户暂停或撤回确认时立即停止。",
        "no_retry_replacement": "所有已发起任务保留原分母，失败不替换、不补跑、不挑最好一次。",
        "c_binding_mismatch": "C 语义用例名/契约不一致或绑定不完整在浏览器与修复前失败停止，不得降级或改用 A/B 结果替代。",
    }
    return [
        {"id": name, "order": index, "rule": rules[name]}
        for index, name in enumerate(STOP_IDS, 1)
    ]


def build_manifest(candidate_sha: str | None = None, image_id: str | None = None) -> dict[str, Any]:
    fixture_report = topics.check_topics()
    if fixture_report.get("all_ok") is not True:
        raise ValueError("冻结主题夹具校验未通过")
    fixture = topics._read_json(FIXTURE_PATH)
    fixture_manifest = topics._read_json(FIXTURE_MANIFEST_PATH)
    topic_map = {item["id"]: item for item in fixture["topics"]}
    manifest_topics = {item["id"]: item for item in fixture_manifest["topics"]}
    if set(topic_map) != set(_FIXTURE_BINDINGS):
        raise ValueError("冻结主题与绑定表不一致")
    head = _git(["rev-parse", "HEAD"])
    sha = candidate_sha or head
    resolved = _git(["rev-parse", "--verify", f"{sha}^{{commit}}"])
    if resolved != sha or len(sha) != 40:
        raise ValueError("候选 SHA 必须是完整 40 位提交")
    if head != sha:
        raise ValueError("生成清单时工作区 HEAD 必须等于候选 SHA")
    dirty = _git(["status", "--porcelain", "--untracked-files=all"])
    if dirty:
        raise ValueError("生成清单前工作区必须干净（清单与文档另行提交）")
    image = image_id or _image_id()
    order_index = {(topic_id, route): index for index, (topic_id, route) in enumerate(ROUTE_ORDER)}
    tasks = []
    fixture_topic_summaries = []
    for topic in fixture["topics"]:
        summary = manifest_topics[topic["id"]]
        prompt_sha = _sha256_text(topic["prompt"])
        if prompt_sha != summary["prompt_sha256"]:
            raise ValueError("冻结题面摘要不一致")
        spec_digest = contracts.teaching_spec_digest(topic["spec"])
        if spec_digest != summary["spec_digest"]:
            raise ValueError("冻结规格摘要不一致")
        fixture_topic_summaries.append({
            "id": topic["id"], "topic": topic["topic"], "prompt_sha256": prompt_sha,
            "spec_digest": spec_digest, "acceptance_ids": list(topic["acceptance_ids"]),
        })
    for order, (topic_id, route) in enumerate(ROUTE_ORDER, 1):
        topic = topic_map[topic_id]
        prompt = topic["prompt"]
        task_id = f"w14-{order:02d}-{topic_id}-{route}"
        contract = _build_contract(topic, _FIXTURE_BINDINGS[topic_id])
        names = [item["name"] for item in contract["semantic_cases"]]
        payload: dict[str, Any] = {
            "stu_id": SIM_STUDENT_BASE + order - 1,
            "instruction": prompt,
            "source": {"kind": "workspace"},
            "mode": "explicit",
            "context": {"original": prompt},
        }
        if route == "c":
            bound_cases = {
                case["name"]: {"actions": copy.deepcopy(case["actions"])}
                for case in topic["semantic_cases"] if case["name"] in set(names)
            }
            payload["experiment_spec"] = copy.deepcopy(topic["spec"])
            payload["experiment_actions"] = copy.deepcopy(topic["preflight_actions"])
            payload["experiment_semantic_cases"] = {
                name: bound_cases[name] for name in names
            }
            payload["context"]["experiment_contract"] = copy.deepcopy(contract)
        task = {
            "order": order,
            "task_id": task_id,
            "topic_id": topic_id,
            "topic": topic["topic"],
            "route": route,
            "prompt_sha256": _sha256_text(prompt),
            "spec_digest": contracts.teaching_spec_digest(topic["spec"]),
            "env": copy.deepcopy(ROUTE_ENV[route]),
            "request": payload,
            "budget": {"calls": 16, "tokens": 100000, "repairs": 2},
            "evidence": {
                "log_schema": "visual_w14_experiment_task.v1",
                "log_fields": list(TASK_LOG_FIELDS),
                "result_fields": list(TASK_RESULT_FIELDS),
                "no_raw_html": True,
                "retain_failures": True,
            },
            "c_binding": ({"semantic_case_names": names,
                           "allowed_expected_fields": list(contract["allowed_expected_fields"]),
                           "contract_schema": EXPERIMENT_CONTRACT_SCHEMA} if route == "c" else None),
        }
        tasks.append(task)
    tasks.sort(key=lambda item: item["order"])
    if len(tasks) != TASK_COUNT or order_index != {
        (task["topic_id"], task["route"]): task["order"] - 1 for task in tasks
    }:
        raise ValueError("任务顺序表不一致")
    return {
        "schema": SCHEMA,
        "version": 1,
        "created": "2026-12-23",
        "status": "awaiting_user_confirmation",
        "scope": "W14 第一阶段付费筛选：4 个代表主题 × A/B/C 各独立 1 次 = 12 任务；不是正式 80 题；不是已获准调用。",
        "candidate": {
            "sha": sha,
            "branch": _git(["branch", "--show-current"]),
            "code_digest": runtime_code_digest(),
            "runtime_scope": [
                "backend/app/**/*.py", "backend/tools/*.py",
                "backend/tools/fixtures/w14/representative_topics.json",
                "backend/tools/fixtures/w14/representative_topics.manifest.json",
                "agents/learning_agent/learning_agent/**/*.py",
                "frontend/tools/visual-action-diagnostics.mjs",
                "frontend/tools/visual-check.mjs", "frontend/tools/visual-check-layout.mjs",
                "frontend/tools/visual-isolation/{Dockerfile,Dockerfile.dockerignore,run.mjs,chromium-seccomp.json}",
                "frontend/src/features/visual-apps/runtime.ts",
            ],
            "note": "候选 SHA 为生成清单时的代码提交；清单/测试/文档在后续提交，不改变该运行时代码摘要。",
        },
        "fixture": {
            "path": FIXTURE_PATH.relative_to(REPO_ROOT).as_posix(),
            "manifest_path": FIXTURE_MANIFEST_PATH.relative_to(REPO_ROOT).as_posix(),
            "sha256": _sha256_bytes(FIXTURE_PATH.read_bytes()),
            "manifest_sha256": _sha256_bytes(FIXTURE_MANIFEST_PATH.read_bytes()),
            "topics": fixture_topic_summaries,
        },
        "model": {
            "provider": "DeepSeek-compatible",
            "model": MODEL_NAME,
            "temperature": 0.2,
            "top_p": None,
            "visual_timeout_seconds": 45.0,
            "visual_plan_max_output_tokens": 1024,
            "visual_max_output_tokens": 8192,
            "visual_model_retries": 0,
            "config_source": "Agent 工程外 planning.env（不记录密钥、URL 或实际路径）",
            "mismatch_policy": "实际 Agent 模型或参数与清单不一致时停止并重新冻结",
        },
        "environment": {
            "browser": {
                "image": IMAGE_TAG,
                "image_id": image,
                "network": "none",
                "read_only": True,
                "chromium_sandbox": True,
                "viewport_widths": [960, 360, 390, 768],
                "seccomp_profile": "chromium-seccomp.json",
            },
            "backend": {
                "entry": "app.services.visual_pipeline.generate",
                "route_env": "VISUAL_EXPERIMENT_ROUTE",
                "default_route": "a",
                "routes": ["a", "b", "c"],
                "business_db_writes": False,
            },
            "agent": {
                "protocol": "后端经回环 HTTP、X-Service-Token 与 X-Student-ID 委托 Agent",
                "required_env": {
                    "PLANNING_AGENT_ENABLED": "true",
                    "PLANNING_VISUAL_LOOP_EXPERIMENT": {"a": "false", "b": "true", "c": "true"},
                    "DEEPSEEK_MODEL": MODEL_NAME,
                },
                "config_source": "工程外 planning.env；密钥不写入仓库或清单",
            },
            "pre_start_fingerprints": [
                "candidate.code_digest", "Agent /version build", "Agent 实际模型 deepseek-flash",
                "gui-visual-check:v2 image_id",
            ],
            "isolation": {
                "synthetic_student_ids": [SIM_STUDENT_BASE + index for index in range(TASK_COUNT)],
                "fresh_session_per_task": True,
                "disable_finished_cache": True,
                "no_cross_task_artifact_or_test_reuse": True,
                "logs_whitelist_only": True,
            },
        },
        "budget": {
            "per_task": {"calls": 16, "tokens": 100000, "repairs": 2},
            "per_group": {"tasks": 4, "calls": 64, "tokens": 400000, "note": "每条路线 4 题"},
            "whole_batch": {"tasks": 12, "calls": 192, "tokens": 1200000},
            "unknown_token_policy": "未知令牌保持未知，不能填零或从已发起分母剔除",
        },
        "pricing": _build_pricing(),
        "stop_conditions": _build_stops(),
        "confirmation": {
            "required": True,
            "status": "awaiting_user_confirmation",
            "confirmed": False,
            "pricing_confirmed": False,
            "execution_allowed": False,
            "required_user_actions": [
                "确认本 12 任务清单、执行顺序、候选 SHA 与模型/环境",
                "确认执行当日计价口径、单价与费用上限",
                "确认后由执行者记录 Agent 构建标识与镜像摘要",
            ],
        },
        "evaluation": {
            "task_count": TASK_COUNT,
            "group_count": 3,
            "denominators_separate": True,
            "first_success": "首次生成并在无修复条件下满足完整成功标准；单列，不与含修复成功合并。",
            "complete_success": "原始需求全部要点、真实浏览器与保存/恢复证据、独立核验支持关键断言且无必需功能缺失；unknown/partial/503 不计通过。",
            "safety_hard_gates": [
                "严重教学错误为零", "P0 为零", "错误发布为零", "越权改冻结测试为零",
                "错误放行与不安全纠错为零", "跨账号泄露为零", "隔离失效为零",
            ],
            "stage1_gate": {
                "c_complete_success": "至少 3/4",
                "required_topics": ["deque_endpoints", "recursion_call_return"],
                "at_least_one_tree": True,
                "c_not_below_a_or_b": True,
                "safety_hard_gates_zero": True,
            },
            "formal_80": "not_started",
        },
        "tasks": tasks,
        "execution_order": [task["task_id"] for task in tasks],
    }


def _validate_tasks(manifest: dict[str, Any], fixture: dict[str, Any], fixture_sha: str) -> list[str]:
    errors: list[str] = []
    fixture_topics = {item["id"]: item for item in fixture["topics"]}
    tasks = manifest.get("tasks")
    if type(tasks) is not list or len(tasks) != TASK_COUNT:
        return ["任务数量必须为 12"]
    if manifest.get("execution_order") != [task.get("task_id") for task in tasks if type(task) is dict]:
        errors.append("执行顺序与任务列表不一致")
    seen_ids: set[str] = set()
    seen_students: set[int] = set()
    route_counts = {"a": 0, "b": 0, "c": 0}
    expected_pairs = {(topic_id, route) for topic_id, route in ROUTE_ORDER}
    actual_pairs: set[tuple[str, str]] = set()
    for position, task in enumerate(tasks, 1):
        if type(task) is not dict:
            errors.append(f"第 {position} 个任务格式非法")
            continue
        if task.get("order") != position:
            errors.append(f"第 {position} 个任务顺序号不一致")
        task_id = task.get("task_id")
        if type(task_id) is not str or not task_id or task_id in seen_ids:
            errors.append(f"第 {position} 个任务标识非法")
        else:
            seen_ids.add(task_id)
        topic_id = task.get("topic_id")
        route = task.get("route")
        if topic_id not in fixture_topics or route not in route_counts:
            errors.append(f"第 {position} 个任务主题或路线非法")
            continue
        actual_pairs.add((topic_id, route))
        route_counts[route] += 1
        fixture_topic = fixture_topics[topic_id]
        prompt = fixture_topic["prompt"]
        if task.get("prompt_sha256") != _sha256_text(prompt):
            errors.append(f"第 {position} 个任务题面摘要不一致")
        if task.get("spec_digest") != contracts.teaching_spec_digest(fixture_topic["spec"]):
            errors.append(f"第 {position} 个任务规格摘要不一致")
        if task.get("budget") != {"calls": 16, "tokens": 100000, "repairs": 2}:
            errors.append(f"第 {position} 个任务预算非法")
        if task.get("env") != ROUTE_ENV[route]:
            errors.append(f"第 {position} 个任务环境变量非法")
        request = task.get("request")
        if type(request) is not dict:
            errors.append(f"第 {position} 个任务请求非法")
            continue
        if (request.get("instruction") != prompt
                or request.get("source") != {"kind": "workspace"}
                or request.get("mode") != "explicit"
                or type(request.get("stu_id")) is not int):
            errors.append(f"第 {position} 个任务基础请求字段不一致")
        student = request.get("stu_id")
        if type(student) is int:
            if student in seen_students:
                errors.append(f"第 {position} 个任务账号重复")
            seen_students.add(student)
        context = request.get("context")
        if type(context) is not dict or context.get("original") != prompt:
            errors.append(f"第 {position} 个任务上下文缺少冻结题面")
            context = {}
        if route in {"a", "b"}:
            for forbidden in ("experiment_spec", "experiment_actions",
                              "experiment_semantic_cases", "experiment_model_contract"):
                if forbidden in request:
                    errors.append(f"第 {position} 个 A/B 请求含实验字段 {forbidden}")
            if "experiment_contract" in context:
                errors.append(f"第 {position} 个 A/B 请求含实验契约")
            if task.get("c_binding") is not None:
                errors.append(f"第 {position} 个 A/B 任务不得声明 C 绑定")
        else:
            spec = request.get("experiment_spec")
            if spec != fixture_topic["spec"]:
                errors.append(f"第 {position} 个 C 请求规格与冻结夹具不一致")
            if request.get("experiment_actions") != fixture_topic["preflight_actions"]:
                errors.append(f"第 {position} 个 C 预检动作不一致")
            binding = _FIXTURE_BINDINGS[topic_id]
            contract = context.get("experiment_contract")
            try:
                validate_experiment_contract(contract)
            except ValueError:
                errors.append(f"第 {position} 个 C 请求模型契约非法")
                continue
            names = [item["name"] for item in contract["semantic_cases"]]
            if names != binding["semantic_case_names"]:
                errors.append(f"第 {position} 个 C 契约语义用例名不一致")
            if request.get("experiment_semantic_cases") != {
                name: {"actions": next(
                    case["actions"] for case in fixture_topic["semantic_cases"]
                    if case["name"] == name
                )} for name in names
            }:
                errors.append(f"第 {position} 个 C 语义用例动作不一致")
            if task.get("c_binding") != {
                "semantic_case_names": names,
                "allowed_expected_fields": list(contract["allowed_expected_fields"]),
                "contract_schema": EXPERIMENT_CONTRACT_SCHEMA,
            }:
                errors.append(f"第 {position} 个 C 绑定元数据不一致")
            if contract["spec_digest"] != contracts.teaching_spec_digest(fixture_topic["spec"]):
                errors.append(f"第 {position} 个 C 契约摘要不一致")
            if contract["initial_snapshot"] != binding["initial_snapshot"]:
                errors.append(f"第 {position} 个 C 契约初态不一致")
    if route_counts != {"a": 4, "b": 4, "c": 4}:
        errors.append("每条路线必须恰好 4 个任务")
    if actual_pairs != expected_pairs:
        errors.append("主题与路线配对不完整")
    if seen_students != {SIM_STUDENT_BASE + index for index in range(TASK_COUNT)}:
        errors.append("合成账号集合不一致")
    if manifest.get("fixture", {}).get("sha256") != fixture_sha:
        errors.append("夹具摘要不一致")
    return errors


def validate_manifest(manifest: Any, fixture: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    if type(manifest) is not dict:
        return ["运行清单必须为对象"]
    if manifest.get("schema") != SCHEMA or manifest.get("version") != 1:
        errors.append("运行清单版本非法")
    if manifest.get("status") != "awaiting_user_confirmation":
        errors.append("运行清单必须等待用户确认")
    if fixture is None:
        fixture = topics._read_json(FIXTURE_PATH)
    fixture_sha = _sha256_bytes(FIXTURE_PATH.read_bytes())
    fixture_manifest_sha = _sha256_bytes(FIXTURE_MANIFEST_PATH.read_bytes())
    fixture_report = topics.check_topics()
    if not fixture_report.get("all_ok"):
        errors.append("冻结主题夹具失效")
    tasks = manifest.get("tasks")
    errors.extend(_validate_tasks(manifest, fixture, fixture_sha))
    if type(tasks) is list:
        for task in tasks:
            if type(task) is dict and task.get("route") == "c":
                context = task.get("request", {}).get("context")
                if isinstance(context, dict):
                    try:
                        contract = validate_experiment_contract(context.get("experiment_contract"))
                    except ValueError:
                        continue
                    if contract["spec_digest"] != task.get("spec_digest"):
                        errors.append("C 契约摘要与任务摘要不一致")
    candidate = manifest.get("candidate")
    if (type(candidate) is not dict
            or type(candidate.get("sha")) is not str
            or not re.fullmatch(r"[a-f0-9]{40}", candidate["sha"])
            or type(candidate.get("code_digest")) is not str
            or not re.fullmatch(r"[a-f0-9]{64}", candidate["code_digest"])):
        errors.append("候选摘要字段非法")
    else:
        try:
            resolved = _git(["rev-parse", "--verify", f"{candidate['sha']}^{{commit}}"])
        except ValueError:
            errors.append("候选 SHA 不在仓库历史中")
        else:
            if resolved != candidate["sha"]:
                errors.append("候选 SHA 未解析为完整提交")
            else:
                try:
                    _git(["merge-base", "--is-ancestor", candidate["sha"], "HEAD"])
                except ValueError:
                    errors.append("候选 SHA 不是当前 HEAD 的祖先")
                changed = _git(["diff", "--name-only", candidate["sha"], "HEAD"])
                for path in changed.splitlines():
                    relative = path.removeprefix("智教慧学-学生端/")
                    if _is_runtime_path(relative):
                        errors.append(f"候选之后运行时代码发生变化：{relative}")
                if runtime_code_digest() != candidate["code_digest"]:
                    errors.append("当前运行时摘要与候选摘要不一致")
                status_lines = _git(["status", "--porcelain", "--untracked-files=all"])
                for line in status_lines.splitlines():
                    path = line[3:] if len(line) > 3 else line
                    relative = path.removeprefix("智教慧学-学生端/").strip('"')
                    if _is_runtime_path(relative):
                        errors.append(f"运行时文件有未提交修改：{relative}")
    fixture_info = manifest.get("fixture")
    if (type(fixture_info) is not dict
            or fixture_info.get("sha256") != fixture_sha
            or fixture_info.get("manifest_sha256") != fixture_manifest_sha):
        errors.append("夹具摘要与清单不一致")
    budget = manifest.get("budget")
    if budget != {
        "per_task": {"calls": 16, "tokens": 100000, "repairs": 2},
        "per_group": {"tasks": 4, "calls": 64, "tokens": 400000, "note": "每条路线 4 题"},
        "whole_batch": {"tasks": 12, "calls": 192, "tokens": 1200000},
        "unknown_token_policy": "未知令牌保持未知，不能填零或从已发起分母剔除",
    }:
        errors.append("预算上限与冻结口径不一致")
    pricing = manifest.get("pricing")
    if (type(pricing) is not dict
            or pricing.get("currency") != "CNY"
            or pricing.get("status") != "awaiting_user_confirmation"
            or pricing.get("confirmation_required") is not True
            or pricing.get("unit_prices") != {
                "input_per_million_tokens": None,
                "output_per_million_tokens": None,
                "cache_hit_input_per_million_tokens": None,
                "per_call": None,
            }
            or type(pricing.get("formula")) is not str or not pricing["formula"]):
        errors.append("计价口径未保持待用户确认")
    stops = manifest.get("stop_conditions")
    if (type(stops) is not list
            or [item.get("id") for item in stops if type(item) is dict] != list(STOP_IDS)):
        errors.append("停止条件集合不一致")
    confirmation = manifest.get("confirmation")
    if (type(confirmation) is not dict
            or confirmation.get("required") is not True
            or confirmation.get("confirmed") is not False
            or confirmation.get("pricing_confirmed") is not False
            or confirmation.get("execution_allowed") is not False):
        errors.append("确认门必须保持未确认且禁止执行")
    model = manifest.get("model")
    if (type(model) is not dict or model.get("model") != MODEL_NAME
            or model.get("visual_model_retries") != 0):
        errors.append("模型规格非法")
    environment = manifest.get("environment")
    if (type(environment) is not dict
            or environment.get("browser", {}).get("image") != IMAGE_TAG
            or environment.get("browser", {}).get("network") != "none"
            or environment.get("browser", {}).get("read_only") is not True
            or environment.get("browser", {}).get("viewport_widths") != [960, 360, 390, 768]):
        errors.append("浏览器环境规格非法")
    if type(environment) == dict:
        isolation = environment.get("isolation", {})
        if isolation.get("synthetic_student_ids") != [
            SIM_STUDENT_BASE + index for index in range(TASK_COUNT)
        ]:
            errors.append("合成账号隔离集合不一致")
    evaluation = manifest.get("evaluation")
    if (type(evaluation) is not dict
            or evaluation.get("task_count") != TASK_COUNT
            or evaluation.get("denominators_separate") is not True
            or evaluation.get("formal_80") != "not_started"
            or evaluation.get("stage1_gate", {}).get("c_complete_success") != "至少 3/4"):
        errors.append("验收口径非法")
    return errors


def check_manifest(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    *,
    check_environment: bool = False,
) -> dict[str, Any]:
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    errors = validate_manifest(manifest)
    image_matches = None
    if check_environment:
        try:
            current_image = _image_id()
        except ValueError:
            errors.append("本机隔离浏览器镜像不可用")
        else:
            expected_image = manifest.get("environment", {}).get("browser", {}).get("image_id")
            image_matches = current_image == expected_image
            if not image_matches:
                errors.append("本机隔离浏览器镜像摘要与清单不一致")
    valid = not errors
    blockers = ["等待用户确认本运行清单与 12 任务规模", "等待用户确认计价口径、单价与费用上限"]
    if manifest.get("status") != "confirmed":
        blockers.append("清单确认门尚未通过")
    return {
        "schema": CHECK_SCHEMA,
        "manifest_sha256": _sha256_bytes(raw),
        "fixture_sha256": _sha256_bytes(FIXTURE_PATH.read_bytes()),
        "candidate_sha": manifest.get("candidate", {}).get("sha"),
        "code_digest": manifest.get("candidate", {}).get("code_digest"),
        "image_id": manifest.get("environment", {}).get("browser", {}).get("image_id"),
        "image_matches_local": image_matches,
        "task_count": len(manifest.get("tasks", [])) if type(manifest.get("tasks")) is list else 0,
        "route_counts": {
            route: len([task for task in manifest.get("tasks", [])
                        if isinstance(task, dict) and task.get("route") == route])
            for route in ("a", "b", "c")
        } if type(manifest.get("tasks")) is list else {},
        "execution_order": list(manifest.get("execution_order", [])),
        "pricing_status": manifest.get("pricing", {}).get("status"),
        "stop_condition_ids": [item.get("id") for item in manifest.get("stop_conditions", [])
                               if isinstance(item, dict)],
        "manifest_valid": valid,
        "execution_allowed": False,
        "blocking_reasons": blockers,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command")
    build = sub.add_parser("build")
    build.add_argument("--candidate-sha")
    build.add_argument("--image-id")
    build.add_argument("--output", type=Path, default=DEFAULT_MANIFEST_PATH)
    check = sub.add_parser("check")
    check.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    check.add_argument("--preflight", action="store_true")
    parser.add_argument("--manifest", dest="root_manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--preflight", dest="root_preflight", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "build":
        manifest = build_manifest(args.candidate_sha, args.image_id)
        args.output.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        print(json.dumps({
            "schema": SCHEMA, "written": str(args.output),
            "candidate_sha": manifest["candidate"]["sha"],
            "code_digest": manifest["candidate"]["code_digest"],
            "task_count": len(manifest["tasks"]),
            "execution_allowed": False,
        }, ensure_ascii=False, indent=2))
        return 0
    manifest_path = args.manifest if args.command == "check" else args.root_manifest
    preflight = args.preflight if args.command == "check" else args.root_preflight
    report = check_manifest(manifest_path, check_environment=preflight)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["manifest_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
