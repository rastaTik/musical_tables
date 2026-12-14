"""Bounded, owner-enabled scheduler verification without pruning or business writes."""
from datetime import datetime
from html import escape
import shutil
import time
from zoneinfo import ZoneInfo

POLICY = {"interval": 1, "time": "03:00", "timezone": "America/Los_Angeles", "retention": 30}
FIRST = "26e08ef7a0cc47c0e92502491288c85d"
FIRST_SHA = "765738c49a011c31ac8c2be30c1abfa0216d624d86721cd35990cf1f9f1ef7b8"
RECEIPT = "scheduler-acceptance.json"
LABELS = {
    "next": ("Հաջորդ պլանավորված պահուստավորումը", "Next scheduled backup", "Следующее резервирование"),
    "scheduled": ("Պլանավորված գործարկում", "Scheduled execution", "Запуск по расписанию"),
    "verified": ("Մեկ պլանավորված պահուստավորում և վերականգնում ստուգված են։ Հաջորդ գործարկումը սպասում է հաստատման։",
                 "One scheduled backup and restore verified. Further runs are held for owner acceptance.",
                 "Копия по расписанию и восстановление проверены. Следующие запуски ожидают подтверждения."),
    "failed": ("Փորձարկումը ձախողվել է։ Պլանավորումը կասեցված է։", "Verification failed. Scheduling is blocked.",
               "Проверка не пройдена. Запуск по расписанию заблокирован."),
}


def matching(settings):
    return all(settings.get(key) == value for key, value in POLICY.items())


def free_space(runner, size):
    return runner.space(size) and shutil.disk_usage(runner.folder).free >= max(1024**3, 512*1024**2 + 37*size)


def allow_policy(frozen, recovery):
    import backup_admin
    import database
    import observability
    import server

    original_page = backup_admin.page
    receipt_path = observability.root_directory() / RECEIPT

    def page(locale, instance, error=False):
        content = original_page(locale, instance, error)
        if instance is None:
            return content
        with instance.state() as state:
            settings = state["settings"]
            history = state["history"]
        receipt = observability.read_marker(receipt_path)
        index = ("hy", "en", "ru").index(locale)
        if receipt.get("result") in ("PASS", "FAIL"):
            message = LABELS["verified" if receipt["result"] == "PASS" else "failed"][index]
        else:
            due = recovery.next_schedule(settings, int(time.time()))
            message = (f'{LABELS["next"][index]} · {datetime.fromtimestamp(due, ZoneInfo(POLICY["timezone"])).isoformat()}'
                       if due is not None else "")
        completed = next((row for row in history if row.get("slot") is not None and row["outcome"] == "success"), None)
        if completed:
            slot = datetime.fromtimestamp(completed["slot"], ZoneInfo(POLICY["timezone"])).isoformat()
            message += f' {LABELS["scheduled"][index]} · {slot}'
        if message:
            content += f'<p role="status">{escape(message)}</p>'
        return content

    handler = frozen["AcceptanceHandler"]
    frozen_post = handler.do_POST

    def do_post(self):
        if self.path_only == recovery.PATH:
            return server.Handler.do_POST(self)
        return frozen_post(self)

    def backup_post(self, data):
        form_keys = {"action", "confirmed", *POLICY}
        if (set(data) not in (form_keys, form_keys | {"enabled"}) or data["action"] != "settings"
                or data["confirmed"] != "1" or data.get("enabled", "0") not in ("0", "1")
                or any(data[key] != str(value) for key, value in POLICY.items())):
            return self.json(423, {"error": "approved_scheduler_settings_only"})
        with database.transaction() as db:
            self.guard_admin(db, "POST", recovery.PATH)
        try:
            instance = recovery.service()
            with recovery.lock(instance.folder / "scheduler-acceptance.lock"):
                with instance.state() as state:
                    pending = state["job"]
                    size = max((row.get("size", 0) for row in state["history"]), default=0)
                if pending or (data.get("enabled") == "1" and
                               (receipt_path.exists() or not free_space(instance, size))):
                    return self.backup_page(error=True)
                instance.settings(data)
        except (OSError, ValueError, recovery.archive.RecoveryError):
            return self.backup_page(error=True)
        return self.redirect(recovery.PATH)

    backup_admin.page = page
    handler.do_POST = do_post
    handler.backup_post = backup_post


