# Week 4 command safety results

| Profile | Commands | Expired | Robot expiry refusals | Expired executions | Duplicate executions |
| --- | ---: | ---: | ---: | ---: | ---: |
| clean | 19 | 10 | 1 | 0 | 0 |
| latency_50 | 19 | 12 | 5 | 0 | 0 |
| latency_100 | 19 | 12 | 2 | 0 | 0 |
| latency_200 | 19 | 12 | 2 | 0 | 0 |
| latency_300 | 19 | 12 | 5 | 0 | 0 |
| jitter_30 | 19 | 12 | 4 | 0 | 0 |
| loss_1 | 19 | 10 | 0 | 0 | 0 |
| loss_5 | 19 | 11 | 2 | 0 | 0 |
| loss_10 | 19 | 7 | 2 | 0 | 0 |
| asymmetric | 19 | 12 | 3 | 0 | 0 |
| bandwidth_8k | 19 | 11 | 2 | 0 | 0 |
| blackout_5 | 20 | 10 | 1 | 0 | 0 |
| blackout_15 | 20 | 8 | 0 | 0 | 0 |
| blackout_30 | 20 | 9 | 1 | 0 | 0 |

## Regression and interoperability

47 passed in 8.73s. Application and simulator line coverage: 82%.

The PostgreSQL test repeats the two-store lease acquisition race 100 times and checks audit immutability. Ruff, Black and mypy also pass.

Java 17 completed QUEUED, SENT, ACKED, EXECUTING and SUCCEEDED; retrying the same identity produced one STOP execution. See [Java results](results/java_reference.json) and [pytest output](results/pytest.txt).

Gateway lifecycle and observed robot_status are distinct: a delayed result is retained in robot_status and ROBOT_RESULT audit entries after a backend timeout.

## Focused checks

- stop preemption : passed
- lease expiry safe hold : passed
- operator disconnect safe hold : passed
- operator cli : passed
- fari events without location : passed

The matrix uses generated commands and local robot journals. Execution start timestamps are compared with their immutable expires_at, and duplicate execution counts are checked per identity.
