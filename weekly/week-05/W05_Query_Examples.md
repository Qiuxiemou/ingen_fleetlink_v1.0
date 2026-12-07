# Week 5 worked query examples

These requests ran against the seeded PostgreSQL fixture using the real FastAPI routes. Response cursors are shown as placeholders because they are signed and process-specific unless CURSOR_SECRET is configured.

PowerShell curl examples use the development operator token in $env:OPERATOR_TOKEN. Replace the base URL if needed. All ranges are UTC and half-open [start,end). Bucket ranges must align to 10-second or minute boundaries.

Each EXPLAIN is a representative SQL query for that endpoint's access pattern. The API adds authentication, policy bounds, limit+1 and cursor conditions. The benchmark keeps normal planner settings, warms each query three times and retains the median run. Before measurements remove query indexes in a transaction, including the step-order unique index, then roll back before after measurements. Never run this experiment on a shared database.

The fixture contains generated data. Raw and event responses respect current retention even before physical deletion, so rerunning examples later can return fewer rows.

## 1. Raw telemetry

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/history/robots/seed-robot-0000/telemetry?start=2026-12-06+17%3A59%3A00%2B00%3A00&end=2026-12-06+23%3A59%3A00%2B00%3A00&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "sample_id": "bf66d9d2-2e25-20fc-b99e-92481d4ae539",
      "robot_id": "seed-robot-0000",
      "captured_at": "2026-12-06T17:59:00Z",
      "received_at": "2026-12-06T17:59:00.030000Z",
      "sample_seq": 19800,
      "session_id": "6dd0f0d9-a3f4-28a8-989b-afaf7045bf09",
      "x": 7.4,
      "y": 5.4,
      "theta": 0.0,
      "velocity": 1.2,
      "battery": 94.0,
      "mode": "PATROL",
      "replayed": false
    },
    {
      "sample_id": "60bbfec7-99c2-a9ce-47c1-135bc8c38e41",
      "robot_id": "seed-robot-0000",
      "captured_at": "2026-12-06T18:00:00Z",
      "received_at": "2026-12-06T18:00:00.030000Z",
      "sample_seq": 19801,
      "session_id": "6dd0f0d9-a3f4-28a8-989b-afaf7045bf09",
      "x": 0.0,
      "y": 0.0,
      "theta": 0.0,
      "velocity": 1.2,
      "battery": 20.0,
      "mode": "PATROL",
      "replayed": false
    }
  ],
  "next_cursor": "<opaque signed cursor>"
}
```

Representative SQL and bound parameters:

```sql
SELECT sample_id,captured_at,x,y,battery FROM telemetry_samples WHERE robot_id=:robot AND captured_at>=:start AND captured_at<:end ORDER BY captured_at,sample_id LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 15209.41,
    "Total Cost": 15209.53,
    "Plan Rows": 50,
    "Plan Width": 69,
    "Actual Startup Time": 10.76,
    "Actual Total Time": 10.766,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 13041,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 15209.41,
        "Total Cost": 15210.29,
        "Plan Rows": 352,
        "Plan Width": 69,
        "Actual Startup Time": 10.758,
        "Actual Total Time": 10.761,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Sort Key": [
          "captured_at",
          "sample_id"
        ],
        "Sort Method": "top-N heapsort",
        "Sort Space Used": 31,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 13041,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Heap Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "telemetry_samples",
            "Alias": "telemetry_samples",
            "Startup Cost": 1623.2,
            "Total Cost": 15197.72,
            "Plan Rows": 352,
            "Plan Width": 69,
            "Actual Startup Time": 10.51,
            "Actual Total Time": 10.679,
            "Actual Rows": 360,
            "Actual Loops": 1,
            "Recheck Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
            "Rows Removed by Index Recheck": 0,
            "Filter": "((captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
            "Rows Removed by Filter": 19800,
            "Exact Heap Blocks": 12658,
            "Lossy Heap Blocks": 0,
            "Shared Hit Blocks": 13041,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Index Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Index Name": "uq_telemetry_identity",
                "Startup Cost": 0.0,
                "Total Cost": 1623.11,
                "Plan Rows": 19541,
                "Plan Width": 0,
                "Actual Startup Time": 2.039,
                "Actual Total Time": 2.039,
                "Actual Rows": 20160,
                "Actual Loops": 1,
                "Index Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
                "Shared Hit Blocks": 383,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 26,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.178,
  "Triggers": [],
  "Execution Time": 10.786
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 0.42,
    "Total Cost": 203.09,
    "Plan Rows": 50,
    "Plan Width": 69,
    "Actual Startup Time": 0.018,
    "Actual Total Time": 0.054,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 36,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Index Scan",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Scan Direction": "Forward",
        "Index Name": "ix_telemetry_robot_time",
        "Relation Name": "telemetry_samples",
        "Alias": "telemetry_samples",
        "Startup Cost": 0.42,
        "Total Cost": 1427.18,
        "Plan Rows": 352,
        "Plan Width": 69,
        "Actual Startup Time": 0.017,
        "Actual Total Time": 0.05,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Index Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
        "Rows Removed by Index Recheck": 0,
        "Shared Hit Blocks": 36,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 1,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.079,
  "Triggers": [],
  "Execution Time": 0.064
}
```

## 2. Ten-second telemetry

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/history/robots/seed-robot-0000/telemetry?start=2026-12-06+17%3A59%3A00%2B00%3A00&end=2026-12-06+23%3A59%3A00%2B00%3A00&limit=2&resolution=10s"
```

Recorded response:

```json
{
  "items": [
    {
      "captured_at": "2026-12-06T17:59:00Z",
      "sample_count": 1,
      "x": 7.4,
      "y": 5.4,
      "battery": 94.0,
      "velocity": 1.2,
      "battery_min": 94.0,
      "battery_max": 94.0
    },
    {
      "captured_at": "2026-12-06T18:00:00Z",
      "sample_count": 1,
      "x": 0.0,
      "y": 0.0,
      "battery": 20.0,
      "velocity": 1.2,
      "battery_min": 20.0,
      "battery_max": 20.0
    }
  ],
  "next_cursor": "<opaque signed cursor>"
}
```

Representative SQL and bound parameters:

