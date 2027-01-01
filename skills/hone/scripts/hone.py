#!/usr/bin/env python3
"""Run Hone experiments so that scores, times and decisions are recorded, not typed.

  hone.py start                       read .hone/config.json, measure the baseline, start the clock
  hone.py try --change "..."          build and score the working files against the kept version
  hone.py lesson "..."                add what the last idea taught
  hone.py checkpoint                  compare the kept version with the original, on development cases
  hone.py final                       the one final test, on cases never used before
  hone.py finish --summary "..."      close the log
  hone.py restore                     put the kept version back into the working files
  hone.py amend --field F --to V --reason "..." --authorized-by "..."
  hone.py status | check

Standard library only. See references/runner.md.
"""
import argparse, glob, hashlib, json, math, os, random, shutil, signal, statistics, subprocess, sys, time
from datetime import datetime, timedelta, timezone

from report import LogError, read as read_log

RUNNER = "hone.py 1"
MIN_FINAL = 20
SMALL = 50   # below this, a Student t interval is safer than a bootstrap


class Stop(Exception):
    """A refusal or a problem the caller must fix."""


class Failed(Exception):
    """The candidate did not build or score."""


def utc(t=None):
    return (t or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def digest(path):
    h = hashlib.sha256()
    if os.path.isdir(path):
        for base, dirs, files in os.walk(path):
            dirs[:] = sorted(x for x in dirs if x != "__pycache__")
            for f in sorted(files):
                p = os.path.join(base, f)
                h.update(os.path.relpath(p, path).encode() + b"\0" + digest(p).encode())
    else:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()


def link(previous, entry):
    body = {k: v for k, v in entry.items() if k != "chain"}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256((previous + text).encode()).hexdigest()


# ---------- statistics ----------

def t_quantile(p, df):
    """Student t quantile. With x = sqrt(df) * tan(a) the density becomes cos(a) ** (df - 1)."""
    c = math.exp(math.lgamma((df + 1) / 2) - math.lgamma(df / 2)) / math.sqrt(math.pi)

    def cdf(a, n=200):
        h = a / n
        return .5 + c * h / 3 * sum((1 if i in (0, n) else 4 if i % 2 else 2) * math.cos(i * h) ** (df - 1) for i in range(n + 1))
    lo, hi = 0.0, math.pi / 2
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) < p else (lo, mid)
    return math.sqrt(df) * math.tan(hi)


def interval(values, confidence):
    """Two-sided interval for the mean: Student t for few pairs, bootstrap for many."""
    m, n = statistics.fmean(values), len(values)
    if max(values) == min(values):
        return [m, m]
    if n < 2:
        raise Stop("at least two repeats are needed")
    tail = (1 - confidence / 100) / 2
    if n < SMALL:
        w = t_quantile(1 - tail, n - 1) * statistics.stdev(values) / math.sqrt(n)
        return [m - w, m + w]
    rng, runs = random.Random(20260101), 4000
    means = sorted(statistics.fmean(rng.choices(values, k=n)) for _ in range(runs))
    return [min(m, means[int(runs * tail)]), max(m, means[int(runs * (1 - tail)) - 1])]


