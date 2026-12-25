# Model card for the FleetLink risk badge

The console asks whether an online or degraded rover will enter OFFLINE in the next ten seconds. The selected random forest flags scores of 0.30 or higher. It is an experimental operator hint for simulated rovers. A missing badge gives no assurance of connectivity. No lease, dispatch, expiry, stop or command-button decision consumes the score.

## How the examples were made

The [experiment harness](../../experiments/harness.py) generated all samples locally. It used simulated network conditions, including recovery without a blackout. No operator records or external training data were used. Each of 4,500 fleet trials contributes one rover chosen by seed modulo fleet size. This keeps a 25-rover trial from outweighing a single-rover trial. The first eligible reading is at or after second two, then once a second at a seeded phase.

At observation time t the rover must still be connected. A positive label means the gateway will declare it OFFLINE during (t, t + 10 s]. The experiment declares OFFLINE after 2.5 seconds without a heartbeat. Windows extending beyond the 36-second recording are dropped. The time, scenario name, seed, future event time and injected impairment parameters are excluded from model inputs.

| Observed input | Computation at the gateway |
| --- | --- |
| RTT and trend in ms | EWMA with weight 0.2 and newest minus oldest smoothed sample over the last five readings |
| Jitter in ms | EWMA of successive absolute RTT differences with weight 0.125 |
| Recent misses | Fraction of the last ten resolved probe outcomes that timed out after 2.5 s. Retries can conceal packet loss. |
| Heartbeat age and gaps in seconds | Time since last received heartbeat or valid echo, plus the maximum and mean of the last ten arrival gaps |
| Buffer depth | Unacknowledged telemetry count at the rover when it captured its latest sample |

The [feature code](../../app/services/link_quality.py) is shared by training and live scoring. Histories start empty. Unavailable statistics use zero in the simulation. Live scoring waits for RTT and depth. A client advertises `buffer-depth-v1` in HELLO, the gateway requests `report_depth` and that client includes `buffer_depth` with telemetry. Older clients can continue without the badge.

## Separation and test results

A random 80/20 row split can work for independent ad impressions. Here adjacent windows share observations and nine seconds of future labels. Splitting rows could put the same outage in training and evaluation. The entire seed family stays together across profiles, fleet sizes and time windows. These are held-out simulations drawn from the same generator. There is no test on a later real deployment.

| Partition | Seeds | Fleet trials | Windows | Positives |
| --- | --- | ---: | ---: | ---: |
| Fit | 1707–1766 | 2,700 | 63,907 | 3,562 |
| Validation | 1767–1786 | 900 | 21,283 | 1,194 |
| Test | 1787–1806 | 900 | 21,297 | 1,187 |

The rule fires when heartbeat age reaches 1.5 s or smoothed RTT exceeds 500 ms. Logistic regression standardizes its inputs on the fit set. The forest uses 36 trees of depth at most six. Boosting uses 50 trees of depth at most three. Both require 20 examples per leaf. Model seed is 17. Each learned cutoff maximizes validation F1 over 0.05 through 0.95 in steps of 0.05. The forest had the highest validation F1. Model selection and thresholds were frozen before the test pass.

| Model | Cutoff | Validation F1 | Test precision | Test recall | Test F1 | Median lead |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Rule | binary | 0.0411 | 0.0255 | 0.1003 | 0.0406 | 0.60 s |
| Logistic regression | 0.25 | 0.5008 | 0.4606 | 0.4280 | 0.4437 | 4.82 s |
| Random forest | 0.30 | 0.5155 | 0.6037 | 0.4684 | 0.5275 | 3.60 s |
| Gradient boosting | 0.30 | 0.5116 | 0.5991 | 0.4381 | 0.5061 | 2.62 s |

## Interpretation and limits

Precision and recall count windows. For lead time, take the earliest correct warning within ten seconds of each declaration and compute the median over warned events. The forest warned on at least one window for 120 of 120 visible outages. It still missed 53.16% of positive windows. The rule warned on 119 events but also flagged many slow links that stayed connected.

The forest gave 7.60 s median lead on fades and 1.05 s on sudden outages. A sudden loss may already have happened by the time the badge appears. Recovery without disconnection triggered 358 false warnings in 1,442 windows. The retry model can hide probe misses, the replay queue is simplified and the simulated outage mix determines precision. Treat scores as uncalibrated. Check event lead, missed events and false alerts on separate field traces before wider use.

## Reproduction and rollback

Run [the notebook](../../experiments/link_predictor.ipynb) or `uv run --group experiments python -m experiments.train` from the repository root. [Training](../../experiments/train.py) verifies the exported scores against scikit-learn for held-out examples. See [results](results/predictor.json), [plain JSON trees](../../app/services/risk.json) and [the runtime scorer](../../app/services/link_predictor.py).

The application defaults to `LINK_PREDICTOR_ENABLED=false`. The local Compose bootstrap sets it to true for review. Set it to false in the ignored `.env.compose` and run `docker compose --env-file .env.compose up -d --no-deps api` to disable scoring. Plan for a brief gateway disconnect. The model is cached per process. Rebuild the image after updating the model.
