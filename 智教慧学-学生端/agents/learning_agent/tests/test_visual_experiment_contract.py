"""W14 C 实验契约在 Agent 侧只对显式 experiment_contract 生效。"""
import json
import unittest
from types import SimpleNamespace

from pydantic import SecretStr

from learning_agent.settings import ModelSettings
from learning_agent.visual_apps import (
    Request,
    _experiment_contract,
    _experiment_contract_prompt,
    run_app,
)

CONTRACT = {
    "schema": "visual_w14_c_model_contract.v1",
    "topic": "双端队列",
    "topic_id": "deque_endpoints",
    "spec_digest": "a" * 64,
    "snapshot_fields": {
        "items": {"kind": "array", "item_kind": "string", "meaning": "队列元素"},
        "size": {"kind": "number", "meaning": "当前长度"},
        "last_result": {"kind": "string", "nullable": True, "meaning": "最近结果"},
    },
    "initial_snapshot": {"items": ["B", "C"], "size": 2, "last_result": None},
    "allowed_expected_fields": ["items", "size", "last_result"],
    "semantic_cases": [{"name": "deque-terminal", "description": "队列操作终态"}],
}


class VisualExperimentContractTests(unittest.IsolatedAsyncioTestCase):
    def test_contract_is_optional_and_strict_without_echoing_sentinel(self):
        plain = Request(student_id="42", instruction="队列演示", context={"original": "队列演示"})
        self.assertIsNone(_experiment_contract(plain))
        req = Request(student_id="42", instruction="队列演示",
                      context={"original": "队列演示", "experiment_contract": CONTRACT})
        self.assertEqual(_experiment_contract(req), CONTRACT)
        bad = dict(CONTRACT, extra="哨兵值")
        with self.assertRaises(ValueError) as error:
            _experiment_contract(Request(
                student_id="42", instruction="队列演示",
                context={"experiment_contract": bad},
            ))
        self.assertNotIn("哨兵", str(error.exception))
        for broken in (
            dict(CONTRACT, spec_digest="bad"),
            dict(CONTRACT, allowed_expected_fields=["missing"]),
            dict(CONTRACT, semantic_cases=[{"name": "dup", "description": "a"},
                                           {"name": "dup", "description": "b"}]),
            dict(CONTRACT, snapshot_fields={"items": {"kind": "array", "item_kind": "哨兵", "meaning": "x"}}),
        ):
            with self.assertRaises(ValueError):
                _experiment_contract(Request(
                    student_id="42", instruction="队列演示",
                    context={"experiment_contract": broken},
                ))

    def test_prompt_adds_required_case_names_and_fields_only_for_contract(self):
        self.assertEqual(_experiment_contract_prompt("tests", None), "")
        self.assertEqual(_experiment_contract_prompt("review", CONTRACT), "")
        prompt = _experiment_contract_prompt("tests", CONTRACT)
        self.assertIn("deque-terminal", prompt)
        self.assertIn("队列操作终态", prompt)
        self.assertIn("last_result", prompt)
        self.assertIn("必须恰好生成 1 个用例", prompt)
        compose = _experiment_contract_prompt("compose", CONTRACT)
        self.assertIn("snapshot_fields", compose)
        self.assertIn("items", compose)

    async def test_control_protocol_marker_adds_only_minimal_loop_controls(self):
        slot = {
            "id": "s1", "section_id": "main", "delivery": "canvas", "form": "队列实验",
            "required_actions": ["按钮 #w14_push_front，参数输入 #w14_push_front_value"],
            "acceptance": [{"id": "a", "check": "检查队列"}],
            "evidence_refs": [], "state_schema": "custom", "risk": "low",
        }
        base = dict(
            student_id="42", instruction="队列实验", source={"kind": "workspace"},
            mode="explicit", slot=slot, plan_hash="abc",
            context={"experiment_contract": CONTRACT},
        )

        class Capture:
            def __init__(self):
                self.prompt = ""
                self.user_data = ""

            async def complete(self, messages, **kwargs):
                self.prompt = messages[0]["content"]
                self.user_data = messages[1]["content"]
                return SimpleNamespace(
                    content=json.dumps({
                        "title": "队列实验",
                        "snapshot_fields": CONTRACT["snapshot_fields"],
                        "html": '<button id="w14_push_front">插入</button>',
                    }),
                    prompt_tokens=1, completion_tokens=1,
                )

        for marker, expected in ((None, False), ("w14_controls_v1", True)):
            request_data = dict(base)
            if marker is not None:
                request_data["context"] = {**base["context"], "experiment_control_protocol": marker}
            transport = Capture()
            await run_app(ModelSettings(api_key=SecretStr("test")), "compose",
                          Request(**request_data), transport=transport)
            self.assertEqual('id="w14_<动作名>"' in transport.prompt, expected)
            if expected:
                self.assertIn('id="w14_<动作名>_<参数名>"', transport.prompt)
                self.assertIn("w14_push_front_value", transport.user_data)
                self.assertIn("snapshot_fields", transport.prompt)
                self.assertIn("eval/Function", transport.prompt)

    async def test_repair_control_protocol_requests_full_artifact_not_changes(self):
        slot = {
            "id": "s1", "section_id": "main", "delivery": "canvas", "form": "队列实验",
            "required_actions": ["按钮 #w14_push_front，参数输入 #w14_push_front_value"],
            "acceptance": [{"id": "a", "check": "检查队列"}],
            "evidence_refs": [], "state_schema": "custom", "risk": "low",
        }
        html = '<div id="app"><button id="w14_push_front">插入</button><input id="w14_push_front_value"></div>'
        artifact = {
            "title": "队列实验", "snapshot_fields": CONTRACT["snapshot_fields"], "html": html,
        }

        class Capture:
            def __init__(self):
                self.prompt = ""

            async def complete(self, messages, **kwargs):
                self.prompt = messages[0]["content"]
                return SimpleNamespace(
                    content=json.dumps({
                        "title": "队列实验", "snapshot_fields": CONTRACT["snapshot_fields"],
                        "html": html.replace("</div>", "<span>已修复</span></div>"),
                    }),
                    prompt_tokens=2, completion_tokens=2,
                )

        transport = Capture()
        request = Request(
            student_id="42", instruction="队列实验", source={"kind": "workspace"},
            mode="explicit", slot=slot, artifact=artifact, plan_hash="abc",
            issues={"first_failure": {"name": "deque-terminal", "mismatches": [{
                "index": 1, "key": "items", "expected": "[]", "actual": "[]",
            }]}, "cases": []},
            context={"experiment_contract": CONTRACT,
                     "experiment_control_protocol": "w14_controls_v1"},
        )
        result = await run_app(
            ModelSettings(api_key=SecretStr("test")), "repair", request, transport=transport,
        )
        self.assertIn("本次必须直接返回完整制品", transport.prompt)
        self.assertNotIn('{"changes":[{"before"', transport.prompt)
        self.assertNotIn("优先局部补丁", transport.prompt)
        self.assertIn("不要返回 changes", transport.prompt)
        self.assertIn("w14_push_front", result["html"])

    async def test_run_app_sends_contract_prompt_for_tests_phase(self):
        slot = {
            "id": "s1", "section_id": "main", "delivery": "canvas", "form": "队列实验",
            "required_actions": ["点击"], "acceptance": [{"id": "a", "check": "检查队列"}],
            "evidence_refs": [], "state_schema": "custom", "risk": "low",
        }
        artifact = {
            "title": "队列实验",
            "snapshot_fields": {
                "items": {"kind": "array", "item_kind": "string", "meaning": "队列元素"},
                "size": {"kind": "number", "meaning": "队列长度"},
                "last_result": {"kind": "string", "nullable": True, "meaning": "最近结果"},
            },
            "html": "<button id=\"go\" onclick=\"LearningUI.stateChanged({items:[],size:0,last_result:null})\">点击</button>",
        }

        class CaptureTransport:
            def __init__(self):
                self.messages = []

            async def complete(self, messages, **kwargs):
                self.messages = messages
                return SimpleNamespace(
                    content=json.dumps({"cases": [{
                        "name": "deque-terminal",
                        "steps": [{"action": "click", "selector": "#go"}],
                        "expected": {"items": [], "size": 0},
                    }]}),
                    prompt_tokens=10, completion_tokens=5,
                )

        transport = CaptureTransport()
        request = Request(
            student_id="42", instruction="队列实验", source={"kind": "workspace"},
            mode="explicit", slot=slot, artifact=artifact, plan_hash="abc",
            observations={"controls": [{"id": "go"}], "initial": {"items": [], "size": 0}},
            context={"experiment_contract": CONTRACT},
        )
        result = await run_app(
            ModelSettings(api_key=SecretStr("test")), "tests", request, transport=transport,
        )
        system_prompt = transport.messages[0]["content"]
        self.assertIn("W14 C 实验契约", system_prompt)
        self.assertIn("deque-terminal", system_prompt)
        self.assertIn("last_result", system_prompt)
        self.assertEqual(result["cases"][0]["name"], "deque-terminal")


if __name__ == "__main__":
    unittest.main()
