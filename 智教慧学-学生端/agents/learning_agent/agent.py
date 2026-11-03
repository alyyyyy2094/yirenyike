"""AgentArts SDK 的本地样例入口；仅绑定回环地址，不接受客户端自选身份。"""
from __future__ import annotations

import argparse

from agentarts.sdk import AgentArtsRuntimeApp
from pydantic import ValidationError

from learning_agent.contracts import Contract
from learning_agent.samples import SAMPLE_NAMES, run_sample

app = AgentArtsRuntimeApp()


class LocalInvocation(Contract):
    sample_id: str = "normal"


@app.entrypoint
def invoke(payload: dict) -> dict:
    try:
        invocation = LocalInvocation.model_validate(payload)
    except ValidationError:
        return {
            "success": False, "mode": "local_fixture",
            "error": {"code": "INVALID_LOCAL_INPUT", "message": "本地入口只接受 sample_id，不接受身份或任意业务载荷"},
        }
    if invocation.sample_id not in SAMPLE_NAMES:
        return {
            "success": False, "mode": "local_fixture",
            "error": {"code": "UNKNOWN_SAMPLE", "message": "未知样例，请使用文档中的样例名称"},
        }
    return run_sample(invocation.sample_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="无需 LLM 的本地 AgentArts 样例服务")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    app.run(host="127.0.0.1", port=args.port)
