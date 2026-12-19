from app.services.visual_fit import conflicts, scoped_evidence
from app.services.learning_algorithms.queue import stack_trace


def test_scope():
    args = dict(algorithm="stack", stack_operations=["push:A", "push:B", "pop"])
    for msg in ("我要双向栈的演示流程图，两个栈共用一个空间，然后画流程图", "共享栈", "两个栈实现队列"):
        assert conflicts(msg, args)
        assert scoped_evidence(msg, args) is None
    original = "栈 push:A push:B pop"
    assert not conflicts(original, args, dict(steps=stack_trace(args["stack_operations"])))
    assert conflicts(original, args, dict(steps=[{}]))
    assert conflicts("栈 push:C pop", args)
    assert conflicts("循环队列", {"algorithm": "queue"})


def test_scoped_stack_projection():
    ops = ["push:A", "push:B", "pop"]
    facts = dict(algorithm="stack", parameters={"stack_operations": ops},
                 steps=[step["text"] for step in stack_trace(ops)])
    request = "不要共享栈，普通栈 push:A push:B pop"
    assert scoped_evidence(request, facts) == facts
    assert scoped_evidence("你这还是单向栈啊，两个栈共用空间", facts) is None
    assert scoped_evidence("讲一下矩阵压缩", facts) is None
    assert scoped_evidence(request, dict(facts, steps=["省略"])) is None
