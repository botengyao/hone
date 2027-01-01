#!/usr/bin/env python3
"""Render a Hone run log (JSONL) as report.html, report.md and curve.svg.

Usage: python3 report.py .hone/runs.jsonl [--out DIR]

Standard library only. Verdicts are computed here from intervals, margins and
phases. They are never read from the log. See references/run-log.md.
"""
import argparse, hashlib, json, math, os, sys
from datetime import datetime
from html import escape

KINDS = ("score", "ratio", "percent", "difference")
PHASES = ("explore", "select", "verify")
DECISIONS = ("keep", "revise", "discard", "defer", "pending")
STATUSES = ("complete", "interrupted", "error")
ICON = {"verified": "✓", "pass": "✓", "ruled out": "✕", "fail": "✕", "unverified": "?", "provisional": "○", "none": "–"}
WINDOW = 10

TEXT = {  # key: (English, Chinese)
    "goal": ("Goal", "目标"), "iteration": ("Iteration", "迭代"), "count": ("Iterations", "迭代次数"), "baseline": ("Baseline", "起点"), "target": ("Target", "目标线"),
    "each": ("Each iteration", "单次迭代"), "avg": ("Average of the last 10", "最近 10 次平均"), "kept": ("Kept version, estimated", "当前保留的版本（估计值）"),
    "final_test": ("Final test on fresh data", "最终测试（全新数据）"), "no_final": ("No final test yet", "尚未做最终测试"),
    "vs": ("from {a} to {b}", "从 {a} 到 {b}"), "range": ("range {a} to {b}", "误差范围 {a} 到 {b}"), "exact": ("exact", "精确值"), "noci": ("no error range", "无误差范围"),
    "read": ("Hover or tap to see what each iteration changed. Numbers above the curve match the steps below.", "悬停或点按可查看每次迭代改了什么。曲线上方的编号对应下面的步骤。"),
    "log": ("The vertical scale is logarithmic.", "纵轴为对数刻度。"),
    "steps": ("What changed, step by step", "每一步改了什么"), "its": ("Iterations {a}–{b}", "第 {a}–{b} 次"), "it1": ("Iteration {a}", "第 {a} 次"),
    "trials": ("{n} tried, {k} kept", "试了 {n} 次，保留 {k} 次"), "dropped": ("No gain, dropped", "无提升，已放弃"), "noresult": ("No result", "无结果"),
    "stepnote": ("Gains are estimates from the search, so they need not add up to the final test. They also depend on the order of the steps.", "各步提升是搜索阶段的估计值，加起来不一定等于最终测试结果，也和先后顺序有关。"),
    "analysis": ("What the data says", "数据说明了什么"),
    "a_count": ("{n} scored iterations: {i} new ideas and {s} automatic parameter trials. {k} were kept.", "共 {n} 次计分迭代：{i} 次是新想法，{s} 次是自动调参。最终保留 {k} 次。"),
    "a_when": ("Half of the gain was in place by iteration {h}, and 90% by iteration {n}.", "一半的提升在第 {h} 次前就拿到了，90% 在第 {n} 次前拿到。"),
    "a_flat": ("Nothing was kept in the last {n} iterations. The search had levelled off.", "最后 {n} 次没有任何改动被保留，搜索已经进入平台期。"),
    "a_top": ("The largest single step: {t} ({g}).", "贡献最大的一步：{t}（{g}）。"),
    "a_limit": ("The final test closed {p}% of the gap between the starting point and “{n}”.", "最终测试补上了起点与“{n}”之间差距的 {p}%。"),
    "protected": ("What had to stay the same", "哪些不能变差"), "metric": ("Requirement", "要求"), "result": ("Result", "结果"), "measured": ("Measured change", "实测变化"), "margin": ("Accepted margin", "允许的退化"),
    "nomargin": ("None", "不允许退化"), "by": ("{m}, accepted by {w}", "{m}，由{w}认可"), "worse": ("{a} to {b} (positive is worse)", "{a} 到 {b}（正数表示变差）"), "unmeasured": ("Not measured", "未测量"),
    "all": ("Full log, {n} entries", "完整记录（{n} 条）"), "change": ("What changed", "改了什么"), "decision": ("Decision", "决定"), "learned": ("Learned", "学到什么"),
    "judged": ("How this was judged", "如何判定"), "conf": ("{c}% confidence. {m}. Stop rule: {s}.", "置信水平 {c}%。{m}。停止规则：{s}。"),
    "noplan": ("No rule for the final test has been logged, so every result is provisional.", "尚未记录最终测试的判定规则，因此所有结果都是暂定的。"),
    "workload": ("Measured on", "测量对象"), "amended": ("Criteria changed: {f}, {a} → {b}. Authorized by {w}. {r}", "标准变更：{f}，{a} → {b}。授权人：{w}。{r}"),
    "next": ("Next question", "下一个问题"), "restore": ("Restore this version", "恢复此版本"), "time": ("{u} of {t} minutes used", "已用 {u} / {t} 分钟"), "time1": ("{u} minutes used", "已用 {u} 分钟"),
    "keep": ("Kept", "保留"), "revise": ("Revised", "修改后再试"), "discard": ("Dropped", "放弃"), "defer": ("Deferred", "暂缓"), "pending": ("Tried", "已尝试"),
    "verified": ("Verified", "已验证"), "ruled out": ("Ruled out", "已排除"), "unverified": ("Unverified", "未验证"), "provisional": ("Provisional", "暂定"), "none": ("No result", "无结果"), "pass": ("Passed", "通过"), "fail": ("Failed", "未通过"),
    "S_progress": ("In progress", "进行中"), "S_yes": ("Improvement verified", "提升已验证"), "S_miss": ("Improvement verified, target not reached", "提升已验证，但未达到目标"),
    "S_unsure": ("Improvement verified, target unconfirmed", "提升已验证，目标尚不能确认"), "S_ask": ("Needs your decision", "需要你做决定"), "S_no": ("No qualifying change", "没有合格的改进"),
    "H_stopped": ("The final test could not finish: {e}", "最终测试未能完成：{e}"),
    "H_none": ("No version has been kept yet.", "还没有保留任何版本。"), "H_early": ("Early result, not yet tested on fresh data.", "这是早期结果，还没有用全新数据验证。"),
    "H_broken": ("Failed requirement: {n}.", "未通过的要求：{n}。"), "H_open": ("Not yet shown: {n}.", "尚未证明：{n}。"), "H_out": ("The final test found no improvement.", "最终测试没有发现提升。"), "H_un": ("The final test could not confirm an improvement.", "最终测试无法确认有提升。"),
    "W_sim": ("Simulated numbers. They do not come from real measurements.", "数字为模拟，并非真实测量。"),
    "W_plan": ("A final test ran before its decision rule was logged, so it cannot count as verified.", "有一次最终测试在记录判定规则之前就跑了，因此不能算作已验证。"),
    "W_late": ("The decision rule changed after final testing had started.", "最终测试开始后，判定规则又被修改过。"),
    "W_many": ("The final test was attempted {n} times. Repeated attempts make a lucky pass more likely.", "最终测试进行了 {n} 次。次数越多，越可能碰巧通过。"),
    "W_over": ("{n} iterations finished after the deadline.", "有 {n} 次迭代在截止时间之后才完成。"),
    "W_broken": ("The log was edited after it was recorded (line {n}). Nothing in it counts as verified.", "记录在生成后被改动过（第 {n} 行），其中任何结果都不算已验证。"),
    "W_blocked": ("Scoring was refused {n} times because protected files had changed: {f}.", "有 {n} 次因为受保护文件被改动而拒绝计分：{f}。"),
    "recorded": ("The runner measured and recorded every score. {p} evaluation files were checked before and after each iteration, and the log is unbroken.", "所有分数都由运行器实测并记录。每次迭代前后都检查了 {p} 个评测文件，记录没有断开。"),
    "typed": ("Scores were written to the log by hand, not recorded by the runner. Check them against the raw output.", "分数是手工写入记录的，不是由运行器测得。请对照原始输出核对。"),
    "W_applied": ("The change was applied although it did not qualify.", "改动不合格，却已被应用。"),
}


