"""R1-J 原题冻结测试：先手算 FIFO，不接触候选、V 源码、回执或历史答案。"""
import json
import os

import pytest

import r1_judge as judge


requires_browser = pytest.mark.skipif(
    os.getenv("R2_BROWSER") != "1",
    reason="需显式开启 R2_BROWSER=1 运行隔离浏览器用例",
)


def synthetic_page(
    *,
    ids=None,
    layout="column",
    reverse_roles=False,
    reverse_on_back=False,
    reverse_after_restore=False,
    reverse_after_finish=False,
    first_step_wrong=False,
    queue_line_bug=False,
    snapshot_bug=False,
    explanation_bug=False,
    fifo_wrong=False,
    roles_absent=False,
    canvas_only=False,
):
    ids = ids or dict(judge.DEFAULT_IDS)
    config = {
        "ids": ids,
        "layout": layout,
        "reverse": reverse_roles,
        "revBack": reverse_on_back,
        "revRestore": reverse_after_restore,
        "revFinish": reverse_after_finish,
        "firstWrong": first_step_wrong,
        "lineBug": queue_line_bug,
        "snapBug": snapshot_bug,
        "explBug": explanation_bug,
        "fifoWrong": fifo_wrong,
        "noRoles": roles_absent,
    }
    buttons = "".join(
        f'<button type="button" id="{ids[key]}">{label}</button>'
        for key, label in (
            ("N", "下一步"), ("B", "回退"), ("F", "一键完成"), ("Z", "复位"),
        )
    )
    stage = (
        '<canvas id="canvas" width="220" height="80"></canvas>'
        if canvas_only else '<div id="stage" style="display:flex;align-items:flex-end;gap:16px;margin:8px 0"></div>'
    )
    return f"""<div id="queueLine">队列：空</div>
{stage}
<div id="feedback">队列为空。</div>
<div role="group" aria-label="操作" style="display:flex;flex-wrap:wrap;gap:8px">{buttons}</div>
<script>
(function(){{
  const cfg={json.dumps(config, ensure_ascii=False)};
  const ops=[['en', 'D'],['en','E'],['de',''],['en','F'],['de','']];
  const expl=['队列为空。','入队 D，放到队尾。','入队 E，放到队尾。','出队，移出 D。','入队 F，放到队尾。','出队，移出 E。'];
  if(cfg.explBug) expl[3]='出队，移出 E。';
  if(cfg.fifoWrong){{ expl[3]='出队，移出 E。'; expl[5]='出队，移出 F。'; }}
  let cursor=0;
  const line=document.getElementById('queueLine');
  const stage=document.getElementById('stage');
  const canvas=document.getElementById('canvas');
  const feedback=document.getElementById('feedback');
  function queueAt(n){{
    const q=[];
    for(let i=0;i<n;i++){{
      const item=ops[i];
      if(item[0]==='en') q.push(item[1]);
      else if(cfg.fifoWrong) q.pop(); else q.shift();
    }}
    if(cfg.firstWrong && n===1) return ['E'];
    return q;
  }}
  function render(){{
    const q=queueAt(cursor);
    let shown=q;
    if(cfg.lineBug && cursor===2) shown=['E'];
    line.textContent='队列：'+(shown.length?shown.join(''):'空');
    feedback.textContent=expl[cursor];
    if(canvas){{
      const ctx=canvas.getContext('2d');
      ctx.clearRect(0,0,220,80);
      q.forEach((value,i)=>{{ ctx.fillRect(20+i*60,20,40,40); ctx.fillText(value,36+i*60,46); }});
    }} else {{
      stage.replaceChildren();
      q.forEach((value,i)=>{{
        const cell=document.createElement('div');
        const inline=cfg.layout==='inline';
        cell.style.cssText=inline
          ? 'display:inline-flex;flex-direction:row;align-items:center;gap:6px;min-width:64px;padding:6px;border:1px solid currentColor;border-radius:8px'
          : 'display:inline-flex;flex-direction:column;align-items:center;gap:4px;min-width:44px;padding:6px;border:1px solid currentColor;border-radius:8px';
        const head=i===0, tail=i===q.length-1;
        if(!cfg.noRoles && (cfg.reverse ? tail : head)){{
          const tag=document.createElement('span'); tag.textContent='队首'; tag.style.fontSize='12px'; cell.append(tag);
        }}
        const valueNode=document.createElement('span'); valueNode.textContent=value; cell.append(valueNode);
        if(!cfg.noRoles && (cfg.reverse ? head : tail)){{
          const tag=document.createElement('span'); tag.textContent='队尾'; tag.style.fontSize='12px'; cell.append(tag);
        }}
        stage.append(cell);
      }});
    }}
  }}
  function report(){{
    const q=queueAt(cursor);
    const snap={{index:cursor,queue:q,done:cursor===5}};
    if(cfg.snapBug && cursor===4) snap.queue=['E'];
    LearningUI.stateChanged(snap);
  }}
  function update(n){{ cursor=n; render(); report(); }}
  document.getElementById(cfg.ids.N).addEventListener('click',()=>{{ if(cursor<5) update(cursor+1); }});
  document.getElementById(cfg.ids.B).addEventListener('click',()=>{{
    if(cfg.revBack){{ const prev=cfg.reverse; cfg.reverse=true; update(Math.max(0,cursor-1)); cfg.reverse=prev; }}
    else update(Math.max(0,cursor-1));
  }});
  document.getElementById(cfg.ids.F).addEventListener('click',()=>{{
    if(cfg.revFinish) cfg.reverse=true;
    update(5);
  }});
  document.getElementById(cfg.ids.Z).addEventListener('click',()=>update(0));
  LearningUI.on('restore',snap=>{{
    const prev=cfg.reverse;
    if(cfg.revRestore) cfg.reverse=true;
    cursor=Number(snap.index)||0; render(); report();
    cfg.reverse=prev;
  }});
  render();
  report();
}})();
</script>"""


