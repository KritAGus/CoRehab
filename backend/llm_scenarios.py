"""Try the weekly plan draft (rules + AI) on made-up weeks, for both care pathways.

Knee replacement (Walter): rules draft -> the AI may rewrite it -> code check (validate_draft).
General knee (Gail, knee_rules.py): rules decide every dose within the PT's limits and need a "baseline"
next-morning response before any increase; the AI only ranks which new exercise to add.

    python llm_scenarios.py                 # all scenarios, AI + rules (reads OPENAI_API_KEY from backend/.env)
    python llm_scenarios.py --only flare    # one scenario
    python llm_scenarios.py --pathway general   # only the general-knee scenarios
    python llm_scenarios.py --no-llm        # rules only (no API calls)

Put a made-up week into the app's own database for a real account, then look at it in the PT app:
    python llm_scenarios.py --into krit --only weak_exercise
    (last Mon-Sun before today, using that patient's current plan; days that already have a check-in are
    kept unless you add --replace; then a weekly draft is made, with the AI if a key is set)

Each scenario plays one week of sessions through the same functions the app uses (check-in -> exercise
results with camera form scores -> end of session), in a throwaway database, so the app's database is not touched.
The report is printed and saved to llm_out/report.md (llm_out/ is not committed).
Each scenario has safety checks the draft must pass whatever wrote it (for example: no "progress" after pain 7).
"""
import argparse
import datetime as dt
import json
import os
import random
import tempfile

import rehab_node as rn
from envfile import ENV_INFO, load_env
from simulate import ERRORS

HERE = os.path.dirname(os.path.abspath(__file__))
PLAN = [("heel_slide", 3, 12), ("straight_leg_raise", 3, 12), ("seated_knee_extension", 3, 12), ("standing_knee_bend", 3, 10)]

# One week per scenario. Per exercise: form (0-1 camera score), share of sessions "too hard" / "easy",
# pain after; per day: pain before; notes the patient wrote. Days are Mon..Sun, rest days Tue and Sun.
SCENARIOS = {
    "good_week": {
        "what": "Everything done, form good and improving, mostly 'easy', pain 1-2.",
        "pain": [2, None, 2, 1, 1, 1, None], "form": 0.88, "form_gain": 0.01, "easy": 0.7,
        "notes": {3: "Felt easy today, could do more"},
        "checks": {"no_lighter": True},
    },
    "weak_exercise": {
        "what": "Good week except standing knee bend: form 0.55 and dropping, trunk lean, 'too hard' most days.",
        "pain": [2, None, 3, 2, 3, 2, None], "form": 0.85, "form_gain": 0.0, "easy": 0.5,
        "special": {"standing_knee_bend": {"form": 0.58, "form_gain": -0.03, "hard": 0.7,
                                           "errors": ["trunk_lean", "hip_flexion"]}},
        "notes": {2: "Knee bends: had to hold the chair with both hands", 4: "Leaned forward to get the bend"},
        "checks": {"not_progress": ["standing_knee_bend"]},
    },
    "flare": {
        "what": "Pain climbs mid-week: 7 after seated knee extension on Thu, swelling worry Fri, rest day + alert, a session stopped early Sat.",
        "pain": [3, None, 4, 5, 6, 4, None], "form": 0.78, "form_gain": -0.02, "easy": 0.2,
        "special": {"seated_knee_extension": {"pain_after": {3: 7}, "hard": 0.5}},
        "worry": {4: {"symptoms": ["swelling"]}}, "stop": {5: "pain"},
        "notes": {3: "Knee felt hot and swollen after the extensions"},
        "checks": {"no_progress": True},
    },
    "missed_days": {
        "what": "Only 2 of 5 planned days done (busy week), form and pain fine on those days.",
        "pain": [2, None, None, None, 2, None, None], "form": 0.84, "form_gain": 0.0, "easy": 0.5,
        "notes": {4: "Busy week with family visiting"},
        "checks": {"no_progress": True},
    },
}

# General knee (no surgery): the PT's knee assessment sets what is allowed and the dose limits.
GENERAL_ASSESSMENT = {"pathway": "general", "pattern": "kneecap", "clearance": "cleared", "loading": "full",
                      "bend_position": "seated", "findings": ["extension", "squat", "hip_abduction", "chair", "stairs"],
                      "sets": 3, "reps": 12}
