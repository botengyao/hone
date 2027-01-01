# Changelog

## 0.10.0

- New runner, `scripts/hone.py`. It measures, decides and logs each iteration, so scores and times are no longer typed by the agent.
- It refuses to score when protected files, the config, saved versions or the log have changed.
- The final test draws new cases when it starts and runs once. It can resume after an interruption.
- The report says whether scores were recorded by the runner, and verifies nothing if a runner's log was edited.
- The final result compares the original and the new version on the same cases.

## 0.9.1

- One workflow: define success, build a fast loop, search, absorb and compress, then test once on unused data.
- A report script that computes verdicts from logged measurements.
- A reference for planning noisy measurements.