class LogError(Exception):
    pass


def need(obj, key, where):
    if obj.get(key) in (None, ""):
        raise LogError(f"{where}: missing '{key}'")
    return obj[key]


def number(x, where):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise LogError(f"{where}: expected a finite number, got {x!r}")
    return float(x)


def interval(pair, where):
    if not isinstance(pair, list) or len(pair) != 2:
        raise LogError(f"{where}: an interval is [low, high]")
    lo, hi = (number(v, where) for v in pair)
    if lo > hi:
        raise LogError(f"{where}: interval low is above high")
    return [lo, hi]


def when(text, where):
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        raise LogError(f"{where}: bad time {text!r}, use 2026-01-31T09:00:00Z")
    if t.tzinfo is None:
        raise LogError(f"{where}: time {text!r} needs a UTC marker, such as Z")
    return t


def load(path):
    with open(path, encoding="utf-8") as f:
        return read(f)


def read(lines):
    d = dict(start=None, runs=[], plans=[], amends=[], blocked=[], final=None, byid={}, broken=None)
    head = ""
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        w = f"line {n}"
        try:
            e = json.loads(line)
        except json.JSONDecodeError as err:
            raise LogError(f"{w}: not valid JSON ({err.msg})")
        if not isinstance(e, dict):
            raise LogError(f"{w}: expected a JSON object")
        if d["start"] is None and e.get("recorded_by") or d["start"] and d["start"].get("recorded_by"):
            body = json.dumps({k: v for k, v in e.items() if k != "chain"}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            head = hashlib.sha256((head + body).encode()).hexdigest()
            if e.get("chain") != head and d["broken"] is None:
                d["broken"] = n
        kind = need(e, "type", w)
        if kind not in ("start", "run", "plan", "amend", "lesson", "blocked", "final"):
            raise LogError(f"{w}: unknown type {kind!r}")
        if kind != "start" and d["start"] is None:
            raise LogError(f"{w}: the first entry must be 'start'")
        if d["final"]:
            raise LogError(f"{w}: nothing may follow 'final'")
        globals()["add_" + kind](d, e, w)
    if d["start"] is None:
        raise LogError("the log is empty")
    for r in d["runs"]:
        r["_broken"] = d["broken"] is not None
    return d


def add_lesson(d, e, w):
    run = d["byid"].get(str(need(e, "run", w)))
    if run is None:
        raise LogError(f"{w}: lesson for unknown run '{e['run']}'")
    run["learned"] = need(e, "text", w)


def add_blocked(d, e, w):
    d["blocked"].append(need(e, "files", w))


def add_start(d, e, w):
    if d["start"]:
        raise LogError(f"{w}: second 'start'. Use 'amend' to change criteria")
    for k in ("title", "goal", "metric", "effect", "started"):
        need(e, k, w)
    eff = e["effect"]
    if eff.get("kind") not in KINDS:
        raise LogError(f"{w}: effect.kind must be one of {', '.join(KINDS)}")
    if eff.get("better") not in ("higher", "lower"):
        raise LogError(f"{w}: effect.better must be higher or lower")
    if eff.get("target") is not None:
        eff["target"] = number(eff["target"], w)
    eff["_unit"] = eff.get("unit", e["metric"].get("unit", "")) if eff["kind"] in ("score", "difference") else ""
    eff["_zero"] = {"ratio": 1.0, "percent": 0.0, "difference": 0.0}.get(eff["kind"])
    if eff["kind"] == "score":
        eff["_zero"] = number(need(e["metric"], "baseline", f"{w}: metric"), w)
    when(e["started"], w)
    if e.get("deadline"):
        when(e["deadline"], w)
    names = [need(c, "name", w) for c in e.setdefault("constraints", [])]
    if len(names) != len(set(names)):
        raise LogError(f"{w}: constraint names must be unique")
    for c in e["constraints"]:
        if c.get("margin") is not None:
            number(c["margin"], w)
            need(c, "accepted_by", f"{w}: margin for '{c['name']}'")
    for r in e.setdefault("references", []):
        need(r, "name", w)
        r["value"] = number(need(r, "value", w), w)
    d["start"] = e


def add_plan(d, e, w):
    for k in ("confidence", "method", "stopping_rule"):
        need(e, k, w)
    e["_late"] = any(r["phase"] == "verify" for r in d["runs"])
    d["plans"].append(e)


def add_amend(d, e, w):
    for k in ("field", "reason", "authorized_by"):
        need(e, k, w)
    eff, field, to = d["start"]["effect"], e["field"], e.get("to")
    if field == "target":
        e["_from"], eff["target"] = eff.get("target"), None if to is None else number(to, w)
    elif field == "mandatory":
        e["_from"], eff["mandatory"] = bool(eff.get("mandatory")), bool(to)
    elif field.startswith("margin:"):
        c = next((c for c in d["start"]["constraints"] if c["name"] == field[7:]), None)
        if c is None:
            raise LogError(f"{w}: no constraint named '{field[7:]}'")
        e["_from"], c["margin"] = c.get("margin"), None if to is None else number(to, w)
        c["accepted_by"] = e["authorized_by"]
    elif field in ("protected", "budget.minutes", "budget.iterations"):
        e["_from"] = "…"
        if e.get("deadline"):
            when(e["deadline"], w)
            d["start"]["deadline"] = e["deadline"]
    else:
        raise LogError(f"{w}: field must be target, mandatory, margin:<name>, protected or budget.<limit>")
    d["amends"].append(e)


def add_run(d, e, w):
    runs, start = d["runs"], d["start"]
    e["id"] = str(e["id"]) if e.get("id") not in (None, "") else str(len(runs) + 1)
    w = f"{w} (run {e['id']})"
    if e["id"] in d["byid"]:
        raise LogError(f"{w}: id already used")
    for k, allowed, default in (("phase", PHASES, "explore"), ("status", STATUSES, "complete"),
                                ("decision", DECISIONS, "pending"), ("kind", ("idea", "sweep"), "idea")):
        e.setdefault(k, default)
        if e[k] not in allowed:
            raise LogError(f"{w}: {k} must be one of {', '.join(allowed)}")
    for k in ("parent", "candidate"):
        if e.get(k) is not None:
            e[k] = str(e[k])
            if e[k] not in d["byid"]:
                raise LogError(f"{w}: {k} '{e[k]}' is not an earlier run")
    if not e.get("candidate"):
        need(e, "change", w)
    else:
        e.setdefault("change", d["byid"][e["candidate"]]["change"])
    if not e.get("approach"):
        e["approach"] = runs[-1]["approach"] if runs else e["change"]
    e.setdefault("ci", None)
    if e["status"] == "complete":
        e["effect"] = number(need(e, "effect", w), w)
        if e.get("exact"):
            e["ci"] = [e["effect"]] * 2
        if e.get("ci") is not None:
            e["ci"] = interval(e["ci"], w)
            if not e["ci"][0] <= e["effect"] <= e["ci"][1]:
                raise LogError(f"{w}: effect is outside its own interval")
        if e.get("vs_baseline_ci") is not None:
            e["vs_baseline_ci"] = interval(e["vs_baseline_ci"], w)
        if e.get("baseline") is not None:
            e["baseline"] = number(e["baseline"], w)
        if e.get("gain") is not None:
            e["gain"] = number(e["gain"], w)
    else:
        e["effect"] = e["ci"] = None
    known = {c["name"] for c in start["constraints"]}
    for c in e.setdefault("checks", []):
        if need(c, "name", w) not in known:
            raise LogError(f"{w}: check '{c['name']}' is not in start.constraints")
        if c.get("ci") is not None:
            c["ci"] = interval(c["ci"], w)
        elif c.get("result") not in ("pass", "fail", "unknown"):
            raise LogError(f"{w}: check '{c['name']}' needs a result or a ci")
    if e.get("time"):
        t = when(e["time"], w)
        e["_over"] = bool(start.get("deadline")) and t > when(start["deadline"], w)
    e["_planned"], e["_x"] = bool(d["plans"]), len(runs) + 1
    d["byid"][e["id"]] = e
    runs.append(e)


def add_final(d, e, w):
    e["run"] = str(need(e, "run", w))
    if e["run"] not in d["byid"]:
        raise LogError(f"{w}: final run '{e['run']}' does not exist")
    need(e, "summary", w)
    if e.get("time"):
        when(e["time"], w)
    d["final"] = e


# ---------- verdicts ----------

def judge(run, eff):
    """Return (improvement, target) as verified, ruled out, unverified or provisional."""
    has = eff.get("target") is not None
    if run["status"] != "complete":
        return "none", "none"
    if run["phase"] != "verify":
        return "provisional", "provisional" if has else "none"
    if run.get("ci") is None or not run["_planned"] or run.get("_broken"):
        return "unverified", "unverified" if has else "none"
    sign = 1 if eff["better"] == "higher" else -1
    # A raw score is compared with a measured baseline, so it needs its own interval for the difference.
    diff, zero = (run.get("vs_baseline_ci"), 0.0) if eff["kind"] == "score" else (run["ci"], eff["_zero"])
    if diff is None:
        imp = "unverified"
    else:
        lo, hi = sorted(sign * (v - zero) for v in diff)
        imp = "verified" if lo > 0 else "ruled out" if hi <= 0 else "unverified"
    if not has:
        return imp, "none"
    lo, hi = sorted(sign * (v - eff["target"]) for v in run["ci"])
    return imp, "verified" if lo >= 0 else "ruled out" if hi < 0 else "unverified"


def judge_check(c, run, t):
    """Regression intervals are signed so that positive means worse."""
    got = next((x for x in run["checks"] if x["name"] == c["name"]), None)
    if got is None:
        return "unverified", t("unmeasured")
    if got.get("ci") is None:
        return {"pass": "pass", "fail": "fail", "unknown": "unverified"}[got["result"]], got.get("note", "")
    lo, hi = got["ci"]
    unit, limit = c.get("unit", "%"), c.get("margin") or 0.0
    return ("pass" if hi <= limit else "fail" if lo > limit else "unverified"), t("worse", a=signed(lo) + unit, b=signed(hi) + unit)


def outcome(d, t):
    run, eff = d["byid"][d["final"]["run"]], d["start"]["effect"]
    imp, tgt = judge(run, eff)
    checks = [judge_check(c, run, t)[0] for c in d["start"]["constraints"]]
    must = bool(eff.get("mandatory"))
    if imp != "verified" or "fail" in checks or (must and tgt == "ruled out"):
        return "S_no"
    if "unverified" in checks or (must and tgt == "unverified"):
        return "S_ask"
    return {"ruled out": "S_miss", "unverified": "S_unsure"}.get(tgt, "S_yes")


def current(d):
    if d["final"]:
        return d["byid"][d["final"]["run"]]
    done = [r for r in d["runs"] if r["status"] == "complete" and (r["phase"] == "verify" or r["decision"] == "keep")]
    return done[-1] if done else None


# ---------- numbers ----------

def num(x):
    a = abs(x)
    s = f"{x:,.0f}" if a >= 1000 else f"{x:.1f}" if a >= 10 else f"{x:.2f}"
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return "0" if s in ("-0", "") else s.replace("-", "−")


def signed(x):
    s = num(x)
    return "+" + s if x > 0 and s != "0" else s


def with_unit(s, u):
    return s + ("" if not u or u in ("%", "×") else " ") + u


def show(x, eff):
    k = eff["kind"]
    return num(x) + "×" if k == "ratio" else signed(x) + "%" if k == "percent" else with_unit(num(x) if k == "score" else signed(x), eff["_unit"])


def show_gain(g, eff):
    k = eff["kind"]
    if k == "ratio":
        return num(g) + "×"
    u = eff["_unit"]
    return signed(g) + "%" if k == "percent" else with_unit(signed(g), eff.get("gain_unit", u))


def step(prev, cur, kind):
    if kind == "ratio":
        return cur / prev if prev else 1.0
    if kind == "percent":
        return ((1 + cur / 100) / (1 + prev / 100) - 1) * 100 if prev != -100 else 0.0
    return cur - prev


def combine(gains, kind):
    if kind == "ratio":
        return math.prod(gains)
    if kind == "percent":
        return (math.prod(1 + g / 100 for g in gains) - 1) * 100
    return sum(gains)


def size(g, eff):
    """Additive size of a gain in the improving direction."""
    s = 1 if eff["better"] == "higher" else -1
    k = eff["kind"]
    return s * (math.log(g) if k == "ratio" and g > 0 else math.log(max(1e-9, 1 + g / 100)) if k == "percent" else g)


def set_gains(d):
    """Fill the gain of each kept search run against the version it replaced."""
    eff, prev = d["start"]["effect"], None
    for r in d["runs"]:
        if r["effect"] is None or r["decision"] != "keep" or r["phase"] == "verify" or r.get("candidate"):
            continue
        base = d["byid"][r["parent"]]["effect"] if r.get("parent") else prev
        r["_gain"] = r["gain"] if r.get("gain") is not None else step(eff["_zero"] if base is None else base, r["effect"], eff["kind"])
        prev = r["effect"]


def chapters(d):
    out = []
    for r in d["runs"]:
        if r["phase"] == "verify" or r.get("candidate"):
            continue
        if not out or out[-1]["name"] != r["approach"]:
            out.append(dict(name=r["approach"], runs=[]))
        out[-1]["runs"].append(r)
    for i, c in enumerate(out, 1):
        rs = c["runs"]
        kept = [r for r in rs if "_gain" in r]
        c.update(no=i, kept=len(kept), gain=combine([r["_gain"] for r in kept], d["start"]["effect"]["kind"]) if kept else None,
                 text=rs[0]["change"], learned=next((r["learned"] for r in reversed(rs) if r.get("learned")), ""),
                 scored=any(r["effect"] is not None for r in rs))
    return out


def facts(d, t):
    eff, runs = d["start"]["effect"], [r for r in d["runs"] if r["phase"] != "verify" and not r.get("candidate")]
    kept = [r for r in runs if "_gain" in r]
    n = len(runs)
    out = []
    if n:
        s = sum(r["kind"] == "sweep" for r in runs)
        out.append(t("a_count", n=n, i=n - s, s=s, k=len(kept)))
    total = sum(size(r["_gain"], eff) for r in kept)
    if len(kept) >= 4 and total > 0:
        acc, marks = 0, {}
        for r in kept:
            acc += size(r["_gain"], eff)
            for p in (.5, .9):
                if acc >= p * total:
                    marks.setdefault(p, r["id"])
        out.append(t("a_when", h=marks[.5], n=marks[.9]))
    if kept:
        gone = n - 1 - runs.index(kept[-1])
        if gone >= max(10, n * .1):
            out.append(t("a_flat", n=gone))
        c = max((c for c in chapters(d) if c["kept"]), key=lambda c: size(c["gain"], eff))
        if size(c["gain"], eff) > 0:
            out.append(t("a_top", t=c["name"], g=show_gain(c["gain"], eff)))
    run = current(d)
    if run and run["phase"] == "verify" and run["effect"] is not None:
        sign = 1 if eff["better"] == "higher" else -1
        for ref in d["start"]["references"]:
            gap = sign * (ref["value"] - eff["_zero"])
            if gap > 0 and ref.get("limit"):
                out.append(t("a_limit", p=num(round(100 * sign * (run["effect"] - eff["_zero"]) / gap)), n=ref["name"]))
    return out


def warnings(d, t):
    out, v = [], [r for r in d["runs"] if r["phase"] == "verify"]
    if d["start"].get("simulated"):
        out.append(t("W_sim"))
    if d["broken"]:
        out.append(t("W_broken", n=d["broken"]))
    if d["blocked"]:
        out.append(t("W_blocked", n=len(d["blocked"]), f=", ".join(sorted({x for b in d["blocked"] for x in b}))))
    if any(not r["_planned"] for r in v):
        out.append(t("W_plan"))
    if any(p["_late"] for p in d["plans"]):
        out.append(t("W_late"))
    if len(v) > 1:
        out.append(t("W_many", n=len(v)))
    over = sum(bool(r.get("_over")) for r in d["runs"])
    if over:
        out.append(t("W_over", n=over))
    if d["final"] and d["final"].get("applied") and outcome(d, t) in ("S_no", "S_ask"):
        out.append(t("W_applied"))
    return out


def error_range(run, eff, t):
    if run.get("ci") is None:
        return t("noci")
    lo, hi = run["ci"]
    return t("exact") if lo == hi else t("range", a=show(lo, eff), b=show(hi, eff))


def headline(d, t):
    eff, run = d["start"]["effect"], current(d)
    state = t(outcome(d, t)) if d["final"] else t("S_progress")
    if run is None or run["effect"] is None:
        return state, t("H_stopped", e=run.get("learned", "")) if run and run["phase"] == "verify" else t("H_none")
    name = d["start"]["metric"]["name"] if eff["kind"] == "score" else eff.get("name", d["start"]["metric"]["name"])
    before = run.get("baseline", eff["_zero"])
    text = f"{name}: {t('vs', a=show(before, eff), b=show(run['effect'], eff))} ({error_range(run, eff, t)})."
    if t.zh:
        text = text.replace(": ", "：").replace(" (", "（").replace(").", "）。")
    imp = judge(run, eff)[0]
    extra = [t({"provisional": "H_early", "ruled out": "H_out", "unverified": "H_un"}[imp])] if imp in ("provisional", "ruled out", "unverified") else []
    if run["phase"] == "verify":
        for v, key in (("fail", "H_broken"), ("unverified", "H_open")):
            names = [c["name"] for c in d["start"]["constraints"] if judge_check(c, run, t)[0] == v]
            if names:
                extra.append(t(key, n=("、" if t.zh else ", ").join(names)))
    return state, " ".join([text] + extra)


def used_time(d, t):
    s = d["start"]
    times = [when(x["time"], "log") for x in d["runs"] + ([d["final"]] if d["final"] else []) if x.get("time")]
    if not times:
        return ""
    t0 = when(s["started"], "start")
    u = max(0, (max(times) - t0).total_seconds() / 60)
    if s.get("deadline"):
        return t("time", u=num(round(u, 1)), t=num(round((when(s["deadline"], "start") - t0).total_seconds() / 60)))
    return t("time1", u=num(round(u, 1)))


# ---------- curve ----------

def ticks(lo, hi, n=5):
    raw = (hi - lo) / n or 1
    mag = 10 ** math.floor(math.log10(raw))
    st = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw * .999)
    k = math.ceil(lo / st - 1e-9)
    return [round(i * st, 10) for i in range(k, math.floor(hi / st + 1e-9) + 1)]