HAND_MAIN = {
    "N": (1, ["D"], False),
    "NN": (2, ["D", "E"], False),
    "NNN": (3, ["E"], False),
    "NNNN": (4, ["E", "F"], False),
    "NNNNN": (5, ["F"], True),
    "NNNB": (2, ["D", "E"], False),
    "NF": (5, ["F"], True),
    "FB": (4, ["E", "F"], False),
    "NNZ": (0, [], False),
}


def test_independent_fifo_states_match_hand_calculation():
    assert judge.STATE_TABLE == (
        (),
        ("D",),
        ("D", "E"),
        ("E",),
        ("E", "F"),
        ("F",),
    )
    assert judge.STEP_ACTIONS == {
        1: ("enqueue", "D"),
        2: ("enqueue", "E"),
        3: ("dequeue", "D"),
        4: ("enqueue", "F"),
        5: ("dequeue", "E"),
    }


def test_main_paths_match_hand_calculation():
    assert judge.MAIN_PATHS == (
        "N", "NN", "NNN", "NNNN", "NNNNN", "NNNB", "NF", "FB", "NNZ",
    )
    for path, (index, queue, done) in HAND_MAIN.items():
        states = judge.simulate_path(path)
        assert states[-1] == {"index": index, "queue": queue, "done": done}, path


def test_prefix_restore_and_continuation_hand_calculation():
    assert judge.simulate_path("NNNBN")[-1] == {"index": 3, "queue": ["E"], "done": False}
    assert judge.simulate_path("NNZN")[-1] == {"index": 1, "queue": ["D"], "done": False}
    assert judge.simulate_path("F")[-1] == {"index": 5, "queue": ["F"], "done": True}
    assert judge.simulate_path("NN")[-1] == {"index": 2, "queue": ["D", "E"], "done": False}
    for name, path, kind, restore_after in judge.ALL_SPECS:
        if kind == "main":
            assert restore_after == (2 if len(path) >= 3 else None)


