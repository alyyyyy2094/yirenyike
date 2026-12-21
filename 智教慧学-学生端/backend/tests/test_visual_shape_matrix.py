"""嵌套对象与数组形状矩阵：固定种子独立构造预期，交叉校验参考投影与表示检查。"""
import asyncio
import copy
import json
import random

import pytest

from app.services import visual_pipeline as pipeline

RANDOM_SEED = 20261221
CASE_COUNT = 24
MAX_SHAPE_DEPTH = 8
SENTINEL = "嵌套答案说明哨兵-禁止泄露"
SCALAR_KINDS = ("number", "string", "boolean")
TOP_PROJECTION_KEYS = {"kind", "labels", "item_kind", "nullable", "cumulative", "text_data", "result_scope"}
NESTED_PROJECTION_KEYS = {"kind", "nullable", "item_kind", "fields"}


def _key(rng, used):
    while True:
        key = "k" + "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(4))
        if key not in used:
            used.add(key)
            return key


def _scalar_value(rng, kind):
    if kind == "number":
        return rng.choice([0, 1, -2, 7, 1.5, 2.0])
    if kind == "string":
        return rng.choice(["a", "b", "x1", "move"])
    if kind == "boolean":
        return rng.choice([True, False])
    raise AssertionError(f"未知标量类型：{kind}")


def _gen_fields(rng, depth, max_depth):
    fields = {}
    used = set()
    kinds = list(SCALAR_KINDS)
    rng.shuffle(kinds)
    chosen = kinds[:rng.randint(1, 2)]
    if "number" not in chosen:
        chosen[0] = "number"
    for kind in chosen:
        spec = {"kind": kind}
        nullable = rng.choice([None, False, True])
        if nullable is not None:
            spec["nullable"] = nullable
        fields[_key(rng, used)] = spec
    array_spec = {"kind": "array", "item_kind": rng.choice(SCALAR_KINDS)}
    nullable = rng.choice([None, False, True])
    if nullable is not None:
        array_spec["nullable"] = nullable
    fields[_key(rng, used)] = array_spec
    if depth < max_depth:
        container = rng.choice(["object", "object_array"])
        nullable = rng.choice([None, False, True])
        child_fields = _gen_fields(rng, depth + 1, max_depth)
        if container == "object":
            spec = {"kind": "object", "fields": child_fields}
        else:
            spec = {"kind": "array", "item_kind": "object", "fields": child_fields}
        if nullable is not None:
            spec["nullable"] = nullable
        fields[_key(rng, used)] = spec
    return fields


def _decorate_nested(shape):
    raw = {}
    for key, spec in shape.items():
        child = copy.deepcopy(spec)
        child["meaning"] = f"{SENTINEL}:{key}:meaning"
        child["example"] = f"{SENTINEL}:{key}:example"
        child["answer"] = f"{SENTINEL}:{key}:answer"
        child["expected"] = f"{SENTINEL}:{key}:expected"
        child["labels"] = {"x": f"{SENTINEL}:{key}:labels"}
        if "fields" in spec:
            child["fields"] = _decorate_nested(spec["fields"])
        raw[key] = child
    return raw


def _gen_case(rng):
    used = set()
    root_key = _key(rng, used)
    root_fields = _gen_fields(rng, 1, rng.choice([2, 3]))
    if rng.choice([True, False]):
        root_spec = {"kind": "object", "fields": root_fields}
    else:
        root_spec = {"kind": "array", "item_kind": "object", "fields": root_fields}
    nullable = rng.choice([None, False, True])
    if nullable is not None:
        root_spec["nullable"] = nullable
    pure = {
        root_key: root_spec,
        "counter": {"kind": "number", "cumulative": True, "result_scope": "last_operation"},
        "flag": {"kind": "boolean"},
        "note": {"kind": "string", "nullable": True, "text_data": True},
        "tags": {"kind": "array", "item_kind": "string"},
        "phase": {"kind": "string", "labels": {"ready": "就绪", "done": "完成"}},
    }
    raw = {}
    for key, spec in pure.items():
        entry = copy.deepcopy(spec)
        entry["meaning"] = f"{SENTINEL}:{key}:meaning"
        entry["example"] = f"{SENTINEL}:{key}:example"
        entry["answer"] = f"{SENTINEL}:{key}:answer"
        if "fields" in spec:
            entry["fields"] = _decorate_nested(spec["fields"])
        raw[key] = entry
    return pure, {"snapshot_fields": raw}