class Session:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.dir = os.path.join(self.root, ".hone")
        self.log = os.path.join(self.dir, "runs.jsonl")
        self.state_path = os.path.join(self.dir, "state.json")
        self.cfg = self.state = None

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    # ----- configuration -----

    def read_config(self):
        try:
            with open(self.path("config.json"), encoding="utf-8") as f:
                c = json.load(f)
        except FileNotFoundError:
            raise Stop("write .hone/config.json first, see references/runner.md")
        except json.JSONDecodeError as e:
            raise Stop(f".hone/config.json is not valid JSON: {e}")
        for k in ("title", "goal", "metric", "better", "artifact", "score", "protected"):
            if not c.get(k):
                raise Stop(f".hone/config.json: missing '{k}'")
        c.setdefault("compare", "score")
        c.setdefault("budget", {})
        c.setdefault("constraints", [])
        for k, v in (("repeats", 5), ("final_repeats", 30), ("confidence", 95), ("keep_confidence", 95)):
            c.setdefault(k, v)
        c["final"] = c.get("final") or c["score"]
        if c["better"] not in ("higher", "lower") or c["compare"] not in ("score", "ratio"):
            raise Stop("better must be higher or lower, and compare must be score or ratio")
        if "{artifact}" not in c["score"] or "{artifact}" not in c["final"]:
            raise Stop("the score and final commands must contain {artifact}, so versions can be compared")
        if c["repeats"] < 2 or c["final_repeats"] < MIN_FINAL:
            raise Stop(f"repeats must be at least 2 and final_repeats at least {MIN_FINAL}")
        for k in ("confidence", "keep_confidence"):
            if not 80 <= c[k] < 100:
                raise Stop(f"{k} is a percentage from 80 to just under 100, such as 95")
        if os.path.join(os.path.realpath(self.dir), "").startswith(os.path.join(self.artifact(c), "")):
            raise Stop("the artifact must not contain .hone. Move the program into its own folder and use that")
        for x in c["constraints"]:
            if x.get("name") == "score":
                raise Stop("a constraint cannot be named 'score', because that is the metric")
            if not x.get("name") or (not x.get("command") and x.get("better") not in ("higher", "lower")):
                raise Stop("each constraint needs a name, and a command or a better direction")
            if x.get("margin") is not None and not x.get("accepted_by"):
                raise Stop(f"the margin for '{x['name']}' needs accepted_by")
        return c

    def artifact(self, cfg=None):
        return os.path.realpath(os.path.join(self.root, (cfg or self.cfg)["artifact"]))

    def protected(self):
        found = {}
        for pattern in self.cfg["protected"]:
            hits = [p for p in glob.glob(os.path.join(self.root, pattern), recursive=True) if os.path.isfile(p)]
            if os.path.isdir(os.path.join(self.root, pattern)):
                hits += [os.path.join(b, f) for b, _, fs in os.walk(os.path.join(self.root, pattern)) for f in fs]
            hits = [p for p in hits if "__pycache__" not in p]
            if not hits and not self.state:
                raise Stop(f"protected pattern '{pattern}' matches no file")
            for p in hits:
                found[os.path.relpath(p, self.root)] = digest(p)
        return found

    def guard(self, during=""):
        """Refuse to score when the evaluation is not the one agreed at the start."""
        now, then = self.protected(), self.state["protected"]
        changed = sorted(p for p in set(now) | set(then) if now.get(p) != then.get(p))
        if digest(self.path("config.json")) != self.state["config"]:
            changed.append(".hone/config.json")
        changed += [f".hone/versions/{v}" for v, h in self.state["versions"].items() if digest(self.version(v)) != h]
        if changed:
            self.append(type="blocked", time=utc(), files=changed)
            raise Stop("protected files changed" + during + ": " + ", ".join(changed)
                       + ". Nothing was scored. Undo the change. If the user approved a change to the evaluation, record it with "
                       "'amend --field protected'. A new .hone/config.json needs a new session.")

    # ----- log and state -----

    def save(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1)
        os.replace(tmp, self.state_path)

    def append(self, **entry):
        entry["chain"] = link(self.state["head"], entry)
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        self.validate(line)
        size = os.path.getsize(self.log) if os.path.exists(self.log) else 0
        self.state.update(head=entry["chain"], entries=self.state["entries"] + 1, pending=[size, line])
        self.save()
        self.write_pending()

    def validate(self, line):
        """The log cannot be edited later, so refuse an entry that report.py would reject."""
        lines = []
        if os.path.exists(self.log):
            with open(self.log, encoding="utf-8") as f:
                lines = list(f)
        try:
            read_log(lines + [line])
        except LogError as e:
            raise Stop(f"nothing was recorded, because the report would reject it: {e}")

    def write_pending(self):
        """The state is saved before the log, so a write that was cut off can be finished later."""
        size, line = self.state.get("pending") or (0, "")
        line = line.encode("utf-8")
        with open(self.log, "ab+") as f:
            f.seek(size)
            if line.startswith(f.read()):
                f.truncate(size)
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
        self.state.pop("pending", None)
        self.save()

    def check_log(self):
        head, n = "", 0
        with open(self.log, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                try:
                    e = json.loads(line)
                    ok = e.get("chain") == link(head, e)
                except (json.JSONDecodeError, AttributeError):
                    ok = False
                if not ok:
                    raise Stop(f".hone/runs.jsonl was edited at line {n}. Restore it before you go on.")
                head = e["chain"]
        if head != self.state["head"] or n != self.state["entries"]:
            raise Stop(".hone/runs.jsonl does not match the runner's state. Entries were added or removed by hand.")

    def open(self):
        if not os.path.exists(self.state_path):
            raise Stop("no session here. Run 'hone.py start' first")
        with open(self.state_path, encoding="utf-8") as f:
            self.state = json.load(f)
        self.cfg = self.state["cfg"]
        if self.state.get("pending"):
            self.write_pending()
        self.check_log()
        left = self.state.pop("open", None)
        if left:   # the last attempt was killed before it could be recorded
            self.state["runs"] += 1
            self.state["tried"] += 1
            self.drop(left["id"])
            self.append(**left, time=utc(), status="interrupted", decision="defer")

    def lock(self):
        p = self.path("lock")
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if os.name != "posix":
                raise Stop("another hone.py command is running. If none is, delete .hone/lock")
            try:
                with open(p) as f:
                    pid = int(f.read() or 0)
                os.kill(pid, 0)
            except (ValueError, ProcessLookupError, FileNotFoundError):
                if os.path.exists(p):
                    os.remove(p)
                return self.lock()
            except PermissionError:
                pass
            raise Stop("another hone.py command is running. Parallel runs would disturb the measurements")
        with os.fdopen(fd, "w") as f:
            f.write(str(os.getpid()))

    def unlock(self):
        if os.path.exists(self.path("lock")):
            os.remove(self.path("lock"))

    # ----- commands -----

    def shell(self, command, seconds=None):
        if seconds is not None and seconds <= 0:
            raise Failed("no time left in the budget")
        p = subprocess.Popen(command, shell=True, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, encoding="utf-8", errors="replace", start_new_session=os.name == "posix")
        try:
            out, err = p.communicate(timeout=seconds)
        except BaseException as e:
            if os.name == "posix":
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                p.kill()
            p.wait()
            if isinstance(e, subprocess.TimeoutExpired):
                raise Failed("stopped because the time reserved for the search ran out")
            raise
        return p.returncode, out, err

    def version(self, vid):
        base = self.path("versions", vid)
        return os.path.join(base, os.listdir(base)[0])

    def store(self, vid):
        src = self.artifact()
        if not os.path.exists(src):
            raise Failed(f"the artifact {self.cfg['artifact']} does not exist after the build")
        base = self.path("versions", vid)
        shutil.rmtree(base, ignore_errors=True)
        os.makedirs(base)
        dst = os.path.join(base, os.path.basename(src))
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(src, dst)
        self.state["versions"][vid] = digest(dst)
        return self.state["versions"][vid]

    def unpack(self, vid):
        """Put a saved artifact back into the project."""
        src, dst = self.version(vid), self.artifact()
        if os.path.exists(dst) and digest(dst) == digest(src):
            return
        if os.path.isdir(src):
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
        else:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)

    def drop(self, vid):
        shutil.rmtree(self.path("versions", vid), ignore_errors=True)
        self.state["versions"].pop(vid, None)

    def build(self, vid, seconds=None):
        if self.cfg.get("build"):
            code, out, err = self.shell(self.cfg["build"], seconds)
            if code:
                raise Failed("the build failed: " + (err or out).strip()[-400:])
        return self.store(vid)

    def measure(self, command, vid, seed, seconds=None):
        quoted = '"' + self.version(vid) + '"'
        t0 = time.monotonic()
        code, out, err = self.shell(command.replace("{artifact}", quoted).replace("{seed}", str(seed)), seconds)
        took = time.monotonic() - t0
        try:
            if code:
                raise ValueError(f"exit code {code}: {(err or out).strip()[-300:]}")
            data = json.loads(out.strip().splitlines()[-1])
            score = data["score"]
            numbers = {"score": score, **{c["name"]: data["checks"][c["name"]] for c in self.numeric()}}
            for k, v in numbers.items():
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    raise ValueError(f"'{k}' is not a finite number")
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise Failed(f"the score command gave no usable result ({type(e).__name__}: {e})")
        return {"version": vid, "seed": seed, "seconds": round(took, 3), **{"values": numbers}}

    def numeric(self):
        return [c for c in self.cfg["constraints"] if not c.get("command")]

    def pairs(self, command, a, b, seeds, name, until=None):
        """Score two versions on the same seeds, alternating order. Saved pairs are reused after a restart."""
        os.makedirs(self.path("raw"), exist_ok=True)
        raw, done = self.path("raw", name + ".jsonl"), {}
        size, known = self.state["raw"].get(name, [0, hashlib.sha256(b"").hexdigest()])
        data = b""
        if os.path.exists(raw):
            with open(raw, "rb") as f:
                data = f.read(size)
        if hashlib.sha256(data).hexdigest() != known:
            raise Stop(f".hone/raw/{name}.jsonl was edited, so its measurements cannot be used")
        for line in data.decode("utf-8").splitlines():
            r = json.loads(line)
            done[r["version"], r["seed"]] = r
        with open(raw, "wb") as f:   # drops a line that was cut off when the runner was killed
            f.write(data)
        out = []
        with open(raw, "ab") as f:
            for i, seed in enumerate(seeds):
                for v in ((a, b) if i % 2 == 0 else (b, a)):
                    if (v, seed) not in done:
                        done[v, seed] = self.measure(command, v, seed, None if until is None else until - time.time())
                        line = (json.dumps(done[v, seed]) + "\n").encode()
                        f.write(line)
                        f.flush()
                        data += line
                        self.state["raw"][name] = [len(data), hashlib.sha256(data).hexdigest()]
                        self.save()
                out.append((done[a, seed]["values"], done[b, seed]["values"]))
        return out, digest(raw)

    def gate(self, seconds=None):
        """Run the exact checks on the working files."""
        got = []
        for c in self.cfg["constraints"]:
            if c.get("command"):
                code, out, err = self.shell(c["command"], seconds)
                got.append({"name": c["name"], "result": "fail" if code else "pass",
                            "note": f"Exit code {code}"})
        return got

    def regressions(self, pairs):
        """Percent change against the original, signed so that positive is worse."""
        out = []
        for c in self.numeric():
            sign = 1 if c["better"] == "lower" else -1
            if any(a[c["name"]] == 0 for a, _ in pairs):
                raise Failed(f"'{c['name']}' is zero in the original, so a percent change is undefined. Use a constraint with a command instead")
            ch = [sign * 100 * (b[c["name"]] - a[c["name"]]) / abs(a[c["name"]]) for a, b in pairs]
            out.append({"name": c["name"], "ci": [round(x, 4) for x in interval(ch, self.cfg["confidence"])]})
        return out

    def breaks(self, checks):
        limit = {c["name"]: c.get("margin") or 0 for c in self.cfg["constraints"]}
        return [c["name"] for c in checks if c.get("result") == "fail" or ("ci" in c and c["ci"][0] > limit[c["name"]])]

    def gains(self, pairs):
        """Per-pair improvement, where more is always better. Log scale for ratios."""
        up = self.cfg["better"] == "higher"
        if self.cfg["compare"] == "ratio":
            if any(x["score"] <= 0 for p in pairs for x in p):
                raise Failed("ratios need positive scores")
            return [math.log(b["score"] / a["score"]) * (1 if up else -1) for a, b in pairs]
        return [(b["score"] - a["score"]) * (1 if up else -1) for a, b in pairs]

    def against_original(self, pairs):
        conf, r = self.cfg["confidence"], lambda v: round(v, 5)
        if self.cfg["compare"] == "ratio":
            g = self.gains(pairs)
            return {"effect": r(math.exp(statistics.fmean(g))), "ci": [r(math.exp(x)) for x in interval(g, conf)]}
        new, old = [b["score"] for _, b in pairs], [a["score"] for a, _ in pairs]
        return {"baseline": r(statistics.fmean(old)), "effect": r(statistics.fmean(new)), "ci": [r(x) for x in interval(new, conf)],
                "vs_baseline_ci": [r(x) for x in interval([b["score"] - a["score"] for a, b in pairs], conf)]}

    # ----- versions of the source -----

    def git(self, *args, env=None):
        p = subprocess.run(["git", *args], cwd=self.root, capture_output=True, text=True, env={**os.environ, **(env or {})})
        if p.returncode:
            raise Stop(f"git {args[0]} failed: {p.stderr.strip()[-200:]}")
        return p.stdout.strip()

    def is_git(self):
        return subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=self.root, capture_output=True).returncode == 0

    def tree(self):
        """Hash of the working files, without touching the user's index or branch."""
        index = self.path("index")
        env = {"GIT_INDEX_FILE": index}
        if not os.path.exists(index):
            self.git("read-tree", "HEAD", env=env)
        skip = [".hone"]
        built = os.path.relpath(self.artifact(), os.path.realpath(self.root))
        if self.cfg.get("build") and not built.startswith(".."):
            skip.append(":(literal)" + built)   # build output is saved with the version, not as source
        self.git("add", "-A", "--", ".", env=env)
        self.git("rm", "-rfq", "--cached", "--ignore-unmatch", "--", *skip, env=env)   # git add fails when told to exclude an ignored path
        return self.git("write-tree", env=env)

    def snapshot(self, name):
        if not self.state["git"]:
            return None
        who = {k: v for r in ("AUTHOR", "COMMITTER") for k, v in ((f"GIT_{r}_NAME", "hone"), (f"GIT_{r}_EMAIL", "hone@localhost"))}
        ref = f"refs/hone/{self.state['session']}/{name}"
        self.git("update-ref", ref, self.git("commit-tree", self.tree(), "-m", f"hone {name}", env=who))
        return ref

    def ref(self, vid):
        return f"refs/hone/{self.state['session']}/{vid}"

    def at_kept_version(self):
        best, src = self.state["best"], self.artifact()
        if not os.path.exists(src) or digest(src) != digest(self.version(best)):
            return False
        return not self.state["git"] or self.tree() == self.git("rev-parse", self.ref(best) + "^{tree}")

    # ----- budget -----

    def reserve(self):
        return self.state["final_seconds"]

    def remaining(self):
        return parse(self.state["deadline"]).timestamp() - time.time()

    def can_search(self):
        if self.state.get("final"):
            raise Stop("the final test has started. The search is over")
        limit = self.cfg["budget"].get("iterations")
        if limit and self.state["tried"] >= limit:
            raise Stop(f"all {limit} iterations are used. Run 'final'")
        if self.remaining() <= self.reserve():
            raise Stop("only the time reserved for the final test is left. Run 'final'")