def curve(d, t):
    """Geometry in fractions of the plot, shared by the HTML and SVG versions."""
    eff, runs = d["start"]["effect"], d["runs"]
    done = [r for r in runs if r["effect"] is not None]
    if not done:
        return None
    search = [r for r in done if r["phase"] != "verify"]
    checks = [r for r in done if r["phase"] == "verify"]
    refs = [(t("baseline"), eff["_zero"])] + ([(t("target"), eff["target"])] if eff.get("target") is not None else [])
    many = len(search) >= 30
    # The bold line follows the kept version, so failed trials do not look like lost progress.
    avg, gains = [], []
    if any("_gain" in r for r in search):
        kind = eff["kind"]
        value = lambda: combine([eff["_zero"]] + gains, "difference" if kind == "score" else kind)
        for r in search:
            if "_gain" in r:
                avg.append((r["_x"], value()))
                gains.append(r["_gain"])
            avg.append((r["_x"], value()))
        avg.append((len(runs), value()))
    elif many:
        for i in range(len(search)):
            w = [r["effect"] for r in search[max(0, i - WINDOW + 1):i + 1]]
            avg.append((search[i]["_x"], sum(w) / len(w)))
    vals = [v for _, v in refs] + [v for _, v in avg] + [r["effect"] for r in done] + [v for r in checks for v in r["ci"] or []]
    if not many:
        vals += [v for r in search for v in r["ci"] or []]
    lo, hi = min(vals), max(vals)
    for r in d["start"]["references"]:   # distant references would flatten the curve; the footer still lists them
        if lo - .15 * (hi - lo) <= r["value"] <= hi + .15 * (hi - lo):
            refs.append((r["name"], r["value"]))
            lo, hi = min(lo, r["value"]), max(hi, r["value"])
    log = eff["kind"] == "ratio" and lo > 0 and hi / lo >= 20
    if log:
        lo, hi, f = lo / 1.2, hi * 1.2, math.log10
        marks = [m * 10.0 ** e for e in range(math.floor(f(lo)), math.ceil(f(hi)) + 1) for m in (1, 2, 5) if lo <= m * 10.0 ** e <= hi]
    else:
        pad = (hi - lo) * .06 or 1
        lo2 = lo - pad
        lo = 0 if lo >= 0 > lo2 else lo2
        hi, f = hi + pad, float
        marks = ticks(lo, hi)
    n = len(runs)
    X = lambda i: (i - .5) / n
    Y = lambda v: (f(v) - f(lo)) / (f(hi) - f(lo))
    st = max(1, int(ticks(0, n, 6)[1])) if n > 12 else 1
    xt = [(X(r["_x"]), r["id"]) for r in runs if n <= 12 or r["_x"] % st == 0 or r["_x"] == 1]
    ref_pts = sorted(((name, v, Y(v)) for name, v in refs), key=lambda r: r[2])
    lab, last = [], -1
    for name, v, y in ref_pts:   # keep right-hand labels from overlapping
        last = max(y, last + .105)
        lab.append([name, v, y, last])
    over = lab[-1][3] - 1.0
    if over > 0:
        for i in range(len(lab) - 1, -1, -1):
            cap = 1.0 if i == len(lab) - 1 else lab[i + 1][3] - .105
            lab[i][3] = min(lab[i][3], cap)
    steps, lastx = [], -1
    for c in chapters(d):
        x = X(c["runs"][0]["_x"])
        steps.append((x, c["no"], x - lastx >= .032, c["kept"] > 0))
        if x - lastx >= .032:
            lastx = x
    return dict(many=many, log=log, bold="kept" if gains else "avg", raw=[(X(r["_x"]), Y(r["effect"])) for r in search], avg=[(X(x), Y(v)) for x, v in avg],
                dots=[] if many else [(X(r["_x"]), Y(r["effect"]), r["decision"] == "keep", [Y(v) for v in r["ci"]] if r["ci"] else None) for r in search],
                checks=[(X(r["_x"]), Y(r["effect"]), [Y(v) for v in r["ci"]] if r["ci"] else None) for r in checks],
                refs=lab, xt=xt, yt=[(Y(v), show(v, eff)) for v in marks], steps=steps, n=n)


