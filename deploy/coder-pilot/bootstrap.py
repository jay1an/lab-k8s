"""Create or log in to the synthetic administrator on the local Coder tunnel."""

import argparse
import json
import os
from pathlib import Path
import secrets
import ssl
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(ca, path, body):
    response = urlopen(
        Request(
            f"https://127.0.0.1:18443/api/v2/{path}",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        ),
        context=ssl.create_default_context(cafile=ca),
        timeout=15,
    )
    with response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    credentials = args.bundle / "pilot-admin.json"
    ca = args.bundle / "ca.pem"
    if not credentials.exists():
        account = {"email": "coder-pilot-admin@example.invalid", "password": secrets.token_urlsafe(32)}
        with credentials.open("x") as stream:
            json.dump(account, stream)
    account = json.loads(credentials.read_text())
    try:
        request(ca, "users/first", {**account, "username": "pilot-admin", "name": "Pilot Admin"})
    except HTTPError as error:
        if error.code != 409:
            raise
    session = request(ca, "users/login", account)
    token_path = args.bundle / "session"
    token_path.write_text(session["session_token"] + "\n")
    print("Synthetic administrator authenticated through the TLS tunnel.")


if __name__ == "__main__":
    main()