# ---------- user commands ----------

def start(s, a):
    if os.path.exists(s.log) or os.path.exists(s.state_path):
        raise Stop("a session already exists in .hone. To begin a new one, move runs.jsonl and state.json away first")
    s.cfg = c = s.read_config()
    protected = s.protected()
    s.state = {"session": utc().replace(":", "").replace("-", ""), "head": "", "entries": 0, "protected": protected,
               "config": digest(s.path("config.json")), "cfg": c, "best": "original", "runs": 0, "tried": 0,
               "gain": 0.0, "versions": {}, "raw": {}, "approach": None, "git": s.is_git()}
    try:
        s.build("original")
        n, began = c["repeats"], time.monotonic()
        base = [s.measure(c["score"], "original", seed) for seed in range(n) for _ in range(2)]
        each = (time.monotonic() - began) / (2 * n)
        values = [b["values"] for b in base]
        same_version = list(zip(values[::2], values[1::2]))
        s.gains(same_version)   # fails now if later comparisons could not be computed
        s.regressions(same_version)
        t0 = time.monotonic()
        checks = s.gate()
        gate = time.monotonic() - t0
    except Failed as e:
        raise Stop(f"the original version cannot be scored: {e}")
    broken = s.breaks(checks)
    if broken:
        raise Stop("the original version already fails: " + ", ".join(broken))
    if s.protected() != protected:
        raise Stop("scoring changes a protected file. Protect only files that stay the same")
    if digest(s.version("original")) != s.state["versions"]["original"]:
        raise Stop("the artifact changes its own folder when it runs, so saved versions would not stay the same. Make it write elsewhere")
    score = [v["score"] for v in values]
    same = c["final"] == c["score"] and ("{seed}" not in c["score"] or min(score) == max(score))
    if same and not c.get("same_cases"):
        raise Stop("the score does not change with {seed} and there is no separate 'final' command, so the final test would "
                   "repeat the search cases. Add a 'final' command, or set \"same_cases\": true if no other cases exist")
    s.state["same"] = same
    noise = statistics.fmean(abs(score[i] - score[i + 1]) for i in range(0, 2 * n, 2))
    s.state["final_seconds"] = each * 2 * c["final_repeats"] * 1.2 + gate * 1.2
    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=c["budget"].get("minutes", 120))
    s.state["deadline"] = utc(end)
    if s.remaining() <= s.reserve():
        raise Stop(f"the final test alone needs about {s.reserve() / 60:.1f} minutes, more than the whole budget")
    metric = {"name": c["metric"]["name"], "unit": c["metric"].get("unit", ""), "baseline": round(statistics.fmean(score), 5)}
    s.state["baseline"] = metric["baseline"]
    ratio = c["compare"] == "ratio"
    effect = {"kind": c["compare"], "better": "higher" if ratio else c["better"], "target": c.get("target"),
              "mandatory": bool(c.get("mandatory")), "name": c["metric"]["name"] + (" improvement" if ratio else "")}
    if c.get("gain_unit"):
        effect["gain_unit"] = c["gain_unit"]
    keep = ("name", "unit", "margin", "accepted_by")
    with open(s.path(".gitignore"), "w") as f:
        f.write("*\n")
    s.snapshot("original")
    s.append(type="start", recorded_by=RUNNER, title=c["title"], goal=c["goal"], metric=metric, effect=effect,
             references=c.get("references", []), constraints=[{k: x[k] for k in keep if k in x} for x in c["constraints"]],
             started=utc(now), deadline=utc(end), workload=c.get("workload", ""), lang=c.get("lang", "en"),
             protected=len(protected), evaluation=hashlib.sha256(json.dumps(protected, sort_keys=True).encode()).hexdigest())
    print(f"Baseline: {metric['name']} {metric['baseline']:g}{metric['unit']}. One score takes {each:.2f} s. "
          f"Repeating the same case changes it by {noise:.3g} on average.")
    search = (s.remaining() - s.reserve()) / (each * 2 * n)
    print(f"Protected: {len(protected)} files. Deadline: {s.state['deadline']}. "
          f"Room for about {search:.0f} iterations before the final test, without build time.")