def synthetic_controls_page():
    return """@playTrace:fixedInputs
@controls
<div id="queueLine">队列：空</div>
<div id="stage" style="display:flex;align-items:flex-end;gap:16px;margin:8px 0"></div>
<div id="feedback">队列为空。</div>
<script>
const initial={queue:[],done:false,feedback:'队列为空。'};
const fixedInputs=['入队D','入队E','出队','入队F','出队'];
function applyInput(state,input){
  const q=[...state.queue];
  let feedback='';
  if(input.startsWith('入队')){const value=input.slice(2);q.push(value);feedback='入队 '+value+'，放到队尾。';}
  else {const value=q.shift();feedback='出队，移出 '+value+'。';}
  return {queue:q,done:false,feedback};
}
function render(snapshot){
  const q=snapshot.queue||[];
  document.getElementById('queueLine').textContent='队列：'+(q.length?q.join(''):'空');
  const stage=document.getElementById('stage');
  stage.replaceChildren();
  q.forEach((value,i)=>{
    const cell=document.createElement('div');
    cell.style.cssText='display:inline-flex;flex-direction:column;align-items:center;gap:4px;min-width:44px;padding:6px;border:1px solid currentColor;border-radius:8px';
    if(i===0){const tag=document.createElement('span');tag.textContent='队首';tag.style.fontSize='12px';cell.append(tag);}
    const valueNode=document.createElement('span');valueNode.textContent=value;cell.append(valueNode);
    if(i===q.length-1){const tag=document.createElement('span');tag.textContent='队尾';tag.style.fontSize='12px';cell.append(tag);}
    stage.append(cell);
  });
  document.getElementById('feedback').textContent=snapshot.feedback||'队列为空。';
}
</script>"""


def test_main_table_has_36_unique_combinations_and_four_widths():
    combos = {
        (path, width)
        for name, path, kind, _ in judge.ALL_SPECS
        if kind == "main"
        for width in judge.WIDTHS
    }
    assert judge.WIDTHS == (360, 390, 768, 960)
    assert len(combos) == 36
    assert len({path for path, _ in combos}) == 9


@requires_browser
def test_synthetic_correct_page_passes_all_rows():
    rows = judge.evaluate(synthetic_page(), dict(judge.DEFAULT_IDS))
    assert len(rows) == len(judge.ALL_SPECS) * 4
    main = [row for row in rows if row["kind"] == "main"]
    assert len(main) == 36
    assert len({(row["path"], row["width"]) for row in main}) == 36
    bad = [row for row in rows if row["verdict"] != "pass"]
    assert not bad, [(row["path"], row["width"], row["step"], row["verdict"], row["reason"]) for row in bad[:5]]
    assert all(row["visible"] == ("队列：" + ("空" if not row["queue"] else "".join(row["queue"]))) for row in rows)
    assert all(row["evidence_keys"] == [capture["key"] for capture in row["captures"]] for row in rows)
    assert all(row["captures"] for row in rows)
    assert all(
        capture["verdict"] == "pass" and capture["diagram"]["verdict"] == "pass"
        for row in rows for capture in row["captures"]
    )
    restore_row = next(row for row in rows if row["spec"] == "restore_nn" and row["width"] == 360)
    assert restore_row["evidence_keys"] == [
        "restore_nn|360|0|initial",
        "restore_nn|360|1|click",
        "restore_nn|360|2|click",
        "restore_nn|360|2|restore",
    ]
    assert restore_row["captures"][-1]["key"] == "restore_nn|360|2|restore"
    assert restore_row["captures"][-1]["visible"] == restore_row["visible"] == "队列：DE"


@requires_browser
def test_synthetic_custom_ids_and_inline_layout_pass():
    ids = {"N": "stepBtn", "B": "undoBtn", "F": "finishBtn", "Z": "restartBtn"}
    rows = judge.evaluate(synthetic_page(ids=ids, layout="inline"), ids)
    bad = [row for row in rows if row["verdict"] != "pass"]
    assert not bad, [(row["path"], row["width"], row["verdict"], row["reason"]) for row in bad[:5]]
    assert all(row["diagram"]["verdict"] == "pass" for row in rows)
    assert all(row["diagram"]["cells"] for row in rows if row["queue"])


@requires_browser
def test_synthetic_controls_declaration_page_passes():
    rows = judge.evaluate(synthetic_controls_page(), dict(judge.DEFAULT_IDS))
    bad = [row for row in rows if row["verdict"] != "pass"]
    assert not bad, [(row["path"], row["width"], row["verdict"], row["reason"]) for row in bad[:5]]
    assert len([row for row in rows if row["kind"] == "main"]) == 36