def _expected_projection(spec, *, top):
    keys = (("kind", "labels", "item_kind", "nullable", "cumulative", "text_data", "result_scope")
            if top else ("kind", "nullable", "item_kind"))
    entry = {key: copy.deepcopy(spec[key]) for key in keys if key in spec and spec[key] is not None}
    if spec.get("fields") and isinstance(spec["fields"], dict) and (
            spec.get("kind") == "object" or (spec.get("kind") == "array" and spec.get("item_kind") == "object")):
        entry["fields"] = {key: _expected_projection(child, top=False)
                           for key, child in spec["fields"].items()}
    return entry


def _assert_projection_clean(fields):
    for entry in fields.values():
        assert set(entry) <= TOP_PROJECTION_KEYS | {"fields"}
        if "fields" not in entry:
            continue
        stack = [entry["fields"]]
        while stack:
            shape = stack.pop()
            assert isinstance(shape, dict) and shape
            for nested in shape.values():
                assert set(nested) <= NESTED_PROJECTION_KEYS
                assert "labels" not in nested and "meaning" not in nested
                assert "answer" not in nested and "example" not in nested
                if "fields" in nested:
                    stack.append(nested["fields"])


def _value_for(rng, spec, *, empty=False, allow_null=True, nonempty=False):
    if allow_null and spec.get("nullable") is True and (empty or rng.random() < 0.22):
        return None
    kind = spec["kind"]
    if kind in SCALAR_KINDS:
        labels = spec.get("labels")
        if kind == "string" and labels:
            return rng.choice(sorted(labels))
        return _scalar_value(rng, kind)
    if kind == "object":
        return {key: _value_for(rng, child, empty=empty, allow_null=allow_null, nonempty=nonempty)
                for key, child in spec["fields"].items()}
    if kind == "array":
        if empty:
            return []
        if not nonempty and rng.random() < 0.3:
            return []
        count = rng.randint(1, 3)
        item_kind = spec["item_kind"]
        if item_kind == "object":
            return [
                {key: _value_for(rng, child, empty=empty, allow_null=allow_null, nonempty=nonempty)
                 for key, child in spec["fields"].items()}
                for _ in range(count)
            ]
        return [_scalar_value(rng, item_kind) for _ in range(count)]
    raise AssertionError(f"未知形状类型：{kind}")


def _row_for(rng, fields, *, empty=False, allow_null=True, nonempty=False):
    return {key: _value_for(rng, spec, empty=empty, allow_null=allow_null, nonempty=nonempty)
            for key, spec in fields.items()}


def _independent_type_ok(kind, value):
    if kind == "number":
        return type(value) in (int, float)
    if kind == "string":
        return type(value) is str
    if kind == "boolean":
        return type(value) is bool
    return False


def _independent_object_accepts(value, shape, depth, *, max_depth):
    if depth > max_depth or not isinstance(shape, dict) or not shape:
        return False
    if type(value) is not dict or set(value) != set(shape):
        return False
    for key, child_spec in shape.items():
        if not isinstance(child_spec, dict):
            return False
        if not _independent_value_accepts(child_spec, value[key], top=False, depth=depth, max_depth=max_depth):
            return False
    return True


def _independent_value_accepts(spec, value, *, top, depth, max_depth):
    if not spec:
        return True
    if value is None:
        return spec.get("nullable") is True
    kind = spec.get("kind")
    if top and kind == "mixed" and type(value) is str and spec.get("text_data") is not True \
            and not spec.get("labels"):
        return False
    if kind in SCALAR_KINDS:
        if not _independent_type_ok(kind, value):
            return False
    elif kind == "array":
        if type(value) is not list:
            return False
        item_kind = spec.get("item_kind")
        if item_kind in SCALAR_KINDS and any(
                not _independent_type_ok(item_kind, item) for item in value):
            return False
        shape = spec.get("fields")
        if shape:
            if item_kind != "object" or depth + 1 > max_depth:
                return False
            for item in value:
                if not _independent_object_accepts(item, shape, depth + 1, max_depth=max_depth):
                    return False
    elif kind == "object":
        if type(value) is not dict:
            return False
        shape = spec.get("fields")
        if shape:
            if depth + 1 > max_depth:
                return False
            if not _independent_object_accepts(value, shape, depth + 1, max_depth=max_depth):
                return False
    elif kind == "mixed":
        pass
    else:
        return False
    if top and type(value) is str and spec.get("labels") and value not in spec["labels"]:
        return False
    return True