```sql
SELECT date_bin(INTERVAL '10 seconds',captured_at,TIMESTAMPTZ '1970-01-01') bucket,count(*),avg(battery) FROM telemetry_samples WHERE robot_id=:robot AND captured_at>=:start AND captured_at<:end GROUP BY 1 ORDER BY 1 LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 15213.49,
    "Total Cost": 15214.74,
    "Plan Rows": 50,
    "Plan Width": 24,
    "Actual Startup Time": 11.29,
    "Actual Total Time": 11.304,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 13041,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Aggregate",
        "Strategy": "Sorted",
        "Partial Mode": "Simple",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 15213.49,
        "Total Cost": 15222.24,
        "Plan Rows": 349,
        "Plan Width": 24,
        "Actual Startup Time": 11.288,
        "Actual Total Time": 11.3,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Group Key": [
          "(date_bin('00:00:10'::interval, captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
        ],
        "Shared Hit Blocks": 13041,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Sort",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Startup Cost": 15213.49,
            "Total Cost": 15214.37,
            "Plan Rows": 352,
            "Plan Width": 16,
            "Actual Startup Time": 11.282,
            "Actual Total Time": 11.284,
            "Actual Rows": 51,
            "Actual Loops": 1,
            "Sort Key": [
              "(date_bin('00:00:10'::interval, captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
            ],
            "Sort Method": "quicksort",
            "Sort Space Used": 39,
            "Sort Space Type": "Memory",
            "Shared Hit Blocks": 13041,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Heap Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Relation Name": "telemetry_samples",
                "Alias": "telemetry_samples",
                "Startup Cost": 1623.2,
                "Total Cost": 15198.6,
                "Plan Rows": 352,
                "Plan Width": 16,
                "Actual Startup Time": 11.087,
                "Actual Total Time": 11.256,
                "Actual Rows": 360,
                "Actual Loops": 1,
                "Recheck Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
                "Rows Removed by Index Recheck": 0,
                "Filter": "((captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
                "Rows Removed by Filter": 19800,
                "Exact Heap Blocks": 12658,
                "Lossy Heap Blocks": 0,
                "Shared Hit Blocks": 13041,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0,
                "Plans": [
                  {
                    "Node Type": "Bitmap Index Scan",
                    "Parent Relationship": "Outer",
                    "Parallel Aware": false,
                    "Async Capable": false,
                    "Index Name": "uq_telemetry_identity",
                    "Startup Cost": 0.0,
                    "Total Cost": 1623.11,
                    "Plan Rows": 19541,
                    "Plan Width": 0,
                    "Actual Startup Time": 1.965,
                    "Actual Total Time": 1.966,
                    "Actual Rows": 20160,
                    "Actual Loops": 1,
                    "Index Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
                    "Shared Hit Blocks": 383,
                    "Shared Read Blocks": 0,
                    "Shared Dirtied Blocks": 0,
                    "Shared Written Blocks": 0,
                    "Local Hit Blocks": 0,
                    "Local Read Blocks": 0,
                    "Local Dirtied Blocks": 0,
                    "Local Written Blocks": 0,
                    "Temp Read Blocks": 0,
                    "Temp Written Blocks": 0
                  }
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 0,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.096,
  "Triggers": [],
  "Execution Time": 11.332
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 1278.32,
    "Total Cost": 1278.45,
    "Plan Rows": 50,
    "Plan Width": 24,
    "Actual Startup Time": 0.312,
    "Actual Total Time": 0.316,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 236,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 1278.32,
        "Total Cost": 1279.2,
        "Plan Rows": 349,
        "Plan Width": 24,
        "Actual Startup Time": 0.312,
        "Actual Total Time": 0.313,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Sort Key": [
          "(date_bin('00:00:10'::interval, captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
        ],
        "Sort Method": "top-N heapsort",
        "Sort Space Used": 31,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 236,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Aggregate",
            "Strategy": "Hashed",
            "Partial Mode": "Simple",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Startup Cost": 1261.5,
            "Total Cost": 1266.73,
            "Plan Rows": 349,
            "Plan Width": 24,
            "Actual Startup Time": 0.259,
            "Actual Total Time": 0.284,
            "Actual Rows": 360,
            "Actual Loops": 1,
            "Group Key": [
              "date_bin('00:00:10'::interval, captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone)"
            ],
            "Planned Partitions": 0,
            "HashAgg Batches": 1,
            "Peak Memory Usage": 93,
            "Disk Usage": 0,
            "Shared Hit Blocks": 236,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Heap Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Relation Name": "telemetry_samples",
                "Alias": "telemetry_samples",
                "Startup Cost": 32.91,
                "Total Cost": 1258.86,
                "Plan Rows": 352,
                "Plan Width": 16,
                "Actual Startup Time": 0.042,
                "Actual Total Time": 0.213,
                "Actual Rows": 360,
                "Actual Loops": 1,
                "Recheck Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
                "Rows Removed by Index Recheck": 0,
                "Exact Heap Blocks": 227,
                "Lossy Heap Blocks": 0,
                "Shared Hit Blocks": 236,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0,
                "Plans": [
                  {
                    "Node Type": "Bitmap Index Scan",
                    "Parent Relationship": "Outer",
                    "Parallel Aware": false,
                    "Async Capable": false,
                    "Index Name": "ix_telemetry_robot_time",
                    "Startup Cost": 0.0,
                    "Total Cost": 32.82,
                    "Plan Rows": 352,
                    "Plan Width": 0,
                    "Actual Startup Time": 0.03,
                    "Actual Total Time": 0.03,
                    "Actual Rows": 360,
                    "Actual Loops": 1,
                    "Index Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
                    "Shared Hit Blocks": 9,
                    "Shared Read Blocks": 0,
                    "Shared Dirtied Blocks": 0,
                    "Shared Written Blocks": 0,
                    "Local Hit Blocks": 0,
                    "Local Read Blocks": 0,
                    "Local Dirtied Blocks": 0,
                    "Local Written Blocks": 0,
                    "Temp Read Blocks": 0,
                    "Temp Written Blocks": 0
                  }
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 1,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.062,
  "Triggers": [],
  "Execution Time": 0.332
}
```

