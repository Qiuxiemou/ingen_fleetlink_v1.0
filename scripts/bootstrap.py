"""One-time local Compose setup. Standard library only. Never overwrite an existing environment."""

import secrets
from pathlib import Path


def main():
    path = Path(".env.compose")
    if not path.exists():
        with path.open("x", encoding="ascii") as env:
            for key in (
                "PG_PASSWORD",
                "ROBOT_DEV_TOKEN",
                "OPERATOR_TOKEN",
                "CURSOR_SECRET",
            ):
                print(key + "=" + secrets.token_urlsafe(32), file=env)
            print("LINK_PREDICTOR_ENABLED=true", file=env)
        path.chmod(0o600)
    print("Read OPERATOR_TOKEN in .env.compose to sign in at http://127.0.0.1:15173/")


if __name__ == "__main__":
    main()