def _independent_row_accepts(fields, row):
    if not isinstance(row, dict):
        return False
    for key, value in row.items():
        spec = fields.get(key)
        if spec is not None and not _independent_value_accepts(
                spec, value, top=True, depth=0, max_depth=MAX_SHAPE_DEPTH):
            return False
    return True


def _object_sites(spec, value, depth=0):
    sites = []
    if value is None:
        return sites
    kind = spec.get("kind")
    if kind == "object" and spec.get("fields") and isinstance(value, dict):
        sites.append((value, spec["fields"], depth + 1))
        for key, child in spec["fields"].items():
            if key in value:
                sites.extend(_object_sites(child, value[key], depth + 1))
    elif kind == "array" and spec.get("item_kind") == "object" and spec.get("fields") \
            and isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                sites.append((item, spec["fields"], depth + 1))
                for key, child in spec["fields"].items():
                    if key in item:
                        sites.extend(_object_sites(child, item[key], depth + 1))
    return sites


def _object_sites_all(fields, row):
    sites = []
    for key, spec in fields.items():
        if key in row:
            sites.extend(_object_sites(spec, row[key]))
    return sites


def _value_slots(spec, value, parent, accessor):
    slots = []
    if value is None:
        return slots
    slots.append((parent, accessor, spec, value))
    kind = spec.get("kind")
    if kind == "object" and spec.get("fields") and isinstance(value, dict):
        for key, child in spec["fields"].items():
            if key in value:
                slots.extend(_value_slots(child, value[key], value, key))
    elif kind == "array" and isinstance(value, list):
        item_kind = spec.get("item_kind")
        if item_kind in SCALAR_KINDS:
            for index, item in enumerate(value):
                if item is not None:
                    slots.append((value, index, {"kind": item_kind}, item))
        elif item_kind == "object" and spec.get("fields"):
            for item in value:
                if isinstance(item, dict):
                    for key, child in spec["fields"].items():
                        if key in item:
                            slots.extend(_value_slots(child, item[key], item, key))
    return slots


def _all_slots(fields, row):
    slots = []
    for key, spec in fields.items():
        if key in row:
            slots.extend(_value_slots(spec, row[key], row, key))
    return slots


def _invalid_mutations(rng, fields, base):
    mutations = {}

    changed = copy.deepcopy(base)
    sites = _object_sites_all(fields, changed)
    assert sites
    container, _, _ = rng.choice(sites)
    del container[rng.choice(sorted(container))]
    mutations["missing_key"] = changed

    changed = copy.deepcopy(base)
    container, _, _ = rng.choice(_object_sites_all(fields, changed))
    extra = "extra_key"
    while extra in container:
        extra += "_"
    container[extra] = 1
    mutations["extra_key"] = changed

    changed = copy.deepcopy(base)
    number_slots = [slot for slot in _all_slots(fields, changed) if slot[2].get("kind") == "number"]
    assert number_slots
    parent, accessor, _, _ = rng.choice(number_slots)
    parent[accessor] = rng.choice([True, False])
    mutations["bool_as_number"] = changed

    changed = copy.deepcopy(base)
    nested_slots = [slot for slot in _all_slots(fields, changed)
                    if slot[2].get("kind") == "number" and slot[0] is not changed]
    assert nested_slots
    parent, accessor, _, _ = rng.choice(nested_slots)
    parent[accessor] = rng.choice([True, False])
    mutations["bool_as_number_nested"] = changed

    changed = copy.deepcopy(base)
    nullable_slots = [slot for slot in _all_slots(fields, changed) if slot[2].get("nullable") is not True]
    assert nullable_slots
    parent, accessor, _, _ = rng.choice(nullable_slots)
    parent[accessor] = None
    mutations["null_denied"] = changed

    changed = copy.deepcopy(base)
    arrays = [slot for slot in _all_slots(fields, changed)
              if slot[2].get("kind") == "array" and isinstance(slot[3], list) and slot[3]]
    assert arrays
    parent, accessor, spec, values = rng.choice(arrays)
    wrong = {"number": rng.choice([True, False, "bad"]), "string": 1,
             "boolean": 1, "object": "not-object"}[spec["item_kind"]]
    values[rng.randrange(len(values))] = wrong
    mutations["item_type"] = changed

    return mutations


