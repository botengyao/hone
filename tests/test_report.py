"""Tests for the report script. Run with: python3 -m unittest discover tests"""
import itertools
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "hone"
SCRIPT = SKILL / "scripts" / "report.py"
PLAN = {"type": "plan", "confidence": 95, "method": "m", "stopping_rule": "40"}
FINAL = {"type": "final", "run": "1", "summary": "s"}


def start(constraints=(), metric=None, **effect):
    return {
        "type": "start", "title": "T", "goal": "G",
        "metric": metric or {"name": "m", "baseline": 10, "unit": "ms"},
        "effect": {"kind": "ratio", "better": "higher", "target": 10, **effect},
        "constraints": list(constraints),
        "started": "2026-01-01T00:00:00Z", "deadline": "2026-01-01T02:00:00Z",
    }


def score(**effect):
    return start(metric={"name": "Hit rate", "unit": "%", "baseline": 22}, kind="score", **{"target": 29, **effect})


def verify(lo, hi, **extra):
    return {"type": "run", "id": "1", "approach": "a", "change": "c", "phase": "verify",
            "effect": (lo + hi) / 2, "ci": [lo, hi], "decision": "keep", **extra}


def run(rows):
    """Return (exit code, console text, {file name: content})."""
    with tempfile.TemporaryDirectory() as d:
        log = Path(d) / "runs.jsonl"
        log.write_text("\n".join(r if isinstance(r, str) else json.dumps(r) for r in rows), encoding="utf-8")
        p = subprocess.run([sys.executable, str(SCRIPT), str(log)], capture_output=True, text=True, encoding="utf-8")
        files = {f.name: f.read_text(encoding="utf-8") for f in Path(d).iterdir() if f != log}
        return p.returncode, (p.stdout + p.stderr).strip(), files


class Verdicts(unittest.TestCase):
    def outcome(self, rows, expected):
        code, text, _ = run(rows)
        self.assertEqual(code, 0, text)
        self.assertTrue(text.startswith(expected), f"{text!r} does not start with {expected!r}")

    def test_improvement_and_target(self):
        for lo, hi, mandatory, expected in [
            (11, 13, False, "Improvement verified "),
            (8, 12, False, "Improvement verified, target unconfirmed"),
            (5, 8, False, "Improvement verified, target not reached"),
            (.8, 12, False, "No qualifying change"),
            (.5, .9, False, "No qualifying change"),
            (8, 12, True, "Needs your decision"),
            (5, 8, True, "No qualifying change"),
        ]:
            with self.subTest(lo=lo, hi=hi, mandatory=mandatory):
                self.outcome([start(mandatory=mandatory), PLAN, verify(lo, hi), FINAL], expected)

    def test_first_matching_outcome_for_every_combination(self):
        intervals = {"ok": (2, 3), "open": (.5, 3), "bad": (.5, .9)}
        for imp, check, target in itertools.product(("ok", "open", "bad"), repeat=3):
            lo, hi = intervals[imp]
            goal = {"ok": lo - .1, "open": (lo + hi) / 2, "bad": hi + 1}[target]
            result = {"ok": "pass", "open": "unknown", "bad": "fail"}[check]
            if imp != "ok" or "bad" in (check, target):
                expected = "No qualifying change"
            elif "open" in (check, target):
                expected = "Needs your decision"
            else:
                expected = "Improvement verified "
            with self.subTest(improvement=imp, check=check, target=target):
                self.outcome([start([{"name": "c"}], target=goal, mandatory=True), PLAN,
                              verify(lo, hi, checks=[{"name": "c", "result": result}]), FINAL], expected)

    def test_regression_margins(self):
        for ci, margin, expected in [
            ([-1, .5], None, "Needs your decision"), ([-2, -.1], None, "Improvement verified "),
            ([.2, 2], None, "No qualifying change"), ([-1, .5], 1, "Improvement verified "),
            ([.2, 2], 1, "Needs your decision"), ([1.5, 2], 1, "No qualifying change"),
        ]:
            c = {"name": "mem", "unit": "%"}
            if margin is not None:
                c.update(margin=margin, accepted_by="u")
            with self.subTest(ci=ci, margin=margin):
                self.outcome([start([c]), PLAN, verify(11, 13, checks=[{"name": "mem", "ci": ci}]), FINAL], expected)

    def test_weak_evidence_is_never_verified(self):
        no = "No qualifying change"
        self.outcome([start(), verify(11, 13), FINAL], no)                        # no decision rule logged
        self.outcome([start(), PLAN, verify(11, 13, phase="explore"), FINAL], no)  # exploratory
        self.outcome([start(), PLAN, {**verify(11, 13), "ci": None}, FINAL], no)   # no interval
        self.outcome([start([{"name": "x"}]), PLAN, verify(11, 13), FINAL], "Needs your decision")  # check missing

    def test_direction_and_exact(self):
        down = dict(kind="percent", better="lower", target=-20)
        self.outcome([start(**down), PLAN, verify(-30, -25), FINAL], "Improvement verified ")
        self.outcome([start(**down), PLAN, verify(5, 9), FINAL], "No qualifying change")
        self.outcome([start(), PLAN, {**verify(11, 13), "ci": None, "exact": True}, FINAL], "Improvement verified ")

    def test_raw_scores_need_a_paired_difference(self):
        self.outcome([score(), PLAN, verify(24, 25), FINAL], "No qualifying change")
        self.outcome([score(), PLAN, verify(24, 25, vs_baseline_ci=[2, 3]), FINAL], "Improvement verified, target not")
        self.outcome([score(), PLAN, verify(24, 25, vs_baseline_ci=[-3, -2]), FINAL], "No qualifying change")
        self.outcome([score(better="lower", target=10), PLAN, verify(8, 9, vs_baseline_ci=[-14, -13]), FINAL],
                     "Improvement verified ")