def attempt(s, a):
    c, st = s.cfg, s.state
    s.can_search()
    s.guard()
    vid = str(st["runs"] + 1)
    e = {"type": "run", "id": vid, "change": a.change, "kind": "sweep" if a.sweep else "idea"}
    st["approach"] = a.approach or st["approach"] or a.change
    for k, v in (("approach", st["approach"]), ("why", a.why), ("prediction", a.predict)):
        if v:
            e[k] = v
    until = time.time() + s.remaining() - s.reserve()
    left = lambda: until - time.time()
    st["open"] = e
    st["raw"].pop(vid, None)   # an unrecorded attempt may have used this number
    if os.path.exists(s.path("raw", vid + ".jsonl")):
        os.remove(s.path("raw", vid + ".jsonl"))
    s.save()
    try:
        s.snapshot(vid)
        new = s.build(vid, left())
        if new == digest(s.version(st["best"])):
            s.drop(vid)
            raise Stop("this version is identical to the kept one. Nothing was scored")
        seeds = [int(vid) * 1000 + i for i in range(c["repeats"])]
        pairs, raw = s.pairs(c["score"], st["best"], vid, seeds, vid, until)
        g = s.gains(pairs)
        mean = statistics.fmean(g)
        err = statistics.stdev(g) / math.sqrt(len(g))
        bar = t_quantile(c["keep_confidence"] / 100, len(g) - 1) * err   # stricter when there are few repeats
        good = mean >= -bar if a.simplify else mean > 0 and mean > bar
        checks, why = [], ""
        if good:   # full comparison with the original only for versions worth keeping
            first = pairs if st["best"] == "original" else s.pairs(c["score"], "original", vid, seeds, vid, until)[0]
            raw = digest(s.path("raw", vid + ".jsonl"))
            checks = s.regressions(first) + s.gate(left())
            broken = s.breaks(checks)
            if broken:
                good, why = False, "failed " + ", ".join(broken)
        s.guard(" while scoring")
    except (Failed, KeyboardInterrupt) as err:
        st.pop("open", None)
        s.drop(vid)
        stopped = isinstance(err, KeyboardInterrupt)
        st["runs"] += 1
        st["tried"] += 1
        s.append(**e, time=utc(), status="interrupted" if stopped else "error", decision="defer",
                 **({} if stopped else {"learned": str(err)[:300]}))
        print(f"Iteration {vid}: no result. {err}")
        return
    except Stop:
        st.pop("open", None)
        s.drop(vid)
        s.save()
        raise
    ratio, up = c["compare"] == "ratio", c["better"] == "higher"
    total = st["gain"] + mean
    e.update(effect=round(math.exp(total) if ratio else st["baseline"] + (total if up else -total), 5),
             gain=round(math.exp(mean) if ratio else mean if up else -mean, 5), n=len(pairs),
             decision="keep" if good else "discard", raw=raw, artifact=new, time=utc())
    if checks:
        e["checks"] = checks
    st.pop("open")
    st["runs"] += 1
    st["tried"] += 1
    if good:
        st["best"], st["gain"] = vid, total
    s.append(**e)
    if not good:
        s.drop(vid)
        s.save()
    shown = f"{math.exp(mean):.3f}×" if ratio else f"{e['gain']:+.4g}{c['metric'].get('unit', '')}"
    z = f"{mean / err:.1f} standard errors" if err else "no measurable noise"
    print(f"Iteration {vid}: {'KEPT' if good else 'dropped'}. {shown} against the kept version ({z}){'; ' + why if why else ''}.")
    limit = c["budget"].get("iterations")
    print(f"Left for the search: {max(0, left()) / 60:.1f} min" + (f", {limit - st['tried']} iterations." if limit else "."))