## 3. One-minute telemetry

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/history/robots/seed-robot-0000/telemetry?start=2026-12-06+17%3A59%3A00%2B00%3A00&end=2026-12-06+23%3A59%3A00%2B00%3A00&limit=2&resolution=1m"
```

Recorded response:

```json
{
  "items": [
    {
      "captured_at": "2026-12-06T17:59:00Z",
      "sample_count": 1,
      "x": 7.4,
      "y": 5.4,
      "battery": 94.0,
      "velocity": 1.2,
      "battery_min": 94.0,
      "battery_max": 94.0
    },
    {
      "captured_at": "2026-12-06T18:00:00Z",
      "sample_count": 1,
      "x": 0.0,
      "y": 0.0,
      "battery": 20.0,
      "velocity": 1.2,
      "battery_min": 20.0,
      "battery_max": 20.0
    }
  ],
  "next_cursor": "<opaque signed cursor>"
}
```

Representative SQL and bound parameters:

```sql
SELECT captured_at,sum(n) sample_count,sum(total)/sum(n) battery FROM (
            SELECT date_bin(INTERVAL '1 minute',captured_at,TIMESTAMPTZ '1970-01-01') captured_at,
            count(*) n,sum(battery) total FROM telemetry_samples WHERE robot_id=:robot
            AND captured_at>=:start AND captured_at<:end GROUP BY 1
            UNION ALL SELECT bucket_at,sample_count,battery_sum FROM telemetry_rollups
            WHERE robot_id=:robot AND bucket_at>=:start AND bucket_at<:end) combined
            GROUP BY captured_at ORDER BY captured_at LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 15237.92,
    "Total Cost": 15239.67,
    "Plan Rows": 50,
    "Plan Width": 48,
    "Actual Startup Time": 10.481,
    "Actual Total Time": 10.502,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 13041,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Aggregate",
        "Strategy": "Sorted",
        "Partial Mode": "Simple",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 15237.92,
        "Total Cost": 15244.92,
        "Plan Rows": 200,
        "Plan Width": 48,
        "Actual Startup Time": 10.479,
        "Actual Total Time": 10.497,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Group Key": [
          "(date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
        ],
        "Shared Hit Blocks": 13041,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Sort",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Startup Cost": 15237.92,
            "Total Cost": 15238.79,
            "Plan Rows": 350,
            "Plan Width": 24,
            "Actual Startup Time": 10.458,
            "Actual Total Time": 10.462,
            "Actual Rows": 51,
            "Actual Loops": 1,
            "Sort Key": [
              "(date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
            ],
            "Sort Method": "quicksort",
            "Sort Space Used": 41,
            "Sort Space Type": "Memory",
            "Shared Hit Blocks": 13041,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Append",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Startup Cost": 15213.49,
                "Total Cost": 15223.13,
                "Plan Rows": 350,
                "Plan Width": 24,
                "Actual Startup Time": 10.349,
                "Actual Total Time": 10.436,
                "Actual Rows": 360,
                "Actual Loops": 1,
                "Shared Hit Blocks": 13041,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0,
                "Subplans Removed": 0,
                "Plans": [
                  {
                    "Node Type": "Aggregate",
                    "Strategy": "Sorted",
                    "Partial Mode": "Simple",
                    "Parent Relationship": "Member",
                    "Parallel Aware": false,
                    "Async Capable": false,
                    "Startup Cost": 15213.49,
                    "Total Cost": 15221.37,
                    "Plan Rows": 349,
                    "Plan Width": 24,
                    "Actual Startup Time": 10.349,
                    "Actual Total Time": 10.411,
                    "Actual Rows": 360,
                    "Actual Loops": 1,
                    "Group Key": [
                      "(date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
                    ],
                    "Shared Hit Blocks": 13041,
                    "Shared Read Blocks": 0,
                    "Shared Dirtied Blocks": 0,
                    "Shared Written Blocks": 0,
                    "Local Hit Blocks": 0,
                    "Local Read Blocks": 0,
                    "Local Dirtied Blocks": 0,
                    "Local Written Blocks": 0,
                    "Temp Read Blocks": 0,
                    "Temp Written Blocks": 0,
                    "Plans": [
                      {
                        "Node Type": "Sort",
                        "Parent Relationship": "Outer",
                        "Parallel Aware": false,
                        "Async Capable": false,
                        "Startup Cost": 15213.49,
                        "Total Cost": 15214.37,
                        "Plan Rows": 352,
                        "Plan Width": 16,
                        "Actual Startup Time": 10.343,
                        "Actual Total Time": 10.353,
                        "Actual Rows": 360,
                        "Actual Loops": 1,
                        "Sort Key": [
                          "(date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
                        ],
                        "Sort Method": "quicksort",
                        "Sort Space Used": 39,
                        "Sort Space Type": "Memory",
                        "Shared Hit Blocks": 13041,
                        "Shared Read Blocks": 0,
                        "Shared Dirtied Blocks": 0,
                        "Shared Written Blocks": 0,
                        "Local Hit Blocks": 0,
                        "Local Read Blocks": 0,
                        "Local Dirtied Blocks": 0,
                        "Local Written Blocks": 0,
                        "Temp Read Blocks": 0,
                        "Temp Written Blocks": 0,
                        "Plans": [
                          {
                            "Node Type": "Bitmap Heap Scan",
                            "Parent Relationship": "Outer",
                            "Parallel Aware": false,
                            "Async Capable": false,
                            "Relation Name": "telemetry_samples",
                            "Alias": "telemetry_samples",
                            "Startup Cost": 1623.2,
                            "Total Cost": 15198.6,
                            "Plan Rows": 352,
                            "Plan Width": 16,
                            "Actual Startup Time": 10.151,
                            "Actual Total Time": 10.319,
                            "Actual Rows": 360,
                            "Actual Loops": 1,
                            "Recheck Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
                            "Rows Removed by Index Recheck": 0,
                            "Filter": "((captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
                            "Rows Removed by Filter": 19800,
                            "Exact Heap Blocks": 12658,
                            "Lossy Heap Blocks": 0,
                            "Shared Hit Blocks": 13041,
                            "Shared Read Blocks": 0,
                            "Shared Dirtied Blocks": 0,
                            "Shared Written Blocks": 0,
                            "Local Hit Blocks": 0,
                            "Local Read Blocks": 0,
                            "Local Dirtied Blocks": 0,
                            "Local Written Blocks": 0,
                            "Temp Read Blocks": 0,
                            "Temp Written Blocks": 0,
                            "Plans": [
                              {
                                "Node Type": "Bitmap Index Scan",
                                "Parent Relationship": "Outer",
                                "Parallel Aware": false,
                                "Async Capable": false,
                                "Index Name": "uq_telemetry_identity",
                                "Startup Cost": 0.0,
                                "Total Cost": 1623.11,
                                "Plan Rows": 19541,
                                "Plan Width": 0,
                                "Actual Startup Time": 1.56,
                                "Actual Total Time": 1.56,
                                "Actual Rows": 20160,
                                "Actual Loops": 1,
                                "Index Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
                                "Shared Hit Blocks": 383,
                                "Shared Read Blocks": 0,
                                "Shared Dirtied Blocks": 0,
                                "Shared Written Blocks": 0,
                                "Local Hit Blocks": 0,
                                "Local Read Blocks": 0,
                                "Local Dirtied Blocks": 0,
                                "Local Written Blocks": 0,
                                "Temp Read Blocks": 0,
                                "Temp Written Blocks": 0
                              }
                            ]
                          }
                        ]
                      }
                    ]
                  },
                  {
                    "Node Type": "Subquery Scan",
                    "Parent Relationship": "Member",
                    "Parallel Aware": false,
                    "Async Capable": false,
                    "Alias": "*SELECT* 2",
                    "Startup Cost": 0.0,
                    "Total Cost": 0.01,
                    "Plan Rows": 1,
                    "Plan Width": 24,
                    "Actual Startup Time": 0.008,
                    "Actual Total Time": 0.008,
                    "Actual Rows": 0,
                    "Actual Loops": 1,
                    "Shared Hit Blocks": 0,
                    "Shared Read Blocks": 0,
                    "Shared Dirtied Blocks": 0,
                    "Shared Written Blocks": 0,
                    "Local Hit Blocks": 0,
                    "Local Read Blocks": 0,
                    "Local Dirtied Blocks": 0,
                    "Local Written Blocks": 0,
                    "Temp Read Blocks": 0,
                    "Temp Written Blocks": 0,
                    "Plans": [
                      {
                        "Node Type": "Seq Scan",
                        "Parent Relationship": "Subquery",
                        "Parallel Aware": false,
                        "Async Capable": false,
                        "Relation Name": "telemetry_rollups",
                        "Alias": "telemetry_rollups",
                        "Startup Cost": 0.0,
                        "Total Cost": 0.0,
                        "Plan Rows": 1,
                        "Plan Width": 20,
                        "Actual Startup Time": 0.007,
                        "Actual Total Time": 0.008,
                        "Actual Rows": 0,
                        "Actual Loops": 1,
                        "Filter": "((bucket_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (bucket_at < '2026-12-06 23:59:00+00'::timestamp with time zone) AND ((robot_id)::text = 'seed-robot-0000'::text))",
                        "Rows Removed by Filter": 0,
                        "Shared Hit Blocks": 0,
                        "Shared Read Blocks": 0,
                        "Shared Dirtied Blocks": 0,
                        "Shared Written Blocks": 0,
                        "Local Hit Blocks": 0,
                        "Local Read Blocks": 0,
                        "Local Dirtied Blocks": 0,
                        "Local Written Blocks": 0,
                        "Temp Read Blocks": 0,
                        "Temp Written Blocks": 0
                      }
                    ]
                  }
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 23,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.194,
  "Triggers": [],
  "Execution Time": 10.581
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 1280.39,
    "Total Cost": 1280.51,
    "Plan Rows": 50,
    "Plan Width": 48,
    "Actual Startup Time": 0.464,
    "Actual Total Time": 0.469,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 236,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 1280.39,
        "Total Cost": 1280.89,
        "Plan Rows": 200,
        "Plan Width": 48,
        "Actual Startup Time": 0.463,
        "Actual Total Time": 0.465,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Sort Key": [
          "(date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
        ],
        "Sort Method": "top-N heapsort",
        "Sort Space Used": 30,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 236,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Aggregate",
            "Strategy": "Hashed",
            "Partial Mode": "Simple",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Startup Cost": 1270.25,
            "Total Cost": 1273.75,
            "Plan Rows": 200,
            "Plan Width": 48,
            "Actual Startup Time": 0.387,
            "Actual Total Time": 0.436,
            "Actual Rows": 360,
            "Actual Loops": 1,
            "Group Key": [
              "(date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone))"
            ],
            "Planned Partitions": 0,
            "HashAgg Batches": 1,
            "Peak Memory Usage": 109,
            "Disk Usage": 0,
            "Shared Hit Blocks": 236,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Append",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Startup Cost": 1261.5,
                "Total Cost": 1267.62,
                "Plan Rows": 350,
                "Plan Width": 24,
                "Actual Startup Time": 0.299,
                "Actual Total Time": 0.339,
                "Actual Rows": 360,
                "Actual Loops": 1,
                "Shared Hit Blocks": 236,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0,
                "Subplans Removed": 0,
                "Plans": [
                  {
                    "Node Type": "Aggregate",
                    "Strategy": "Hashed",
                    "Partial Mode": "Simple",
                    "Parent Relationship": "Member",
                    "Parallel Aware": false,
                    "Async Capable": false,
                    "Startup Cost": 1261.5,
                    "Total Cost": 1265.86,
                    "Plan Rows": 349,
                    "Plan Width": 24,
                    "Actual Startup Time": 0.298,
                    "Actual Total Time": 0.321,
                    "Actual Rows": 360,
                    "Actual Loops": 1,
                    "Group Key": [
                      "date_bin('00:01:00'::interval, telemetry_samples.captured_at, '1970-01-01 00:00:00+00'::timestamp with time zone)"
                    ],
                    "Planned Partitions": 0,
                    "HashAgg Batches": 1,
                    "Peak Memory Usage": 61,
                    "Disk Usage": 0,
                    "Shared Hit Blocks": 236,
                    "Shared Read Blocks": 0,
                    "Shared Dirtied Blocks": 0,
                    "Shared Written Blocks": 0,
                    "Local Hit Blocks": 0,
                    "Local Read Blocks": 0,
                    "Local Dirtied Blocks": 0,
                    "Local Written Blocks": 0,
                    "Temp Read Blocks": 0,
                    "Temp Written Blocks": 0,
                    "Plans": [
                      {
                        "Node Type": "Bitmap Heap Scan",
                        "Parent Relationship": "Outer",
                        "Parallel Aware": false,
                        "Async Capable": false,
                        "Relation Name": "telemetry_samples",
                        "Alias": "telemetry_samples",
                        "Startup Cost": 32.91,
                        "Total Cost": 1258.86,
                        "Plan Rows": 352,
                        "Plan Width": 16,
                        "Actual Startup Time": 0.049,
                        "Actual Total Time": 0.256,
                        "Actual Rows": 360,
                        "Actual Loops": 1,
                        "Recheck Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
                        "Rows Removed by Index Recheck": 0,
                        "Exact Heap Blocks": 227,
                        "Lossy Heap Blocks": 0,
                        "Shared Hit Blocks": 236,
                        "Shared Read Blocks": 0,
                        "Shared Dirtied Blocks": 0,
                        "Shared Written Blocks": 0,
                        "Local Hit Blocks": 0,
                        "Local Read Blocks": 0,
                        "Local Dirtied Blocks": 0,
                        "Local Written Blocks": 0,
                        "Temp Read Blocks": 0,
                        "Temp Written Blocks": 0,
                        "Plans": [
                          {
                            "Node Type": "Bitmap Index Scan",
                            "Parent Relationship": "Outer",
                            "Parallel Aware": false,
                            "Async Capable": false,
                            "Index Name": "ix_telemetry_robot_time",
                            "Startup Cost": 0.0,
                            "Total Cost": 32.82,
                            "Plan Rows": 352,
                            "Plan Width": 0,
                            "Actual Startup Time": 0.037,
                            "Actual Total Time": 0.037,
                            "Actual Rows": 360,
                            "Actual Loops": 1,
                            "Index Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (captured_at < '2026-12-06 23:59:00+00'::timestamp with time zone))",
                            "Shared Hit Blocks": 9,
                            "Shared Read Blocks": 0,
                            "Shared Dirtied Blocks": 0,
                            "Shared Written Blocks": 0,
                            "Local Hit Blocks": 0,
                            "Local Read Blocks": 0,
                            "Local Dirtied Blocks": 0,
                            "Local Written Blocks": 0,
                            "Temp Read Blocks": 0,
                            "Temp Written Blocks": 0
                          }
                        ]
                      }
                    ]
                  },
                  {
                    "Node Type": "Subquery Scan",
                    "Parent Relationship": "Member",
                    "Parallel Aware": false,
                    "Async Capable": false,
                    "Alias": "*SELECT* 2",
                    "Startup Cost": 0.0,
                    "Total Cost": 0.01,
                    "Plan Rows": 1,
                    "Plan Width": 24,
                    "Actual Startup Time": 0.003,
                    "Actual Total Time": 0.003,
                    "Actual Rows": 0,
                    "Actual Loops": 1,
                    "Shared Hit Blocks": 0,
                    "Shared Read Blocks": 0,
                    "Shared Dirtied Blocks": 0,
                    "Shared Written Blocks": 0,
                    "Local Hit Blocks": 0,
                    "Local Read Blocks": 0,
                    "Local Dirtied Blocks": 0,
                    "Local Written Blocks": 0,
                    "Temp Read Blocks": 0,
                    "Temp Written Blocks": 0,
                    "Plans": [
                      {
                        "Node Type": "Seq Scan",
                        "Parent Relationship": "Subquery",
                        "Parallel Aware": false,
                        "Async Capable": false,
                        "Relation Name": "telemetry_rollups",
                        "Alias": "telemetry_rollups",
                        "Startup Cost": 0.0,
                        "Total Cost": 0.0,
                        "Plan Rows": 1,
                        "Plan Width": 20,
                        "Actual Startup Time": 0.002,
                        "Actual Total Time": 0.002,
                        "Actual Rows": 0,
                        "Actual Loops": 1,
                        "Filter": "((bucket_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND (bucket_at < '2026-12-06 23:59:00+00'::timestamp with time zone) AND ((robot_id)::text = 'seed-robot-0000'::text))",
                        "Rows Removed by Filter": 0,
                        "Shared Hit Blocks": 0,
                        "Shared Read Blocks": 0,
                        "Shared Dirtied Blocks": 0,
                        "Shared Written Blocks": 0,
                        "Local Hit Blocks": 0,
                        "Local Read Blocks": 0,
                        "Local Dirtied Blocks": 0,
                        "Local Written Blocks": 0,
                        "Temp Read Blocks": 0,
                        "Temp Written Blocks": 0
                      }
                    ]
                  }
                ]
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 2,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.103,
  "Triggers": [],
  "Execution Time": 0.495
}
```

## 4. Missions at a site

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/missions?site_id=seed-site-0&start=2026-12-06+17%3A59%3A00%2B00%3A00&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "mission_id": "bd52edee-05d2-550a-953d-db4c9b842662",
      "site_id": "seed-site-0",
      "name": "seed synthetic 2949",
      "kind": "ONESHOT",
      "status": "SUCCEEDED",
      "required_capabilities": [
        "commands-v1",
        "simulated-motion"
      ],
      "min_battery": 20.0,
      "current_step": 4,
      "completed_cycles": 0,
      "version": 3,
      "created_at": "2026-12-06T18:07:27+00:00",
      "updated_at": "2026-12-06T18:08:27+00:00",
      "reason": null
    },
    {
      "mission_id": "8f6176c1-8c22-517f-b54d-cdf539aee926",
      "site_id": "seed-site-0",
      "name": "seed synthetic 2952",
      "kind": "ONESHOT",
      "status": "SUCCEEDED",
      "required_capabilities": [
        "commands-v1",
        "simulated-motion"
      ],
      "min_battery": 20.0,
      "current_step": 4,
      "completed_cycles": 0,
      "version": 3,
      "created_at": "2026-12-06T18:27:36+00:00",
      "updated_at": "2026-12-06T18:28:36+00:00",
      "reason": null
    }
  ],
  "next_cursor": "<opaque signed cursor>"
}
```