def _matrix_repro(case_index, pure, mutation=None, row=None):
    payload = {"seed": RANDOM_SEED, "case": case_index, "snapshot_fields": pure}
    if mutation is not None:
        payload["mutation"] = mutation
    if row is not None:
        payload["row"] = row
    return "最小复现=" + json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _assert_conflict(rows, fields, category, index, repro):
    try:
        pipeline.check_representation(rows, fields, category)
    except pipeline.ReferenceConflict as error:
        assert (error.category, error.index) == (category, index), f"冲突类别或位置不符：{repro}"
        assert SENTINEL not in str(error), f"异常泄露哨兵：{repro}"
        return error
    raise AssertionError(f"应拒绝非法形状：{repro}")


def _minimal_case():
    pure = {
        "records": {"kind": "array", "item_kind": "object", "fields": {
            "name": {"kind": "string"},
            "score": {"kind": "number", "nullable": True},
            "tags": {"kind": "array", "item_kind": "string"},
        }},
        "box": {"kind": "object", "fields": {
            "open": {"kind": "boolean"},
            "depth": {"kind": "number"},
        }},
        "count": {"kind": "number"},
        "note": {"kind": "string", "nullable": True},
        "phase": {"kind": "string", "labels": {"ready": "就绪", "done": "完成"}},
    }
    product = {"snapshot_fields": copy.deepcopy(pure)}
    for key, spec in product["snapshot_fields"].items():
        spec["meaning"] = f"{SENTINEL}:{key}:meaning"
        spec["answer"] = f"{SENTINEL}:{key}:answer"
        if "fields" in spec:
            spec["fields"] = _decorate_nested(spec["fields"])
    return pure, product


def _verify_with_outputs(monkeypatch, fields, expected_rows, output_rows):
    seen = []

    async def isolated(request, reference=False):
        seen.append(reference)
        return copy.deepcopy(output_rows)

    monkeypatch.setattr(pipeline, "isolated_report", isolated)
    cases = [dict(name=f"形状用例{i}", steps=[dict(action="click", selector="#go")],
                  expected=copy.deepcopy(row))
             for i, row in enumerate(expected_rows, 1)]
    inputs = [dict(initial=copy.deepcopy(row), steps=[dict(action="click", selector="#go")], keys=sorted(row))
              for row in expected_rows]
    proof = asyncio.run(pipeline.verify_program("program", inputs, cases, fields=fields))
    return proof, seen


def _expect_verify_conflict(monkeypatch, fields, expected_rows, output_rows, category, index=1):
    repro = "最小复现=" + json.dumps(
        {"fields": fields, "expected": expected_rows, "outputs": output_rows},
        ensure_ascii=False, sort_keys=True)
    try:
        _verify_with_outputs(monkeypatch, fields, expected_rows, output_rows)
    except pipeline.ReferenceConflict as error:
        assert (error.category, error.index) == (category, index), (
            f"预期 {category}/{index}，实际 {error.category}/{error.index}：{repro}")
        assert SENTINEL not in str(error), repro
        return
    raise AssertionError(f"独立复算应报告 {category}：{repro}")


def test_reference_fields_projection_matrix_is_clean_and_derived_from_shape():
    rng = random.Random(RANDOM_SEED)
    for case_index in range(CASE_COUNT):
        pure, product = _gen_case(rng)
        original = copy.deepcopy(product)
        fields = pipeline.reference_fields(product)
        expected = {key: _expected_projection(spec, top=True) for key, spec in pure.items()}
        repro = _matrix_repro(case_index, pure)
        assert product == original, f"投影不得修改输入：{repro}"
        assert fields == expected, f"投影与独立形状预期不符：{repro}"
        serialized = json.dumps(fields, ensure_ascii=False, sort_keys=True)
        assert SENTINEL not in serialized, f"投影泄露嵌套说明或答案：{repro}"
        assert "meaning" not in serialized and "example" not in serialized and "answer" not in serialized
        _assert_projection_clean(fields)
        assert fields["phase"]["labels"] == {"ready": "就绪", "done": "完成"}
        assert fields["counter"]["cumulative"] is True and fields["counter"]["result_scope"] == "last_operation"
        assert fields["note"]["nullable"] is True and fields["note"]["text_data"] is True