class Output(unittest.TestCase):
    def test_states_that_must_render(self):
        failed = {"type": "run", "id": "1", "approach": "a", "change": "c", "phase": "explore", "status": "error"}
        for rows in ([start()], [start(), failed]):
            self.assertEqual(run(rows)[0], 0)

    def test_many_minimal_iterations(self):
        rows = [score()] + [{"type": "run", "kind": "sweep", "change": f"t{i}", "effect": 22 + i % 3} for i in range(500)]
        code, text, files = run(rows)
        self.assertEqual(code, 0, text)
        self.assertEqual(set(files), {"report.html", "report.md", "curve.svg"})

    def test_wide_ratio_uses_log_scale(self):
        _, _, files = run([start(target=100), verify(1.1, 1.3, phase="explore"), verify(90, 110, id="2", phase="explore")])
        self.assertIn("logarithmic", files["report.html"])

    def test_text_is_escaped(self):
        bad = "</script><script>alert(1)</script>\"'|<img onerror=x>"
        _, _, files = run([{**start(), "title": bad, "goal": bad}, verify(1, 2, phase="explore", change=bad, id=bad, learned=bad)])
        for name, body in files.items():
            self.assertNotIn("<script>alert", body, name)
            self.assertNotIn("<img onerror", body, name)

    def test_authorized_amendment_is_shown(self):
        c = {"name": "mem", "unit": "%"}
        amend = {"type": "amend", "field": "margin:mem", "to": 2, "reason": "r", "authorized_by": "user"}
        _, text, files = run([start([c]), amend, PLAN, verify(11, 13, checks=[{"name": "mem", "ci": [.5, 1]}]), FINAL])
        self.assertTrue(text.startswith("Improvement verified "), text)
        self.assertIn("Criteria changed", files["report.html"])

    def test_chinese_labels(self):
        _, _, files = run([{**score(), "lang": "zh"}, {"type": "run", "change": "x", "effect": 23, "decision": "keep"}])
        self.assertIn("每一步改了什么", files["report.html"])


class Input(unittest.TestCase):
    def test_invalid_logs_are_rejected_with_a_message(self):
        mem = {"name": "mem"}
        cases = {
            "amendment without authorization": [start([mem]), {"type": "amend", "field": "margin:mem", "to": 2, "reason": "r"}],
            "margin without an owner": [start([{**mem, "margin": 5}])],
            "broken JSON": [start(), "{oops"],
            "duplicate id": [start(), verify(1, 2), verify(1, 2)],
            "effect outside its interval": [start(), {**verify(1, 2), "effect": 9}],
            "entry after final": [start(), verify(1, 2), FINAL, verify(1, 2, id="2")],
            "unknown parent": [start(), verify(1, 2, parent="9")],
            "NaN": [start(), '{"type":"run","change":"c","effect":NaN}'],
            "empty log": [""],
            "time without a zone": [{**start(), "started": "2026-01-01T00:00:00"}],
            "second start": [start(), start()],
        }
        for name, rows in cases.items():
            with self.subTest(name):
                code, text, _ = run(rows)
                self.assertNotEqual(code, 0)
                self.assertNotIn("Traceback", text)


class Package(unittest.TestCase):
    def test_documented_examples_are_valid(self):
        doc = (SKILL / "references" / "run-log.md").read_text(encoding="utf-8")
        first, idea, sweep, plan, check, amend, lesson, final = map(json.loads, re.findall(r"```json\n(.*?)\n```", doc, re.S))
        code, text, _ = run([first, idea, sweep, amend, plan, check, final])
        self.assertEqual(code, 0, text)

    def test_linked_files_exist(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        for path in re.findall(r"\]\((references/[^)]+)\)", text) + ["scripts/report.py", "scripts/hone.py"]:
            self.assertTrue((SKILL / path).is_file(), path)

    def test_versions_match(self):
        version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
        self.assertIn(f"## {version}\n", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
