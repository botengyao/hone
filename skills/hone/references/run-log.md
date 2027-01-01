# Run log format

`.hone/runs.jsonl` holds one JSON object per line. Append only: never edit or delete earlier lines. **`scripts/hone.py` writes this file for you** and links every entry to the one before it, see [runner.md](runner.md). Write entries by hand only when the runner cannot be used. The report then says that scores were typed. `scripts/report.py` stops with a line number when an entry is invalid. Do not log verdicts. The script computes them.

Order: `start` → `run` and `amend` entries → `plan` → `verify` runs → `final`

## start

```json
{"type":"start","title":"Better cache eviction","goal":"Raise the hit rate from 22% to 29% at the same size","metric":{"name":"Hit rate","unit":"%","baseline":22.2},"effect":{"kind":"score","better":"higher","target":29,"mandatory":false,"gain_unit":"points"},"references":[{"name":"Theoretical limit","value":37.3,"limit":true}],"constraints":[{"name":"At most 400 entries"},{"name":"CPU per request","unit":"%","margin":1,"accepted_by":"project owner"}],"started":"2026-01-31T09:00:00Z","deadline":"2026-01-31T11:00:00Z","workload":"Generated traces of 16,000 requests, new ones each iteration","lang":"en"}
```

- `effect.kind` sets the scale of every result:
  - `score`: the metric itself, such as a hit rate, win rate or latency. The curve is easiest to read this way. `metric.baseline` is required.
  - `ratio` (no change = 1), `percent` or `difference` (no change = 0): always against the original baseline, never the previous step. Use one of these when the baseline drifts between runs.
- `effect.better`: `higher` or `lower`. `target` is optional and uses the same scale. `gain_unit` optionally names the unit of a gain.
- `references` are optional lines, such as a competitor or a limit. `limit: true` marks a bound that cannot be passed.
- `margin` needs `accepted_by`. Leave it out when nobody accepted one: no regression is then allowed.
- `deadline` is optional when the budget is a number of iterations. `simulated: true` puts a notice on the report. `lang` is `en` (default) or `zh`. Set `zh` only when the user asks for a Chinese report.

## run

A new idea, with everything a reader needs:

```json
{"type":"run","id":"11","time":"2026-01-31T09:14:00Z","approach":"Popularity","change":"Also consider how often an entry was used, not only how recently","effect":23.4,"gain":1.05,"decision":"keep","version":"a1f03c2"}
```

An automatic trial can be this short:

```json
{"type":"run","kind":"sweep","change":"Popularity weight 1.00 to 1.25","effect":23.1,"gain":0.06,"decision":"discard"}
```

- Required: `change`, and `effect` when `status` is `complete`.
- `id` defaults to the position in the log. `approach` defaults to the previous one. Give consecutive iterations on one idea the same `approach`: the report turns each group into one step, so start it with a plain description of the idea.
- `kind`: `idea` (default) or `sweep` for automatic parameter trials. Do not log a sweep as an idea.
- `gain`: the difference from the version it would replace, measured on the same inputs. Log it whenever inputs change between iterations, because raw scores are then not comparable. Same unit as `effect`: a factor for `ratio`, percent for `percent`, otherwise a difference.
- `decision`: `keep`, `revise`, `discard`, `defer` or `pending` (default).
- `phase`: `explore` (default), `select` or `verify`.
- `status`: `complete` (default), `interrupted` or `error`. Leave `effect` out for the last two.
- `learned`: one plain sentence, at least on the last iteration of each approach.
- `parent`: the kept run this one builds on, if not the previous kept one. `ci`: the uncertainty interval of `effect`. `exact: true` replaces it for a deterministic result.
- `checks`: `result` (`pass`, `fail`, `unknown`) with an optional `note` for exact checks, or `ci` for noisy ones, as a regression interval where **positive means worse**. Measure it against the original baseline, not the previous version.

## plan

Log it before the first `verify` run.

```json
{"type":"plan","confidence":95,"method":"Paired with the original on the same traces, bootstrap interval","stopping_rule":"exactly 100 unused traces"}
```

## verify

The final test on fresh data. Only this phase can produce a verified result, and only after a `plan`.

```json
{"type":"run","id":"241","phase":"verify","candidate":"11","effect":24.6,"ci":[24.1,25.2],"vs_baseline_ci":[2.2,2.4],"checks":[{"name":"At most 400 entries","result":"pass"},{"name":"CPU per request","ci":[-0.4,0.6]}],"decision":"keep"}
```

- `candidate`: the search run being tested.
- `vs_baseline_ci` is required to verify a `score`: the interval of the difference from the original, measured on the same data.

## amend

The only way to change criteria. Only the user or project can authorize one. The report shows it.

```json
{"type":"amend","field":"margin:CPU per request","to":2,"reason":"This tier has spare CPU","authorized_by":"user, in chat"}
```

`field` is `target`, `mandatory`, `margin:<constraint name>`, `budget.minutes`, `budget.iterations` or `protected`.

## lesson

```json
{"type":"lesson","run":"12","text":"Recency and popularity catch different entries."}
```

Fills in `learned` for an earlier run. The runner also writes `blocked` entries, which list protected files that had changed when a score was refused.

## final

```json
{"type":"final","time":"2026-01-31T10:50:00Z","run":"241","applied":true,"summary":"The gain is real but far from the target. Most of it came from popularity.","next_question":"Can scans be detected and bypassed?","restore":"git checkout a1f03c2"}
```

`run` is the run that supports the final claim, normally a `verify` run. Nothing may follow `final`. To continue later, start a new log and keep the old one.
