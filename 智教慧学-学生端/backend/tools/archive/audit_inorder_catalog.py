"""只读复算中序专题资源，不连接数据库、安装资源或发模型请求。"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.services.learning_catalog import LESSON, REVIEW_SOURCE, reviewed_pack, shape


def iterative_inorder(tree):
    result, stack, current = [], [], tree
    while current is not None or stack:
        while current is not None:
            stack.append(current)
            current = current[1]
        current = stack.pop()
        result.append(current[0])
        current = current[2]
    return result


def audit():
    pack = reviewed_pack()
    seen = set()
    rows = []
    for resource in pack:
        content = resource["content"]
        if resource["kind"] == "question":
            tree = content["tree"]
            expected = " ".join(iterative_inorder(tree))
            option = content["question_options"]["ABCD".index(content["question_answer"])].split(". ", 1)[1]
            assert option == expected, resource["code"]
            assert expected in content["question_explanation"], resource["code"]
            signature = shape(tree)
            assert signature not in seen, resource["code"]
            seen.add(signature)
        rows.append(dict(code=resource["code"], modes=resource["modes"], minutes=resource["estimated_minutes"]))
    assert "先修补齐" in LESSON and "自查二" in LESSON
    return dict(scope="binary_tree.inorder", source=REVIEW_SOURCE,
                provenance="项目内置自编讲解与结构化树例题；不声称外部教材页码或独立教师审校",
                counts={mode: sum(mode in row["modes"] for row in pack)
                        for mode in ("learn", "practice", "independent_check")},
                checked_questions=len(seen), prerequisites="二叉树左右子树、空树、递归返回；讲解及两道自查，不是独立先修测验",
                delayed_review="通过任务后次日进入审核题池新题复测；题池耗尽明确阻断",
                resources=rows)


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
