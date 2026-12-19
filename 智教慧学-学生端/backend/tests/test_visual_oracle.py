import pytest
from app.services.visual_oracle import reference_cases

SPEC = dict(capacity=5, input="#v", push_left="#pl", push_right="#pr", pop_left="#ol",
            pop_right="#orr", reset="#reset", cells="a", left="l", right="r",
            accepted="ok", removed="out")


def test_competition():
    runs = reference_cases("双向栈", dict(shared_stack=SPEC))
    states = [x["expected"] for x in runs[0]["steps"] if x["action"] == "click"]
    assert states[4] == dict(a=[1, 3, 5, 4, 2], l=2, r=3, ok=True, out=None)
    assert states[5] == states[6] == dict(states[4], ok=False)
    assert states[7]["out"] == 4
    assert states[8]["a"] == [1, 3, 5, 9, 2]
    assert runs[1]["expected"]["l"] == 4
    assert runs[2]["expected"]["r"] == 1


def test_edges():
    assert reference_cases("双栈实现队列", {}) == []
    with pytest.raises(ValueError):
        reference_cases("共享栈", {})
    with pytest.raises(ValueError):
        reference_cases("共享栈", dict(shared_stack=dict(SPEC, right="l")))
    for size in range(1, 17):
        for run in reference_cases("共享栈", dict(shared_stack=dict(SPEC, capacity=size))):
            for step in run["steps"]:
                if step["action"] == "click":
                    state = step["expected"]
                    assert -1 <= state["l"] < state["r"] <= size
                    assert state["a"].count(None) == state["r"] - state["l"] - 1


def test_graph_traces_ignore_claimed_results_and_unreachable_nodes():
    from app.services.visual_oracle import traversal_cases

    steps, reset = traversal_cases(dict(
        traversalKind="graph-v1", start="A", bfsOrder=["wrong"],
        adjacency={"A": ["B", "C"], "B": ["A", "D"], "C": ["D"], "D": ["A"], "E": []}))
    assert steps["steps"][2]["expected"] == dict(bfsOrder=list("ABC"), dfsOrder=list("ABD"))
    assert steps["expected"] == dict(bfsOrder=list("ABCD"), dfsOrder=list("ABDC"))
    assert reset["steps"][0]["expected"] == steps["expected"]
    assert reset["expected"] == dict(bfsOrder=[], dfsOrder=[])


def test_tree_edits_preserve_identity_and_restore_all_orders():
    from app.services.visual_oracle import traversal_cases

    links = {"A": ["B", "C"], "B": [None, None], "C": [None, None]}
    left, right, reject = traversal_cases(dict(traversalKind="tree-v1", treeRoot="A", treeLinks=links))
    assert left["steps"][2]["expected"] == dict(
        preorder=list("ABZC"), inorder=list("ZBAC"), postorder=list("ZBCA"))
    assert right["steps"][2]["expected"]["inorder"] == list("BZAC")
    assert left["expected"] == right["expected"] == dict(
        preorder=list("ABC"), inorder=list("BAC"), postorder=list("BCA"))
    assert reject["steps"][1]["expected"]["treeLinks"] == links
    assert reject["steps"][-1]["expected"]["inorder"] == list("BAC")
    assert links["B"] == [None, None]


@pytest.mark.parametrize("links", [
    {"A": ["A", None]}, {"A": ["B", "B"], "B": [None, None]},
    {"A": [None, None], "B": [None, None]}, {"A": ["missing", None]},
])
def test_invalid_tree_rejected(links):
    from app.services.visual_oracle import traversal_cases

    with pytest.raises(ValueError):
        traversal_cases(dict(traversalKind="tree-v1", treeRoot="A", treeLinks=links))


def test_traversal_schema_requires_matching_snapshot():
    from app.services.visual_oracle import traversal_cases

    for state in ({}, {"traversalKind": "tree-v1"}, None):
        with pytest.raises(ValueError, match="graph-v1"):
            traversal_cases(state, "traversal.graph.v1")
    assert traversal_cases({}, "other.v1") == []


def test_reference_scope():
    assert reference_cases("不要共享栈，改成普通栈", {}) == []
    assert reference_cases("共享栈和普通队列", {}, slot={"form": "普通队列"}, multi=True) == []
    with pytest.raises(ValueError):
        reference_cases("容量改为12", {}, slot={"state_schema": "shared.stack.v1"})


def test_frozen_suite_is_stable_and_limited_without_reference():
    from app.services.visual_oracle import freeze_cases

    cases = [dict(name="无专用工具", steps=[dict(action="click", selector="#run")],
                  expected={"result": [1, 2]})]
    frozen = freeze_cases([], cases)
    assert frozen.evidence["basis"] == "observations_only"
    assert frozen.evidence["scope"] == "limited"
    assert frozen.evidence == freeze_cases([], cases).evidence
    cases[0]["expected"]["result"].reverse()
    frozen.cases[0]["expected"].clear()
    assert frozen.cases[0]["expected"] == {"result": [1, 2]}
    assert frozen.evidence != freeze_cases([], cases).evidence


def test_reference_checks_intermediate_results_and_input_identity():
    from app.services.visual_oracle import OracleConflict, freeze_cases

    refs = reference_cases("共享栈", dict(shared_stack=SPEC))
    test = dict(name="入栈", steps=[dict(action="fill", selector="#v", value="1"),
                                  dict(action="click", selector="#pl")], expected={"l": 9})
    with pytest.raises(OracleConflict, match="独立参考"):
        freeze_cases(refs, [test])
    test["expected"] = {"l": 0, "ok": True}
    assert freeze_cases(refs, [test]).evidence["reference_count"] == 3
    test["expected"] = {"ok": 1}
    with pytest.raises(OracleConflict):
        freeze_cases(refs, [test])
    test["steps"][0]["value"] = "7"
    freeze_cases(refs, [test])


def test_conflicting_dynamic_cases_and_static_boundary():
    from app.services.visual_oracle import OracleConflict, freeze_cases

    case = dict(name="终态", steps=[dict(action="advance", selector=".next")], expected={"x": [True]})
    with pytest.raises(OracleConflict, match="动态用例"):
        freeze_cases([], [case, dict(case, expected={"x": [1]})])
    static = dict(name="静态", steps=[], expected={})
    with pytest.raises(OracleConflict):
        freeze_cases([], [static])
    assert freeze_cases([], [static], static=True).cases == [static]
