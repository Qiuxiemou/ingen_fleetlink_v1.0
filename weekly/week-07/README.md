# Week 7 experiments and deployment

Read the [six-page performance report](W07_QoE_and_Performance_Report.docx), watch the [live risk and recovery recording](W07_Demo_Recording.mp4) or follow the [five-command startup](../../README.md#run-the-full-stack). The [engineering log](../Wk-07-Log.md) explains why the gateway handles heartbeats while a sample is waiting for commit.

## Findings

| Question | Observed result | Evidence |
| --- | --- | --- |
| When do simulated patrols fail? | At 50 ms each way with no retries, all laps finished. At 100 ms none did. At zero extra delay and 5% modeled retries only 10–12% finished. | [Curve](results/patrol.png) · [45 configurations](results/qoe.csv) · [paired trials](results/paired.csv) |
| Does the real gateway show the same boundary? | The single-rover checks agreed. At 25 rovers concurrent commands exposed extra limits. Direct runs completed 23 and 24 laps. Proxy runs completed 0 and 17. | [Direct](results/direct3.json) · [repeat](results/direct-repeat.json) · [proxy](results/optimized.json) · [repeat](results/repeat.json) |
| Did command timing meet the targets? | Clean STOP p95 was 3.58 ms. Detection took at most 2.547 s and the largest measured extra stop delay was 15 ms. In 269 command checks there were no late starts or duplicate executions. | [Week 3 comparison](results/budget.csv) · [summaries](results/evidence.json) · [earlier sweep](results/initial-budget.csv) |
| Can we warn of an outage? | Random forest test F1 was 0.5275 versus 0.0406 for the rule. Median lead before OFFLINE was 3.6 s. Recovery can trigger false alarms. | [Model card](W07_Link_Predictor.md) · [notebook](../../experiments/link_predictor.ipynb) · [scores](results/predictor.json) |
| What scales? | At 250 telemetry clients and three viewers, batching raised writes from 10.92 to 1,241.47 rows/s. Sustained simultaneous patrols at that size remain untested. | [Load plot](results/load.png) · [table](results/capacity.csv) · [serial](results/serial.json) · [batched](results/after.json) |

The experiment defines an acceptable patrol as at least 90% completed laps with no more than 25% extra mean time among successful laps. These thresholds are project assumptions. Success time is blank when every lap fails. Low latency among the remaining successes can hide a high failure rate.

## Rerun the virtual trials and prediction

Use Python 3.11 and uv from the repository root. Commands refresh the corresponding tracked results. Use a separate checkout to preserve the submitted files. The analysis can run on the committed data without rerunning the generator.

```sh
uv sync --locked --group experiments --group report
uv run --group experiments python -m experiments.harness --workers 4
uv run --group experiments python -m experiments.analyze
uv run --group experiments python -m experiments.train
```

The [matrix](../../experiments/matrix.json) fixes the seed range, trial count, fleet sizes, route, command lifetime and link settings. The [async orchestrator](../../experiments/harness.py) simulates link delivery in virtual time and runs the simulator's motion, clock and command checks. The transport approximation preserves order and adds 200 ms when a retry is drawn. Fading, recovery and sudden blackout extend the delay and loss grid. The proxy tests below use wall-clock time.

- [Fleet trial data](results/trials.csv.gz) contains one row per trial, including received command RTTs in ms, completion counts, summed successful seconds and stale rover-seconds. [Analysis](../../experiments/analyze.py) pairs each trial with its clean seed and size. The aggregate curve weights successful laps by count within each configuration.
- [Model windows](results/windows.csv.gz) contain locally generated telemetry features and labels. [Training](../../experiments/train.py) keeps whole seed families together and exports the selected [JSON model](../../app/services/risk.json) to the [runtime scorer](../../app/services/link_predictor.py).
- [Report generation](../../experiments/report.py) rebuilds the submitted Word document with `uv run --group report python -m experiments.report`. The interpretation describes the recorded runs. Review the narrative if replacing those measurements.
- The console displays a risk badge for compatible robots when `LINK_PREDICTOR_ENABLED=true`. The [runbook](W07_Observability.md) describes alerts, correlation and recovery. The application defaults to off and [local bootstrap](../../scripts/bootstrap.py) enables the demo flag.

## Reproduce the live experiments

Use an isolated PostgreSQL 16 database with permission to create schemas. Set `FLEETLINK_TEST_DATABASE_URL` and `DATABASE_URL` to the same test URL as in [the verification setup](../../README.md#verification). Run the following sequentially. Use Docker Desktop with Linux containers. Leave ports 18474, 18800, 18801 and 18817 free. The temporary lab gateway uses a host-accessible listener so the proxy container can reach it. Run this lab on a trusted, isolated development host.

```sh
uv run alembic upgrade head
docker compose -f lab/compose.yaml up --build -d
uv run --group experiments python -m experiments.live --stage 0 --output live.json
uv run --group experiments python -m experiments.live --stage 3 --output optimized.json
uv run --group experiments python -m experiments.live --stage 3 --output repeat.json
uv run python -m scripts.measure_links --seconds 25 --output private/week7-links.json
uv run python -m scripts.verify_commands --output private/week7-commands.json
docker compose -f lab/compose.yaml down
uv run --group experiments python -m experiments.analyze --links private/week7-links.json --safety private/week7-commands.json
```

The [live patrol check](../../experiments/live.py) starts real simulator sockets, assigns a four-step lap through the API and scores final mission states from the console stream. The cutoff is 32 seconds after assignment starts. The lab runs one rover under four conditions, then 10 and 25 under clean proxy conditions. An HTTP 201 only confirms assignment. A paused mission remains incomplete. The repeat used the final settings with the separate deployment stack stopped.

[Link probes](../../scripts/measure_links.py) time successful STOP acknowledgements against the [Week 3 reference](../week-03/results/summary.csv) with history disabled. The [command checks](../../scripts/verify_commands.py) use PostgreSQL separately. Raw traces stay under ignored `private/`. The analysis exports aggregate counts and timing only. The [first run](results/initial-evidence.json) includes a 17.438 s recovery outlier. Both measurements are retained. The final sweep ran after the scheduler, lease and heartbeat changes. Timing varies with load.

## Reproduce the direct measurements

```sh
uv run --group experiments python -m experiments.live --direct --stage 0 --output direct0.json
uv run --group experiments python -m experiments.live --direct --stage 1 --output direct.json
uv run --group experiments python -m experiments.live --direct --stage 2 --output direct2.json
uv run --group experiments python -m experiments.live --direct --stage 3 --output direct3.json
uv run --group experiments python -m experiments.live --direct --stage 3 --output direct-repeat.json
uv run --group experiments python -m experiments.load --serial --profile --output serial.json
uv run --group experiments python -m experiments.load --profile --output after.json
uv run --group experiments python -m experiments.analyze
```

[Stage 0](results/direct0.json) keeps batching enabled. [Stage 1](results/direct.json) enables `SCHEDULER_PREFILTER`, [stage 2](results/direct2.json) adds `PARALLEL_LEASES` and [stage 3](results/direct3.json) adds `HEARTBEAT_READ_AHEAD`. Each stage retains previous changes. The [load generator](../../experiments/load.py) tests `BATCH_INGEST` separately with 50, 100 and 250 telemetry clients and three acknowledging observers. It collects py-spy samples for the largest size and EXPLAIN ANALYZE plans for each size. Omit `--profile` if local process sampling is unavailable. The runs use fresh temporary schemas.

## Local verification and recording

[79 Python tests passed with 86% application and simulator coverage](results/pytest.txt). Ruff, Black, mypy, Alembic checks, the console build, six component tests and the three-rover Chromium test passed. The [browser sample](results/browser.json) records 258 online observations with a delivery p95 of 163 ms. During the smoke blackout, staleness and disabled controls appeared after 2.168 s. The [repeat after adding recording support](results/browser-repeat.json) measured 2.406 s and 164 ms delivery p95. The [experiment tests](../../tests/test_experiments.py) check grouped trial data, scoring, metrics, failed transactions, retention, deduplication and heartbeat handling.

The deployment check passed from a fresh local clone. The API ran as UID 10001 and the console as UID 101. Three telemetry counters advanced, database readiness passed, the proxy was enabled and Prometheus reported its target up. The [CI workflow](../../.github/workflows/ci.yml) repeats the stack check independently.

For the recording, stop the deployment stack to free ports 15173 and 18806. The browser harness also needs port 18807 and the isolated test database. Use Node 22 with the repository lockfile.

```sh
cd console
npm ci
npx playwright install chromium
cd ..
uv run python -m scripts.verify_console
uv run python -m scripts.verify_console --risk-demo
ffmpeg -ss 1 -i console/.recordings/risk.webm -an -c:v libx264 -crf 19 -pix_fmt yuv420p -movflags +faststart weekly/week-07/W07_Demo_Recording.mp4
```

The [recorder](../../console/record-risk.cjs) uses a local TCP relay for Rover-0001. It adds a delay ramp, cuts the link and restores it. The banner reads current counters from the gateway and quotes the stored test score at the end. The script checks the advisory badge while sending is still enabled, then verifies disabled commands while offline and fresh telemetry after replay. The [recorded timeline](results/demo.json) uses the test clock before trimming the first second of video. The 45.68 s recording shows a warning at about 21 s and the difference between a resumed connection and fresh telemetry at about 30 s.
