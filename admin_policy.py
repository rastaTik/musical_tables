"""HTTP and data-access rules for the existing administrator roles."""
import re

SECURITY = "/admin/security"
SYSTEM = ("/admin/system-health", "/admin/system-logs")
BACKUPS = "/admin/backups"
SMTP = ("/admin/notifications/settings", "/admin/notifications/test-checkout")
ORDER = re.compile(r"/admin/orders/[0-9a-f]{24}")
EXPORT = re.compile(r"/admin/business/export/(orders|customers|payments|outstanding|services)\.csv")
FINANCE = {"/admin/payments", "/admin/payments/reconciliation"}
FINANCIAL_MUTATIONS = {"cash", "refund", "revise", "rates", "link", "retry", "review", "escalate"}


def allows(role, method, path):
    if path == BACKUPS:
        return role == "super_admin" and method in ("GET", "POST")
    if path in SYSTEM:
        return role == "super_admin" and method == "GET"
    if role not in ("staff", "admin", "super_admin"):
        return False
    if path == "/admin/logout":
        return method == "POST"
    if path == SECURITY or path == SECURITY + "/qr":
        return method in ("GET", "POST")
    if path == "/admin/accounts" or path.startswith("/admin/accounts/") or path in SMTP:
        return role == "super_admin"
    if role in ("admin", "super_admin"):
        return True
    return method == "GET" and (path in ("/admin", "/admin/orders", "/admin/calendar", "/admin/classes")
                                or bool(ORDER.fullmatch(path)))


def recent(method, path, operation=""):
    if method == "GET":
        return bool(EXPORT.fullmatch(path) and not path.endswith("/services.csv"))
    return (path.startswith("/admin/accounts/") or path in SMTP or path == BACKUPS
            or path in FINANCE and operation in FINANCIAL_MUTATIONS)
