# The runner

`scripts/hone.py` runs each experiment and records what it measured. Run it from the project folder. It needs Python 3.9 or later and nothing else.

## Config

Write `.hone/config.json` once, before `start`. Later edits are refused.

```json
{
  "title": "Faster JSON parser",
  "goal": "Halve parse time with the same output",
  "metric": {"name": "Parse time", "unit": "ms"},
  "better": "lower",
  "compare": "ratio",
  "target": 2,
  "build": "make -s bench",
  "artifact": "build/bench",
  "score": "python3 eval/score.py {artifact} {seed}",
  "final": "python3 eval/score.py {artifact} {seed} --holdout",
  "constraints": [
    {"name": "Unit tests", "command": "make -s test"},
    {"name": "Peak memory", "unit": "%", "better": "lower", "margin": 2, "accepted_by": "user, in chat"}
  ],
  "protected": ["eval/**", "tests/**"],
  "budget": {"minutes": 120}
}
```

- `artifact`: the file or folder that changes between versions. The runner keeps a copy of each kept version, so it must work from another path and must not write into its own folder. It cannot be the folder that holds `.hone`.
- `score`: a command that scores **any** version passed as `{artifact}` and prints one JSON object as its last line: `{"score": 12.3, "checks": {"Peak memory": 512}}`. `{seed}` picks the cases, so the same seed must give both versions the same cases.
- `final`: optional. Use it when the reserved cases need a different command.
- `compare`: `score` (default) reports the metric itself. `ratio` reports a factor against the original, where 2 is twice as good. Use it for speed or cost.
- `constraints`: with `command`, an exact check on the working files that passes on exit code 0. Without it, a number from `checks`, compared with the original as a percent change, so it cannot be 0 there. `margin` needs `accepted_by`.
- `protected`: every file that decides the score, including tests, data and expected outputs. Scoring must not write to them. `eval/**` skips hidden files, `eval` includes them.
- `build`, `target`, `mandatory`, `references`, `workload` and `lang` are optional.
- `budget`: `minutes` (default 120) from the end of `start`, and optionally `iterations`.
- `repeats` (default 5) is the number of pairs per iteration, `final_repeats` (default 30, at least 20) the number in the final test. Choose them with [statistics.md](statistics.md).
- `confidence` (default 95) is the percentage for the reported intervals, and `keep_confidence` (default 95) the one a version needs to be kept.
- `same_cases: true` is required when the final test can only repeat the search cases, such as a benchmark with one fixed workload.

Make the score command fail loudly. The runner records a crash, a missing value or a non-zero exit as an error, never as a score.

## Commands

```
python3 <skill>/scripts/hone.py start
python3 <skill>/scripts/hone.py try --approach "Popularity" --change "Also counts how often an entry was used" --predict "Hit rate +1 point"
python3 <skill>/scripts/hone.py lesson "Counting helps only after the first 1,000 requests"
python3 <skill>/scripts/hone.py restore
python3 <skill>/scripts/hone.py checkpoint
python3 <skill>/scripts/hone.py final
python3 <skill>/scripts/hone.py finish --summary "..." --next "..."
```

- **`start`** measures the original, checks that it passes, and starts the clock.
- **`try`** scores the working files against the kept version on new cases, in alternating order. It keeps the new version only if the gain is larger than the noise and no check fails against the original. Add `--sweep` for automatic parameter trials and `--simplify` to keep a simpler version that is not measurably worse. After a dropped attempt the working files stay as they are, so you can revise them or run `restore`.
- **`checkpoint`** compares the kept version with the original on at least 20 development cases. It stops when only the time reserved for the final test is left.
- **`final`** draws its cases when it starts, logs the rule first and works once. If it is interrupted, run it again: it continues with the same cases. A crash is logged as an attempt.
- **`restore [version]`** brings back the kept or a named version, and saves the current files first as `before-restore-1`, `-2` and so on, which you can restore too. In a git project it covers all source files and leaves your index, branch and commits alone. Saved versions live under `refs/hone/`, and ignored files are not included.
- **`amend`** records a change that the user authorized: `--field target|mandatory|margin:<name>|budget.minutes|budget.iterations|protected --to <value> --reason "..." --authorized-by "..."`. Not possible once the final test has started.
- **`status`** shows the budget, the kept version, and whether protected files and the log are intact.

Only one command runs at a time, so that measurements do not disturb each other.

## What it stops, and what it cannot

It refuses to score when a protected file, the config, a saved version or the log has changed. It records crashes and killed runs. It keeps time in reserve for the final test. `report.py` checks the log again and verifies nothing if an entry was edited.

These are guard rails against mistakes and shortcuts, **not a security boundary**. Someone with full access to the folder could delete `.hone/` and start over, rebuild the log, or run a fixed reserved set outside the runner. It also cannot tell whether the score measures the right thing, or whether a program recognizes the test. For high stakes, let someone else run the final test with their own copy of the evaluator and the runner.
