"""Compare isolated checkout latency with and without active observability."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from math import ceil
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter
from unittest.mock import patch
from urllib.request import HTTPCookieProcessor, build_opener

from business import eligible_date, la_today
from checkout_http_check import post
import observability as obs
from system_http_check import local_site
from test_core import DatabaseCase, test_order


def sample(active):
    case = DatabaseCase()
    case.setUp()
    try:
        with TemporaryDirectory() as folder:
            monitor = obs.Monitor(Path(folder), expected_workers=()) if active else None
            with patch.object(obs, "ACTIVE", monitor), patch("portal_access.allowed", return_value=True), local_site(workers=False) as origin:
                day = la_today()
                dates = [value.isoformat() for offset in range(1, 80)
                         if eligible_date("boards", (value := day + timedelta(days=offset)).isoformat(), day)][:40]
                sessions = []
                for _ in dates:
                    client = build_opener(HTTPCookieProcessor())
                    status, _, session = post(client, origin, "/api/checkout", {"action":"prepare"})
                    assert status == 200
                    sessions.append((client, session["attempt"]))
                done = Event()
                sampler = monitor.start_sampler(done) if monitor else None

                def checkout(index):
                    client, attempt = sessions[index]
                    start = perf_counter()
                    status, _, _ = post(client, origin, "/api/bookings", test_order(date=dates[index], locale="en"),
                                        {"Checkout-Attempt":attempt})
                    return status, (perf_counter()-start)*1000

                try:
                    with ThreadPoolExecutor(max_workers=4) as workers:
                        data = list(workers.map(checkout, range(len(dates))))
                finally:
                    done.set()
                    if sampler:
                        sampler.join(timeout=5)
                assert all(status == 201 for status, _ in data)
                return [duration for _, duration in data]
    finally:
        case.doCleanups()


if __name__ == "__main__":
    values = {False: [], True: []}
    for active in (False, True, True, False, False, True):
        values[active].extend(sample(active))
    engine = "PostgreSQL" if os.getenv("TEST_DATABASE_URL") else "SQLite"
    for active, samples in values.items():
        p95 = sorted(samples)[ceil(.95*len(samples))-1]
        print(f"{engine} monitoring {'on' if active else 'off'} | {len(samples)} checkout requests, 0 errors | "
              f"p50 {median(samples):.2f} ms | p95 {p95:.2f} ms", flush=True)
