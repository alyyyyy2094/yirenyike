"""离线回放已保存的合成遍历实验，并确认错误中间值必被拒绝。"""
import asyncio
import json
from copy import deepcopy
from pathlib import Path
from sys import argv

from app.services.visual_oracle import traversal_cases
from app.services.visual_pipeline import digest, inspect_browser


async def replay(path):
    sample = json.loads(path.read_text(encoding="utf-8"))
    artifact = sample["artifact"]
    if digest(artifact) != sample["verification"]["digest"]:
        raise ValueError("制品摘要不匹配")
    html = artifact["html"]
    initial = (await inspect_browser(html, None))["initial"]
    cases = traversal_cases(initial)
    if len(cases) < 2:
        raise ValueError("缺少遍历协议")
    bad = deepcopy(cases[0])
    graph = initial["traversalKind"] == "graph-v1"
    key = "dfsOrder" if graph else "inorder"
    step = bad["steps"][0 if graph else 2]
    step["expected"][key] = ["错误标识"] + step["expected"][key]
    bad["name"] = "错误中间值必须被拒绝"
    rows = await inspect_browser(html, cases + [bad])
    for width in (960, 360, 390, 768):
        runs = [r for r in rows if r["width"] == width]
        if len(runs) != len(cases) + 1 or not all(r["ok"] for r in runs[:-1]):
            raise ValueError("正确操作未通过")
        if runs[-1]["ok"] or not any(m.get("key") == key for m in runs[-1]["mismatches"]):
            raise ValueError("错误未按预期拦截")
        print(path.name[:11], width, f"正例通过 {len(cases)}，错误中间值拦截 1")


async def main(directory):
    for prefix in ("09-", "10-"):
        files = sorted(directory.glob(prefix + "*.json"))
        if not files:
            raise ValueError("缺少合成样本 " + prefix)
        for path in files:
            await replay(path)


if __name__ == "__main__":
    asyncio.run(main(Path(argv[1])))
