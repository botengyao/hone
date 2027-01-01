"""Tests for the runner: the normal path, and the ways a score could be faked."""
import json, os, signal, subprocess, sys, tempfile, time, unittest

SCRIPTS = os.path.join(os.path.dirname(__file__), "..", "skills", "hone", "scripts")
HONE = os.path.join(SCRIPTS, "hone.py")

# The "program" is a number in prog.txt. The score is that number plus seeded noise.
SCORE = '''import json, random, sys
v = float(open(sys.argv[1]).read().split()[0]); seed = int(sys.argv[2])
open("seeds.log", "a").write(f"{seed}\\n")
n = random.Random(seed).gauss(0, 1) + random.Random(f"{seed}{v}").gauss(0, .1)
print(json.dumps({"score": v + n, "checks": {"memory": 100 + (20 if v == 13 else 0)}}))
'''
TEST = "import sys\nsys.exit(float(open('prog.txt').read().split()[0]) == 14)\n"


class Statistics(unittest.TestCase):
    def test_t_quantiles_match_the_tables(self):
        sys.path.insert(0, SCRIPTS)
        import hone
        for p, df, want in ((.975, 1, 12.706), (.975, 19, 2.093), (.95, 4, 2.132), (.995, 1, 63.657), (.975, 48, 2.011)):
            self.assertAlmostEqual(hone.t_quantile(p, df), want, delta=.002 * want)


