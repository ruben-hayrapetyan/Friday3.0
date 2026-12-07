"""What Friday for Linux's scripts ask Friday's server (setup.sh, friday-open), with Friday's own Python: a fresh
Ubuntu has no curl.

    ask.py status PORT        prints the server's pid when Friday answers on PORT; nothing otherwise
    ask.py ready PORT         exits 0 when Friday is set up (a time zone and sleep: its first start's init done)
    ask.py taken PORT         exits 0 when something that isn't Friday answers on PORT
    ask.py join PORT PASS     joins as a test user with a pass from their page; prints "joined" or what was said
"""

import contextlib
import json
import sys
import urllib.error
import urllib.request


def ask(port: str, path: str, body: dict | None = None, timeout: float = 2) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data,
                                     headers={"Content-Type": "application/json"} if data else {})  # fmt: skip
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.loads(answer.read())


def main(what: str, port: str, *rest: str) -> int:
    if what == "status":
        with contextlib.suppress(OSError, ValueError):
            print(ask(port, "/api/q/status").get("server_pid") or "")
        return 0
    if what == "ready":
        try:
            return 0 if ask(port, "/api/q/status").get("ready") else 1
        except (OSError, ValueError):
            return 1
    if what == "taken":
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).close()
        except urllib.error.HTTPError:
            return 0  # something answers, if not with a page
        except OSError:
            return 1
        try:
            return 1 if ask(port, "/api/q/status").get("server_pid") else 0
        except (OSError, ValueError):
            return 0
    if what == "join":
        try:
            said = ask(port, "/api/c/update_test_invite", {"invite": rest[0]}, timeout=60)
        except urllib.error.HTTPError as refused:
            try:
                print(json.loads(refused.read()).get("message") or refused)
            except ValueError:
                print(refused)
            return 1
        except OSError as wrong:
            print(wrong)
            return 1
        said = said.get("result", said)  # a command's answer comes as {"result": …}
        joined = (said.get("test_user") or {}).get("device")
        print("joined" if joined else "not joined")
        return 0 if joined else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