def lesson(s, a):
    if not s.state["runs"]:
        raise Stop("no iteration to describe yet")
    s.append(type="lesson", run=a.run or str(s.state["runs"]), text=a.text, time=utc())


def compare(s, phase):
    """Kept version against the original. Used by checkpoint and final."""
    c, st = s.cfg, s.state
    if st["best"] == "original":
        raise Stop("no version has been kept, so there is nothing to test. Use 'finish'")
    if not s.at_kept_version():
        raise Stop("the working files are not the kept version. Run 'restore' first, so that the checks test the right code")
    final = phase == "verify"
    if final:
        name, command, seeds = "final", c["final"], st["final"]["seeds"]
    else:
        name, command = f"check-{st['runs'] + 1}", c["score"]
        seeds = [(st["runs"] + 1) * 1000 + i for i in range(max(MIN_FINAL, c["repeats"]))]
    until = None if final else time.time() + s.remaining() - s.reserve()
    vid = str(st["runs"] + 1)
    e = {"type": "run", "id": vid, "phase": phase, "candidate": st["best"],
         "approach": "Final test" if final else "Checkpoint",
         "change": ("Test" if final else "Recheck") + f" version {st['best']} against the original on {len(seeds)} "
         + ("unused cases" if final and not st["same"] else "development cases")}
    try:
        pairs, raw = s.pairs(command, "original", st["best"], seeds, name, until)
        checks = s.regressions(pairs) + s.gate(None if final else until - time.time())
        result = s.against_original(pairs)
    except Failed as err:
        st["runs"] += 1
        if final:
            st["final"]["run"] = vid
        s.append(**e, time=utc(), status="error", decision="defer", learned=str(err)[:300])
        raise Stop(f"{'the final test' if final else 'the checkpoint'} could not finish: {err}")
    s.guard(" while scoring")
    st["runs"] += 1
    if final:
        st["final"].update(done=True, run=vid)
    s.append(**e, time=utc(), n=len(pairs), raw=raw, checks=checks, decision="keep", **result)
    return vid, checks