@requires_browser
def test_combined_behavior_mutations_are_rejected_with_first_failure():
    rows = judge.evaluate(
        synthetic_page(
            first_step_wrong=True,
            queue_line_bug=True,
            explanation_bug=True,
            snapshot_bug=True,
        ),
        dict(judge.DEFAULT_IDS),
    )
    by_key = {(row["path"], row["width"]): row for row in rows}
    first = next(row for row in rows if row["verdict"] != "pass")
    assert first["first_failure"]["width"] == 360
    assert first["first_failure"]["path"] == "N"
    assert first["first_failure"]["step"] == 1
    n_row = by_key[("N", 360)]
    assert n_row["verdict"] == "fail"
    assert "队列行不符" in n_row["reason"]
    last_row = by_key[("NNNNN", 360)]
    assert last_row["visible"] == "队列：F"
    assert last_row["actual_index"] == 5 and last_row["done"] is True
    assert last_row["verdict"] == "fail"
    assert last_row["failure"]["step"] == 1
    assert last_row["steps"][0]["verdict"] == "fail"
    line_row = by_key[("NN", 360)]
    assert line_row["verdict"] == "fail"
    assert "队列行不符" in line_row["steps"][1]["reason"]
    assert line_row["steps"][1]["actual_queue"] == ["D", "E"]
    assert line_row["steps"][1]["visible"] == "队列：E"
    explanation_row = by_key[("NNN", 360)]
    assert explanation_row["steps"][2]["reason"] == "出队解释误写移出E"
    assert explanation_row["steps"][2]["visible"] == "队列：E"
    assert explanation_row["steps"][2]["actual_queue"] == ["E"]
    snapshot_row = by_key[("NNNN", 360)]
    assert snapshot_row["verdict"] == "fail"
    assert "快照 queue 不符" in snapshot_row["steps"][3]["reason"]
    assert snapshot_row["steps"][3]["visible"] == "队列：EF"
    assert snapshot_row["steps"][3]["actual_queue"] == ["E"]


@requires_browser
def test_wrong_fifo_page_fails_independent_expectation():
    rows = judge.evaluate(synthetic_page(fifo_wrong=True), dict(judge.DEFAULT_IDS))
    first = next(row for row in rows if row["verdict"] != "pass")
    assert first["first_failure"]["width"] == 360
    assert first["first_failure"]["path"] == "NNN"
    assert first["first_failure"]["step"] == 3
    by_key = {(row["path"], row["width"]): row for row in rows}
    assert by_key[("N", 360)]["verdict"] == "pass"
    assert by_key[("NN", 360)]["verdict"] == "pass"
    assert by_key[("NNN", 360)]["verdict"] == "fail"
    assert by_key[("NNN", 360)]["queue"] == ["E"]


@requires_browser
def test_reversed_roles_fail_even_when_queue_line_and_snapshot_match():
    rows = judge.evaluate(synthetic_page(reverse_roles=True), dict(judge.DEFAULT_IDS))
    by_key = {(row["path"], row["width"]): row for row in rows}
    row = by_key[("NN", 360)]
    assert row["visible"] == "队列：DE"
    assert row["actual_queue"] == ["D", "E"]
    assert row["verdict"] == "fail"
    assert "角色标记位置不符" in row["reason"]
    assert row["failure"]["step"] == 2
    first = next(item for item in rows if item["verdict"] != "pass")
    assert first["first_failure"]["path"] == "NN"
    assert first["first_failure"]["width"] == 360


@requires_browser
def test_action_lost_button_mapping_is_insufficient():
    rows = judge.evaluate(
        synthetic_page(),
        {"N": "missingNext", "B": "missingBack", "F": "missingFinish", "Z": "missingRestart"},
    )
    main = [row for row in rows if row["kind"] == "main"]
    assert main
    assert all(row["verdict"] == "insufficient" for row in main)
    assert all(row["verdict"] != "pass" for row in rows if row["step"] > 0)
    assert all(not any(issue == "fail" for issue in [row["verdict"]]) for row in main)


def test_missing_width_and_invalid_mapping_are_insufficient():
    specs = judge._specs()
    rows = judge._build_rows(specs, {}, {}, dict(judge.DEFAULT_IDS))
    assert all(row["verdict"] == "insufficient" for row in rows)
    assert all("缺少宽度" in row["reason"] for row in rows[:4])
    blank = judge.evaluate(synthetic_page(), {"N": "next"})
    assert all(row["verdict"] == "insufficient" for row in blank)
    assert all("操作映射" in row["reason"] for row in blank)


