"""学习记忆检查点：注册表、坐标、懒创建和只读查询边界。"""
from __future__ import annotations

import unittest
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.database import Base
from app.models import Course, Student
from app.models.learning_run import LearningMemoryNode
from app.services.learning_checkpoint_coaching import adapt_quick_partition_practice
from app.services.learning_example_algorithms import quick_partition_trace
from app.services.learning_memory_anchors import (
    ANCHORS,
    REGISTERED_METHODS,
    detail_key_for_skill,
    get_anchor,
)
from app.services.learning_memory_lifecycle import LearningMemoryLifecycleService


def _quick_content(values: list[int] | None = None) -> dict:
    values = list(values or [5, 3, 8, 4, 2])
    trace = quick_partition_trace(values)
    content = {
        "source": {
            "kind": "verified_variant", "rule_version": "v1",
            "rule_id": "section.8.3.quick_partition.v1",
            "instance": {"values": values, "result": trace[-1]["array"]},
        },
        "quick_partition_practice": {"values": values, "instructions": "做一次教材挖坑法划分。"},
    }
    adapt_quick_partition_practice(content)
    return content


class LearningMemoryAnchorTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.addAsyncCleanup(self.engine.dispose)
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([
                Student(stu_id=101, stu_name="记忆甲"),
                Student(stu_id=102, stu_name="记忆乙"),
                Course(course_id=10, course_name="数据结构", kg_id=None, is_public=True),
            ])
            await db.commit()
        self.service = LearningMemoryLifecycleService()

    def _run(self, *, section_uid: str | None = "u-8.3"):
        planning = {"general_method": "quick_partition"}
        if section_uid:
            planning["target"] = {"section_uid": section_uid}
        return SimpleNamespace(id="run-1", course_id=10, node_uid="node-quick", planning_input=planning)

    def _attempt(self, *, attempt_id: str = "attempt-1", correct: bool, answer: str,
                 assisted: bool = False):
        return SimpleNamespace(id=attempt_id, correct=correct, answer=answer, assisted=assisted)

    async def _fact(self, db, *, detail_key: str = "quick_partition.full_trace",
                    claim: str = "已在快排完整划分上独立通过"):
        return await self.service.create(
            db, 101, 10, node_type="fact", claim=claim, confidence="medium",
            anchor_level="checkpoint", section_uid="u-8.3",
            method="quick_partition", detail_key=detail_key,
            evidence_refs=["attempt:a1"],
        )

    async def test_registry_covers_registered_methods_and_rejects_unknown(self):
        self.assertEqual({item.method for item in ANCHORS}, set(REGISTERED_METHODS))
        self.assertGreaterEqual(len(REGISTERED_METHODS), 40)
        self.assertIsNotNone(get_anchor("quick_partition.full_trace"))
        self.assertIsNone(get_anchor("not.registered"))
        self.assertEqual(detail_key_for_skill("kmp", "next"), "kmp.next_array")
        self.assertEqual(detail_key_for_skill("bfs", "queue"), "bfs.queue_state")
        self.assertEqual(detail_key_for_skill("prim", "edge:2"), "prim.selected_edges")
        self.assertEqual(detail_key_for_skill("preorder", "seq:2"), "preorder.visit_order")
        self.assertEqual(detail_key_for_skill("hash_chain", "chain"), "hash_chain.result")
        from app.services.learning_section_rules import METHOD_RULES
        self.assertFalse(set(METHOD_RULES) - set(REGISTERED_METHODS))

    async def test_create_requires_registered_checkpoint_coordinates(self):
        async with self.sessions() as db:
            with self.assertRaises(ValueError):
                await self.service.create(
                    db, 101, 10, node_type="fact", claim="缺小节",
                    detail_key="quick_partition.full_trace",
                )
            with self.assertRaises(ValueError):
                await self.service.create(
                    db, 101, 10, node_type="fact", claim="未登记键",
                    section_uid="u-8.3", method="quick_partition",
                    detail_key="quick_partition.not_registered",
                )

    async def test_fact_is_unique_and_superseded(self):
        async with self.sessions() as db:
            old = await self._fact(db)
            new = await self.service.create(
                db, 101, 10, node_type="fact", claim="快排划分已能独立完成",
                confidence="high", anchor_level="checkpoint", section_uid="u-8.3",
                method="quick_partition", detail_key="quick_partition.full_trace",
                on_conflict="supersede",
            )
            self.assertEqual(new["supersedes_id"], old["id"])
            rows = (await db.execute(select(LearningMemoryNode))).scalars().all()
            self.assertEqual(len(rows), 2)
            self.assertEqual({row.status for row in rows}, {"superseded", "active"})
            active = await self.service.lookup(
                db, 101, 10, section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            self.assertTrue(active["found"])
            self.assertEqual(len(active["items"]), 1)
            self.assertEqual(active["items"][0]["id"], new["id"])

    async def test_evidence_can_repeat_and_dedupes_source(self):
        async with self.sessions() as db:
            first = await self.service.create(
                db, 101, 10, node_type="evidence", claim="第一次偏差",
                source_ref="attempt:1", confidence="medium",
                section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            duplicate = await self.service.create(
                db, 101, 10, node_type="evidence", claim="第一次偏差",
                source_ref="attempt:1", confidence="medium",
                section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            second = await self.service.create(
                db, 101, 10, node_type="evidence", claim="第二次偏差",
                source_ref="attempt:2", confidence="medium",
                section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            self.assertEqual(first["id"], duplicate["id"])
            self.assertNotEqual(first["id"], second["id"])
            manual_one = await self.service.create(
                db, 101, 10, node_type="evidence", claim="学生自己记一次",
                section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            manual_two = await self.service.create(
                db, 101, 10, node_type="evidence", claim="学生再记一次",
                section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            self.assertNotEqual(manual_one["id"], manual_two["id"])
            items = await self.service.list_nodes(
                db, 101, 10, section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            self.assertEqual(len(items), 4)

    async def test_lookup_exact_then_method_then_section_and_no_record(self):
        async with self.sessions() as db:
            fact = await self._fact(db)
            exact = await self.service.lookup(
                db, 101, 10, section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            self.assertEqual(exact["anchor"]["matched_level"], "checkpoint")
            self.assertEqual(exact["items"][0]["id"], fact["id"])
            # 已登记但当前没有记录的检查点，回退到同方法，再回退到同小节。
            method_level = await self.service.lookup(
                db, 101, 10, section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.pivot_index",
            )
            self.assertEqual(method_level["anchor"]["matched_level"], "method")
            section_level = await self.service.lookup(db, 101, 10, section_uid="u-8.3")
            self.assertEqual(section_level["anchor"]["matched_level"], "section")
            missing = await self.service.lookup(db, 101, 10, section_uid="u-other")
            self.assertTrue(missing["no_record"])
            self.assertFalse(missing["found"])
            self.assertIn("不是教材证据", missing["boundary"])

    async def test_coverage_counts_registered_and_active_checkpoints(self):
        async with self.sessions() as db:
            await self._fact(db)
            await self.service.create(
                db, 101, 10, node_type="evidence", claim="BFS 队列状态偏差",
                source_ref="attempt:bfs-1", confidence="medium",
                section_uid="u-6.3", method="bfs", detail_key="bfs.queue_state",
            )
            deleted = await self.service.create(
                db, 101, 10, node_type="evidence", claim="KMP 临时证据",
                source_ref="attempt:kmp-1", confidence="low",
                section_uid="u-4.1", method="kmp_next", detail_key="kmp.next_array",
            )
            await self.service.delete(db, 101, deleted["id"])
            coverage = await self.service.coverage(db, 101, 10)
            self.assertEqual(coverage["registered"], len(ANCHORS))
            self.assertEqual(coverage["covered"], 2)
            self.assertEqual(coverage["active_nodes"], 2)
            self.assertEqual(coverage["ratio"], round(2 / len(ANCHORS), 4))
            quick = next(item for item in coverage["items"]
                         if item["detail_key"] == "quick_partition.full_trace")
            self.assertTrue(quick["covered"])
            kmp = next(item for item in coverage["items"]
                       if item["detail_key"] == "kmp.next_array")
            self.assertFalse(kmp["covered"])
            methods = {item["method"]: item for item in coverage["by_method"]}
            self.assertEqual(methods["bfs"]["covered"], 1)
            self.assertEqual(methods["bfs"]["label"], "BFS")
            self.assertEqual(methods["kmp_next"]["active"], 0)

    async def test_cross_student_isolation(self):
        async with self.sessions() as db:
            fact = await self._fact(db)
            other = await self.service.lookup(
                db, 102, 10, section_uid="u-8.3", method="quick_partition",
                detail_key="quick_partition.full_trace",
            )
            self.assertTrue(other["no_record"])
            with self.assertRaises(LookupError):
                await self.service.delete(db, 102, fact["id"])

    async def test_quick_partition_wrong_attempt_writes_evidence(self):
        async with self.sessions() as db:
            content = _quick_content()
            result = await self.service.record_attempt_memory(
                db, 101, run=self._run(), activity=SimpleNamespace(id="act-1", mode="practice"),
                resource=SimpleNamespace(content=content),
                attempt=self._attempt(correct=False, answer="0,0,0"),
            )
            self.assertIsNotNone(result)
            self.assertEqual(result["node_type"], "evidence")
            self.assertEqual(result["detail_key"], "quick_partition.full_trace")
            self.assertEqual(result["confidence"], "medium")
            self.assertEqual(result["anchor_level"], "checkpoint")
            self.assertEqual(result["section_uid"], "u-8.3")
            self.assertIn("出现偏差", result["claim"])
            self.assertIn("attempt:attempt-1", result["evidence_refs"])

    async def test_quick_partition_independent_pass_writes_fact_and_assisted_does_not(self):
        async with self.sessions() as db:
            content = _quick_content()
            passed = await self.service.record_attempt_memory(
                db, 101, run=self._run(),
                activity=SimpleNamespace(id="act-2", mode="independent_check"),
                resource=SimpleNamespace(content=content),
                attempt=self._attempt(attempt_id="attempt-2", correct=True,
                                      answer=content["question_answer"]),
            )
            self.assertEqual(passed["node_type"], "fact")
            self.assertTrue(passed["claim"].startswith("已在"))
            assisted = await self.service.record_attempt_memory(
                db, 101, run=self._run(),
                activity=SimpleNamespace(id="act-3", mode="independent_check"),
                resource=SimpleNamespace(content=content),
                attempt=self._attempt(attempt_id="attempt-3", correct=True,
                                      answer=content["question_answer"], assisted=True),
            )
            self.assertEqual(assisted["node_type"], "evidence")
            self.assertEqual(assisted["confidence"], "low")
            facts = await self.service.list_nodes(
                db, 101, 10, node_type="fact", section_uid="u-8.3",
            )
            self.assertEqual(len(facts), 1)

    async def test_non_pilot_registered_method_writes_method_result_fact(self):
        content = {
            "source": {
                "kind": "verified_variant", "rule_version": "v1",
                "rule_id": "section.8.5.merge_sort.v1",
                "instance": {"method": "merge_sort_full", "mode": "final",
                             "result": [1, 2, 3, 4]},
            },
        }
        run = SimpleNamespace(
            id="run-merge", course_id=10, node_uid="node-merge",
            planning_input={"general_method": "merge_sort_full",
                            "target": {"section_uid": "u-8.5"}},
        )
        async with self.sessions() as db:
            result = await self.service.record_attempt_memory(
                db, 101, run=run,
                activity=SimpleNamespace(id="act-merge", mode="independent_check"),
                resource=SimpleNamespace(content=content),
                attempt=self._attempt(attempt_id="attempt-merge", correct=True,
                                      answer="1 2 3 4"),
            )
            self.assertIsNotNone(result)
            self.assertEqual(result["node_type"], "fact")
            self.assertEqual(result["method"], "merge_sort_full")
            self.assertEqual(result["detail_key"], "merge_sort_full.pass_sequence")

    async def test_record_skips_without_section_uid(self):
        async with self.sessions() as db:
            content = _quick_content()
            result = await self.service.record_attempt_memory(
                db, 101, run=self._run(section_uid=None),
                activity=SimpleNamespace(id="act-4", mode="practice"),
                resource=SimpleNamespace(content=content),
                attempt=self._attempt(attempt_id="attempt-4", correct=False, answer="0,0,0"),
            )
            self.assertIsNone(result)
            rows = (await db.execute(select(LearningMemoryNode))).scalars().all()
            self.assertEqual(rows, [])

    async def test_lookup_unknown_detail_key_raises(self):
        async with self.sessions() as db:
            with self.assertRaises(ValueError):
                await self.service.lookup(
                    db, 101, 10, section_uid="u-8.3", method="quick_partition",
                    detail_key="quick_partition.not_registered",
                )


if __name__ == "__main__":
    unittest.main()
