"""Supervised, loopback-only HTTPS preview for the PostgreSQL staging database."""
import argparse
import json
import logging
import os
from pathlib import Path
import signal
import ssl
import subprocess
import sys
from threading import BoundedSemaphore, Event, Thread
import time

import database
import observability
from business import APP_ENV, LOCALES


class RedactedLog(logging.Formatter):
    def format(self, record):
        # Omit messages, arguments, request paths and database exception details.
        event = {"level": record.levelname, "module": record.module, "event": record.funcName}
        if record.exc_info and record.exc_info[0]:
            event["exception"] = record.exc_info[0].__name__
        return json.dumps(event)


def report(event, component=None, **details):
    print(json.dumps({"event": event, "component": component, **details}), flush=True)
    if component in observability.SLOTS and event in ("component_started", "component_exited"):
        observability.event(component, "warning" if event == "component_exited" else "info", event)


def validate():
    if APP_ENV != "staging":
        raise ValueError("The private staging runner requires APP_ENV=staging.")
    prohibited = ("STRIPE_SECRET_KEY", "STRIPE_WEBHOOK_SECRET", "ADMIN_SMTP_HOST", "ADMIN_SMTP_FROM",
                  "ADMIN_SMTP_USER", "ADMIN_SMTP_PASSWORD", "CUSTOMER_SMTP_HOST", "CUSTOMER_SMTP_FROM",
                  "CUSTOMER_SMTP_USER", "CUSTOMER_SMTP_PASSWORD")
    if any(os.getenv(key) for key in prohibited) or any(
            os.getenv(key, "0") != "0" for key in ("CUSTOMER_SMTP_ENABLED", "CUSTOMER_SMTP_APPROVED")):
        raise ValueError("Staging requires mock payments and local capture only.")
    from admin_auth import idle_seconds
    idle_seconds()
    database.private_postgres(database.DATABASE_URL)
    port = int(os.getenv("STAGING_PORT", "8443"))
    origin = f"https://127.0.0.1:{port}"
    if (not 1024 <= port <= 65535 or os.getenv("PUBLIC_URL") != origin
            or os.getenv("CUSTOMER_PUBLIC_URL", origin) != origin or os.getenv("DEFAULT_LOCALE", "en") not in LOCALES):
        raise ValueError("Configure the exact HTTPS loopback origin and a supported default locale.")
    return port


def tls_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(os.environ["STAGING_TLS_CERT"], os.environ["STAGING_TLS_KEY"])
    return context


def serve(port, stop, context):
    import recovery
    from server import Handler, LocalServer

    class StagingServer(LocalServer):
        daemon_threads = False

        def get_request(self):
            request, client = super().get_request()
            try:
                return context.wrap_socket(request, server_side=True, do_handshake_on_connect=False), client
            except BaseException:
                request.close()
                raise

        def process_request(self, request, address):
            if not slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, address)
            except BaseException:
                slots.release()
                raise

        def process_request_thread(self, request, address):
            try:
                super().process_request_thread(request, address)
            finally:
                slots.release()

    slots = BoundedSemaphore(16)
    with StagingServer(("127.0.0.1", port), Handler) as server:
        # BaseServer.shutdown must run on a different thread from serve_forever.
        def shutdown():
            stop.wait()
            server.shutdown()

        Thread(target=shutdown, daemon=True).start()
        sampler = observability.ACTIVE.start_sampler(stop)
        backup_stop, backup_worker = recovery.start()
        report("listening", "web", port=port)
        try:
            server.serve_forever()
        finally:
            stop.set()
            backup_stop.set()
            sampler.join(timeout=5)
            backup_worker.join(timeout=5)


def supervise(component_path, stop):
    children = {}
    retry = {}
    components = ("web", "invoice", "notification")
    # The parent keeps its runtime configuration; children do not inherit ambient libpq settings.
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    try:
        while not stop.is_set():
            for name in components:
                child = children.get(name)
                if child and child.poll() is not None:
                    report("component_exited", name, code=child.returncode)
                    retry[name] = time.monotonic() + 2
                    del children[name]
                if name not in children and time.monotonic() >= retry.get(name, 0):
                    child = subprocess.Popen([sys.executable, component_path, name], env=env)
                    children[name] = child
                    report("component_started", name, pid=child.pid)
            stop.wait(.25)
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate()
        deadline = time.monotonic() + 20
        for child in children.values():
            try:
                child.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "migrate", "web", "invoice", "notification"))
    args = parser.parse_args()
    handler = logging.StreamHandler()
    handler.setFormatter(RedactedLog())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    stop = Event()

    def stop_process(_signum, _frame):
        stop.set()

    signal.signal(signal.SIGTERM, stop_process)
    signal.signal(signal.SIGINT, stop_process)
    try:
        port = validate()
        if args.action == "migrate":
            database.migrate()
            report("migrations_ready")
            return
        if not database.ready():
            raise ValueError("Apply database migrations before starting staging.")
        observability.configure("supervisor" if args.action == "start" else args.action)
        if args.action == "start":
            tls_context()
            supervise(Path(__file__).resolve(), stop)
        elif args.action == "web":
            serve(port, stop, tls_context())
        elif args.action == "invoice":
            from invoices import worker
            worker(stop)
        else:
            from notifications import run
            run(stop)
    except Exception as error:
        report("startup_failed", args.action, error=type(error).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