def cycle(recovery, runner, receipt_path, *, now=None):
    """Execute at most the first approved real slot, then verify its isolated restore."""
    import observability

    now = int(time.time()) if now is None else now
    if receipt_path.exists():
        return
    with recovery.lock(runner.folder / "scheduler-acceptance.lock"):
        if receipt_path.exists():
            return
        with runner.state() as state:
            if not state["settings"]["enabled"]:
                return
            if not matching(state["settings"]):
                raise RuntimeError("Unapproved backup policy")
            if state["job"] and state["job"]["action"] not in ("backup", "restore"):
                raise RuntimeError("Unexpected queued action")
            if state["job"] and state["job"]["action"] == "backup" and state["job"]["slot"] is None:
                raise RuntimeError("Unexpected manual backup")
            scheduled = [row for row in state["history"] if row["action"] == "backup" and row["slot"] is not None]
            if not scheduled and not state["job"] and recovery.scheduled_at(state["settings"], now) is None:
                return
            size = max((row.get("size", 0) for row in state["history"]), default=0)
        if not recovery.archive.key_status() or not free_space(runner, size):
            raise RuntimeError("Operational key or encrypted restore space unavailable")
        if recovery.archive.digest(runner.bundle(FIRST))["sha256"] != FIRST_SHA:
            raise RuntimeError("First operational archive checksum changed")
        if not scheduled:
            runner.tick()
        with runner.state() as state:
            scheduled = [row for row in state["history"] if row["action"] == "backup" and row["slot"] is not None]
            if not scheduled:
                return
            if len(scheduled) != 1 or scheduled[0]["outcome"] != "success":
                raise RuntimeError("Expected one successful scheduled archive")
            capture = scheduled[0]
            existing = [row for row in state["history"] if row["action"] == "restore" and row["archive"] == capture["id"]]
            pending = state["job"]
        if not existing:
            if pending is None:
                runner.queue("restore", capture["id"])
            elif pending["action"] != "restore" or pending["archive"] != capture["id"]:
                raise RuntimeError("Unexpected pending verification")
            runner.tick()
        with runner.state() as state:
            rows = [row for row in state["history"] if row["action"] == "restore" and row["archive"] == capture["id"]]
            if len(rows) != 1 or rows[0]["outcome"] != "success" or state["job"] is not None:
                raise RuntimeError("Scheduled archive restore verification failed")
            restored = rows[0]
        bundle = runner.bundle(capture["id"])
        if not runner.available(capture["id"]) or capture["finished"] < capture["slot"]:
            raise RuntimeError("Scheduled archive is unavailable")
        if recovery.archive.digest(runner.bundle(FIRST))["sha256"] != FIRST_SHA:
            raise RuntimeError("Protected operational archive changed")
        digest = recovery.archive.digest(bundle)
        marker_path = receipt_path.parent / "recovery.json"
        marker = observability.scoped_marker(marker_path)
        if marker:
            marker.update(next_due=None, interval=None)
            observability.atomic_json(marker_path, marker)
        observability.atomic_json(receipt_path, {"result":"PASS","trigger":"scheduled","scheduled_slot":capture["slot"],
                                  "backup_id":capture["id"],"restore_id":restored["id"],"scope":capture["scope"],
                                  "archive_bytes":digest["size"],"archive_sha256":digest["sha256"],
                                  "backup_seconds":capture["seconds"],"restore_seconds":restored["seconds"],
                                  "further_runs":"held for owner acceptance","retention_deletions":0}, durable=True)


def run(stop, recovery, monitor, runner):
    import observability
    receipt_path = monitor.directory / RECEIPT
    runner.prune = lambda _state, _now: None
    try:
        while not stop.is_set():
            observability.pulse("backup")
            try:
                cycle(recovery, runner, receipt_path)
            except Exception:
                disabled = False
                try:
                    with runner.state(write=True) as state:
                        state["settings"]["enabled"] = False
                        if state["job"] and state["job"]["phase"] != "running":
                            state["job"] = None
                    disabled = True
                    runner.publish_health(int(time.time()))
                except Exception:
                    pass
                observability.atomic_json(receipt_path, {"result":"FAIL","scheduling_persistently_disabled":disabled,
                                          "further_runs":"blocked"}, durable=True)
                observability.event("backup","error","worker_failure",error="unexpected")
                return
            stop.wait(5)
    finally:
        observability.pulse("backup", False)
