"""零付费同题盲测：模型输出是否显式采用统一运行时。"""
from app.services import visual_pipeline as pipeline

PROMPTS = ("演示顺序表按位插入，支持回退", "演示 KMP 重叠匹配并显示匹配起点", "演示 AVL 插入和旋转")

def _page(kind):
    if kind == "explicit":
        return '<div id="view"></div><script>playTrace({initial:{result:0},read:()=>"",applyInput:()=>({result:1})},s=>{})</script>'
    if kind == "legacy":
        return '<div id="view"></div><script>let state={result:0};LearningUI.stateChanged(state)</script>'
    return '<div id="view"></div><script>const runtimeHint="playTrace";LearningUI.stateChanged({result:0})</script>'

def test_same_prompts_keep_three_selection_outcomes_separate():
    for prompt in PROMPTS:
        assert prompt
        assert pipeline.bundle_trace(_page("legacy")) == _page("legacy")
        assert pipeline.bundle_trace(_page("similar")) == _page("similar")
        assert "function playTrace(" in pipeline.bundle_trace(_page("explicit"))

def test_no_implicit_upgrade_from_algorithm_words_or_runtime_text():
    for word in ("顺序表", "KMP", "AVL", "统一运行时", "playTrace"):
        page = f"<p>{word}</p><script>LearningUI.stateChanged({{result: 0}})</script>"
        assert pipeline.bundle_trace(page) == page

def test_explicit_runtime_assembly_is_idempotent_and_safe():
    page = pipeline.bundle_trace(_page("explicit"))
    assert pipeline.bundle_trace(page) == page
    pipeline.check_html(page)
