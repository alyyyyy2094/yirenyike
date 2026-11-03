"""仅为明确选择的真实模型本地试调用构造合成资源简介。"""
from .llm_planning import CandidateBrief, ModelPlanningInput
from .samples import load_sample


def load_model_sample(name):
    request, context, _ = load_sample(name)
    briefs = [CandidateBrief(
        candidate_id=item.candidate_id, resource_version=item.resource_version,
        summary=("合成中序遍历教材：理解左子树、根、右子树的访问顺序" if item.kind == "material"
                 else "合成二叉树中序遍历题，用于练习或在不同树结构上独立核验"),
        difficulty=None if item.kind != "question" else 2,
    ) for item in request.candidates]
    return ModelPlanningInput(planning_input=request, candidate_briefs=briefs), context
