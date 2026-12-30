"""R1-J 原题冻结测试：先手算 FIFO，不接触候选、V 源码、回执或历史答案。"""
import json

import r1_judge as judge


def synthetic_page(
    *,
    ids=None,
    layout="column",
    reverse_roles=False,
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
  document.getElementById(cfg.ids.B).addEventListener('click',()=>update(Math.max(0,cursor-1)));
  document.getElementById(cfg.ids.F).addEventListener('click',()=>update(5));
  document.getElementById(cfg.ids.Z).addEventListener('click',()=>update(0));
  LearningUI.on('restore',snap=>{{ cursor=Number(snap.index)||0; render(); report(); }});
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


def test_synthetic_correct_page_passes_all_rows():
    rows = judge.evaluate(synthetic_page(), dict(judge.DEFAULT_IDS))
    assert len(rows) == len(judge.ALL_SPECS) * 4
    main = [row for row in rows if row["kind"] == "main"]
    assert len(main) == 36
    assert len({(row["path"], row["width"]) for row in main}) == 36
    bad = [row for row in rows if row["verdict"] != "pass"]
    assert not bad, [(row["path"], row["width"], row["step"], row["verdict"], row["reason"]) for row in bad[:5]]
    assert all(row["visible"] == ("队列：" + ("空" if not row["queue"] else "".join(row["queue"]))) for row in rows)


def test_synthetic_custom_ids_and_inline_layout_pass():
    ids = {"N": "stepBtn", "B": "undoBtn", "F": "finishBtn", "Z": "restartBtn"}
    rows = judge.evaluate(synthetic_page(ids=ids, layout="inline"), ids)
    bad = [row for row in rows if row["verdict"] != "pass"]
    assert not bad, [(row["path"], row["width"], row["verdict"], row["reason"]) for row in bad[:5]]
    assert all(row["diagram"]["verdict"] == "pass" for row in rows)
    assert all(row["diagram"]["cells"] for row in rows if row["queue"])


def test_synthetic_controls_declaration_page_passes():
    rows = judge.evaluate(synthetic_controls_page(), dict(judge.DEFAULT_IDS))
    bad = [row for row in rows if row["verdict"] != "pass"]
    assert not bad, [(row["path"], row["width"], row["verdict"], row["reason"]) for row in bad[:5]]
    assert len([row for row in rows if row["kind"] == "main"]) == 36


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