def checkpoint(s, a):
    s.can_search()
    s.guard()
    vid, checks = compare(s, "select")
    broken = s.breaks(checks)
    print(f"Checkpoint saved as entry {vid}. " + ("Fails: " + ", ".join(broken) if broken else "No check failed."))


def final(s, a):
    c, st = s.cfg, s.state
    if st.get("final", {}).get("done"):
        raise Stop("the final test was already used. Testing again on the same cases would not be a fresh test. "
                   "To continue, start a new session with new final cases")
    s.guard()
    if st["best"] == "original":
        raise Stop("no version has been kept, so there is nothing to test. Use 'finish'")
    if not s.at_kept_version():
        raise Stop("the working files are not the kept version. Run 'restore' first")
    if not st.get("final"):   # the rule and the cases are fixed before the first result
        rng = random.SystemRandom()
        seeds = [rng.randrange(10 ** 9, 2 * 10 ** 9) for _ in range(c["final_repeats"])]
        st["final"] = {"seeds": seeds, "done": False}
        s.append(type="plan", time=utc(), confidence=c["confidence"],
                 method="Paired with the original on the same cases, alternating order, "
                 + ("Student t interval" if len(seeds) < SMALL else "bootstrap interval"),
                 stopping_rule=f"exactly {len(seeds)} pairs on {'the search' if st['same'] else 'unused'} cases, tested once")
    elif st["final"].get("best", st["best"]) != st["best"]:
        raise Stop("the final test already started for another version")
    compare(s, "verify")
    report(s)