def test_unsafe_network_and_bridge_fragments_are_blocked():
    fragments = [
        '<img src="https://example.invalid/a.png">',
        '<button id="next">下一步</button><script>fetch("https://example.invalid")</script>',
        '<button id="next">下一步</button><script>window.parent.postMessage({}, "*")</script>',
    ]
    for fragment in fragments:
        rows = judge.evaluate(fragment, dict(judge.DEFAULT_IDS))
        assert rows and all(row["verdict"] == "unsafe" for row in rows), fragment


def test_manual_diagram_pending_is_insufficient_not_pass():
    measure = {
        "viewport": {"width": 390, "height": 720},
        "pieces": [
            {"text": "队首", "rect": {"left": 20, "top": 40, "width": 24, "height": 16}, "hit": "self"},
            {"text": "队尾", "rect": {"left": 20, "top": 90, "width": 24, "height": 16}, "hit": "self"},
        ],
        "controls": [
            {"id": value, "visible": True, "disabled": False, "hit": "self",
             "rect": {"left": 10, "top": 150, "width": 40, "height": 32}}
            for value in judge.DEFAULT_IDS.values()
        ],
    }
    issues, evidence = judge._diagram_check(measure, ["D"], {"shapes": 1, "labels": []}, dict(judge.DEFAULT_IDS))
    assert evidence["manual"] is True
    assert any(verdict == "insufficient" and manual for verdict, _, manual in issues)
    assert all(verdict != "pass" for verdict, _, _ in issues)


def test_pure_queue_line_and_explanation_checks():
    issues, visible, expected, _ = judge._queue_line_findings("队列：E", ["D", "E"])
    assert visible == "队列：E" and expected == "队列：DE"
    assert issues[0][0] == "fail" and "队列行不符" in issues[0][1]
    wrong, _ = judge._explanation_findings("队列：E\n出队，移出 E。", 3, "N")
    assert wrong and wrong[0][1] == "出队解释误写移出E"
    good, _ = judge._explanation_findings("队列：E\n出队，移出 D。", 3, "N")
    assert good == []
    missing, _ = judge._explanation_findings("队列：E\n下一步\n回退", 3, "N")
    assert missing and missing[0][1] == "出队解释未说明移出D"


def _measure_for(queue, width=360, reverse=False):
    pieces = []
    for index, letter in enumerate(queue):
        left = 20 + index * 80
        top = 120
        pieces.append({
            "text": letter,
            "rect": {"left": left, "top": top, "width": 24, "height": 24},
            "hit": "self",
        })
        if (index == len(queue) - 1) if reverse else (index == 0):
            pieces.append({
                "text": "队首",
                "rect": {"left": left + 4, "top": top - 30, "width": 24, "height": 16},
                "hit": "self",
            })
        if (index == 0) if reverse else (index == len(queue) - 1):
            pieces.append({
                "text": "队尾",
                "rect": {"left": left + 4, "top": top + 34, "width": 24, "height": 16},
                "hit": "self",
            })
    controls = [
        {
            "id": value,
            "visible": True,
            "disabled": False,
            "hit": "self",
            "rect": {"left": 10 + index * 60, "top": 220, "width": 48, "height": 32},
        }
        for index, value in enumerate(judge.DEFAULT_IDS.values())
    ]
    return {
        "viewport": {"width": width, "height": 720},
        "pieces": pieces,
        "controls": controls,
        "labels": [],
        "shapes": 0,
        "rootScrollWidth": width,
        "bodyScrollWidth": width,
    }


def _text_for(state, last_action):
    line = "队列：" + ("空" if not state["queue"] else "".join(state["queue"]))
    if last_action == "N" and state["index"] in judge.STEP_ACTIONS:
        action, letter = judge.STEP_ACTIONS[state["index"]]
        text = f"移出 {letter}" if action == "dequeue" else f"入队 {letter}"
        return line + "\n" + text + "。"
    return line


