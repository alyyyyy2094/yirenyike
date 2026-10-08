"""显式运行的独立库 HTTP 回归；不由 unittest discovery 自动执行。"""
import argparse
import asyncio
from uuid import uuid4

import httpx


def require(condition, message):
    # 不用 assert，避免 Python -O 跳过验收。
    if not condition:
        raise RuntimeError(message)


async def check(base_url):
    async with httpx.AsyncClient(base_url=base_url, timeout=15, trust_env=False) as client:
        async def request(method, path, token=None, **kwargs):
            headers = {"Authorization": "Bearer " + token} if token else {}
            response = await client.request(method, path, headers=headers, **kwargs)
            response.raise_for_status()
            return response.json()

        for path, method, payload in [
            ("/api/mistakes/patterns", "GET", None),
            ("/api/learning/mastery/batch", "POST", {"course_id": 1}),
            ("/api/practice/recommendation/next", "POST", {"course_id": 1}),
            ("/api/ai/agent/chat", "POST", {"message": "栈是什么"}),
            ("/api/ai/chat/guided", "POST", {"question_id": 1, "action": "start"}),
        ]:
            response = await client.request(method, path, json=payload)
            require(response.status_code in (401, 403), f"未登录访问未被拒绝：{path}")

        courses = await request("GET", "/api/practice/courses")
        course = next(c for c in courses if c["course_name"] == "数据结构")
        cid = course["course_id"]
        questions = await request("GET", f"/api/practice/questions?course_id={cid}")
        # 只提交隔离库的指定原创题，避免猜测生产题答案。
        question = next(q for q in questions if q["question_description"] ==
                        "【原创联调题】栈遵循哪种访问顺序？" and q["question_type"] == "single_choice")
        tokens = []
        emails = []
        for _ in range(2):
            email = f"verify-{uuid4().hex[:10]}@chuma.local"
            # 一次性验收账号，密码随机生成（注册后同轮登录即弃），避免字面量凭据。
            password = "Vv-" + uuid4().hex + "!0"
            await request("POST", "/api/auth/register/student", json={
                "stu_name": "独立库HTTP回归", "stu_email": email, "stu_pwd": password})
            login = await request("POST", "/api/auth/login", json={
                "email": email, "password": password, "user_type": "student"})
            tokens.append(login["access_token"])
            emails.append(email)
        token, cold_token = tokens
        async def guided(auth, action, **kwargs):
            return await client.post("/api/ai/chat/guided",
                headers={"Authorization": "Bearer " + auth},
                json={"question_id": question["question_id"], "action": action, **kwargs})
        require((await guided(token, "reveal")).status_code == 409, "未作答不能查看解析")
        capped = await guided(token, "hint", hint_level=3)
        require(capped.status_code == 200 and "event: completed" in capped.text and
                "标准答案" not in capped.text, "提示上限不能自动揭晓")
        # 失效所选图必须在网关结束，不请求已禁用的模型上游。
        missing_graph = await client.post("/api/ai/agent/chat", headers={"Authorization": "Bearer " + token},
                                          json={"message": "栈是什么", "kg_graph_ids": [2147483647]})
        require(missing_graph.status_code == 404, "失效所选图不应回退全库检索或请求模型")

        async def batch(auth, **filters):
            return await request("POST", "/api/learning/mastery/batch", auth,
                                 json={"course_id": cid, **filters})

        async def recommend(auth, excluded=None):
            return await request("POST", "/api/practice/recommendation/next", auth,
                                 json={"course_id": cid, "exclude_question_ids": excluded or []})

        initial = await recommend(token)
        require(initial["status"] == "ready" and initial["mode"] == "new" and
                initial["reason_code"] == "new_question", "冷启动推荐不应伪装薄弱")
        require("question_answer" not in initial["question"] and
                "question_explanation" not in initial["question"], "推荐题干不应直接暴露答案/解析")

        require((await batch(token))["node_states"] == {}, "新账号掌握度应为空")
        payload = {"question_id": question["question_id"], "course_id": cid,
                   "question_type": "single_choice", "question_difficulty": 1, "do_stu_answer": "B"}
        wrong = await request("POST", "/api/practice/submit", token, json=payload)
        require(wrong["do_isTrue"] is False, "原创栈题错答判分错误")
        mistakes = await request("GET", "/api/mistakes/patterns", token)
        require(mistakes["total_wrong_questions"] == 1 and mistakes["total_patterns"] == 1,
                "错答后应为一题一个知识点")
        item = mistakes["items"][0]
        require(item["node_name"] == "栈" and item["wrong_question_count"] == 1 and
                item["question_type_counts"] == {"single_choice": 1}, "错题分组契约错误")
        first = await batch(token)
        reveal = await guided(token, "reveal")
        require(reveal.status_code == 200 and "标准答案：A" in reveal.text and
                "event: completed" in reveal.text, "本人已作答应能显式查看题库解析")
        require((await guided(cold_token, "reveal")).status_code == 409, "解析授权不能串账号")
        confirm = await guided(token, "confirm", stage="explained")
        require(confirm.status_code == 200 and '"stage": "finished"' in confirm.text,
                "确认理解应结束本轮")
        require(await batch(token) == first, "解析/确认理解不应改写掌握度")
        require(first == await batch(token, node_names=None), "省略名单与 null 应等价")
        require((await batch(token, node_names=[]))["node_states"] == {}, "空名单不应查询全部")
        require((await batch(token, node_names=["不存在的知识点"]))["masteries"] == {},
                "未知节点不应返回其他掌握度")
        require((await batch(token, node_names=["栈"])) == first, "指定节点过滤不一致")
        state = first["node_states"]["栈"]
        require(first["masteries"] == {"栈": 0} and state["answered_count"] == 1 and
                state["correct_count"] == 0 and state["mastery_status"] == "weak", "首次错答记账错误")
        require(state["kg_node_uid"] is None, "独立库不应伪造图谱 UID")
        require((await batch(cold_token))["masteries"] == {}, "掌握度串到第二账号")
        require((await request("GET", "/api/mistakes/patterns", cold_token))["total_wrong_questions"] == 0,
                "错题串到第二账号")
        suggested = await recommend(token)
        require(suggested["reason_code"] == "weak_new" and suggested["mode"] == "new" and
                suggested["question"]["kg_node_name"] == "栈" and
                suggested["question"]["question_id"] != question["question_id"], "错答后应推荐栈的另一道新题")
        require(suggested["evidence"]["mastery"] == 0 and
                suggested["evidence"]["current_wrong_question_count"] == 1, "推荐依据未反映当前学习记录")
        require((await recommend(cold_token))["reason_code"] == "new_question", "推荐串到第二账号")
        alternatives = [q["question_id"] for q in questions if q["question_id"] != question["question_id"]]
        retry = await recommend(token, alternatives)
        require(retry["mode"] == "retry" and retry["reason_code"] == "wrong_retry", "无可用新题时应允许重做当前错题")
        require((await recommend(token, [q["question_id"] for q in questions]))["reason_code"] == "all_excluded",
                "全部排除应返回耗尽状态")
        invalid = await client.get("/api/mistakes/patterns?limit=0",
                                   headers={"Authorization": "Bearer " + token})
        require(invalid.status_code == 422, "错题 limit=0 应拒绝")
        payload["do_stu_answer"] = "A"
        correct = await request("POST", "/api/practice/submit", token, json=payload)
        require(correct["do_isTrue"] is True, "重做答对判分错误")
        require((await request("GET", "/api/mistakes/patterns", token))["total_wrong_questions"] == 0,
                "改对后仍计为当前错题")
        final = await batch(token)
        state = final["node_states"]["栈"]
        require(final["masteries"] == {"栈": .5} and state["answered_count"] == 2 and
                state["correct_count"] == 1 and state["mastery_status"] == "learning", "重做累计记账错误")
        require(len((await request("GET", "/api/learning/progress", token))["knowledge_mastery"]) == 1,
                "进度接口未返回该账号掌握度")
        require((await recommend(token, alternatives))["reason_code"] == "completed",
                "改对题不应继续作为错题重做推荐")
        require(await request("GET", "/api/knowledge/graphs", token) == [], "本脚本只适用于无 AGE 图的独立库")
        print(f"通过：{base_url} 登录限制、双账号隔离、名单语义、错答→改对、掌握度0→0.5、计数1→2、错题1→0。")
        print("验收账号（记录保留在独立库）：" + ", ".join(emails))
        print("推荐通过：冷启动、题干无答案、薄弱新题、双账号隔离、排除/耗尽及改对退出重做。")
        print("引导B边界通过：未作答拒绝解析、提示上限、本人解析/确认、双账号隔离及掌握度不变；未请求AI。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="有写入：仅用于 chuma_b_integration 后端或其前端代理")
    parser.add_argument("--base-url", choices=["http://127.0.0.1:8006", "http://127.0.0.1:8008"],
                        default="http://127.0.0.1:8006")
    parser.add_argument("--confirm-isolated-database", action="store_true",
                        help="确认服务连接独立 chuma_b_integration；脚本无法从 HTTP 判断数据库名")
    args = parser.parse_args()
    if not args.confirm_isolated_database:
        parser.error("必须先核对后端数据库配置，再提供 --confirm-isolated-database；禁止用于原库")
    asyncio.run(check(args.base_url))
