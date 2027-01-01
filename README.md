# Hone

English | [简体中文](README.zh-CN.md)

**Measured experiments for coding agents.** Give your agent a goal in one sentence. It tries ideas, scores each one, keeps what works and tests the result on data it has not seen.

## Demos

### Golf swing detection

[On a String](https://github.com/from-idea-to-product/on-a-string), an iPhone app that finds golf swings in practice videos, runs every detection change through Hone. On eight real practice sessions:

| Goal | Before | After |
|---|---|---|
| Practice swings kept by mistake | 9 | 0 |
| Shots kept without any sound | 68 of 100 | 97 of 101 |
| Time to analyze a practice, on a Mac | 124 s | 13 s |

All eight sessions come from one right-handed golfer at night, and the app was tuned on these same recordings. Expect weaker results elsewhere.

### A cheaper HTTP/2 codec

[oghttp2 in Envoy](https://github.com/botengyao/envoy/pull/1748) went from using 12% more CPU than nghttp2 to 2.41× less in the codec, and 1.30× less in the whole proxy. The gain is verified, but the 10× target was not reached.

![CPU efficiency against nghttp2 over 28 iterations, from 0.89x to 2.41x, with the target at 10x](docs/oghttp2.svg)

Dots are measurements, the line is a running estimate and the diamond is the final test. The run began with a 100× target, lowered to 10× afterwards.

## The idea

**Hone is reinforcement learning on code. The code is the model.**

Deep RL improves a neural network by adjusting its weights. Hone runs the same loop of act, score and update, but what it updates is your program:

| Reinforcement learning | Hone |
|---|---|
| Policy, the model being trained | Your code |
| Environment | Your benchmark, test data or simulator |
| Reward | The score, plus checks on what must not get worse |
| Update | A code edit |
| Experience | The log of every attempt, including failures |
| Not forgetting | Each fixed failure becomes a test |
| Regularization | Removing rules that no longer earn their place |
| Held-out evaluation | One final test on unused data |

There are no gradients. A coding agent reads the failures, works out the cause and writes the next version, so one update can replace a whole algorithm. The result is ordinary code that you can read, review, test and revert, and it runs without the agent.

As in any RL, a weak reward gets exploited. That is why Hone is strict about scoring and free about ideas. It is also limited to what code can express: for open-ended perception or language, a neural network is often the better model.

## Install

| Agent | Command |
|---|---|
| Any agent that reads skills | `npx skills add botengyao/hone` |
| Claude Code | `claude plugin marketplace add botengyao/hone`<br>`claude plugin install hone@botengyao` |
| Codex | `codex plugin marketplace add botengyao/hone`<br>`codex plugin add hone@botengyao` |

Or copy [`skills/hone`](skills/hone) into your agent's skills folder. The scripts need Python 3.9 or later and nothing else.

## Use

```text
Use hone to make request parsing twice as fast without using more memory.
```

```text
Use hone to raise the cache hit rate. Run 200 iterations.
```

Without a budget, it stops after about two hours. It works best when you can measure the result with one command in seconds. Skip it for ordinary bug fixes and refactors.

## Use cases

Hone fits when a command can score a version and better means a number. Some candidates:

| Area | What the agent improves | What scores it |
|---|---|---|
| Speed and cost | Parsers, queries, hot paths, build times | Time, memory or CPU at the same output |
| Detection rules | Finding events in video, audio, logs or sensor data | Misses and false alarms on labeled data |
| Systems policies | Caching, scheduling, load balancing, autoscaling | Replayed production traffic |
| Algorithm discovery | Packing, routing, compression, search heuristics | Solution quality on a benchmark set |
| Control | Game bots, robot gaits, controllers | Episode reward in a simulator |
| Data extraction | Parsing messy documents, matching records | Accuracy per field |
| LLM pipelines | Prompts, retrieval, tool choice | Pass rate on an evaluation set |

So far only detection and speed have measured results, shown above. The rest are ideas to try.

## What it does

![How Hone works: define success, build a fast loop, then repeat search, edit, score and absorb, and test once on unused data](docs/method.svg)

1. **Defines success.** Records the starting point, the target and what must not get worse.
2. **Builds a fast loop.** A small runner builds, scores and logs each version with one command.
3. **Searches.** Finds which stage limits the result, sketches different approaches and tries at least three.
4. **Absorbs and compresses.** Turns fixed failures into tests, then removes changes that no longer earn their place.
5. **Tests once on unused data** and delivers one of three answers: verified, needs your decision, or no qualifying change.

## What keeps it honest

Every experiment goes through `scripts/hone.py`, so the agent does not type in scores or times. The runner:

- refuses to score when your tests, the scoring or the log have changed
- records crashes and stopped runs, not only successes
- draws new cases for the final test and runs it once
- starts one clock, shows any extension in the report, and keeps enough time for the final test

These are guard rails, not a security boundary. An agent with full access to your files could still delete the log and start over, and no runner can tell whether your score measures the right thing. When the stakes are high, run the final test yourself. [How the runner works](skills/hone/references/runner.md)

## The report

Every iteration is logged to `.hone/runs.jsonl`. A script turns the log into `report.html`, an interactive curve that shows what each iteration changed, and into `report.md` and `curve.svg` for pull requests.

The script works out the verdicts from the logged measurements. The agent cannot mark its own result as verified. If scores were typed in by hand, the report says so.

## Limits

- There is no controlled comparison yet between an agent with Hone and the same agent without it.
- It makes results more trustworthy. Good ideas still depend on the model and on what it knows about your project.
- Slow builds limit the search. At five minutes per iteration, 200 iterations take about 17 hours.

## Credits

Hone builds on Heuristic Learning, from Jiayi Weng's [Learning Beyond Gradients](https://trinkle23897.github.io/learning-beyond-gradients/) and [Beating Neural Nets with Code](https://trinkle23897.github.io/beating-neural-nets/). The iteration curve is inspired by the charts in the second article.

## License

[MIT](LICENSE)
