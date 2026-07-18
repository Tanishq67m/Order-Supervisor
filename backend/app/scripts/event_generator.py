"""
event_generator.py  -  Simulate a realistic order lifecycle by firing events into
a running workflow, one after another, with pauses so you can watch the agent
sleep and wake between them.

Usage (backend running on :8000):
    python -m app.scripts.event_generator <run_id>
    python -m app.scripts.event_generator <run_id> --fast      # short gaps
    python -m app.scripts.event_generator <run_id> --scenario happy

Scenarios:
    problem (default) - payment issue + shipment delay + customer message + delivered
    happy             - smooth order, mostly routine events (agent stays quiet)
"""
from __future__ import annotations

import argparse
import time

import httpx

API = "http://localhost:8000"

SCENARIOS: dict[str, list[dict]] = {
    # A bumpy order: several events SHOULD wake the agent and trigger actions.
    "problem": [
        {"type": "order_created", "data": {"item": "Mechanical Keyboard", "value": 129}},
        {"type": "payment_confirmed", "data": {}},
        {"type": "shipment_created", "data": {"carrier": "BlueDart"}},
        {"type": "shipment_delayed", "data": {"reason": "carrier backlog", "eta_days": 3}},
        {"type": "customer_message_received", "data": {"text": "Where is my order?!"}},
        {"type": "delivered", "data": {}},   # terminal -> workflow finalizes
    ],
    # A calm order: routine events the classifier should mostly ignore.
    "happy": [
        {"type": "order_created", "data": {"item": "USB Cable", "value": 9}},
        {"type": "payment_confirmed", "data": {}},
        {"type": "shipment_created", "data": {"carrier": "DTDC"}},
        {"type": "delivered", "data": {}},
    ],
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run_id", help="the run id (UUID) returned when you started the run")
    ap.add_argument("--scenario", default="problem", choices=list(SCENARIOS))
    ap.add_argument("--fast", action="store_true", help="use short 6s gaps")
    ap.add_argument("--gap", type=int, default=20, help="seconds between events")
    args = ap.parse_args()

    gap = 6 if args.fast else args.gap
    events = SCENARIOS[args.scenario]

    with httpx.Client(timeout=30) as client:
        for i, ev in enumerate(events, 1):
            r = client.post(f"{API}/api/runs/{args.run_id}/events", json=ev)
            r.raise_for_status()
            print(f"[{i}/{len(events)}] sent {ev['type']}  ->  {r.json()}")
            if i < len(events):
                print(f"    (waiting {gap}s so you can watch the agent sleep/wake...)")
                time.sleep(gap)
    print("Done. Watch the run in the UI or the Temporal UI at http://localhost:8080")


if __name__ == "__main__":
    main()
