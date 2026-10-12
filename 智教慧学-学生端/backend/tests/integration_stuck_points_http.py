"""独立库卡点真实HTTP回归，须先准备007卡点表，不调用模型或伪造图谱。"""
import argparse
import asyncio
from uuid import uuid4
import httpx
from integration_learning_http import require


async def check(base_url):
    async with httpx.AsyncClient(base_url=base_url, timeout=15, trust_env=False) as client:
        async def request(method, path, token=None, expected=200, **kwargs):
            headers = {"Authorization": "Bearer " + token} if token else {}
            response = await client.request(method, path, headers=headers, **kwargs)
            require(response.status_code == expected, f"{method} {path}预期{expected}，实际{response.status_code}")
            return response.json() if response.content else None
        unauthorized = await client.get("/api/stuck-points")
        require(unauthorized.status_code in (401, 403), "卡点列表须登录")
        tokens, emails = [], []
        for _ in range(2):
            # 一次性验收账号：邮箱与口令均随机生成，不留固定测试凭据
            password = f"S{uuid4().hex}aA!"
            email = f"verify-stuck-{uuid4().hex[:10]}@chuma.local"
            await request("POST", "/api/auth/register/student", json={"stu_name": "卡点HTTP验收",
                          "stu_email": email, "stu_pwd": password})
            login = await request("POST", "/api/auth/login", json={"email": email, "password": password,
                                  "user_type": "student"})
            tokens.append(login["access_token"])
            emails.append(email)
        token, other = tokens
        require((await request("GET", "/api/stuck-points", token)) == {"total": 0, "items": []}, "冷启动应为空")
        payload = {"description": "不理解栈顶指针移动", "evidence": "原创人工确认记录", "source": "manual"}
        await request("POST", "/api/stuck-points", token, expected=422, json=payload)
        payload["confirmed"] = True
        item = await request("POST", "/api/stuck-points", token, expected=201, json=payload)
        require(item["kg_id"] is None and item["kg_node_uid"] is None, "不得伪造图身份")
        path = f"/api/stuck-points/{item['id']}"
        require((await request("GET", "/api/stuck-points", other))["total"] == 0, "跨账号泄露")
        await request("PATCH", path, other, expected=404, json={"status": "resolved"})
        await request("DELETE", path, other, expected=404)
        await request("PATCH", path, token, expected=422, json={"description": None})
        resolved = await request("PATCH", path, token, json={"description": "已能解释指针移动", "status": "resolved"})
        require(resolved["resolved_at"] is not None and resolved["status"] == "resolved", "解决时间未记录")
        require((await request("GET", "/api/stuck-points?status=open", token))["total"] == 0, "已解决项不应在open列表")
        repeated = await request("PATCH", path, token, json={"status": "resolved"})
        require(repeated["resolved_at"] == resolved["resolved_at"], "重复解决不应重写解决时间")
        reopened = await request("PATCH", path, token, json={"status": "open", "evidence": ""})
        require(reopened["resolved_at"] is None and reopened["created_at"] == item["created_at"], "重开状态错误")
        require((await request("GET", "/api/stuck-points?limit=1", token))["total"] == 1, "列表计数错误")
        await request("POST", "/api/stuck-points", token, expected=404,
                      json={**payload, "kg_id": 2147483647, "node_name": "栈"})
        await request("DELETE", path, token, expected=204)
        await request("DELETE", path, token, expected=404)
        require((await request("GET", "/api/stuck-points", token))["total"] == 0, "删除后仍存在")
        print(f"通过：{base_url} 卡点确认、创建、隔离、编辑、解决/重开、过滤与删除；无模型/AGE调用。")
        print("验收账号：" + ", ".join(emails))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="仅独立chuma_b_integration库，会创建专用验收账号")
    parser.add_argument("--base-url", choices=["http://127.0.0.1:8006", "http://127.0.0.1:8008"], default="http://127.0.0.1:8006")
    parser.add_argument("--confirm-isolated-database", action="store_true")
    args = parser.parse_args()
    if not args.confirm_isolated_database:
        parser.error("核对后端连接独立库后才能提供 --confirm-isolated-database；禁止用于原库")
    asyncio.run(check(args.base_url))
