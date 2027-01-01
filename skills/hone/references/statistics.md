# Planning and judging noisy measurements

Read this when the objective or a protected metric is noisy.

## Order

1. Get the margin accepted by the user or project. It comes from impact, never from the noise you observed.
2. Measure the noise with baseline-versus-baseline runs.
3. Choose the number of repeats from both, before the final test.

## What counts as one repeat

Count independent units: a run, trace, seed, device or day. Requests inside one run are usually correlated, so a million requests in one run are still one repeat. Pair old and new on the same unit, alternate their order and analyze the paired differences.

## How many repeats

Let `sd` be the standard deviation of the paired differences. With `n` repeats, the standard error is `sd / sqrt(n)`, so:

`n = (k * sd / margin)^2`

Every required check must pass, so each one needs more certainty when there are several. These values of `k` give an unchanged version about an 80% chance of passing all of them:

| Noisy checks that must all pass | k |
|---|---|
| 1 | 2.5 |
| 2 | 2.9 |
| 3 | 3.1 |
| 5 | 3.4 |
| 10 | 3.7 |

With `k = 2.5` for each of five checks, an unchanged version would pass all five only about a third of the time.

The table assumes roughly normal differences, independent checks, a true difference of zero and one-sided 95% bounds. Use it for planning, not as proof. It does not fit small samples, tail latency or strongly related runs. There, resample whole runs with a bootstrap.

**Best check of a plan:** run the complete decision rule on baseline-versus-baseline data several times. If an unchanged version often fails to pass, add repeats, reduce noise or find stronger evidence. Do not widen the margin.

## Without a margin

An unchanged version passes a zero-margin noisy check only about 5% of the time at 95% confidence. Most results will be "unverified", which leads to **Needs a decision**. That is the correct answer, not a reason to keep measuring.

## Reading results

- Requiring every check to pass does not raise the risk of accepting a bad version. It lowers the chance of accepting a good one.
- If you plan to look at results before the end, use a method that accounts for interim looks.
- A revised candidate needs a new final test on unused cases. Count it as another attempt.
- The best of many noisy trials looks better than it is. Expect the final result to be lower than the search estimate.