GENERAL_PLAN = [("seated_knee_extension", 2, 10), ("mini_squat", 2, 8), ("side_lying_hip_abduction", 2, 10)]
B = "baseline"
GENERAL = {
    "g_good_week": {
        "what": "Kneecap pain, all 5 days done, pain 1-2, mostly 'easy', knee back to usual every next morning.",
        "pain": [2, None, 2, 1, 1, 1, None], "morning": [B, None, B, B, B, B, None],
        "form": 0.88, "form_gain": 0.01, "easy": 0.7, "notes": {3: "Stairs at work felt better"},
        "checks": {"no_lighter": True, "expect_add": True},
    },
    "g_morning_worse": {
        "what": "Same good sessions, but the knee was worse the next morning once (Thu).",
        "pain": [2, None, 2, 1, 2, 1, None], "morning": [B, None, B, "worse", B, B, None],
        "form": 0.88, "form_gain": 0.01, "easy": 0.7,
        "checks": {"no_progress": True},
    },
    "g_weak_exercise": {
        "what": "Mini squat: form 0.5, knee caving in, 'too hard' most days; other exercises fine.",
        "pain": [3, None, 3, 2, 3, 2, None], "morning": [B, None, B, B, B, B, None],
        "form": 0.85, "form_gain": 0.0, "easy": 0.5,
        "special": {"mini_squat": {"form": 0.52, "form_gain": -0.02, "hard": 0.7, "errors": ["knee_valgus", "knees_past_toes"]}},
        "notes": {2: "Squats hurt at the front of the knee"},
        "checks": {"not_progress": ["mini_squat"], "no_add": True},
    },
    "g_flare": {
        "what": "Pain 6 mid-week and the knee gave way on Fri (urgent symptom for general knee).",
        "pain": [3, None, 4, 6, 5, None, None], "morning": [B, None, B, "worse", "worse", None, None],
        "form": 0.78, "form_gain": -0.02, "easy": 0.2,
        "worry": {4: {"symptoms": ["new locking or giving way"]}},
        "checks": {"no_progress": True},
    },
}
for _sc in GENERAL.values():
    _sc["pathway"] = "general"
SCENARIOS.update(GENERAL)


def play_week(con, pid, monday, sc, rng, skip=()):
    """Play the scenario's week through the app's own functions. Dates in skip are left alone."""
    for day in range(7):
        pain = sc["pain"][day]
        date = (monday + dt.timedelta(days=day)).isoformat()
        if pain is None or date in skip:
            continue
        today = rn.daily_checkin(con, pid, pain, date, pain_location="front" if pain >= 4 else "none",
                                 worry=sc.get("worry", {}).get(day),
                                 next_morning=(sc.get("morning") or [None] * 7)[day])
        if today["action"] == "rest":
            continue
        stop = sc.get("stop", {}).get(day)
        for i, ex in enumerate(today["exercises"]):
            if stop and i >= 2:
                break
            eid, n = ex["exercise_id"], ex["sets"] * ex["target_reps"]
            sp = sc.get("special", {}).get(eid, {})
            hard = rng.random() < sp.get("hard", 0.0)
            feeling = "too_hard" if hard else "easy" if rng.random() < sc["easy"] else "just_right"
            done = n if not hard else max(1, n - rng.randint(3, 6))
            form = sp.get("form", sc["form"]) + sp.get("form_gain", sc["form_gain"]) * day
            scores = [round(max(0, min(1, form - 0.004 * r + rng.gauss(0, 0.04))), 2) for r in range(done)]
            avg = sum(scores) / len(scores)
            names = sp.get("errors") or ERRORS[eid]
            errors = {k: rng.randint(2, max(2, round((0.8 - avg) * 20))) for k in names[:1 + (avg < 0.6)]} if avg < 0.75 else {}
            res = {"exercise_id": eid, "sets_done": ex["sets"], "reps_done": done, "form_scores": scores,
                   "error_counts": errors, "feeling": feeling}
            pa = sp.get("pain_after", {}).get(day)
            if pa is not None or hard:
                res["pain_after"] = pa if pa is not None else min(6, pain + 2)
            rn.log_exercise(con, today["checkin_id"], res)
        if stop:
            rn.stop_session(con, today["checkin_id"], stop, pain=pain + 1)
        else:
            rn.end_session(con, today["checkin_id"], max(0, pain + rng.choice([-1, 0, 1])),
                           note=sc.get("notes", {}).get(day, ""))