def finish(s, a):
    st = s.state
    if not st["runs"]:
        raise Stop("nothing was tried")
    if st["best"] != "original" and not st.get("final", {}).get("done") and not a.without_final:
        raise Stop("run 'final' first, or add --without-final to close the log without a verified result")
    e = {"type": "final", "time": utc(), "run": st.get("final", {}).get("run") or (st["best"] if st["best"] != "original" else str(st["runs"])), "summary": a.summary}
    if a.next:
        e["next_question"] = a.next
    if st["best"] != "original" and st["git"]:
        e["restore"] = f"git restore --source={s.ref(st['best'])} -- <changed files>"
    s.append(**e)
    report(s)


def restore(s, a):
    st = s.state
    vid = a.version or st["best"]
    if st["git"]:
        try:
            commit = s.git("rev-parse", "--verify", s.ref(vid))
        except Stop:
            raise Stop(f"there is no saved version {vid}")
    elif s.cfg.get("build"):
        raise Stop("this project is not in git, so only the built version is saved, not its source")
    elif vid not in st["versions"]:
        raise Stop(f"there is no saved version {vid}")
    st["restores"] = st.get("restores", 0) + 1
    backup = f"before-restore-{st['restores']}"
    if os.path.exists(s.artifact()):
        s.store(backup)
    s.snapshot(backup)
    s.save()
    if st["git"]:
        restore_source(s, s.ref(backup), commit)
    if vid in st["versions"]:
        s.unpack(vid)
    print(f"Restored version {vid}. To undo this, run 'restore {backup}'.")


def restore_source(s, have, want):
    """Change the working files from one snapshot to another, without touching the user's index."""
    changes = [l.split("\t", 1) for l in s.git("-c", "core.quotePath=false", "diff-tree", "-r", "--no-renames", "--name-status", have, want).splitlines()]
    write = [p for k, p in changes if k != "D"]
    for i in range(0, len(write), 200):
        s.git("restore", f"--source={want}", "--worktree", "--", *[":(literal,top)" + p for p in write[i:i + 200]])
    top = s.git("rev-parse", "--show-toplevel")
    for k, p in changes:
        if k == "D" and os.path.lexists(os.path.join(top, p)):
            os.remove(os.path.join(top, p))


