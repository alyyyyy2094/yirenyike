"""显式真实模型验收：合成 SQL 学情→后端 HTTP→Agent HTTP→模型→工具。

仅 --env-file 指定的本机凭据会被使用；不连接业务库。会产生有界模型用量。
"""
import argparse
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT.parent / "agents/learning_agent"))

import httpx
from pydantic import SecretStr
import test_learning_assistant as fixture
from app.models.document_chunk import DocumentChunkRow
from app.services.planning_client import PlanningClient
from learning_agent.service import create_app
from learning_agent.settings import ModelSettings


def main():
    parser = argparse.ArgumentParser(description="合成数据的真实模型工具循环，不代表 AgentArts 云端已发布")
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--followup", action="store_true", help="额外真实调用：同一检查的正确/错误预测分别进入后续建议")
    args = parser.parse_args()
    config = ModelSettings.from_environment(args.env_file).model_copy(update={"timeout_seconds": 20.0, "max_output_tokens": 1024})

    class LiveToolSmoke(fixture.LearningAssistantTests):
        async def test_live_pair(self):
            await self.setup_scope()
            async with self.sessions() as db:
                db.add(DocumentChunkRow(id=9900, kg_graph_id=20, is_public=True,
                    chunk_text="合成检查资料：BFS 在入队时标记已发现状态，按字母序处理邻点，使用先进先出队列。",
                    chunk_metadata=dict(source="合成数据结构教材.md", chapter_path="6.3 图的遍历")))
                await db.commit()
            application = create_app(config, SecretStr("local-synthetic-service"))
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://synthetic-agent")
            self.addAsyncCleanup(client.aclose)
            choices = []
            async def choose(payload):
                response = await client.post("/choose-learning-tool", json=payload,
                    headers={"X-Service-Token": "local-synthetic-service", "X-Student-ID": payload["context"]["student_id"]})
                self.assertEqual(response.status_code, 200)
                value = response.json()
                choices.append(value.get("decision") or value.get("error"))
                return value
            evidence = dict(model=config.model, platform="本机 Agent HTTP + 真实远程模型；不是 AgentArts 云端",
                            data="两名合成学生、合成教材与不同的已确认卡点", cases=[])
            try:
                with patch.object(PlanningClient, "choose_learning_tool", side_effect=choose):
                    for student in (101, 102):
                        turn = await self.ask(student=student)
                        evidence["cases"].append(turn)
                        self.assertEqual(turn["status"], "completed", turn["message"])
                self.assertNotEqual(evidence["cases"][0]["trace"][1], evidence["cases"][1]["trace"][1])
                for turn, focus in zip(evidence["cases"], ("discovery", "queue_state")):
                    self.assertTrue(any(step["tool"] == "simulate_example" and step["arguments"].get("challenge") == focus
                                        for step in turn["trace"]))
                if args.followup:
                    original = evidence["cases"][0]
                    action = next(a for a in original["actions"] if a["kind"] == "probe" and a["arguments"].get("challenge") == "discovery")
                    evidence["probe_followups"] = []
                    for prediction, correct in (("是", False), ("否", True)):
                        from uuid import uuid4
                        probe = await self.post(f"/learning/assistant/turns/{original['id']}/probe", dict(
                            request_id=str(uuid4()), action_id=action["id"], prediction=prediction))
                        self.assertEqual(probe["feedback"]["correct"], correct)
                        observed = []
                        async def checked_choose(payload):
                            if payload["context"]["step"] == 1:
                                observed.extend(o["result"] for o in payload["observations"] if o["tool"] == "submitted_probe")
                            return await choose(payload)
                        with patch.object(PlanningClient, "choose_learning_tool", side_effect=checked_choose):
                            next_turn = await self.ask(previous_probe=probe["id"])
                        evidence["probe_followups"].append(dict(correct=correct, observed=observed, turn=next_turn))
                        self.assertEqual(next_turn["status"], "completed", next_turn)
                        self.assertEqual(observed[0]["correct"], correct)
                        self.assertNotIn("expected", json.dumps(observed))
                    self.assertNotEqual(evidence["probe_followups"][0]["turn"]["message"], evidence["probe_followups"][1]["turn"]["message"])
                evidence["passed"] = True
            finally:
                evidence["model_choices"] = choices
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", "utf-8")
                print(json.dumps({"model": config.model, "passed": evidence.get("passed", False),
                    "cases": [{"status": row["status"], "model_requests": row["model_requests"], "trace": row["trace"]}
                              for row in evidence["cases"]]}, ensure_ascii=False))

    result = unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite([LiveToolSmoke("test_live_pair")]))
    raise SystemExit(not result.wasSuccessful())


if __name__ == "__main__":
    main()

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
