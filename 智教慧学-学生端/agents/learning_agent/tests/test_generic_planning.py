"""通用规划边界：不同完成策略、证据引用、拒绝越权和真实请求计数。"""
import json
from dataclasses import replace
import unittest
from unittest.mock import AsyncMock
from pydantic import SecretStr
import httpx
from learning_agent.llm_samples import load_model_sample
from learning_agent.llm_planning import Completion
from learning_agent.generic_planning import (GenericModelInput, GenericContext, GenericDraft, GenericPlanningAgent, validate_draft)
from learning_agent.dispatch import route_event
from learning_agent.settings import ModelSettings
from learning_agent.shared import RoleRejected
from learning_agent.service import create_app


class GenericTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        request, context = load_model_sample("normal")
        old = request.planning_input.model_dump()
        old["schema_version"] = "learning-planning.v0.2"
        for c in old["candidates"]:
            c["variant_id"] = c["tree_shape_id"]
        self.policy = dict(revision="fixture:v1", prefix_modes=["learn", "practice"], required_distinct_new_variants=2,
                           variant_label="合成变式", completion_description="合成验证规则", require_unassisted=True)
        self.request = GenericModelInput(planning_input=old, candidate_briefs=request.candidate_briefs,
            facts=[dict(id="evidence:cold",text="无可用历史，不能判断能力")], facts_digest="fixture:digest", policy=self.policy)
        self.context = GenericContext(**{k:getattr(context,k) for k in GenericContext.model_fields if k not in ("completion_policy","budget")},
            completion_policy=self.policy, budget=dict(model_requests=1,tool_calls=0))
        used, steps = set(), []
        for mode in ["learn","practice","independent_check","independent_check"]:
            c=next(c for c in old["candidates"] if mode in c["allowed_modes"] and c["candidate_id"] not in used)
            used.add(c["candidate_id"])
            steps.append(dict(suggestion_id="suggestion:"+str(len(steps)), candidate_id=c["candidate_id"],resource_version=c["resource_version"],mode=mode))
        self.draft = dict(status="proposed",goal_summary="合成目标",scope=old["goal"]["scope"],activities=steps,reasons=[],
                          evidence_ids=["evidence:cold"],strategy="follow_topic_policy")
        self.settings=ModelSettings(api_key=SecretStr("fixture-secret"))

    async def run_model(self, draft=None, request=None, context=None):
        transport=AsyncMock()
        transport.complete.return_value=Completion(json.dumps(draft or self.draft),10,20)
        result=await GenericPlanningAgent(self.settings,transport).plan(request or self.request,context or self.context)
        return result,transport

    async def test_valid_plan_reuses_transport_and_excludes_identity_from_prompt(self):
        result,transport=await self.run_model()
        self.assertTrue(result.success,result)
        payload=json.loads(transport.complete.call_args.args[0][1]["content"])
        self.assertNotIn("student_id",payload)
        self.assertNotIn("learner_snapshot",payload)
        self.assertNotIn("fixture-secret",json.dumps(payload))
        self.assertEqual(result.call_record.usage.model_requests,1)
        self.assertEqual(result.proposal.facts_digest,"fixture:digest")

    async def test_fabricated_evidence_and_duplicate_variants_are_rejected(self):
        for draft in ({**self.draft,"evidence_ids":["invented"]}, {**self.draft,"activities":self.draft["activities"][:-1]}):
            result,_=await self.run_model(draft)
            self.assertFalse(result.success)
            self.assertEqual(result.call_record.usage.model_requests,1)
        data=self.request.model_dump()
        check_ids=[s["candidate_id"] for s in self.draft["activities"] if s["mode"]=="independent_check"]
        for c in data["planning_input"]["candidates"]:
            if c["candidate_id"] in check_ids:c["variant_id"]="same:pattern"
        result,_=await self.run_model(request=GenericModelInput.model_validate(data))
        self.assertFalse(result.success)
        self.assertEqual(result.error.code,"NEW_VARIANT_REQUIRED")

    async def test_foreign_context_denied_before_model(self):
        context=self.context.model_copy(update={"student_id":"another-student"})
        result,transport=await self.run_model(context=context)
        self.assertFalse(result.success)
        transport.complete.assert_not_awaited()

    async def test_personalization_off_rejects_injected_personal_facts(self):
        data=self.request.model_dump()
        data["planning_input"]["learner_snapshot"]["personalization_enabled"]=False
        data["facts"]=[dict(id="personal:injected",text="不允许消费")]
        result,transport=await self.run_model(request=GenericModelInput.model_validate(data))
        self.assertEqual(result.error.code,"PERSONALIZATION_DENIED")
        transport.complete.assert_not_awaited()

    async def test_policy_is_not_fixed_to_two_trees_or_four_steps(self):
        data=self.request.model_dump()
        data["policy"]={**self.policy,"prefix_modes":["practice"],"required_distinct_new_variants":1}
        request=GenericModelInput.model_validate(data)
        context=self.context.model_copy(update={"completion_policy":request.policy})
        draft={**self.draft,"activities":self.draft["activities"][1:3]}
        result,_=await self.run_model(draft,request,context)
        self.assertTrue(result.success,result)
        self.assertEqual(len(result.proposal.activities),2)

    async def test_service_v2_requires_token_and_matching_actor(self):
        app=create_app(self.settings,SecretStr("service-fixture"))
        payload=dict(model_input=self.request.model_dump(),context=self.context.model_dump())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
            self.assertEqual((await client.post("/v2/plan",json=payload)).status_code,401)
            self.assertEqual((await client.post("/v2/plan",json=payload,headers={"X-Service-Token":"service-fixture","X-Student-ID":"forged"})).status_code,403)

    def test_role_boundaries_keep_system_failure_out_of_diagnosis(self):
        context=self.context.trusted()
        self.assertEqual(route_event("effects_failed",context).status,"business_recovery")
        self.assertEqual(route_event("goal_confirmed",context).status,"ready")
        with self.assertRaises(RoleRejected):route_event("help_requested",context,activity_id="other")
        active=replace(context,activity_id="activity:current")
        self.assertEqual(route_event("help_requested",active,activity_id="activity:current").status,"contract_only")
        self.assertEqual(route_event("verification_failed",active,activity_id="activity:current").status,"contract_only")
