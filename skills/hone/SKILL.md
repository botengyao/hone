---
name: hone
description: Improve a program through measured experiments. Use for a one-line optimization goal, recurring decision errors, algorithm discovery, or a stalled search. Skip routine edits and explanation-only requests.
---

# Hone

One sentence from the user is enough. Inspect the project, infer the goal and what must not get worse, run the experiments and deliver a working change. Ask only when a missing decision or permission blocks progress. Scale the effort to the stakes and the uncertainty.

Be strict about whether a result is true and free about how to reach it. The agent does the research. The finished program must work without the agent.

## Hard rules

These always hold. Everything else is a default: adapt it when the task calls for it, and log why.

- **Protect the evaluation.** Do not change existing tests, scoring, data splits or failure handling. Add new checks separately.
- **Let the runner keep the record.** Get scores, times and keep decisions from `scripts/hone.py`. Never type them in, and never edit its files to get past a refusal.
- **Protect behavior.** Judge every protected metric against the original baseline, not the previous version. An accepted margin covers the whole task and never resets. A gain elsewhere cannot compensate for a failed check.
- **Protect the acceptance criteria.** Do not relax constraints, margins, targets or the final decision rule without explicit authorization from the user or project.
- **Use only runtime information.** The program must not depend on labels, case identifiers or future data.
- **Protect the user's work.** Keep experiments isolated and reversible. Revert only your own changes. Do not push unless asked.
- **Record every experiment**, including failures and interrupted runs.
- **Respect the budget.** Never reset the clock.
- **Never present exploratory evidence as verified**, including the runs that selected a candidate.

## 1. Define success

Before comparing versions, log the baseline, workload, target, selection rule and how each constraint is checked. By default, protect correctness, supported inputs, output quality and essential resource limits. Check each protected metric and required subgroup separately.

Allow no regression unless the user or project accepted a margin. Noise and unused SLO headroom are not permission to regress.

- **Exact checks** must show no regression.
- **Noisy metrics** pass when the confidence bound rules out a regression beyond the accepted margin, or any regression if there is none.

Without a margin, even an identical version rarely passes a noisy check. Look first for stronger evidence, such as an unchanged code path or deterministic counts. If a check must stay noisy, propose a margin in your first progress update, justify it by project impact and keep working. Plan repeats with [references/statistics.md](references/statistics.md).

## 2. Build the feedback loop

Use the existing evaluator. Report suspected defects separately, and treat results they could change as unverified. If there is no evaluator, build a small one that catches a known failure and accepts a known success. Label simulations.

- **Make iterations cheap.** An iteration is one scored version. Write a score command and a config for the runner as described in [references/runner.md](references/runner.md). Each `hone.py try` then builds, scores, runs the checks, decides and logs in one step. If the budget allows fewer than about 50, try incremental builds, a smaller workload, runtime switches or isolated parallel runs. A faster proxy must still rank a known better and a known worse version correctly. If iterations stay expensive, run fewer, better-chosen ones.
- **Check that the score means what it should.** Ask how a version could score well without doing the real job. Watch traces, replays or outputs of the best results as well as the failures. If a high score hides wrong behavior, reject that version, add a separate diagnostic and report the gap.
- **Compare fairly.** During the search, compare each candidate with the current best on the same fresh or rotating inputs, under matched conditions. Interleave repeats when results are noisy. Measure end to end. Reserve final cases and do not look at them.

**Budget.** A budget from the user, in time or iterations, covers all work. If they ask for a number of iterations, use them. Otherwise set a limit for preparing the baseline, then allow two hours from a stable baseline. Log start and deadline in UTC. Reserve time for the final test. If the baseline never stabilizes, stop and report why.

## 3. Search

Find the problem first. Read `.hone/lessons.md` if it exists. For speed or cost, profile the full path. For wrong results, follow one failure and a comparable success through the four stages below and **name the stage that limits the result**. Where the evidence supports it, estimate the most the current approach could gain. If that falls short of the goal, change the formulation, architecture or algorithm early.

- **Observe.** Does the program receive and remember what separates the two cases? If not, no amount of tuning helps. Add the missing information, or stop discarding it.
- **Propose.** Was the right option ever on the table? If it is often absent, generate options differently before touching how they are ranked.
- **Choose.** The right option was there and lost. Now better scoring or tuning can pay off.
- **Act.** The choice was right and the outcome was not. Look at timing, cost and how real conditions differ from the test.

Before the first change, sketch at least five structurally different approaches in the log. Give each a mechanism and a prediction that could prove it wrong. Include one that challenges a shared assumption. If the evidence supports fewer, say why. Do not invent numbers.

Implement and score **at least three structurally different approaches** beyond the baseline when feasible. Tuning counts as part of the approach it tunes. Do fewer only if the log shows why more could not change the result, such as an exact fix that removes the measured bottleneck and meets the target.