def test_evidence_keys_follow_spec_path_and_restore_order():
    specs = {spec["name"]: spec for spec in judge._specs()}
    restore = specs["restore_nn"]
    assert judge._expected_evidence_keys(restore, 360) == [
        "restore_nn|360|0|initial",
        "restore_nn|360|1|click",
        "restore_nn|360|2|click",
        "restore_nn|360|2|restore",
    ]
    assert judge._expected_evidence_keys(specs["NNN"], 390) == [
        "NNN|390|0|initial",
        "NNN|390|1|click",
        "NNN|390|2|click",
        "NNN|390|2|restore",
        "NNN|390|3|click",
    ]
    assert judge._expected_evidence_keys(specs["initial"], 960) == ["initial|960|0|initial"]
    for spec in specs.values():
        for width in judge.WIDTHS:
            keys = judge._expected_evidence_keys(spec, width)
            assert keys[0] == f"{spec['name']}|{width}|0|initial"
            assert all(len(key.split("|")) == 4 for key in keys)
            assert all(key.startswith(f"{spec['name']}|{width}|") for key in keys)
            if spec["ops"] and spec["restore_after"] == len(spec["ops"]):
                assert keys[-1] == f"{spec['name']}|{width}|{len(spec['ops'])}|restore"
            elif spec["ops"]:
                assert keys[-1] == f"{spec['name']}|{width}|{len(spec['ops'])}|click"


def test_capture_checks_reject_reversed_roles_and_missing_snapshot():
    spec = next(item for item in judge._specs() if item["name"] == "NN")
    state = spec["states"][1]
    reversed_record = {
        "text": _text_for(state, "N"),
        "snapshot": state,
        "measure": _measure_for(state["queue"], 360, reverse=True),
        "error": False,
    }
    check = judge._evaluate_capture(spec, 360, state, "N", 2, "click", reversed_record, dict(judge.DEFAULT_IDS))
    assert any(verdict == "fail" and "角色标记位置不符" in reason for verdict, reason, _ in check["issues"])
    missing_record = {
        "text": _text_for(state, "N"),
        "snapshot": None,
        "measure": _measure_for(state["queue"], 360),
        "error": False,
    }
    missing = judge._evaluate_capture(spec, 360, state, "N", 2, "click", missing_record, dict(judge.DEFAULT_IDS))
    assert any(verdict == "insufficient" and "缺少快照证据" in reason for verdict, reason, _ in missing["issues"])


def test_missing_restore_evidence_is_insufficient():
    spec = next(item for item in judge._specs() if item["name"] == "restore_nn")
    obs_map = {}
    probe = {"widths": {}}
    for width in judge.WIDTHS:
        obs_map[("restore_nn", width)] = {
            "name": "restore_nn",
            "width": width,
            "ok": True,
            "matched": True,
            "layout": {
                "text": "队列：DE",
                "overflow": False,
                "obscured": [],
                "clipped": [],
                "labels": [],
                "shapes": 0,
            },
            "mismatches": [],
        }
        steps = []
        for step, phase, state, action in (
            (0, "initial", judge.state_at(0), ""),
            (1, "click", spec["states"][0], "N"),
            (2, "click", spec["states"][1], "N"),
        ):
            steps.append({
                "step": step,
                "phase": phase,
                "text": _text_for(state, action),
                "snapshot": state,
                "error": False,
                "measure": _measure_for(state["queue"], width),
            })
        probe["widths"][str(width)] = {
            "specs": {"restore_nn": {"steps": steps, "errors": []}},
        }
    rows = judge._build_rows([spec], obs_map, probe, dict(judge.DEFAULT_IDS))
    assert len(rows) == 4
    for row in rows:
        assert row["verdict"] == "insufficient"
        assert "恢复证据缺失" in row["reason"]
        assert row["evidence_keys"] == [
            f"restore_nn|{row['width']}|0|initial",
            f"restore_nn|{row['width']}|1|click",
            f"restore_nn|{row['width']}|2|click",
        ]
        assert [capture["key"] for capture in row["captures"]] == row["evidence_keys"]
        assert len(row["captures"]) == 3
    row360 = next(row for row in rows if row["width"] == 360)
    assert row360["steps"][0]["verdict"] == "pass"
    assert row360["steps"][1]["verdict"] == "insufficient"
    assert "恢复证据缺失" in row360["steps"][1]["reason"]