Representative SQL and bound parameters:

```sql
SELECT mission_id,status,created_at FROM missions WHERE site_id=:site AND created_at>=:start ORDER BY created_at,mission_id LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 120.35,
    "Total Cost": 120.39,
    "Plan Rows": 17,
    "Plan Width": 55,
    "Actual Startup Time": 0.405,
    "Actual Total Time": 0.408,
    "Actual Rows": 17,
    "Actual Loops": 1,
    "Shared Hit Blocks": 75,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 120.35,
        "Total Cost": 120.39,
        "Plan Rows": 17,
        "Plan Width": 55,
        "Actual Startup Time": 0.404,
        "Actual Total Time": 0.405,
        "Actual Rows": 17,
        "Actual Loops": 1,
        "Sort Key": [
          "created_at",
          "mission_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 27,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 75,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Seq Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "missions",
            "Alias": "missions",
            "Startup Cost": 0.0,
            "Total Cost": 120.0,
            "Plan Rows": 17,
            "Plan Width": 55,
            "Actual Startup Time": 0.39,
            "Actual Total Time": 0.399,
            "Actual Rows": 17,
            "Actual Loops": 1,
            "Filter": "((created_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND ((site_id)::text = 'seed-site-0'::text))",
            "Rows Removed by Filter": 2983,
            "Shared Hit Blocks": 75,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 29,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.124,
  "Triggers": [],
  "Execution Time": 0.415
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 46.89,
    "Total Cost": 46.93,
    "Plan Rows": 17,
    "Plan Width": 55,
    "Actual Startup Time": 0.033,
    "Actual Total Time": 0.035,
    "Actual Rows": 17,
    "Actual Loops": 1,
    "Shared Hit Blocks": 4,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 46.89,
        "Total Cost": 46.93,
        "Plan Rows": 17,
        "Plan Width": 55,
        "Actual Startup Time": 0.032,
        "Actual Total Time": 0.032,
        "Actual Rows": 17,
        "Actual Loops": 1,
        "Sort Key": [
          "created_at",
          "mission_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 27,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 4,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Heap Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "missions",
            "Alias": "missions",
            "Startup Cost": 4.45,
            "Total Cost": 46.54,
            "Plan Rows": 17,
            "Plan Width": 55,
            "Actual Startup Time": 0.019,
            "Actual Total Time": 0.026,
            "Actual Rows": 17,
            "Actual Loops": 1,
            "Recheck Cond": "(((site_id)::text = 'seed-site-0'::text) AND (created_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
            "Rows Removed by Index Recheck": 0,
            "Exact Heap Blocks": 2,
            "Lossy Heap Blocks": 0,
            "Shared Hit Blocks": 4,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Index Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Index Name": "ix_missions_site_time",
                "Startup Cost": 0.0,
                "Total Cost": 4.45,
                "Plan Rows": 17,
                "Plan Width": 0,
                "Actual Startup Time": 0.015,
                "Actual Total Time": 0.015,
                "Actual Rows": 17,
                "Actual Loops": 1,
                "Index Cond": "(((site_id)::text = 'seed-site-0'::text) AND (created_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
                "Shared Hit Blocks": 2,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 0,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.067,
  "Triggers": [],
  "Execution Time": 0.048
}
```

