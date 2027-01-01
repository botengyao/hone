# Hone

English | [简体中文](README.zh-CN.md)

**Measured experiments for coding agents.** Give your agent a goal in one sentence. It tries ideas, scores each one, keeps what works and tests the result on data it has not seen.

## Results

[On a String](https://github.com/from-idea-to-product/on-a-string), an iPhone app that finds golf swings in practice videos, runs every detection change through Hone. On eight real practice sessions:

| Goal | Before | After |
|---|---|---|
| Practice swings kept by mistake | 9 | 0 |
| Shots kept without any sound | 68 of 100 | 97 of 101 |
| Time to analyze a practice, on a Mac | 124 s | 13 s |

## Install

| Agent | Command |
|---|---|
| Any agent that reads skills | `npx skills add botengyao/hone` |
| Claude Code | `claude plugin marketplace add botengyao/hone`<br>`claude plugin install hone@botengyao` |
| Codex | `codex plugin marketplace add botengyao/hone`<br>`codex plugin add hone@botengyao` |

Or copy [`skills/hone`](skills/hone) into your agent's skills folder. The report needs Python 3.9 or later and nothing else.

## Use

```text
Use hone to make request parsing twice as fast without using more memory.
```

```text
Use hone to raise the cache hit rate. Run 200 iterations.
```

Without a budget, it stops after about two hours. It works best when you can measure the result with one command in seconds. Skip it for ordinary bug fixes and refactors.

## What it does

1. **Defines success.** Records the starting point, the target and what must not get worse.
2. **Builds a fast loop.** One command builds, scores and logs each version.
3. **Searches.** Finds which stage limits the result, sketches different approaches and tries at least three.
4. **Absorbs and compresses.** Turns fixed failures into tests, then removes changes that no longer earn their place.
5. **Tests once on unused data** and delivers one of three answers: verified, needs your decision, or no qualifying change.

Some rules always hold. The agent may not change your tests or scoring, relax the target, call an early result verified or hide a failed attempt.

## The report

Every iteration is logged to `.hone/runs.jsonl`. A script turns the log into `report.html`, an interactive curve that shows what each iteration changed, and into `report.md` and `curve.svg` for pull requests.

The script works out the verdicts from the logged measurements. In the report, the agent cannot mark its own result as verified. It can still log a wrong number, so check the raw data when the result matters.

## Limits

- There is no controlled comparison yet between an agent with Hone and the same agent without it.
- It makes results more trustworthy. Good ideas still depend on the model and on what it knows about your project.
- Slow builds limit the search. At five minutes per iteration, 200 iterations take about 17 hours.

## Credits

Hone builds on Heuristic Learning, from Jiayi Weng's [Learning Beyond Gradients](https://trinkle23897.github.io/learning-beyond-gradients/) and [Beating Neural Nets with Code](https://trinkle23897.github.io/beating-neural-nets/). The iteration curve is inspired by the charts in the second article.

## License

[MIT](LICENSE)