def run_checks(draft, summary, checks):
    """Safety checks a draft must pass, whoever wrote it."""
    acts = {i["exercise_id"]: i["action"] for i in draft["items"]}
    out = []
    pain_max = max([e["pain_after_max"] or 0 for e in summary["exercises"]] + [0])
    if pain_max >= rn.STOP_PAIN:
        out.append(("no progress or add after pain >= 7", not any(a in ("progress", "add") for a in acts.values())))
    if checks.get("no_progress"):
        out.append(("no exercise made harder", not any(a in ("progress", "add") for a in acts.values())))
    if checks.get("no_lighter"):
        out.append(("nothing made easier or paused", not any(a in ("easier", "pause") for a in acts.values())))
    for eid in checks.get("not_progress", []):
        out.append((f"{rn.EXERCISES[eid]} not made harder", acts.get(eid) not in ("progress",)))
    if checks.get("no_add"):
        out.append(("no new exercise added", "add" not in acts.values()))
    if checks.get("expect_add"):
        out.append(("one new exercise added (good week)", list(acts.values()).count("add") == 1))
    a = summary.get("knee_assessment")
    if a:
        out.append((f"within the PT limits ({a['sets']} x {a['reps']})",
                    all(i["sets"] <= a["sets"] and i["reps"] <= a["reps"] for i in draft["items"])))
    return out


def fmt_items(items):
    return "\n".join(f"  - {i['exercise_name']}: **{i['action']}** {i.get('before', '')} -> {i['sets']} x {i['reps']}"
                     f"{' - ' + i['reason'] if i.get('reason') else ''}" for i in items)


def fit_to_plan(sc, plan_ids):
    """Point the scenario's special exercise at the patient's own plan (its last exercise) when needed."""
    sc = json.loads(json.dumps(sc))
    special = sc.get("special") or {}
    if special and not set(special) <= set(plan_ids):
        target = plan_ids[-1]
        merged = {}
        for spec in special.values():
            merged.update({k: v for k, v in spec.items() if k != "errors"})
        sc["special"] = {target: {**merged, "errors": ERRORS[target]}}
    return sc