## 5. Mission status history

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/missions?status=CANCELLED&start=2026-12-06+17%3A59%3A00%2B00%3A00&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "mission_id": "4924f795-4545-5760-bb11-42fed69dc520",
      "site_id": "seed-site-1",
      "name": "seed synthetic 2950",
      "kind": "ONESHOT",
      "status": "CANCELLED",
      "required_capabilities": [
        "commands-v1",
        "simulated-motion"
      ],
      "min_battery": 20.0,
      "current_step": 0,
      "completed_cycles": 0,
      "version": 3,
      "created_at": "2026-12-06T18:14:10+00:00",
      "updated_at": "2026-12-06T18:15:10+00:00",
      "reason": null
    },
    {
      "mission_id": "268e77f0-ab38-53a4-9e2e-a12e91e9deeb",
      "site_id": "seed-site-0",
      "name": "seed synthetic 2955",
      "kind": "ONESHOT",
      "status": "CANCELLED",
      "required_capabilities": [
        "commands-v1",
        "simulated-motion"
      ],
      "min_battery": 20.0,
      "current_step": 0,
      "completed_cycles": 0,
      "version": 3,
      "created_at": "2026-12-06T18:47:45+00:00",
      "updated_at": "2026-12-06T18:48:45+00:00",
      "reason": null
    }
  ],
  "next_cursor": "<opaque signed cursor>"
}
```

Representative SQL and bound parameters:

```sql
SELECT mission_id,created_at FROM missions WHERE status='CANCELLED' AND created_at>=:start ORDER BY created_at,mission_id LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 120.17,
    "Total Cost": 120.19,
    "Plan Rows": 10,
    "Plan Width": 45,
    "Actual Startup Time": 0.307,
    "Actual Total Time": 0.308,
    "Actual Rows": 10,
    "Actual Loops": 1,
    "Shared Hit Blocks": 75,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 120.17,
        "Total Cost": 120.19,
        "Plan Rows": 10,
        "Plan Width": 45,
        "Actual Startup Time": 0.306,
        "Actual Total Time": 0.307,
        "Actual Rows": 10,
        "Actual Loops": 1,
        "Sort Key": [
          "created_at",
          "mission_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 75,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Seq Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "missions",
            "Alias": "missions",
            "Startup Cost": 0.0,
            "Total Cost": 120.0,
            "Plan Rows": 10,
            "Plan Width": 45,
            "Actual Startup Time": 0.297,
            "Actual Total Time": 0.302,
            "Actual Rows": 10,
            "Actual Loops": 1,
            "Filter": "((created_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND ((status)::text = 'CANCELLED'::text))",
            "Rows Removed by Filter": 2990,
            "Shared Hit Blocks": 75,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 0,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.036,
  "Triggers": [],
  "Execution Time": 0.333
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 0.28,
    "Total Cost": 4.48,
    "Plan Rows": 10,
    "Plan Width": 45,
    "Actual Startup Time": 0.013,
    "Actual Total Time": 0.015,
    "Actual Rows": 10,
    "Actual Loops": 1,
    "Shared Hit Blocks": 3,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Index Only Scan",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Scan Direction": "Forward",
        "Index Name": "ix_missions_status_time",
        "Relation Name": "missions",
        "Alias": "missions",
        "Startup Cost": 0.28,
        "Total Cost": 4.48,
        "Plan Rows": 10,
        "Plan Width": 45,
        "Actual Startup Time": 0.012,
        "Actual Total Time": 0.013,
        "Actual Rows": 10,
        "Actual Loops": 1,
        "Index Cond": "((status = 'CANCELLED'::text) AND (created_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
        "Rows Removed by Index Recheck": 0,
        "Heap Fetches": 0,
        "Shared Hit Blocks": 3,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 0,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.079,
  "Triggers": [],
  "Execution Time": 0.024
}
```

## 6. Robot assignment history

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/assignments?robot_id=seed-robot-0000&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "assignment_id": "dd15235e-b2dd-5826-a20b-91e77c738650",
      "mission_id": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72",
      "robot_id": "seed-robot-0000",
      "status": "CANCELLED",
      "actor": "synthetic-seed",
      "assigned_at": "2026-11-23T00:00:00+00:00",
      "ended_at": "2026-11-23T00:01:00+00:00",
      "current_command_id": null
    },
    {
      "assignment_id": "62aeb9db-3dbb-5aaa-8d7c-619dece17dd8",
      "mission_id": "48467fba-85f1-5567-bfc9-3ce72e1e193b",
      "robot_id": "seed-robot-0000",
      "status": "CANCELLED",
      "actor": "synthetic-seed",
      "assigned_at": "2026-11-23T03:21:30+00:00",
      "ended_at": "2026-11-23T03:22:30+00:00",
      "current_command_id": null
    }
  ],
  "next_cursor": "<opaque signed cursor>"
}
```

