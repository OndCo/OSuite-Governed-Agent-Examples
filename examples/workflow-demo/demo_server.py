"""Loopback-only OSuite and idempotent target double. Never use production data."""

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from scenarios import examples

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "--approve-after",
    type=int,
    default=1,
    metavar="N",
    help="keep a request waiting until its Nth status check",
)
parser.add_argument(
    "--deny", action="store_true", help="deny every request instead of approving it"
)
options = parser.parse_args()

lock = threading.Lock()
events = []
actions = {}
ledger = {}
checks = {}


def record(id, plan):
    a = dict(
        action_id=id,
        status="running",
        input_summary=json.dumps(dict(tool_input=plan)),
        policy_snapshot=dict(effective_decision="require_approval"),
    )
    return dict(
        action=a,
        decision=dict(decision="require_approval"),
        approval=dict(
            action_id=id, state="approved", required_approvals=1, approvals_granted=1
        ),
    )


def decide(id):
    checks[id] = checks.get(id, 0) + 1
    waiting = checks[id] < options.approve_after
    state = "pending" if waiting else "denied" if options.deny else "approved"
    res = actions[id]
    if res["action"]["status"] in ("running", "pending_approval"):
        res["action"]["status"] = "pending_approval" if waiting else "running"
        res["approval"].update(state=state, approvals_granted=int(state == "approved"))


def seed():
    for slug, _, _, _, a, _ in examples():
        for mode in ["approved", "changed", "timeout", "denied", "unknown"]:
            id = "act_" + slug + "_" + mode
            actions[id] = record(id, a)
            if mode == "denied":
                actions[id]["approval"]["state"] = "denied"


seed()


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_call(self):
        p = self.path
        id = p.split("/")[-1]
        data = json.loads(
            self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}"
        )
        ev = dict(method=self.command, path=p)
        delay = False
        with lock:
            events.append(ev)
            res = {"ok": True}
            status = 200
            if (
                p.startswith("/api/")
                and self.headers.get("x-api-key") != "OSUITE_API_KEY"
            ):
                status = 401
            elif p == "/api/actions":
                id = data["action_id"]
                plan = json.loads(data["input_summary"])["tool_input"]
                actions[id] = res = record(id, plan)
                checks[id] = 0
                if options.approve_after > 1 or options.deny:
                    res["approval"].update(state="pending", approvals_granted=0)
                    res["action"]["status"] = "pending_approval"
                ev.update(action_id=id, reviewed=plan)
            elif p.startswith("/api/actions/"):
                if id not in actions:
                    status = 404
                else:
                    res = actions[id]
                    if self.command == "GET" and id in checks:
                        decide(id)
                    if self.command == "PATCH":
                        res["action"]["status"] = data["status"]
                        ev["outcome"] = data["output_summary"]
            elif p.startswith("/target/"):
                if self.command == "POST":
                    key = self.headers.get("Idempotency-Key")
                    ev.update(body=data, key=key)
                    if (
                        key != id
                        or id not in actions
                        or data
                        != json.loads(actions[id]["action"]["input_summary"])[
                            "tool_input"
                        ]
                    ):
                        status = 409
                    else:
                        ev["first_write"] = id not in ledger
                        res = ledger.setdefault(
                            id,
                            dict(
                                action_id=id,
                                request=data,
                                status="completed",
                                receipt="receipt-" + id,
                            ),
                        )
                        delay = self.headers.get(
                            "X-Demo-Timeout"
                        ) == "yes" or id.endswith(("_timeout", "_unknown"))
                        if delay:
                            ev["delay_ms"] = 1800
                elif id in ledger and not id.endswith("_unknown"):
                    res = ledger[id]
                else:
                    status, res = 404, dict(status="unknown")
            elif p not in [
                "/api/setup/ping",
                "/api/runtime-sessions",
                "/api/runtime-events",
            ]:
                status = 404
            ev["http"] = status
        raw = json.dumps(res).encode()
        if delay:
            time.sleep(1.8)
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except OSError:
            pass

    do_POST = do_GET = do_PATCH = handle_call


def server():
    return ThreadingHTTPServer(("127.0.0.1", 18761), Stub)


if __name__ == "__main__":
    print(
        "Demo listening on 127.0.0.1:18761. Press Ctrl-C to stop and reset.", flush=True
    )
    server().serve_forever()
