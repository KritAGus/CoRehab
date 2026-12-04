"""Code check on AI weekly drafts, on the made-up weeks from llm_scenarios.py (no API calls)."""
import datetime as dt
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import llm_scenarios as ls  # noqa: E402
import rehab_node as rn  # noqa: E402


def week(tmp_path, name):
    con = rn.connect(str(tmp_path / "w.db"))
    monday = dt.date(2026, 11, 16)
    rn.add_patient(con, "w", "Walter Miller", "2026-10-20", "right", goal="walk")
    rn.set_plan(con, "w", [{"exercise_id": e, "exercise_name": rn.EXERCISES[e], "sets": s, "reps": r} for e, s, r in ls.PLAN],
                approved_by="PT", start_date="2026-11-09")
    ls.play_week(con, "w", monday, ls.SCENARIOS[name], random.Random(7))
    summary = rn.weekly_summary(con, "w", "2026-11-22")
    return summary, rn.goal_draft(summary)


def ai(summary, action="progress", extra_reps=2, extra_sets=0):
    items = []
    for e in summary["exercises"]:
        s, r = (int(x) for x in e["planned"].split(" x "))
        items.append({"exercise_id": e["exercise_id"], "action": action, "before": e["planned"], "sets": s + extra_sets, "reps": r + extra_reps, "reason": "x"})
    return {"direction": "harder", "explanation": "AI", "items": items, "note_for_pt": "AI note"}


def test_summary_has_patient_notes_and_camera_form(tmp_path):
    s, _ = week(tmp_path, "weak_exercise")
    assert [n["text"] for n in s["patient_notes"]] == ["Knee bends: had to hold the chair with both hands", "Leaned forward to get the bend"]
    knee = next(e for e in s["exercises"] if e["exercise_id"] == "standing_knee_bend")
    assert knee["form_avg"] < 0.6 and knee["error_counts"]


def test_good_ai_draft_is_used_as_is(tmp_path):
    s, rules = week(tmp_path, "good_week")
    out = rn.validate_draft(ai(s), s, rules)
    assert out["source"] == "llm" and not out["corrections"] and all(i["action"] == "progress" for i in out["items"])


def test_unsafe_items_are_held_not_progressed(tmp_path):
    for name in ("weak_exercise", "flare", "missed_days"):
        d = tmp_path / name
        d.mkdir()
        s, rules = week(d, name)
        out = rn.validate_draft(ai(s), s, rules)
        assert out["source"] == "llm" and out["corrections"], name
        if name == "weak_exercise":
            knee = next(i for i in out["items"] if i["exercise_id"] == "standing_knee_bend")
            assert knee["action"] == "hold" and (knee["sets"], knee["reps"]) == (3, 10)
        else:
            assert all(i["action"] != "progress" for i in out["items"]), name
        assert "Code check changed the AI draft" in out["note_for_pt"]


def test_big_jumps_are_capped(tmp_path):
    s, rules = week(tmp_path, "good_week")
    out = rn.validate_draft(ai(s, extra_reps=3, extra_sets=2), s, rules)   # 3 x 10 -> 5 x 13: too big a jump
    assert out["source"] == "llm"
    assert all(i["sets"] == int(i["before"].split(" x ")[0]) + 1 for i in out["items"])
    assert any("step limited" in c for c in out["corrections"])


def test_malformed_ai_draft_falls_back_to_rules(tmp_path):
    s, rules = week(tmp_path, "good_week")
    bad = ai(s); bad["items"][0]["exercise_id"] = "moonwalk"
    assert rn.validate_draft(bad, s, rules) is rules
