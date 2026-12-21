"""验证合成业务试测必须使用真实末步，不能以预期代替观测。"""
import json

import pytest

from tools.visual_worker_probe import observed_snapshot, queue_case


def evidence():
    rows = [dict(width=w, ok=True, matched=True) for w in (960, 360, 390, 768)]
    rows[0]["trace"] = [dict(index=5, snapshot=json.dumps({"queue": [28], "extra": 91}))]
    return rows


def test_preserves_full_browser_state():
    assert observed_snapshot(evidence()) == {"queue": [28], "extra": 91}
    assert queue_case()["steps"][-1]["selector"] == "#dequeue"


@pytest.mark.parametrize("fault", ["width", "failed", "mismatch", "missing", "early", "wrong", "truncated"])
def test_rejects_incomplete_browser_state(fault):
    rows = evidence()
    end = rows[0]["trace"][-1]
    if fault == "width":
        rows.pop()
    elif fault == "failed":
        rows[1]["ok"] = False
    elif fault == "mismatch":
        rows[-1]["matched"] = False
    elif fault == "missing":
        rows[0]["trace"] = []
    elif fault == "early":
        end["index"] = 4
    elif fault == "wrong":
        end["snapshot"] = json.dumps({"queue": [8]})
    else:
        end["snapshot"] = '{"queue": [28],'
    with pytest.raises(ValueError):
        observed_snapshot(rows)
