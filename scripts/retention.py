import argparse
import json

from app.core.logging import setup_logging
from app.services.retention import run_retention


def main():
    parser = argparse.ArgumentParser(
        description="Aggregate and expire fleet telemetry/events. Defaults to dry-run."
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    setup_logging()
    print(json.dumps(run_retention(not args.apply), indent=2))


if __name__ == "__main__":
    main()