- **Choose experiments that decide something.** Write down what you will do for each possible result. If the answer is the same either way, skip the experiment. Otherwise run the cheapest version first, on inputs where the competing explanations disagree.
- **Explore cheaply.** Early results are provisional. Do not drop an approach on one noisy or untuned result. After each comparison, look at what was fixed, what broke and what still fails.
- **Explain a stall before adding variants.** When approaches agree unexpectedly, improvements interfere or a small test contradicts a real run, find out why first.
- **Let scripts tune parameters.** Spend your own turns on ideas and diagnosis.
- **Keep going.** Do not pause for confirmation between iterations. A plateau means change direction. Stop early only when the target appears met or no affordable experiment could change the decision, and log the evidence. Do not split one result into many to raise the count.

## 4. Absorb and compress

Run quick checks on every iteration and related regression tests on every kept change. Take a checkpoint after a structural change, at the end of a line of work, or about every tenth of the budget:

- **Measure.** Run the full development evaluator, never the reserved cases. Compare protected metrics with the original baseline. Save a restorable snapshot, update the report and find what now limits the result. If nothing was kept since the last checkpoint, change the approach.
- **Absorb.** Turn each fixed failure into a permanent test or replay that fails on the old version and passes on the new one. Log dead ends with the reason.
- **Compress.** Fold overlapping patches into one simpler rule. Remove kept mechanisms one at a time to see whether each still earns its complexity. First rerun the cases that justified it and try changed conditions, because ordinary cases can make a needed rule look useless. Keep a simplification only if the score and every check hold.

## 5. Keep progress visible

Keep plans and reasoning in the project's experiment log or `.hone/log.md`. The runner appends each iteration to `.hone/runs.jsonl` and writes `report.html`, an interactive curve with what changed, plus `report.md` and `curve.svg` for pull requests. Keep `.hone/` out of commits unless asked.

- **Write for a reader who does not know the code.** Use English unless asked otherwise. Say in one plain sentence what the program now does differently. Group iterations by idea, and end each group with what was learned.
- **Log only what was measured, and do not hand-edit the report.** The script computes the verdicts. If the runner does not fit the task, log by hand as described in [references/run-log.md](references/run-log.md), run `scripts/report.py .hone/runs.jsonl` and tell the user that the scores were not recorded by the runner.
- **Put the report where the user can open it** after the first iteration. On their computer, give the path. In a cloud or remote workspace, publish it as a private page and update it at each checkpoint. Never share it or make it public. If publishing is unavailable or the work is confidential, send the file instead. At the end, also send `runs.jsonl`.

## 6. Test and deliver

1. **Freeze** one candidate and record its version or hash. Prefer the simpler one on ties.
2. **Fix the decision rule** first: confidence level, comparison method and stopping rule. `hone.py final` logs it, draws new cases and runs once. Do not repeat measurements until one looks good. Report the number of attempts.
3. **Separate the judge from the author.** Run the reserved cases once, through the real execution path. Where the host and user allow it, have a fresh process, agent or the user do it and return only the results. Otherwise say it was self-tested.
4. **Test where it will be used.** If real conditions vary, also test groups absent from development, such as new users, devices or workloads. Keep related cases in the same split and report these results separately.
5. **Judge the improvement and the target separately,** against the original baseline. Each is verified if the whole interval is on the right side, ruled out if none of it is, and otherwise unverified. Compare exact values for deterministic metrics.

A numeric target is aspirational unless it was made mandatory. Use the first outcome that applies:

1. **No qualifying change.** The improvement is not verified, a check failed or a mandatory target is ruled out. Keep the original behavior and report what was learned.
2. **Needs a decision.** A check or mandatory target is still unverified. Keep the original behavior, hand over the candidate unapplied and say what would settle it.
3. **Verified.** Everything above passed. Apply the change, and say so plainly if an aspirational target was not reached.

Log the `final` entry and regenerate the report. State the gain with its interval, the remaining gap, costs, uncertainty, who ran the final test, how to restore the version and the next open question.

**Leave a system that can keep growing:** the simplified program, its new tests, the log and the dead ends. Keep `.hone/lessons.md` short: notes on how to run the next search better, each with the situation it came from. Add at most one per task, record whether the ones you used helped, merge duplicates and delete those that stopped working.

When asked to continue, start from the last verified version and that record. Within the same task, keep the original baseline, deadline and margins. Keep project knowledge local unless the user authorizes transfer.

## Background

Hone builds on Heuristic Learning, a term from Jiayi Weng's [Learning Beyond Gradients](https://trinkle23897.github.io/learning-beyond-gradients/): improve code from measured feedback, absorb each failure and compress what was learned. His [explore-policy skill](https://github.com/Trinkle23897/beating-neural-nets/blob/main/prompts/imagenet/6.3/revised/explore-policy/SKILL.md) is worth reading alongside this one.