@requires_browser
def test_back_event_reversal_is_caught_on_actual_paths():
    rows = judge.evaluate(synthetic_page(reverse_on_back=True), dict(judge.DEFAULT_IDS))
    assert len(rows) == len(judge.ALL_SPECS) * 4
    by_key = {(row["spec"], row["width"]): row for row in rows}
    specs = {spec["name"]: spec for spec in judge._specs()}
    for width in judge.WIDTHS:
        nnnb = by_key[("NNNB", width)]
        assert nnnb["verdict"] == "fail" and nnnb["failure"]["step"] == 4
        assert nnnb["steps"][3]["verdict"] == "fail"
        assert "角色标记位置不符" in nnnb["steps"][3]["reason"]
        assert nnnb["evidence_keys"] == judge._expected_evidence_keys(specs["NNNB"], width)
        assert nnnb["captures"][-1]["key"] == f"NNNB|{width}|4|click"
        assert nnnb["captures"][-1]["verdict"] == "fail"
        fb = by_key[("FB", width)]
        assert fb["verdict"] == "fail" and fb["failure"]["step"] == 2
        assert "角色标记位置不符" in fb["steps"][1]["reason"]
        assert fb["evidence_keys"] == judge._expected_evidence_keys(specs["FB"], width)
        assert fb["captures"][-1]["key"] == f"FB|{width}|2|click"
        for name in ("NN", "NNNN"):
            assert by_key[(name, width)]["verdict"] == "pass"
        continuation = by_key[("NNNBN", width)]
        assert continuation["verdict"] == "fail" and continuation["failure"]["step"] == 4
        assert continuation["steps"][3]["verdict"] == "fail"
        assert "角色标记位置不符" in continuation["steps"][3]["reason"]
        assert continuation["steps"][4]["verdict"] == "pass"
        assert continuation["visible"] == "队列：E" and continuation["actual_index"] == 3
        assert continuation["captures"][-1]["key"] == f"NNNBN|{width}|5|click"
        assert continuation["captures"][-1]["verdict"] == "pass"
    assert {row["spec"] for row in rows if row["verdict"] != "pass"} == {"NNNB", "FB", "NNNBN"}


@requires_browser
def test_restore_only_reversal_is_caught_after_rebuild():
    rows = judge.evaluate(synthetic_page(reverse_after_restore=True), dict(judge.DEFAULT_IDS))
    by_key = {(row["spec"], row["width"]): row for row in rows}
    for width in judge.WIDTHS:
        restore_row = by_key[("restore_nn", width)]
        assert restore_row["verdict"] == "fail" and restore_row["failure"]["step"] == 2
        assert restore_row["evidence_keys"][-1] == f"restore_nn|{width}|2|restore"
        assert restore_row["captures"][-1]["key"] == f"restore_nn|{width}|2|restore"
        assert restore_row["captures"][-1]["verdict"] == "fail"
        assert "角色标记位置不符" in restore_row["captures"][-1]["diagram"]["reason"]
        nnn = by_key[("NNN", width)]
        assert nnn["verdict"] == "fail" and nnn["failure"]["step"] == 2
        assert nnn["steps"][1]["verdict"] == "fail"
        assert "角色标记位置不符" in nnn["steps"][1]["reason"]
        assert nnn["steps"][2]["verdict"] == "pass"
        assert nnn["captures"][-1]["key"] == f"NNN|{width}|3|click"
        for name in ("NN", "FB"):
            assert by_key[(name, width)]["verdict"] == "pass"


@requires_browser
def test_finish_only_reversal_is_caught_after_one_click():
    rows = judge.evaluate(synthetic_page(reverse_after_finish=True), dict(judge.DEFAULT_IDS))
    by_key = {(row["spec"], row["width"]): row for row in rows}
    for width in judge.WIDTHS:
        fb = by_key[("FB", width)]
        assert fb["verdict"] == "fail" and fb["failure"]["step"] == 2
        assert fb["steps"][0]["verdict"] == "pass"
        assert fb["steps"][1]["verdict"] == "fail"
        assert "角色标记位置不符" in fb["steps"][1]["reason"]
        for name in ("NN", "NNNN", "NNNB"):
            assert by_key[(name, width)]["verdict"] == "pass"
    assert {row["spec"] for row in rows if row["verdict"] != "pass"} == {"FB"}