Representative SQL and bound parameters:

```sql
SELECT * FROM assignments WHERE robot_id=:robot LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 0.0,
    "Total Cost": 49.75,
    "Plan Rows": 50,
    "Plan Width": 221,
    "Actual Startup Time": 0.005,
    "Actual Total Time": 0.11,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 31,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Seq Scan",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Relation Name": "assignments",
        "Alias": "assignments",
        "Startup Cost": 0.0,
        "Total Cost": 99.5,
        "Plan Rows": 100,
        "Plan Width": 221,
        "Actual Startup Time": 0.004,
        "Actual Total Time": 0.107,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Filter": "((robot_id)::text = 'seed-robot-0000'::text)",
        "Rows Removed by Filter": 1421,
        "Shared Hit Blocks": 31,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 47,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.139,
  "Triggers": [],
  "Execution Time": 0.119
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 9.05,
    "Total Cost": 41.85,
    "Plan Rows": 50,
    "Plan Width": 221,
    "Actual Startup Time": 0.019,
    "Actual Total Time": 0.048,
    "Actual Rows": 50,
    "Actual Loops": 1,
    "Shared Hit Blocks": 34,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Bitmap Heap Scan",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Relation Name": "assignments",
        "Alias": "assignments",
        "Startup Cost": 9.05,
        "Total Cost": 74.64,
        "Plan Rows": 100,
        "Plan Width": 221,
        "Actual Startup Time": 0.019,
        "Actual Total Time": 0.045,
        "Actual Rows": 50,
        "Actual Loops": 1,
        "Recheck Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
        "Rows Removed by Index Recheck": 0,
        "Exact Heap Blocks": 31,
        "Lossy Heap Blocks": 0,
        "Shared Hit Blocks": 34,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Index Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Index Name": "ix_assignments_robot_mission",
            "Startup Cost": 0.0,
            "Total Cost": 9.03,
            "Plan Rows": 100,
            "Plan Width": 0,
            "Actual Startup Time": 0.013,
            "Actual Total Time": 0.013,
            "Actual Rows": 100,
            "Actual Loops": 1,
            "Index Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
            "Shared Hit Blocks": 3,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 21,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.17,
  "Triggers": [],
  "Execution Time": 0.059
}
```