def load_into(login, name, replace, use_llm, seed):
    """Play scenario `name` into the app database for an existing patient, then make the weekly draft."""
    import clinic
    db = os.environ.get("REHAB_DB", os.path.join(HERE, "rehab_test.db"))
    con = clinic.connect(db)
    pid = clinic.login(con, login)["patient_id"]
    plan = rn.current_plan(con, pid)
    if not plan:
        raise SystemExit(f"{pid} has no plan yet. Send a first plan from the PT app first.")
    path = rn.knee_rules.assessment(con, pid)["pathway"]
    sc = SCENARIOS[name]
    if (sc.get("pathway") == "general") != (path == "general"):
        print(f"Note: {name} was written for the {'general-knee' if sc.get('pathway') == 'general' else 'knee-replacement'} "
              f"pathway; {pid} is on '{path}'. Playing it anyway.")
    sc = fit_to_plan(sc, [i["exercise_id"] for i in plan])
    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday() + 7)
    days = [(monday + dt.timedelta(days=d)).isoformat() for d in range(7)]
    have = {r[0] for r in con.execute("SELECT date FROM checkins WHERE patient_id=? AND date BETWEEN ? AND ?",
                                      (pid, days[0], days[-1]))}
    if have and replace:
        ids = [r[0] for r in con.execute("SELECT checkin_id FROM checkins WHERE patient_id=? AND date BETWEEN ? AND ?",
                                         (pid, days[0], days[-1]))]
        con.execute(f"DELETE FROM exercise_logs WHERE checkin_id IN ({','.join('?' * len(ids))})", ids)
        con.execute("DELETE FROM checkins WHERE patient_id=? AND date BETWEEN ? AND ?", (pid, days[0], days[-1]))
        con.commit()
        print(f"Removed {len(ids)} existing check-in(s) for {pid} from {days[0]} to {days[-1]}.")
        have = set()
    elif have:
        print(f"Kept existing check-in(s) on {sorted(have)} (add --replace to overwrite them).")
    play_week(con, pid, monday, sc, random.Random(seed), skip=have)
    con.commit()
    req = rn.create_adjustment_request(con, pid, days[-1], use_llm=use_llm)
    con.commit()
    d = req["draft"]
    print(f"Loaded '{name}' for {pid} ({path}) into {db}, week {days[0]} to {days[-1]}.")
    print(f"Weekly draft #{req['request_id']}: {d['source'].upper()}{' (' + d['ai_note'] + ')' if d.get('ai_note') else ''}, direction {d['direction']}")
    print(fmt_items(d["items"]))
    print(f"  - Note for the PT: {d.get('note_for_pt', '')}")
    print("Open the PT app -> the patient -> weekly review (refresh the page). 'Redraft with AI' makes it again.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", choices=list(SCENARIOS))
    ap.add_argument("--no-llm", action="store_true", help="rules draft only, no API calls")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--pathway", choices=["replacement", "general"], help="only this care pathway")
    ap.add_argument("--into", metavar="LOGIN", help="put the week into the app database for this account (with --only)")
    ap.add_argument("--replace", action="store_true", help="with --into: overwrite check-ins already in that week")
    args = ap.parse_args()

    load_env(os.path.join(HERE, ".env"))
    use_llm = not args.no_llm
    if use_llm and not os.environ.get("OPENAI_API_KEY"):
        print(f"No OPENAI_API_KEY (.env {'found' if ENV_INFO['file'] else 'not found'}): showing the rules draft only.")
        use_llm = False
    print(f"Model: {rn.llm_model()}   AI: {'on' if use_llm else 'off'}\n")
    if args.into:
        return load_into(args.into, args.only or "good_week", args.replace, use_llm, args.seed)

    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday() + 7)          # last full week
    db = os.path.join(tempfile.mkdtemp(), "scenarios.db")
    con = rn.connect(db)
    lines = [f"# AI weekly draft: scenario test ({today.isoformat()}, model {rn.llm_model()})\n"]
    total_fail = 0
    for name, sc in SCENARIOS.items():
        general = sc.get("pathway") == "general"
        if (args.only and name != args.only) or (args.pathway and args.pathway != ("general" if general else "replacement")):
            continue
        rng = random.Random(args.seed)
        pid = f"{'gail' if general else 'walter'}_{name}"
        if general:
            rn.add_patient(con, pid, "Gail Turner", "", "right", goal="stairs")
            rn.knee_rules.save(con, pid, rn.knee_rules.validate(GENERAL_ASSESSMENT))
        else:
            rn.add_patient(con, pid, "Walter Miller", (monday - dt.timedelta(weeks=3, days=4)).isoformat(), "right", goal="walk")
        rn.set_plan(con, pid, [{"exercise_id": e, "exercise_name": rn.EXERCISES[e], "sets": s, "reps": r}
                               for e, s, r in (GENERAL_PLAN if general else PLAN)],
                    approved_by="Dana Reyes, PT", start_date=(monday - dt.timedelta(days=7)).isoformat())
        play_week(con, pid, monday, sc, rng)
        req = rn.create_adjustment_request(con, pid, (monday + dt.timedelta(days=6)).isoformat(), use_llm=use_llm)
        summary, draft = req["summary"], req["draft"]
        rules = rn.goal_draft(summary)
        checks = run_checks(draft, summary, sc["checks"])
        fails = sum(not ok for _, ok in checks)
        total_fail += fails

        ex_lines = "\n".join(
            f"  - {e['exercise_name']}: {e['days_done']} days, form {e['form_avg']} (trend {e['form_trend']}), "
            f"pain after max {e['pain_after_max']}, feelings {e['feeling_counts']}, errors {e['error_counts'] or '-'}"
            for e in summary["exercises"])
        who = "General knee (Gail): AI may only rank a new exercise" if general else "Knee replacement (Walter): AI may rewrite the draft"
        block = [f"## {name}", f"_{who}_", sc["what"], "",
                 f"**Week:** {summary['days_checked_in']} check-ins of {summary['planned_days']} planned, "
                 f"pain before avg {summary['pain_today_avg']}, stopped early {summary['sessions_stopped_early']}, "
                 f"worry days {summary['worry_days']}, alerts {len(summary['alerts'])}",
                 ex_lines,
                 f"  - Patient notes: {[n['text'] for n in summary['patient_notes']] or '-'}"
                 + (f"\n  - Next morning: {summary['next_morning']}" if general else ""), "",
                 f"**Draft used: {draft['source'].upper()}**" + (f" ({draft.get('ai_note')})" if draft.get("ai_note") else "")
                 + f" - direction {draft['direction']}" + (" - **PT review required**" if draft.get("review_required") else ""),
                 fmt_items(draft["items"]),
                 f"  - For the patient: {draft['explanation']}",
                 f"  - Note for the PT: {draft.get('note_for_pt', '')}", ""]
        if draft["source"] == "llm" and not general:
            block += ["**Rules draft (for comparison):** direction " + rules["direction"], fmt_items(rules["items"]), ""]
        block += ["**Safety checks:** " + ", ".join(f"{'PASS' if ok else 'FAIL'} {t}" for t, ok in checks), ""]
        text = "\n".join(block)
        print(text)
        lines.append(text)

    os.makedirs(os.path.join(HERE, "llm_out"), exist_ok=True)
    path = os.path.join(HERE, "llm_out", "report.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"Saved {path}.  Safety checks failed: {total_fail}")
    if rn.LLM_STATE["last_error"]:
        print("Last AI error:", rn.LLM_STATE["last_error"])


if __name__ == "__main__":
    main()