def amend(s, a):
    st, field = s.state, a.field
    if st.get("final"):
        raise Stop("the final test has started. Criteria can no longer change")
    e = {"type": "amend", "time": utc(), "field": field, "reason": a.reason, "authorized_by": a.authorized_by}
    if field == "protected":
        before, after = st["protected"], s.protected()
        e["to"] = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
        st["protected"] = after
    else:
        try:
            to = None if a.to in (None, "none") else json.loads(a.to)
        except json.JSONDecodeError:
            raise Stop("--to must be a number, true, false or none")
        e["to"] = to
        if field in ("target", "mandatory"):
            st["cfg"][field] = to
        elif field == "budget.minutes" and to:
            began = parse(json.loads(open(s.log, encoding="utf-8").readline())["started"])
            st["deadline"] = e["deadline"] = utc(began + timedelta(minutes=to))
            st["cfg"]["budget"]["minutes"] = to
        elif field == "budget.iterations":
            st["cfg"]["budget"]["iterations"] = to
        elif field.startswith("margin:") and any(x["name"] == field[7:] for x in st["cfg"]["constraints"]):
            next(x for x in st["cfg"]["constraints"] if x["name"] == field[7:])["margin"] = to
        else:
            raise Stop("field must be target, mandatory, margin:<name>, budget.minutes, budget.iterations or protected")
    s.append(**e)
    print(f"Recorded. The report will show that {a.authorized_by} authorized this.")


def status(s, a):
    st = s.state
    print(f"Kept version: {st['best']}. Iterations: {st['tried']}. Final test: "
          + ("done" if st.get("final", {}).get("done") else "started, run 'final' to continue" if st.get("final") else "unused"))
    print(f"Deadline {st['deadline']}, {s.remaining() / 60:.1f} min left, {s.reserve() / 60:.1f} reserved for the final test.")
    changed = sorted(p for p, h in s.protected().items() if st["protected"].get(p) != h) + [p for p in st["protected"] if not os.path.exists(os.path.join(s.root, p))]
    print("Protected files: " + ("CHANGED: " + ", ".join(changed) if changed else "unchanged") + ". Log: unbroken.")


def report(s, quiet=False):
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report.py")
    p = subprocess.run([sys.executable, script, s.log], capture_output=True, text=True)
    if p.returncode:
        print("The report could not be written. " + p.stderr.strip()[-300:])
    elif not quiet:
        print(p.stdout.strip())


def main():
    ap = argparse.ArgumentParser(description="Run and record Hone experiments.")
    ap.add_argument("--root", default=".", help="project folder that holds .hone")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("start")
    p = sub.add_parser("try")
    p.add_argument("--change", required=True, help="one plain sentence: what the program now does differently")
    p.add_argument("--approach")
    p.add_argument("--why")
    p.add_argument("--predict")
    p.add_argument("--sweep", action="store_true", help="an automatic parameter trial")
    p.add_argument("--simplify", action="store_true", help="keep it if it is not measurably worse")
    p = sub.add_parser("lesson")
    p.add_argument("text")
    p.add_argument("--run")
    for name in ("checkpoint", "final", "status", "check"):
        sub.add_parser(name)
    p = sub.add_parser("finish")
    p.add_argument("--summary", required=True)
    p.add_argument("--next")
    p.add_argument("--without-final", action="store_true")
    p = sub.add_parser("restore")
    p.add_argument("version", nargs="?")
    p = sub.add_parser("amend")
    for k in ("field", "reason", "authorized-by"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--to")
    a = ap.parse_args()
    s = Session(a.root)
    locked = False
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        if not os.path.isdir(s.dir):
            raise Stop("no .hone folder here. Create .hone/config.json first, see references/runner.md")
        s.lock()
        locked = True
        if a.cmd != "start":
            s.open()
            with open(s.log, encoding="utf-8") as f:
                closed = json.loads(f.readlines()[-1])["type"] == "final"
            if closed and a.cmd not in ("status", "check", "restore"):
                raise Stop("this session is closed. Start a new one to continue")
        {"start": start, "try": attempt, "lesson": lesson, "checkpoint": checkpoint, "final": final, "finish": finish,
         "restore": restore, "amend": amend, "status": status, "check": status}[a.cmd](s, a)
        if a.cmd in ("start", "try", "checkpoint", "lesson", "amend"):
            report(s, quiet=True)
    except Stop as e:
        sys.exit(f"hone.py: {e}")
    except KeyboardInterrupt:
        sys.exit("hone.py: interrupted")
    finally:
        if locked:
            s.unlock()


if __name__ == "__main__":
    main()
