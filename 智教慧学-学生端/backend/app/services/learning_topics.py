"""专题能力与完成策略目录；新增专题在这里接入，不复制任务控制器。"""
from fastapi import HTTPException

TOPICS = {
    "binary_tree.inorder": dict(label="独立完成二叉树中序遍历", aliases=("中序遍历", "中序", "inorder"),
        focus="递归访问左右子树与根的先后顺序", policy=dict(revision="inorder:v2", prefix_modes=["learn", "practice"],
            required_distinct_new_variants=2, variant_label="树结构", require_unassisted=True,
            completion_description="独立答对两道未见过且树结构不同的中序遍历题；本题未使用帮助。")),
    "stack.lifo": dict(label="独立推演栈的入栈与出栈顺序", aliases=("栈", "后进先出", "入栈", "出栈", "lifo", "stack"),
        focus="后进先出、交替入栈出栈与栈顶变化", policy=dict(revision="stack:v1", prefix_modes=["learn", "practice"],
            required_distinct_new_variants=3, variant_label="操作序列", require_unassisted=True,
            completion_description="独立答对三道未见过且入栈出栈模式不同的题；本题未使用帮助。")),
}


def topic(scope):
    if scope not in TOPICS:
        raise HTTPException(422, "此专题尚未接入审核资源和完成策略")
    return TOPICS[scope]


def policy_for(run):
    # 已保存的 v0.1 任务保留原通过要求；新任务使用独立的 v0.2 策略。
    if run.planning_input and run.planning_input.get("model_input", {}).get("schema_version") == "learning-planning-model.v0.1":
        return {"required_distinct_new_trees": 2, "require_unassisted": True}
    if run.planning_input and run.planning_input.get("model_input", {}).get("schema_version") == "learning-planning-model.v0.2":
        return run.planning_input["context"]["completion_policy"]
    return topic(run.scope)["policy"]


def required_checks(run):
    policy = policy_for(run)
    return policy.get("required_distinct_new_variants", policy.get("required_distinct_new_trees", 2))


def variant(resource):
    return resource.content.get("variant_id") or resource.tree_shape_id


def resolve_goal(text, available):
    """有限目录内的透明短语匹配；多命中/未命中先澄清，不假装任意目标理解。"""
    text = text.casefold()
    matches = [scope for scope, spec in TOPICS.items() if any(alias in text for alias in spec["aliases"])]
    # 相邻但尚不支持的能力不偷偷收窄为栈顺序或普通中序遍历。
    unsupported = any(word in text for word in ("队列", "排序", "查找", "共享栈", "链栈", "顺序栈", "线索", "前序", "后序", "二叉搜索", "递归调用栈", "栈的应用", "括号", "表达式", "数制转换"))
    ready = [r for r in available if r["scope"] in matches]
    if len(matches) == 1 and not unsupported and ready:
        return dict(status="resolved", choices=ready, message="已识别范围，请确认后生成安排。")
    if len(matches) == 1 and not unsupported:
        return dict(status="needs_resources", choices=[], message="已识别该专题，但当前课程没有可用的已审核资源。")
    return dict(status="needs_clarification", choices=ready if len(matches) > 1 else available,
                message="请把目标缩小为一个可用专题。目前支持中序遍历，或栈的入栈出栈顺序；其他能力仍需接入资源和策略。")