def test_check_representation_matrix_matches_independent_expectations():
    rng = random.Random(RANDOM_SEED)
    coverage = {name: 0 for name in (
        "missing_key", "extra_key", "bool_as_number", "bool_as_number_nested",
        "null_denied", "item_type", "empty_array_valid", "nullable_allowed",
    )}
    for case_index in range(CASE_COUNT):
        pure, product = _gen_case(rng)
        fields = pipeline.reference_fields(product)

        base = _row_for(rng, pure, allow_null=False, nonempty=True)
        assert _independent_row_accepts(pure, base), _matrix_repro(case_index, pure, "valid", base)
        pipeline.check_representation([base], fields, "test_type")

        empty_row = _row_for(rng, pure, empty=True)
        assert _independent_row_accepts(pure, empty_row), _matrix_repro(
            case_index, pure, "empty_array_valid", empty_row)
        pipeline.check_representation([empty_row], fields, "reference_type")
        coverage["empty_array_valid"] += 1

        nullable_row = copy.deepcopy(base)
        nullable_slots = [slot for slot in _all_slots(pure, nullable_row) if slot[2].get("nullable") is True]
        assert nullable_slots
        parent, accessor, _, _ = rng.choice(nullable_slots)
        parent[accessor] = None
        assert _independent_row_accepts(pure, nullable_row), _matrix_repro(
            case_index, pure, "nullable_allowed", nullable_row)
        pipeline.check_representation([nullable_row], fields, "test_type")
        coverage["nullable_allowed"] += 1

        for name, mutated in _invalid_mutations(rng, pure, base).items():
            assert not _independent_row_accepts(pure, mutated), _matrix_repro(
                case_index, pure, name, mutated)
            position = rng.randint(1, 3)
            rows = [copy.deepcopy(base) for _ in range(3)]
            rows[position - 1] = mutated
            category = rng.choice(["test_type", "reference_type"])
            _assert_conflict(rows, fields, category, position,
                             _matrix_repro(case_index, pure, name, mutated))
            coverage[name] += 1
    assert all(count > 0 for count in coverage.values()), coverage


@pytest.mark.parametrize("row", [
    {"records": [], "box": {"open": True, "depth": 0}, "count": 1, "note": None, "phase": "ready"},
    {"records": [{"name": "a", "score": None, "tags": []},
                 {"name": "b", "score": 2.5, "tags": ["x"]}],
     "box": {"open": False, "depth": -1}, "count": 0, "note": "n", "phase": "done"},
    {"count": 1},
])
def test_minimal_valid_rows_accept_empty_arrays_nullable_and_subset(row):
    pure, product = _minimal_case()
    fields = pipeline.reference_fields(product)
    assert _independent_row_accepts(pure, row)
    pipeline.check_representation([row], fields, "test_type")
    pipeline.check_representation([row], fields, "reference_type")


@pytest.mark.parametrize("row, category", [
    ({"box": {"open": True}}, "test_type"),
    ({"records": [{"name": "a", "tags": []}]}, "reference_type"),
    ({"box": {"open": True, "depth": 1, "extra": 2}}, "reference_type"),
    ({"records": [{"name": "a", "score": 1, "tags": [], "extra": 2}]}, "test_type"),
    ({"box": {"open": True, "depth": True}}, "test_type"),
    ({"records": [{"name": "a", "score": True, "tags": []}]}, "reference_type"),
    ({"count": True}, "reference_type"),
    ({"records": [{"name": "a", "score": 1, "tags": ["x", 1]}]}, "test_type"),
    ({"records": ["not-object"]}, "reference_type"),
    ({"records": [{"name": None, "score": 1, "tags": []}]}, "reference_type"),
    ({"box": None}, "test_type"),
    ({"count": None}, "reference_type"),
    ({"phase": "未知"}, "test_type"),
])
def test_minimal_invalid_rows_are_structural_conflicts(row, category):
    pure, product = _minimal_case()
    fields = pipeline.reference_fields(product)
    assert not _independent_row_accepts(pure, row)
    repro = "最小复现=" + json.dumps({"snapshot_fields": pure, "row": row},
                                     ensure_ascii=False, sort_keys=True)
    _assert_conflict([row], fields, category, 1, repro)