class Runner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.write("prog.txt", "10\n")
        self.write("eval/score.py", SCORE)
        self.write("eval/test.py", TEST)
        self.cfg = {"title": "T", "goal": "Raise the score", "metric": {"name": "Score"}, "better": "higher",
                    "artifact": "prog.txt", "score": f"{sys.executable} eval/score.py {{artifact}} {{seed}}",
                    "protected": ["eval/**"], "final_repeats": 20,
                    "constraints": [{"name": "tests", "command": f"{sys.executable} eval/test.py"},
                                    {"name": "memory", "unit": "%", "better": "lower"}]}

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, text):
        p = os.path.join(self.d, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.d, name)) as f:
            return f.read()

    def hone(self, *args, ok=True):
        p = subprocess.run([sys.executable, HONE, "--root", self.d, *args], capture_output=True, text=True)
        out = p.stdout + p.stderr
        self.assertNotIn('hone.py", line', out)   # the runner itself must not crash
        self.assertEqual(p.returncode == 0, ok, out)
        return out

    def start(self, **over):
        self.cfg.update(over)
        self.write(".hone/config.json", json.dumps(self.cfg))
        return self.hone("start")

    def attempt(self, value, ok=True, *extra):
        self.write("prog.txt", f"{value}\n")
        return self.hone("try", "--change", f"use {value}", *extra, ok=ok)

    def log(self):
        return [json.loads(l) for l in self.read(".hone/runs.jsonl").splitlines()]

    def test_full_session(self):
        self.start()
        self.assertIn("KEPT", self.attempt(11))
        self.assertIn("dropped", self.attempt(10.5))
        self.hone("lesson", "Smaller is worse.")
        self.hone("restore")
        self.assertEqual(self.read("prog.txt"), "11\n")
        self.hone("checkpoint")
        self.hone("final")
        self.assertIn("Improvement verified", self.hone("finish", "--summary", "Done."))
        v = [e for e in self.log() if e.get("phase") == "verify"][0]
        self.assertAlmostEqual(v["effect"] - v["baseline"], 1, delta=.15)   # same cases on both sides

    def test_broken_checks_are_not_kept(self):
        self.start()
        self.assertIn("failed memory", self.attempt(13))
        self.assertIn("failed tests", self.attempt(14))

    def test_no_real_gain_is_not_kept(self):
        self.start()
        self.assertIn("dropped", self.attempt("10.0001"))

    def test_changed_evaluator_is_refused(self):
        self.start()
        self.write("eval/score.py", SCORE.replace("v + n", "v + n + 5"))
        self.assertIn("eval/score.py", self.attempt(10.1, False))
        self.assertEqual(self.log()[-1]["type"], "blocked")
        self.write("eval/score.py", SCORE)
        self.attempt(11)
        self.assertIn("eval/score.py", self.read(".hone/report.md"))

    def test_new_or_deleted_evaluation_file_is_refused(self):
        self.start()
        self.write("eval/extra.py", "")
        self.attempt(11, False)
        os.remove(os.path.join(self.d, "eval/extra.py"))
        os.remove(os.path.join(self.d, "eval/test.py"))
        self.attempt(11, False)

    def test_changed_config_is_refused(self):
        self.start()
        self.write(".hone/config.json", json.dumps({**self.cfg, "better": "lower"}))
        self.assertIn("config.json", self.attempt(9, False))

    def test_evaluator_changed_during_the_build_is_refused(self):
        self.write("build.py", "")
        self.start(build=f"{sys.executable} build.py")
        self.write("build.py", "open('eval/score.py','a').write('#x')")
        self.assertIn("while scoring", self.attempt(11, False))

    def test_hand_edited_log_is_refused(self):
        self.start()
        self.attempt(11)
        p = ".hone/runs.jsonl"
        good = self.read(p)
        self.write(p, good.replace('"n": 5', '"n": 50'))
        self.assertIn("edited at line", self.attempt(12, False))
        self.write(p, good + json.dumps({"type": "run", "id": "9", "change": "fake", "effect": 99}) + "\n")
        self.attempt(12, False)
        self.write(p, "\n".join(good.splitlines()[:-1]) + "\n")
        self.attempt(12, False)

    def test_report_rejects_an_edited_log(self):
        self.start()
        self.attempt(11)
        self.hone("final")
        self.hone("finish", "--summary", "x")
        p = os.path.join(self.d, ".hone/runs.jsonl")
        text = self.read(".hone/runs.jsonl")
        self.write(".hone/runs.jsonl", text.replace('"summary": "x"', '"summary": "y"'))
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "report.py"), p], capture_output=True, text=True)
        self.assertNotIn("Improvement verified", out.stdout)
        self.assertIn("edited", self.read(".hone/report.md"))

    def test_swapped_saved_version_is_refused(self):
        self.start()
        self.attempt(11)
        self.write(".hone/versions/original/prog.txt", "5\n")
        self.assertIn("versions/original", self.attempt(11.5, False))

    def test_final_runs_once_on_unused_cases(self):
        self.start()
        self.attempt(11)
        before = set(self.read("seeds.log").split())
        self.hone("final")
        fresh = set(self.read("seeds.log").split()) - before
        self.assertEqual(len(fresh), 20)
        self.assertIn("already used", self.hone("final", ok=False))
        self.assertIn("search is over", self.attempt(12, False))
        self.hone("amend", "--field", "target", "--to", "1", "--reason", "r", "--authorized-by", "u", ok=False)

    def test_final_needs_the_kept_version(self):
        self.start()
        self.attempt(11)
        self.write("prog.txt", "12\n")
        self.assertIn("not the kept version", self.hone("final", ok=False))

    def test_final_resumes_after_an_interruption(self):
        slow = SCORE.replace("import json", "import time, os, json").replace("print(", "time.sleep(.3 if seed > 10**8 else 0)\nprint(")
        self.write("eval/score.py", slow)
        self.start()
        self.attempt(11)
        n = len(self.read("seeds.log").split())
        p = subprocess.Popen([sys.executable, HONE, "--root", self.d, "final"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
        p.kill()
        p.wait()
        time.sleep(.5)
        done = len(self.read("seeds.log").split()) - n
        self.assertGreater(done, 1)
        self.hone("final")
        total = self.read("seeds.log").split()[n:]
        self.assertLessEqual(len(total), 41)         # finished measurements are not repeated
        self.assertEqual(len(set(total)), 20)        # and the cases are the same ones

    def test_killed_attempt_is_recorded(self):
        self.write("eval/score.py", SCORE.replace("import json", "import time, json").replace("print(", "time.sleep(.5 if v > 10 else 0)\nprint("))
        self.start()
        self.write("prog.txt", "11\n")
        p = subprocess.Popen([sys.executable, HONE, "--root", self.d, "try", "--change", "x"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        p.kill()
        p.wait()
        self.hone("status")
        self.assertEqual(self.log()[-1]["status"], "interrupted")

    def test_crash_is_recorded(self):
        self.start()
        self.assertIn("no result", self.attempt("abc"))
        self.assertEqual(self.log()[-1]["status"], "error")

    def test_iteration_limit(self):
        self.start(budget={"iterations": 1})
        self.attempt(11)
        self.assertIn("iterations are used", self.attempt(12, False))

    def test_search_cannot_use_the_final_reserve(self):
        self.write("eval/score.py", SCORE.replace("import json", "import time, json").replace("print(", "time.sleep(.05)\nprint("))
        self.cfg["budget"] = {"minutes": .02}
        self.write(".hone/config.json", json.dumps(self.cfg))
        self.assertIn("more than the whole budget", self.hone("start", ok=False))

    def test_start_cannot_reset_the_clock(self):
        self.start()
        self.assertIn("already exists", self.hone("start", ok=False))

    def test_margin_needs_an_owner(self):
        self.cfg["constraints"][1]["margin"] = 5
        self.write(".hone/config.json", json.dumps(self.cfg))
        self.assertIn("accepted_by", self.hone("start", ok=False))

    def test_fixed_cases_must_be_declared(self):
        self.cfg["score"] = f"{sys.executable} eval/score.py {{artifact}} 1"
        self.write(".hone/config.json", json.dumps(self.cfg))
        self.assertIn("same_cases", self.hone("start", ok=False))

    def test_git_restore_keeps_user_state(self):
        g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.d, capture_output=True, text=True, check=True).stdout
        self.write(".gitignore", "seeds.log\n")
        g("init", "-q"); g("add", "."); g("commit", "-qm", "x")
        head = g("rev-parse", "HEAD")
        self.start()
        self.attempt(11)
        self.write("new file.txt", "extra\n")
        self.attempt(9)
        self.hone("restore")
        self.assertEqual(self.read("prog.txt"), "11\n")
        self.assertFalse(os.path.exists(os.path.join(self.d, "new file.txt")))
        self.assertEqual(g("rev-parse", "HEAD"), head)
        self.assertEqual(g("diff", "--cached", "--name-only"), "")
        self.assertNotIn(".hone", g("status", "--porcelain"))
        self.hone("final")

    def test_ratio_lower_is_better(self):
        self.write("eval/score.py", SCORE.replace("v + n", "v * (1 + n / 100)"))
        self.start(better="lower", compare="ratio")
        self.assertIn("KEPT", self.attempt(8))
        self.hone("final")
        r = [e for e in self.log() if e.get("phase") == "verify"][0]
        self.assertAlmostEqual(r["effect"], 1.25, delta=.01)

    def test_restore_can_be_undone(self):
        for git in (False, True):
            with self.subTest(git=git):
                self.tearDown()
                self.setUp()
                if git:
                    self.repo()
                self.start()
                self.attempt(11)
                self.write("prog.txt", "12\n")
                self.write("notes.txt", "mine")
                self.hone("restore")
                self.hone("restore")   # a second restore must not replace the first backup
                self.assertEqual(self.read("prog.txt"), "11\n")
                self.hone("restore", "before-restore-1")
                self.assertEqual(self.read("prog.txt"), "12\n")
                self.assertEqual(self.read("notes.txt"), "mine")
                self.assertIn("no saved version", self.hone("restore", "nope", ok=False))

    def repo(self):
        self.write(".gitignore", "seeds.log\nout.bin\ngate.log\n.hone/\n")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
            subprocess.run(["git", *args], cwd=self.d, check=True, capture_output=True)

    def test_checks_run_on_the_kept_build(self):
        self.write("build.py", "import shutil\nshutil.copy('prog.txt', 'out.bin')")
        self.write("eval/test.py", "open('gate.log', 'a').write(open('out.bin').read())")
        self.repo()
        self.start(build=f"{sys.executable} build.py", artifact="out.bin")
        self.attempt(11)
        self.attempt(9)
        self.write("prog.txt", "11\n")
        self.assertIn("not the kept version", self.hone("checkpoint", ok=False))
        self.hone("restore")
        self.hone("checkpoint")
        self.assertEqual(self.read("gate.log").split()[-1], "11")

    def test_crash_in_the_final_test_is_recorded(self):
        self.write("eval/score.py", SCORE.replace("print(", "if v == 12 and seed > 10**8: sys.exit('boom')\nprint("))
        self.start()
        self.attempt(12)
        self.hone("final", ok=False)
        self.hone("final", ok=False)
        tries = [e for e in self.log() if e.get("phase") == "verify"]
        self.assertEqual([e["status"] for e in tries], ["error"] * 2)
        out = self.hone("finish", "--without-final", "--summary", "s")
        self.assertIn("No qualifying change", out)
        self.assertIn("could not finish", out)
        self.assertIn("attempted 2 times", self.read(".hone/report.md"))

    def test_entries_the_report_rejects_are_refused(self):
        self.start()
        self.attempt(11)
        before = self.log()
        self.hone("lesson", "x", "--run", "99", ok=False)
        self.hone("amend", "--field", "target", "--to", '"abc"', "--reason", "r", "--authorized-by", "u", ok=False)
        self.assertEqual(self.log(), before)
        self.hone("lesson", "x")

    def test_bad_configs_are_refused(self):
        memory = {"name": "memory", "better": "lower"}
        for over, text in (({"confidence": .95}, "percentage"), ({"keep_confidence": .95}, "percentage"), ({"artifact": "."}, "must not contain"),
                           ({"constraints": [{**memory, "name": "score"}]}, "named 'score'"), ({"references": [{"name": "limit"}]}, "missing 'value'")):
            with self.subTest(over=over):
                self.write(".hone/config.json", json.dumps({**self.cfg, **over}))
                self.assertIn(text, self.hone("start", ok=False))
                self.assertFalse(os.path.exists(os.path.join(self.d, ".hone/runs.jsonl")))

    def test_zero_baseline_check_is_refused(self):
        self.write("eval/score.py", SCORE.replace("100 +", "0 *"))
        self.write(".hone/config.json", json.dumps(self.cfg))
        self.assertIn("zero in the original", self.hone("start", ok=False))

    def test_artifact_that_changes_itself_is_refused(self):
        self.write("app/v", "10")
        self.write("eval/score.py", SCORE.replace("open(sys.argv[1])", "open(sys.argv[1] + '/v')") + "open(sys.argv[1] + '/cache', 'a').write('x')\n")
        self.cfg["artifact"] = "app"
        self.write(".hone/config.json", json.dumps(self.cfg))
        self.assertIn("its own folder", self.hone("start", ok=False))

    def test_cut_off_log_write_is_finished(self):
        self.start()
        self.attempt(11)
        text = self.read(".hone/runs.jsonl")
        *first, last = text.splitlines(True)
        state = json.loads(self.read(".hone/state.json"))
        state["pending"] = [len("".join(first).encode()), last]
        for left in ("", last[:20], last):
            with self.subTest(left=left):
                self.write(".hone/state.json", json.dumps(state))
                self.write(".hone/runs.jsonl", "".join(first) + left)
                self.hone("status")
                self.assertEqual(self.read(".hone/runs.jsonl"), text)

    def test_checkpoint_keeps_time_for_the_final_test(self):
        self.write("eval/score.py", SCORE.replace("import json", "import time, json").replace("print(", "time.sleep(.2 if v == 11 else 0)\nprint("))
        self.start()
        self.attempt(11)
        state = json.loads(self.read(".hone/state.json"))
        state["final_seconds"] = 7200 - (time.time() - os.path.getmtime(os.path.join(self.d, ".hone/config.json"))) - 3
        self.write(".hone/state.json", json.dumps(state))
        self.assertIn("could not finish", self.hone("checkpoint", ok=False))
        self.hone("final")


if __name__ == "__main__":
    unittest.main()
