"""Bounded loopback checkout baseline. Run only with disposable test databases."""
from concurrent.futures import ThreadPoolExecutor
from math import ceil
import os
import sqlite3
from statistics import median
from threading import Lock
from time import perf_counter
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

import database
from checkout_http_check import post
from system_http_check import local_site
from test_core import DatabaseCase, test_order


def measure(batch, workers, duplicate):
    fixture = DatabaseCase()
    fixture.setUp()
    try:
        waits = []
        lock = Lock()
        original_connect, original_execute = sqlite3.connect, database.Database.execute
        def timed(started):
            with lock:
                waits.append((perf_counter()-started)*1000)

        class TimedSQLite(sqlite3.Connection):
            def execute(self, query, *args):
                start = perf_counter()
                try:
                    return super().execute(query, *args)
                finally:
                    if query == "BEGIN IMMEDIATE":
                        timed(start)

        def execute(db, query, *args):
            start = perf_counter()
            try:
                return original_execute(db, query, *args)
            finally:
                if "pg_advisory_xact_lock" in query:
                    timed(start)

        def connect(*args, **kwargs):
            return original_connect(*args, factory=TimedSQLite, **kwargs)

        with local_site(workers=False) as origin, patch("portal_access.allowed", return_value=True):
            sessions = []
            for _ in range(1 if duplicate else batch):
                client = build_opener(HTTPCookieProcessor())
                code, _, data = post(client, origin, "/api/checkout", {"action":"prepare"})
                assert code == 200
                sessions.append((client, data["attempt"]))
            body = test_order(locale="en")
            def submit(index):
                client, attempt = sessions[0 if duplicate else index]
                start = perf_counter()
                try:
                    status, _, result = post(client, origin, "/api/bookings", body, {"Checkout-Attempt":attempt})
                    return status, result.get("error"), (perf_counter()-start)*1000
                except OSError:
                    return 0, "transport", (perf_counter()-start)*1000

            with patch.object(database.Database, "execute", execute), patch.object(sqlite3, "connect", connect):
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    results = list(pool.map(submit, range(batch)))
        accepted = sum(r[0] == 201 for r in results)
        capacity = sum(r[:2] == (422, "capacity") for r in results)
        errors = batch - accepted - capacity
        with database.transaction() as db:
            orders = db.execute("SELECT COUNT(*) AS n FROM orders").fetchone()["n"]
        def p95(values):
            return sorted(values)[ceil(len(values)*.95)-1]
        responses = [r[2] for r in results]
        engine = "PostgreSQL" if os.getenv("TEST_DATABASE_URL") else "SQLite"
        print(f"{engine} {'retry' if duplicate else 'independent'} {batch}/{workers}: "
              f"HTTP p50/p95 {median(responses):.2f}/{p95(responses):.2f} ms, "
              f"lock p50/p95 {median(waits):.2f}/{p95(waits):.2f} ms, "
              f"accepted {accepted}, capacity {capacity}, errors {errors}, orders {orders}", flush=True)
        assert (accepted, capacity, errors, orders) == ((batch,0,0,1) if duplicate else (3,batch-3,0,3))
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    for count, parallel in ((6,3),(16,8),(32,12)):
        measure(count, parallel, False)
    measure(16,8,True)