def test_nested_missing_key_reports_index_and_does_not_mutate_rows():
    _, product = _minimal_case()
    fields = pipeline.reference_fields(product)
    valid = {"box": {"open": True, "depth": 1}, "count": 2}
    invalid = {"box": {"open": True}}
    rows = [valid, invalid, copy.deepcopy(valid)]
    snapshot = copy.deepcopy(rows)
    repro = "最小复现=" + json.dumps({"snapshot_fields": fields, "rows": rows},
                                     ensure_ascii=False, sort_keys=True)
    _assert_conflict(rows, fields, "reference_type", 2, repro)
    assert rows == snapshot


def test_reference_fields_strips_nested_answers_and_keeps_only_protocol_metadata():
    product = {"snapshot_fields": {
        "record": {"kind": "object", "meaning": f"{SENTINEL}:top",
                   "example": f"{SENTINEL}:example", "answer": f"{SENTINEL}:answer",
                   "fields": {
                       "payload": {"kind": "object", "meaning": f"{SENTINEL}:nested",
                                   "answer": f"{SENTINEL}:nested-answer",
                                   "labels": {"x": f"{SENTINEL}:nested-labels"},
                                   "fields": {"value": {
                                       "kind": "number", "meaning": f"{SENTINEL}:leaf",
                                       "answer": f"{SENTINEL}:leaf-answer",
                                       "example": f"{SENTINEL}:leaf-example"}}},
                       "step": {"kind": "string", "result_scope": "last_operation",
                                "meaning": f"{SENTINEL}:step"},
                   }},
        "done": {"kind": "boolean", "meaning": "终态标记",
                 "example": f"{SENTINEL}:done-example", "answer": f"{SENTINEL}:done-answer"},
        "phase": {"kind": "string", "meaning": f"{SENTINEL}:phase",
                  "labels": {"a": "甲", "b": "乙"}},
    }}
    original = copy.deepcopy(product)
    fields = pipeline.reference_fields(product)
    assert product == original
    assert fields == {
        "record": {"kind": "object", "fields": {
            "payload": {"kind": "object", "fields": {"value": {"kind": "number"}}},
            "step": {"kind": "string"},
        }},
        "done": {"kind": "boolean", "lifecycle": "终态标记"},
        "phase": {"kind": "string", "labels": {"a": "甲", "b": "乙"}},
    }
    serialized = json.dumps(fields, ensure_ascii=False)
    assert SENTINEL not in serialized
    assert "result_scope" not in serialized and "answer" not in serialized and "meaning" not in serialized


def _deep_case(levels):
    spec = {"kind": "number"}
    value = 7
    for level in range(levels - 1, -1, -1):
        key = f"level{level}"
        if level % 2 == 0:
            spec = {"kind": "object", "meaning": SENTINEL, "answer": SENTINEL,
                    "fields": {key: spec}}
            value = {key: value}
        else:
            spec = {"kind": "array", "item_kind": "object", "meaning": SENTINEL,
                    "answer": SENTINEL, "fields": {key: spec}}
            value = [{key: value}]
    return spec, value


def test_depth_boundary_allows_eight_levels_and_rejects_ninth():
    for levels, allowed in ((1, True), (8, True), (9, False)):
        spec, value = _deep_case(levels)
        fields = pipeline.reference_fields({"snapshot_fields": {"root": spec}})
        assert SENTINEL not in json.dumps(fields, ensure_ascii=False)
        depth = 0
        node = fields["root"]
        while node.get("fields"):
            depth += 1
            node = next(iter(node["fields"].values()))
        assert depth == levels
        row = {"root": value}
        repro = "最小复现=" + json.dumps({"snapshot_fields": {"root": spec}, "row": row},
                                         ensure_ascii=False, sort_keys=True)
        if allowed:
            assert _independent_row_accepts({"root": spec}, row)
            pipeline.check_representation([row], fields, "reference_type")
        else:
            assert not _independent_row_accepts({"root": spec}, row)
            _assert_conflict([row], fields, "reference_type", 1, repro)