## 7. Command history

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/history/robots/seed-robot-0000/commands?start=2026-12-06+17%3A59%3A00%2B00%3A00&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "command_id": "03fecdf6-3586-5b96-b7df-26e743df4133",
      "robot_id": "seed-robot-0000",
      "assignment_id": "034aaff5-f655-57b7-b185-98c7b9649ed3",
      "mission_result_applied": true,
      "operator_id": "synthetic-seed",
      "lease_id": "3ab65706-77a9-5c0d-b8f6-b1f1def5b855",
      "idempotency_key": "03fecdf6-3586-5b96-b7df-26e743df4133",
      "kind": "MOVE_TO",
      "target": {
        "x": 8,
        "y": 6
      },
      "ttl_ms": 30000,
      "issued_at": "2026-12-06T20:28:30+00:00",
      "expires_at": "2026-12-06T20:29:00+00:00",
      "state": "CANCELLED",
      "reason": null,
      "robot_status": "cancelled",
      "attempts": 1,
      "last_sent_at": null
    }
  ],
  "next_cursor": null
}
```

Representative SQL and bound parameters:

```sql
SELECT command_id,state,issued_at FROM fleetlink_commands WHERE robot_id=:robot AND issued_at>=:start ORDER BY issued_at,command_id LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 124.52,
    "Total Cost": 124.53,
    "Plan Rows": 2,
    "Plan Width": 55,
    "Actual Startup Time": 0.11,
    "Actual Total Time": 0.111,
    "Actual Rows": 1,
    "Actual Loops": 1,
    "Shared Hit Blocks": 103,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 124.52,
        "Total Cost": 124.53,
        "Plan Rows": 2,
        "Plan Width": 55,
        "Actual Startup Time": 0.11,
        "Actual Total Time": 0.11,
        "Actual Rows": 1,
        "Actual Loops": 1,
        "Sort Key": [
          "issued_at",
          "command_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 103,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Heap Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "fleetlink_commands",
            "Alias": "fleetlink_commands",
            "Startup Cost": 9.03,
            "Total Cost": 124.51,
            "Plan Rows": 2,
            "Plan Width": 55,
            "Actual Startup Time": 0.103,
            "Actual Total Time": 0.104,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Recheck Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
            "Rows Removed by Index Recheck": 0,
            "Filter": "(issued_at >= '2026-12-06 17:59:00+00'::timestamp with time zone)",
            "Rows Removed by Filter": 99,
            "Exact Heap Blocks": 100,
            "Lossy Heap Blocks": 0,
            "Shared Hit Blocks": 103,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Index Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Index Name": "fleetlink_commands_robot_id_idempotency_key_key",
                "Startup Cost": 0.0,
                "Total Cost": 9.03,
                "Plan Rows": 100,
                "Plan Width": 0,
                "Actual Startup Time": 0.017,
                "Actual Total Time": 0.017,
                "Actual Rows": 100,
                "Actual Loops": 1,
                "Index Cond": "((robot_id)::text = 'seed-robot-0000'::text)",
                "Shared Hit Blocks": 3,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 23,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.143,
  "Triggers": [],
  "Execution Time": 0.124
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 11.54,
    "Total Cost": 11.54,
    "Plan Rows": 2,
    "Plan Width": 55,
    "Actual Startup Time": 0.013,
    "Actual Total Time": 0.014,
    "Actual Rows": 1,
    "Actual Loops": 1,
    "Shared Hit Blocks": 3,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 11.54,
        "Total Cost": 11.54,
        "Plan Rows": 2,
        "Plan Width": 55,
        "Actual Startup Time": 0.013,
        "Actual Total Time": 0.013,
        "Actual Rows": 1,
        "Actual Loops": 1,
        "Sort Key": [
          "issued_at",
          "command_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 3,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Heap Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "fleetlink_commands",
            "Alias": "fleetlink_commands",
            "Startup Cost": 4.3,
            "Total Cost": 11.53,
            "Plan Rows": 2,
            "Plan Width": 55,
            "Actual Startup Time": 0.009,
            "Actual Total Time": 0.01,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Recheck Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (issued_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
            "Rows Removed by Index Recheck": 0,
            "Exact Heap Blocks": 1,
            "Lossy Heap Blocks": 0,
            "Shared Hit Blocks": 3,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Index Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Index Name": "ix_command_robot_time",
                "Startup Cost": 0.0,
                "Total Cost": 4.3,
                "Plan Rows": 2,
                "Plan Width": 0,
                "Actual Startup Time": 0.007,
                "Actual Total Time": 0.007,
                "Actual Rows": 1,
                "Actual Loops": 1,
                "Index Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (issued_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
                "Shared Hit Blocks": 2,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 61,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.141,
  "Triggers": [],
  "Execution Time": 0.022
}
```

## 8. Audit history

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/history/robots/seed-robot-0000/audit?start=2026-12-06+17%3A59%3A00%2B00%3A00&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "audit_id": 2971,
      "robot_id": "seed-robot-0000",
      "command_id": "03fecdf6-3586-5b96-b7df-26e743df4133",
      "actor": "synthetic-seed",
      "action": "SYNTHETIC_RESULT",
      "at": "2026-12-06T20:28:30+00:00",
      "details": {
        "synthetic": true,
        "mission_id": "0005a2de-95a0-5a4d-bd1d-524c20ec4171"
      }
    }
  ],
  "next_cursor": null
}
```

Representative SQL and bound parameters:

```sql
SELECT audit_id,at,action FROM fleetlink_audit WHERE robot_id=:robot AND at>=:start ORDER BY at,audit_id LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 124.01,
    "Total Cost": 124.02,
    "Plan Rows": 2,
    "Plan Width": 29,
    "Actual Startup Time": 0.192,
    "Actual Total Time": 0.193,
    "Actual Rows": 1,
    "Actual Loops": 1,
    "Shared Hit Blocks": 79,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 124.01,
        "Total Cost": 124.02,
        "Plan Rows": 2,
        "Plan Width": 29,
        "Actual Startup Time": 0.191,
        "Actual Total Time": 0.192,
        "Actual Rows": 1,
        "Actual Loops": 1,
        "Sort Key": [
          "at",
          "audit_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 79,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Seq Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "fleetlink_audit",
            "Alias": "fleetlink_audit",
            "Startup Cost": 0.0,
            "Total Cost": 124.0,
            "Plan Rows": 2,
            "Plan Width": 29,
            "Actual Startup Time": 0.186,
            "Actual Total Time": 0.188,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Filter": "((at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND ((robot_id)::text = 'seed-robot-0000'::text))",
            "Rows Removed by Filter": 2999,
            "Shared Hit Blocks": 79,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 0,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.05,
  "Triggers": [],
  "Execution Time": 0.201
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 11.39,
    "Total Cost": 11.39,
    "Plan Rows": 2,
    "Plan Width": 29,
    "Actual Startup Time": 0.016,
    "Actual Total Time": 0.016,
    "Actual Rows": 1,
    "Actual Loops": 1,
    "Shared Hit Blocks": 3,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 11.39,
        "Total Cost": 11.39,
        "Plan Rows": 2,
        "Plan Width": 29,
        "Actual Startup Time": 0.015,
        "Actual Total Time": 0.016,
        "Actual Rows": 1,
        "Actual Loops": 1,
        "Sort Key": [
          "at",
          "audit_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 3,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Heap Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "fleetlink_audit",
            "Alias": "fleetlink_audit",
            "Startup Cost": 4.3,
            "Total Cost": 11.38,
            "Plan Rows": 2,
            "Plan Width": 29,
            "Actual Startup Time": 0.011,
            "Actual Total Time": 0.011,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Recheck Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
            "Rows Removed by Index Recheck": 0,
            "Exact Heap Blocks": 1,
            "Lossy Heap Blocks": 0,
            "Shared Hit Blocks": 3,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Index Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Index Name": "ix_audit_robot_time",
                "Startup Cost": 0.0,
                "Total Cost": 4.3,
                "Plan Rows": 2,
                "Plan Width": 0,
                "Actual Startup Time": 0.008,
                "Actual Total Time": 0.008,
                "Actual Rows": 1,
                "Actual Loops": 1,
                "Index Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
                "Shared Hit Blocks": 2,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 35,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.15,
  "Triggers": [],
  "Execution Time": 0.027
}
```

## 9. Event history

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/history/robots/seed-robot-0000/events?start=2026-12-06+17%3A59%3A00%2B00%3A00&limit=2"
```

Recorded response:

```json
{
  "items": [
    {
      "event_id": "b0eee294-4a92-532b-bc05-2721f5beeaf7",
      "robot_id": "seed-robot-0000",
      "captured_at": "2026-12-06T20:28:30+00:00",
      "event_type": "SYNTHETIC_MISSION_RESULT",
      "payload": {
        "synthetic": true,
        "status": "CANCELLED"
      }
    }
  ],
  "next_cursor": null
}
```

Representative SQL and bound parameters:

```sql
SELECT event_id,event_type,captured_at FROM events WHERE robot_id=:robot AND captured_at>=:start ORDER BY captured_at,event_id LIMIT 50
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 107.01,
    "Total Cost": 107.02,
    "Plan Rows": 2,
    "Plan Width": 70,
    "Actual Startup Time": 0.183,
    "Actual Total Time": 0.184,
    "Actual Rows": 1,
    "Actual Loops": 1,
    "Shared Hit Blocks": 62,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 107.01,
        "Total Cost": 107.02,
        "Plan Rows": 2,
        "Plan Width": 70,
        "Actual Startup Time": 0.183,
        "Actual Total Time": 0.183,
        "Actual Rows": 1,
        "Actual Loops": 1,
        "Sort Key": [
          "captured_at",
          "event_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 62,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Seq Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "events",
            "Alias": "events",
            "Startup Cost": 0.0,
            "Total Cost": 107.0,
            "Plan Rows": 2,
            "Plan Width": 70,
            "Actual Startup Time": 0.176,
            "Actual Total Time": 0.179,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Filter": "((captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone) AND ((robot_id)::text = 'seed-robot-0000'::text))",
            "Rows Removed by Filter": 2999,
            "Shared Hit Blocks": 62,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 24,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.116,
  "Triggers": [],
  "Execution Time": 0.193
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Limit",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 11.26,
    "Total Cost": 11.27,
    "Plan Rows": 2,
    "Plan Width": 70,
    "Actual Startup Time": 0.026,
    "Actual Total Time": 0.027,
    "Actual Rows": 1,
    "Actual Loops": 1,
    "Shared Hit Blocks": 3,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Sort",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Startup Cost": 11.26,
        "Total Cost": 11.27,
        "Plan Rows": 2,
        "Plan Width": 70,
        "Actual Startup Time": 0.026,
        "Actual Total Time": 0.026,
        "Actual Rows": 1,
        "Actual Loops": 1,
        "Sort Key": [
          "captured_at",
          "event_id"
        ],
        "Sort Method": "quicksort",
        "Sort Space Used": 25,
        "Sort Space Type": "Memory",
        "Shared Hit Blocks": 3,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Heap Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Relation Name": "events",
            "Alias": "events",
            "Startup Cost": 4.3,
            "Total Cost": 11.25,
            "Plan Rows": 2,
            "Plan Width": 70,
            "Actual Startup Time": 0.023,
            "Actual Total Time": 0.023,
            "Actual Rows": 1,
            "Actual Loops": 1,
            "Recheck Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
            "Rows Removed by Index Recheck": 0,
            "Exact Heap Blocks": 1,
            "Lossy Heap Blocks": 0,
            "Shared Hit Blocks": 3,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0,
            "Plans": [
              {
                "Node Type": "Bitmap Index Scan",
                "Parent Relationship": "Outer",
                "Parallel Aware": false,
                "Async Capable": false,
                "Index Name": "ix_events_robot_time",
                "Startup Cost": 0.0,
                "Total Cost": 4.3,
                "Plan Rows": 2,
                "Plan Width": 0,
                "Actual Startup Time": 0.019,
                "Actual Total Time": 0.02,
                "Actual Rows": 1,
                "Actual Loops": 1,
                "Index Cond": "(((robot_id)::text = 'seed-robot-0000'::text) AND (captured_at >= '2026-12-06 17:59:00+00'::timestamp with time zone))",
                "Shared Hit Blocks": 2,
                "Shared Read Blocks": 0,
                "Shared Dirtied Blocks": 0,
                "Shared Written Blocks": 0,
                "Local Hit Blocks": 0,
                "Local Read Blocks": 0,
                "Local Dirtied Blocks": 0,
                "Local Written Blocks": 0,
                "Temp Read Blocks": 0,
                "Temp Written Blocks": 0
              }
            ]
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 22,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.095,
  "Triggers": [],
  "Execution Time": 0.035
}
```

## 10. Ordered mission steps

```powershell
curl.exe -H "Authorization: Bearer $env:OPERATOR_TOKEN" "http://127.0.0.1:8000/v1/missions/6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
```

Recorded response:

```json
{
  "mission_id": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72",
  "site_id": "seed-site-0",
  "name": "seed synthetic 0",
  "kind": "ONESHOT",
  "status": "CANCELLED",
  "required_capabilities": [
    "commands-v1",
    "simulated-motion"
  ],
  "min_battery": 20.0,
  "current_step": 0,
  "completed_cycles": 0,
  "version": 3,
  "created_at": "2026-11-23T00:00:00+00:00",
  "updated_at": "2026-11-23T00:01:00+00:00",
  "reason": null,
  "steps": [
    {
      "step_id": "abfc3365-7b2f-51ef-a8b6-6f6156523132",
      "mission_id": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72",
      "waypoint_id": "seed-p-0-0",
      "step_order": 0,
      "ttl_ms": 30000
    },
    {
      "step_id": "155e9a96-493a-5090-83a9-cfa0882fb513",
      "mission_id": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72",
      "waypoint_id": "seed-p-0-1",
      "step_order": 1,
      "ttl_ms": 30000
    },
    {
      "step_id": "e28d8443-d4dd-5f1a-bb20-1fe13f81e5af",
      "mission_id": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72",
      "waypoint_id": "seed-p-0-2",
      "step_order": 2,
      "ttl_ms": 30000
    },
    {
      "step_id": "864a7432-ec77-5c13-92a0-d257819505e4",
      "mission_id": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72",
      "waypoint_id": "seed-p-0-3",
      "step_order": 3,
      "ttl_ms": 30000
    }
  ]
}
```

Representative SQL and bound parameters:

```sql
SELECT * FROM mission_steps WHERE mission_id=:mission ORDER BY step_order
```

```json
{
  "robot": "seed-robot-0000",
  "site": "seed-site-0",
  "start": "2026-12-06 17:59:00+00:00",
  "end": "2026-12-06 23:59:00+00:00",
  "mission": "6e0bf3af-d93d-5e4c-bf34-df53f5041c72"
}
```

EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON), before:

```json
{
  "Plan": {
    "Node Type": "Sort",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 335.04,
    "Total Cost": 335.05,
    "Plan Rows": 4,
    "Plan Width": 93,
    "Actual Startup Time": 0.634,
    "Actual Total Time": 0.635,
    "Actual Rows": 4,
    "Actual Loops": 1,
    "Sort Key": [
      "step_order"
    ],
    "Sort Method": "quicksort",
    "Sort Space Used": 25,
    "Sort Space Type": "Memory",
    "Shared Hit Blocks": 185,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Seq Scan",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Relation Name": "mission_steps",
        "Alias": "mission_steps",
        "Startup Cost": 0.0,
        "Total Cost": 335.0,
        "Plan Rows": 4,
        "Plan Width": 93,
        "Actual Startup Time": 0.005,
        "Actual Total Time": 0.629,
        "Actual Rows": 4,
        "Actual Loops": 1,
        "Filter": "((mission_id)::text = '6e0bf3af-d93d-5e4c-bf34-df53f5041c72'::text)",
        "Rows Removed by Filter": 11996,
        "Shared Hit Blocks": 185,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 32,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.161,
  "Triggers": [],
  "Execution Time": 0.645
}
```

After:

```json
{
  "Plan": {
    "Node Type": "Sort",
    "Parallel Aware": false,
    "Async Capable": false,
    "Startup Cost": 18.64,
    "Total Cost": 18.65,
    "Plan Rows": 4,
    "Plan Width": 93,
    "Actual Startup Time": 0.012,
    "Actual Total Time": 0.013,
    "Actual Rows": 4,
    "Actual Loops": 1,
    "Sort Key": [
      "step_order"
    ],
    "Sort Method": "quicksort",
    "Sort Space Used": 25,
    "Sort Space Type": "Memory",
    "Shared Hit Blocks": 3,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0,
    "Plans": [
      {
        "Node Type": "Bitmap Heap Scan",
        "Parent Relationship": "Outer",
        "Parallel Aware": false,
        "Async Capable": false,
        "Relation Name": "mission_steps",
        "Alias": "mission_steps",
        "Startup Cost": 4.32,
        "Total Cost": 18.6,
        "Plan Rows": 4,
        "Plan Width": 93,
        "Actual Startup Time": 0.009,
        "Actual Total Time": 0.009,
        "Actual Rows": 4,
        "Actual Loops": 1,
        "Recheck Cond": "((mission_id)::text = '6e0bf3af-d93d-5e4c-bf34-df53f5041c72'::text)",
        "Rows Removed by Index Recheck": 0,
        "Exact Heap Blocks": 1,
        "Lossy Heap Blocks": 0,
        "Shared Hit Blocks": 3,
        "Shared Read Blocks": 0,
        "Shared Dirtied Blocks": 0,
        "Shared Written Blocks": 0,
        "Local Hit Blocks": 0,
        "Local Read Blocks": 0,
        "Local Dirtied Blocks": 0,
        "Local Written Blocks": 0,
        "Temp Read Blocks": 0,
        "Temp Written Blocks": 0,
        "Plans": [
          {
            "Node Type": "Bitmap Index Scan",
            "Parent Relationship": "Outer",
            "Parallel Aware": false,
            "Async Capable": false,
            "Index Name": "uq_mission_step_order",
            "Startup Cost": 0.0,
            "Total Cost": 4.32,
            "Plan Rows": 4,
            "Plan Width": 0,
            "Actual Startup Time": 0.007,
            "Actual Total Time": 0.007,
            "Actual Rows": 4,
            "Actual Loops": 1,
            "Index Cond": "((mission_id)::text = '6e0bf3af-d93d-5e4c-bf34-df53f5041c72'::text)",
            "Shared Hit Blocks": 2,
            "Shared Read Blocks": 0,
            "Shared Dirtied Blocks": 0,
            "Shared Written Blocks": 0,
            "Local Hit Blocks": 0,
            "Local Read Blocks": 0,
            "Local Dirtied Blocks": 0,
            "Local Written Blocks": 0,
            "Temp Read Blocks": 0,
            "Temp Written Blocks": 0
          }
        ]
      }
    ]
  },
  "Planning": {
    "Shared Hit Blocks": 0,
    "Shared Read Blocks": 0,
    "Shared Dirtied Blocks": 0,
    "Shared Written Blocks": 0,
    "Local Hit Blocks": 0,
    "Local Read Blocks": 0,
    "Local Dirtied Blocks": 0,
    "Local Written Blocks": 0,
    "Temp Read Blocks": 0,
    "Temp Written Blocks": 0
  },
  "Planning Time": 0.044,
  "Triggers": [],
  "Execution Time": 0.023
}
```

## Cursor continuation

Keep every original filter unchanged and pass next_cursor as cursor. The response shape remains {items, next_cursor}; null means there is no further page. Cursors bind to the resource, robot, time filters and resolution. A cursor cannot be reused for a different query.

```powershell
$first = Invoke-RestMethod -Headers @{Authorization="Bearer $env:OPERATOR_TOKEN"} -Uri 'http://127.0.0.1:8000/v1/missions?limit=2'
$cursor = [uri]::EscapeDataString($first.next_cursor)
$next = Invoke-RestMethod -Headers @{Authorization="Bearer $env:OPERATOR_TOKEN"} -Uri "http://127.0.0.1:8000/v1/missions?limit=2&cursor=$cursor"
```

Keyset pagination avoids scanning an increasing OFFSET and uses an ID tie-breaker for identical timestamps. It provides stable continuation over existing rows, rather than a database snapshot across requests. Concurrent edits, new backdated arrivals and retention can change which rows remain visible.

Legacy /v1/robots and /v1/robots/{id}/audit retain their older live/read contracts for compatibility. Every new Week 5 list uses the common envelope.
