"""Check the Docker Compose deployment from the host with Python's standard library."""

import argparse
import json
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


def read(path, token=None):
    req = Request(path, headers={"Authorization": "Bearer " + token} if token else {})
    with urlopen(req, timeout=4) as r:
        return r.read().decode()


def verify(metrics):
    front = "http://127.0.0.1:15173"
    api = "http://127.0.0.1:18806"
    env = dict(
        line.split("=", 1)
        for line in Path(".env.compose").read_text().splitlines()
        if "=" in line
    )
    assert "FleetLink" in read(front)
    assert json.loads(read(api + "/readyz"))["status"] == "ready"
    assert json.loads(read("http://127.0.0.1:18475/proxies/rovers"))["enabled"]
    json.loads(read(front + "/v1/rules", env["OPERATOR_TOKEN"]))

    def counters():
        return {
            bot["robot_id"]: bot["link"]["last_sample_seq"]
            for bot in json.loads(read(front + "/v1/robots"))
            if bot["link"]["state"] == "ONLINE"
        }

    sample = counters()
    time.sleep(1)
    newer = counters()
    assert len(sample) == 3 and all(
        newer.get(key, 0) > value > 0 for key, value in sample.items()
    )
    assert 'fleetlink_robots{state="ONLINE"} 3.0' in read(api + "/metrics")
    if metrics:
        targets = json.loads(read("http://127.0.0.1:19090/api/v1/targets"))["data"][
            "activeTargets"
        ]
        assert any(
            t["labels"]["job"] == "fleetlink" and t["health"] == "up" for t in targets
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--metrics", action="store_true")
    deadline = time.monotonic() + 50
    args = parser.parse_args()
    while True:
        try:
            verify(args.metrics)
            print(
                "Ready. Authenticated API, console proxy, database, metrics and three advancing rover sequences verified."
            )
            break
        except (AssertionError, URLError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)