def path(points, w, h):
    return "M" + "L".join(f"{x * w:.2f},{(1 - y) * h:.2f}" for x, y in points)


def curve_svg(g, d, t):
    """Static light version for Markdown and pull requests."""
    W, H, L, R, T, B = 960, 420, 62, 170, 34, 46
    w, h, e = W - L - R, H - T - B, escape
    o = [f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {W} {H}' font-family='system-ui,-apple-system,Segoe UI,sans-serif' font-size='13'><rect width='{W}' height='{H}' fill='#fff'/><g transform='translate({L},{T})'>"]
    for y, s in g["yt"]:
        o.append(f"<path d='M0,{(1 - y) * h:.1f}H{w}' stroke='#e7e7e7'/><text x='-10' y='{(1 - y) * h + 4:.1f}' text-anchor='end' fill='#666'>{e(s)}</text>")
    for x, s in g["xt"]:
        o.append(f"<text x='{x * w:.1f}' y='{h + 20}' text-anchor='middle' fill='#666'>{e(s)}</text>")
    for x, no, lab, kept in g["steps"]:
        if lab:
            o.append(f"<text x='{x * w:.1f}' y='-12' text-anchor='middle' fill='{'#191919' if kept else '#8f8f8f'}'>{no}</text>")
    for name, v, y, ly in g["refs"]:
        o.append(f"<path d='M0,{(1 - y) * h:.1f}H{w}' stroke='#666' stroke-width='1.5' stroke-dasharray='6 4'/><text x='{w + 10}' y='{(1 - ly) * h + 4:.1f}' fill='#191919'>{e(name)} {e(show(v, d['start']['effect']))}</text>")
    if len(g["raw"]) > 1:
        o.append(f"<path d='{path(g['raw'], w, h)}' fill='none' stroke='#257de0' stroke-opacity='{.3 if g['many'] else .5}' stroke-width='1.2'/>")
    if g["avg"]:
        o.append(f"<path d='{path(g['avg'], w, h)}' fill='none' stroke='#257de0' stroke-width='3' stroke-linejoin='round'/>")
    for x, y, kept, ci in g["dots"]:
        c = "#257de0" if kept else "#8f8f8f"
        o.append(f"<circle cx='{x * w:.1f}' cy='{(1 - y) * h:.1f}' r='4.5' fill='{c if kept else '#fff'}' stroke='{c}' stroke-width='2'/>")
    for x, y, ci in g["checks"]:
        o.append(f"<path d='M{x * w:.1f},{(1 - y) * h - 8:.1f}l8,8l-8,8l-8,-8z' fill='#f47230' stroke='#fff' stroke-width='2'/>")
    o.append(f"<text x='{w / 2}' y='{h + 40}' text-anchor='middle' fill='#666'>{e(t('iteration'))}</text></g></svg>")
    return "".join(o)


def curve_html(g, d, t):
    eff, e = d["start"]["effect"], escape
    pc = lambda v: f"{100 * v:.3f}%"
    o = [f"<div class='key'><span><i class='ln thin'></i>{t('each')}</span>"]
    if g["avg"]:
        o.append(f"<span><i class='ln'></i>{t(g['bold'])}</span>")
    if g["checks"]:
        o.append(f"<span><i class='dia'></i>{t('final_test')}</span>")
    o.append("</div><div class='frame'><div class='plot' tabindex='0' role='slider' aria-label='" + e(t("iteration"), True) + f"' aria-valuemin='1' aria-valuemax='{g['n']}' aria-valuenow='{g['n']}'>")
    o += [f"<div class='gl' style='bottom:{pc(y)}'><span>{e(s)}</span></div>" for y, s in g["yt"]]
    o += [f"<div class='rf' style='bottom:{pc(y)}'></div><div class='rl' style='bottom:{pc(ly)}'>{e(name)} <b>{e(show(v, eff))}</b></div>" for name, v, y, ly in g["refs"]]
    o += [f"<span class='xt' style='left:{pc(x)}'>{e(s)}</span>" for x, s in g["xt"]]
    o += [f"<span class='no{'' if kept else ' off'}' style='left:{pc(x)}'>{no if lab else ''}</span>" for x, no, lab, kept in g["steps"]]
    o.append("<svg viewBox='0 0 1000 1000' preserveAspectRatio='none' aria-hidden='true'>")
    if len(g["raw"]) > 1:
        o.append(f"<path class='raw{'' if g['many'] else ' few'}' d='{path(g['raw'], 1000, 1000)}'/>")
    if g["avg"]:
        o.append(f"<path class='avg' d='{path(g['avg'], 1000, 1000)}'/>")
    o.append("</svg>")
    bar = lambda x, ci, c: f"<i class='ci {c}' style='left:{pc(x)};bottom:{pc(ci[0])};height:{pc(ci[1] - ci[0])}'></i>" if ci else ""
    o += [bar(x, ci, "" if kept else "off") + f"<i class='dot{'' if kept else ' off'}' style='left:{pc(x)};bottom:{pc(y)}'></i>" for x, y, kept, ci in g["dots"]]
    o += [bar(x, ci, "chk") + f"<i class='dia at' style='left:{pc(x)};bottom:{pc(y)}'></i>" for x, y, ci in g["checks"]]
    o.append(f"<i class='cross' hidden></i></div></div><p class='xl'>{t('iteration')}</p>")
    return "".join(o)


CSS = """
:root{color-scheme:light;--page:#f9f9f9;--card:#fff;--ink:#191919;--ink2:#666;--grid:#ececec;--axis:#c2c2c2;--off:#8f8f8f;--blue:#257de0;--org:#f47230;--line:rgba(11,11,11,.1);--good:#006c10;--bad:#b32a2b;--warn:#7a5200}
@media(prefers-color-scheme:dark){:root:where(:not([data-theme=light])){color-scheme:dark;--page:#0b0b0b;--card:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#2b2b2b;--axis:#474747;--off:#858585;--blue:#338ced;--org:#e76624;--line:rgba(255,255,255,.1);--good:#53c556;--bad:#f07a7a;--warn:#fbb315}}
:root[data-theme=dark]{color-scheme:dark;--page:#0b0b0b;--card:#191919;--ink:#efefef;--ink2:#9c9c9c;--grid:#2b2b2b;--axis:#474747;--off:#858585;--blue:#338ced;--org:#e76624;--line:rgba(255,255,255,.1);--good:#53c556;--bad:#f07a7a;--warn:#fbb315}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);font:15px/1.6 system-ui,-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 16px 64px}h1{font-size:26px;line-height:1.3;margin:0}h2{font-size:18px;margin:36px 0 10px}p{margin:6px 0}.mut{color:var(--ink2);font-size:13px}
.lead{font-size:17px;margin:14px 0 18px}.lead b{display:block;font-size:20px}.warn{border-left:3px solid var(--warn);padding:4px 12px;margin:10px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px}.scroll{overflow-x:auto}
.key{display:flex;flex-wrap:wrap;gap:4px 20px;font-size:13px;color:var(--ink2)}.key span{display:flex;align-items:center;gap:7px}.ln{width:20px;height:3px;border-radius:2px;background:var(--blue)}.ln.thin{height:1.5px;opacity:.45}
.dia{width:11px;height:11px;background:var(--org);transform:rotate(45deg);border-radius:1px}
.frame{padding:34px 150px 28px 54px}.plot{position:relative;height:340px;outline:none;touch-action:pan-y;cursor:crosshair}.plot:focus-visible{box-shadow:0 0 0 2px var(--blue)}.plot svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.plot path{fill:none;stroke:var(--blue);vector-effect:non-scaling-stroke;stroke-linejoin:round;stroke-linecap:round}.raw{stroke-width:1.2;opacity:.32}.raw.few{opacity:.5}.avg{stroke-width:3}
.gl,.rf{position:absolute;left:0;right:0;height:0}.gl{border-top:1px solid var(--grid)}.gl span{position:absolute;right:100%;margin-right:10px;transform:translateY(-50%);font-size:12px;color:var(--ink2);white-space:nowrap;font-variant-numeric:tabular-nums}
.rf{height:1.5px;margin-bottom:-.75px;background:repeating-linear-gradient(90deg,var(--ink2) 0 6px,transparent 6px 10px)}.rl{position:absolute;left:100%;margin-left:10px;transform:translateY(50%);font-size:12px;line-height:1.25;width:138px}
.xt{position:absolute;top:100%;margin-top:8px;transform:translateX(-50%);font-size:12px;color:var(--ink2);font-variant-numeric:tabular-nums}.xl{text-align:center;font-size:13px;color:var(--ink2);margin:0}
.no{position:absolute;bottom:100%;margin-bottom:5px;transform:translateX(-50%);font-size:12px;font-weight:600;padding-bottom:0}.no:after{content:"";position:absolute;left:50%;top:100%;height:5px;border-left:1.5px solid currentColor}.no:empty{height:0}.no.off{color:var(--off);font-weight:400}
.dot,.dia.at,.ci{position:absolute}.dot{width:11px;height:11px;margin:0 0 -5.5px -5.5px;border-radius:50%;background:var(--blue);border:2px solid var(--blue);box-shadow:0 0 0 2px var(--card)}.dot.off{background:var(--card);border-color:var(--off)}
.dia.at{width:13px;height:13px;margin:0 0 -6.5px -6.5px;box-shadow:0 0 0 2px var(--card)}.ci{width:2px;margin-left:-1px;background:var(--blue)}.ci.off{background:var(--off)}.ci.chk{background:var(--org)}
.cross{position:absolute;top:0;bottom:0;width:1px;background:var(--ink2)}[hidden]{display:none!important}
.foot{display:flex;flex-wrap:wrap;gap:10px 36px;margin:14px -18px -18px;padding:12px 18px;border-top:1px solid var(--line)}.foot span{display:block;color:var(--ink2);font-size:13px}.foot b{font-size:20px}
.st{display:grid;grid-template-columns:28px 1fr minmax(110px,190px);gap:4px 12px;padding:14px 0;border-bottom:1px solid var(--grid)}.st:first-child{padding-top:0}.st:last-of-type{border:0}.st>.n{font-weight:600;font-size:17px}.st h3{font-size:16px;margin:0;line-height:1.4}.st .g{text-align:right}.st .g b{font-size:17px}.st.off .n,.st.off h3{color:var(--ink2);font-weight:500}
.bar{height:8px;margin:6px 0 0 auto;background:var(--blue);border-radius:4px 0 0 4px;min-width:2px}
ul{margin:0;padding-left:20px}li{margin:4px 0}table{border-collapse:collapse;width:100%;font-size:14px}th{text-align:left;font-weight:500;color:var(--ink2);font-size:13px}th,td{padding:7px 12px 7px 0;border-bottom:1px solid var(--grid);vertical-align:top}tr:last-child td{border:0}.nw{white-space:nowrap;font-variant-numeric:tabular-nums}
.v{white-space:nowrap}.good{color:var(--good)}.badc{color:var(--bad)}.warnc{color:var(--warn)}summary{cursor:pointer;font-size:18px;font-weight:600;margin:36px 0 10px}code{font:13px ui-monospace,Menlo,Consolas,monospace;overflow-wrap:anywhere}
#tip{position:fixed;max-width:320px;background:var(--card);border:1px solid var(--axis);border-radius:8px;padding:8px 11px;font-size:13px;line-height:1.45;pointer-events:none;box-shadow:0 4px 14px rgba(0,0,0,.16);z-index:9}#tip b{display:block;font-size:16px}#tip span{display:block}#tip span:last-child{color:var(--ink2)}
@media(max-width:640px){.frame{padding:34px 4px 28px 44px}.plot{height:270px}.rl{left:auto;right:4px;margin:0;width:auto;transform:none;padding:0 4px;background:color-mix(in srgb,var(--card) 80%,transparent);font-size:11px;pointer-events:none}.st{grid-template-columns:22px 1fr}.st .g{grid-column:2;text-align:left}.bar{margin-left:0;border-radius:0 4px 4px 0}}
"""

JS = """
const D=JSON.parse(document.getElementById('data').textContent),p=document.querySelector('.plot'),t=document.getElementById('tip'),c=p.querySelector('.cross');let n=D.length;
function at(i){n=Math.max(1,Math.min(D.length,i));const r=D[n-1],b=p.getBoundingClientRect(),x=(n-.5)/D.length;c.hidden=t.hidden=false;c.style.left=100*x+'%';
t.replaceChildren(...r.map((s,k)=>{const e=document.createElement(k?'span':'b');e.textContent=s;return e}));p.setAttribute('aria-valuenow',n);p.setAttribute('aria-valuetext',r.join('. '));
let l=b.left+x*b.width+14;if(l+t.offsetWidth>innerWidth-8)l=Math.max(8,b.left+x*b.width-t.offsetWidth-14);t.style.left=l+'px';t.style.top=(innerWidth<640?Math.min(b.bottom+34,innerHeight-t.offsetHeight-8):Math.max(8,b.top+16))+'px'}
const off=()=>{c.hidden=t.hidden=true},mv=e=>{const b=p.getBoundingClientRect();at(Math.floor((e.clientX-b.left)/b.width*D.length)+1)};
p.addEventListener('pointermove',mv);p.addEventListener('pointerdown',mv);p.addEventListener('pointerleave',off);p.addEventListener('blur',off);p.addEventListener('focus',()=>{if(p.matches(':focus-visible'))at(n)});
p.addEventListener('keydown',e=>{const k={ArrowLeft:n-1,ArrowRight:n+1,PageDown:n-10,PageUp:n+10,Home:1,End:D.length}[e.key];if(k!==undefined){e.preventDefault();at(k)}else if(e.key==='Escape')off()});
"""


def badge(v, t):
    c = {"verified": "good", "pass": "good", "ruled out": "badc", "fail": "badc", "unverified": "warnc"}.get(v, "")
    return f"<span class='v {c}'>{ICON[v]} {t(v)}</span>"


def its(c, t):
    a, b = c["runs"][0]["id"], c["runs"][-1]["id"]
    return t("it1", a=a) if a == b else t("its", a=a, b=b)


def page(d, t):
    s, eff, run, e = d["start"], d["start"]["effect"], current(d), escape
    state, text = headline(d, t)
    g = curve(d, t)
    o = [f"<!DOCTYPE html><html lang='{'zh-CN' if t.zh else 'en'}'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(s['title'])}</title><style>{CSS}</style></head><body><main>"
         f"<h1>{e(s['title'])}</h1><p class='mut'>{t('goal')}{t.colon}{e(s['goal'])}</p><div class='lead'><b>{e(state)}</b>{e(text)}</div>"]
    o += [f"<p class='warn'>{e(x)}</p>" for x in warnings(d, t)]
    if g:
        last = next((r for r in reversed(d["runs"]) if r["phase"] == "verify" and r["effect"] is not None), None)
        o.append(f"<div class='card'>{curve_html(g, d, t)}<div class='foot'><div><span>{t('baseline')}</span><b>{e(show(eff['_zero'], eff))}</b></div>")
        o.append(f"<div><span>{t('final_test')}</span><b>{e(show(last['effect'], eff))}</b></div>" if last else f"<div><span>{t('final_test')}</span><b>–</b></div>")
        if eff.get("target") is not None:
            o.append(f"<div><span>{t('target')}</span><b>{e(show(eff['target'], eff))}</b></div>")
        o += [f"<div><span>{e(r['name'])}</span><b>{e(show(r['value'], eff))}</b></div>" for r in s["references"]]
        o.append(f"<div><span>{t('count')}</span><b>{sum(r['phase'] != 'verify' and not r.get('candidate') for r in d['runs'])}</b></div></div></div><p class='mut'>{t('read')}{' ' + t('log') if g['log'] else ''}</p>")
    ch = chapters(d)
    if ch:
        big = max([size(c["gain"], eff) for c in ch if c["kept"]] + [1e-9])
        o.append(f"<h2>{t('steps')}</h2><div class='card'>")
        for c in ch:
            if c["kept"]:
                got = f"<b>{e(show_gain(c['gain'], eff))}</b><div class='bar' style='width:{max(0, size(c['gain'], eff)) / big * 100:.0f}%'></div>"
            else:
                got = f"<span class='mut'>{t('dropped' if c['scored'] else 'noresult')}</span>"
            o.append(f"<div class='st{'' if c['kept'] else ' off'}'><div class='n'>{c['no']}</div><div><h3>{e(c['text'])}</h3><p class='mut'>{e(its(c, t))} · {t('trials', n=len(c['runs']), k=c['kept'])}</p>{'<p>' + e(c['learned']) + '</p>' if c['learned'] else ''}</div><div class='g'>{got}</div></div>")
        o.append(f"<p class='mut'>{t('stepnote')}</p></div>")
    fs = facts(d, t)
    f = d["final"]
    if fs or f:
        o.append(f"<h2>{t('analysis')}</h2><div class='card'>" + (f"<p>{e(f['summary'])}</p>" if f else "") + "<ul>" + "".join(f"<li>{e(x)}</li>" for x in fs) + "</ul>")
        if f and f.get("next_question"):
            o.append(f"<p><b>{t('next')}{t.colon}</b>{e(f['next_question'])}</p>")
        if f and f.get("restore"):
            o.append(f"<p><b>{t('restore')}{t.colon}</b><code>{e(f['restore'])}</code></p>")
        o.append("</div>")
    if s["constraints"]:
        o.append(f"<h2>{t('protected')}</h2><div class='card scroll'><table><tr><th>{t('metric')}</th><th>{t('result')}</th><th>{t('measured')}</th><th>{t('margin')}</th></tr>")
        for c in s["constraints"]:
            v, m = judge_check(c, run, t) if run else ("unverified", t("unmeasured"))
            lim = t("by", m=num(c["margin"]) + c.get("unit", "%"), w=c["accepted_by"]) if c.get("margin") is not None else t("nomargin")
            o.append(f"<tr><td>{e(c['name'])}</td><td>{badge(v, t)}</td><td>{e(m) or '–'}</td><td>{e(lim)}</td></tr>")
        o.append("</table></div>")
    if d["runs"]:
        o.append(f"<details{' open' if len(d['runs']) <= 15 else ''}><summary>{t('all', n=len(d['runs']))}</summary><div class='card scroll'><table><tr><th>#</th><th>{t('change')}</th><th>{t('result')}</th><th>{t('decision')}</th><th>{t('learned')}</th></tr>")
        for r in d["runs"]:
            res = show(r["effect"], eff) if r["effect"] is not None else t("none")
            bad = [c["name"] for c in s["constraints"] if any(x["name"] == c["name"] for x in r["checks"]) and judge_check(c, r, t)[0] == "fail"]
            note = " ".join(x for x in ([t("H_broken", n=", ".join(bad))] if bad else []) + [r.get("learned", "")] if x)
            dec = badge(judge(r, eff)[0], t) if r["phase"] == "verify" else t(r["decision"])
            o.append(f"<tr><td class='nw'>{e(r['id'])}</td><td>{e(r['change'])}</td><td class='nw'>{e(res)}</td><td class='nw'>{dec}</td><td>{e(note)}</td></tr>")
        o.append("</table></div></details>")
    o.append(f"<h2>{t('judged')}</h2><div class='card'>")
    o += [f"<p>{e(t('conf', c=p['confidence'], m=p['method'], s=p['stopping_rule']))}</p>" for p in d["plans"]] or [f"<p>{t('noplan')}</p>"]
    o += [f"<p>{e(t('amended', f=a['field'], a=a['_from'], b=a.get('to'), w=a['authorized_by'], r=a['reason']))}</p>" for a in d["amends"]]
    if not d["broken"]:
        o.append(f"<p>{e(t('recorded', p=s.get('protected', 0)) if s.get('recorded_by') else t('typed'))}</p>")
    if s.get("workload"):
        o.append(f"<p>{t('workload')}{t.colon}{e(s['workload'])}</p>")
    u = used_time(d, t)
    o.append((f"<p>{e(u)}</p>" if u else "") + "</div></main>")
    if g:
        rows = [[show(r["effect"], eff) if r["effect"] is not None else t("none"), r["change"],
                 f"{t('it1', a=r['id'])} · {t('final_test') if r['phase'] == 'verify' else t(r['decision'])}"] for r in d["runs"]]
        o.append(f"<div id='tip' hidden></div><script type='application/json' id='data'>{json.dumps(rows, ensure_ascii=False).replace('<', chr(92) + 'u003c')}</script><script>{JS}</script>")
    return "".join(o) + "</body></html>"


def cell(x):
    return escape(str(x), False).replace("|", "\\|").replace("\n", " ")


def markdown(d, t, g):
    s, eff, run = d["start"], d["start"]["effect"], current(d)
    state, text = headline(d, t)
    o = [f"# {cell(s['title'])}", "", f"**{state}** {cell(text)}", "", f"{t('goal')}{t.colon}{cell(s['goal'])}", ""]
    for w in warnings(d, t):
        o += [f"> ⚠️ {cell(w)}", ""]
    if g:
        o += [f"![{cell(s['title'])}](curve.svg)", ""]
    o += [f"## {t('steps')}", "", f"| # | {t('iteration')} | {t('change')} | {t('result')} | {t('learned')} |", "|---|---|---|---|---|"]
    for c in chapters(d):
        got = show_gain(c["gain"], eff) if c["kept"] else t("dropped" if c["scored"] else "noresult")
        o.append(f"| {c['no']} | {cell(its(c, t))} | {cell(c['text'])} | {got} | {cell(c['learned'])} |")
    o += ["", t("stepnote"), "", f"## {t('analysis')}", ""]
    if d["final"]:
        o += [cell(d["final"]["summary"]), ""]
    o += [f"- {cell(x)}" for x in facts(d, t)]
    if s["constraints"] and run:
        o += ["", f"## {t('protected')}", "", f"| {t('metric')} | {t('result')} | {t('measured')} |", "|---|---|---|"]
        for c in s["constraints"]:
            v, m = judge_check(c, run, t)
            o.append(f"| {cell(c['name'])} | {ICON[v]} {t(v)} | {cell(m) or '–'} |")
    if not d["broken"]:
        o += ["", cell(t("recorded", p=s.get("protected", 0)) if s.get("recorded_by") else t("typed"))]
    o += [""] + [f"- {cell(t('amended', f=a['field'], a=a['_from'], b=a.get('to'), w=a['authorized_by'], r=a['reason']))}" for a in d["amends"]]
    return "\n".join(o).rstrip() + "\n"


def translator(lang):
    zh = str(lang or "en").lower().startswith("zh")

    def t(key, **k):
        return TEXT[key][zh].format(**k)
    t.zh, t.colon = zh, "：" if zh else ": "
    return t


def main():
    ap = argparse.ArgumentParser(description="Render a Hone run log as HTML, Markdown and SVG.")
    ap.add_argument("log")
    ap.add_argument("--out", help="output folder (default: next to the log)")
    a = ap.parse_args()
    out = a.out or os.path.dirname(os.path.abspath(a.log))
    try:
        d = load(a.log)
        t = translator(d["start"].get("lang"))
        set_gains(d)
        g = curve(d, t)
        files = {"report.html": page(d, t), "report.md": markdown(d, t, g)}
        if g:
            files["curve.svg"] = curve_svg(g, d, t)
    except (LogError, OSError) as err:
        sys.exit(f"report.py: {err}")
    os.makedirs(out, exist_ok=True)
    for name, body in files.items():
        tmp = os.path.join(out, name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(body)
        os.replace(tmp, os.path.join(out, name))
    print(" ".join(headline(d, t)))
    print(os.path.join(out, "report.html"))


if __name__ == "__main__":
    main()