def test_structure_and_numeric_consistency_are_distinguished(monkeypatch):
    pure, product = _minimal_case()
    fields = pipeline.reference_fields(product)
    expected = {"records": [{"name": "a", "score": 1, "tags": ["x"]}],
                "box": {"open": True, "depth": 3}, "count": 4, "note": "ok", "phase": "ready"}

    value_mismatch = copy.deepcopy(expected)
    value_mismatch["records"][0]["score"] = 2
    value_mismatch["count"] = 5
    repro = "最小复现=" + json.dumps(
        {"fields": fields, "expected": expected, "outputs": value_mismatch},
        ensure_ascii=False, sort_keys=True)
    assert _independent_row_accepts(pure, value_mismatch), repro
    pipeline.check_representation([value_mismatch], fields, "reference_type")

    numeric_equal = copy.deepcopy(expected)
    numeric_equal["records"][0]["score"] = 1.0
    numeric_equal["box"]["depth"] = 3.0
    assert _independent_row_accepts(pure, numeric_equal), repro
    proof, seen = _verify_with_outputs(monkeypatch, fields, [expected], [numeric_equal])
    assert proof["basis"] == "dynamic_crosscheck" and proof["checked_count"] == 1, repro
    assert seen == [True], repro

    _expect_verify_conflict(monkeypatch, fields, [expected], [value_mismatch], "reference_value")

    shape_mismatch = copy.deepcopy(expected)
    shape_mismatch["box"].pop("depth")
    assert not _independent_row_accepts(pure, shape_mismatch)
    _assert_conflict([shape_mismatch], fields, "test_type", 1,
                     "最小复现=" + json.dumps({"snapshot_fields": pure, "row": shape_mismatch},
                                              ensure_ascii=False, sort_keys=True))
    _expect_verify_conflict(monkeypatch, fields, [expected], [shape_mismatch], "reference_type")

    bool_mismatch = copy.deepcopy(expected)
    bool_mismatch["box"]["depth"] = True
    _expect_verify_conflict(monkeypatch, fields, [expected], [bool_mismatch], "reference_type")

    missing_top = copy.deepcopy(expected)
    missing_top.pop("count")
    _expect_verify_conflict(monkeypatch, fields, [expected], [missing_top], "reference_fields")
    extra_top = dict(copy.deepcopy(expected), extra=1)
    _expect_verify_conflict(monkeypatch, fields, [expected], [extra_top], "reference_fields")

    second_wrong = copy.deepcopy(expected)
    second_wrong["count"] = 9
    _expect_verify_conflict(monkeypatch, fields, [expected, expected],
                            [copy.deepcopy(expected), second_wrong], "reference_value", 2)


def test_legacy_format_keeps_compatibility_and_deep_value_difference(monkeypatch):
    product = {"snapshot_fields": {
        "transfer_log": {"kind": "array", "item_kind": "object", "meaning": "搬运步骤"},
        "inventory": {"kind": "object", "meaning": "库存"},
        "phase": {"kind": "string", "meaning": "阶段",
                  "labels": {"count": "计数中", "done": "完成"}},
        "done": {"kind": "boolean", "meaning": "终态标记"},
    }}
    fields = pipeline.reference_fields(product)
    assert fields == {
        "transfer_log": {"kind": "array", "item_kind": "object"},
        "inventory": {"kind": "object"},
        "phase": {"kind": "string", "labels": {"count": "计数中", "done": "完成"}},
        "done": {"kind": "boolean", "lifecycle": "终态标记"},
    }
    old_tests = {"transfer_log": [{"value": 1, "step": "move"}], "phase": "done"}
    old_ref = {"transfer_log": [{"from": "in", "to": "out", "value": 1, "status": "moved"}],
               "phase": "done"}
    pipeline.check_representation([old_tests], fields, "test_type")
    pipeline.check_representation([old_ref], fields, "reference_type")
    pipeline.check_representation([{"inventory": {"any": [1, None]},
                                    "transfer_log": [{"value": 1}]}], fields, "reference_type")

    _expect_verify_conflict(monkeypatch, fields, [old_tests], [old_ref], "reference_value")
    bool_tests = {"transfer_log": [{"value": 1, "step": "move"}], "phase": "done"}
    bool_ref = {"transfer_log": [{"value": True, "step": "move"}], "phase": "done"}
    pipeline.check_representation([bool_ref], fields, "reference_type")
    _expect_verify_conflict(monkeypatch, fields, [bool_tests], [bool_ref], "reference_value")

    repro = "最小复现=" + json.dumps({"snapshot_fields": fields, "row": {"transfer_log": ["not-object"]}},
                                     ensure_ascii=False, sort_keys=True)
    _assert_conflict([{"transfer_log": ["not-object"]}], fields, "test_type", 1, repro)
    _assert_conflict([{"inventory": "object"}], fields, "reference_type", 1, repro)
