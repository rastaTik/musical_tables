"""Localized, read-only metrics and explicit Backup Center actions."""
from datetime import UTC, datetime
from html import escape
import os

import database
import observability
import recovery
import system_admin

WORDS = {
    "title": ("Պահուստավորման կենտրոն", "Backup Center", "Центр резервного копирования"),
    "status": ("Վերականգնման վիճակ", "Recovery status", "Состояние восстановления"),
    "last": ("Վերջին հաջող պատճենը", "Last successful backup", "Последняя успешная копия"),
    "worker": ("Պահուստավորման ծառայություն", "Backup worker", "Служба резервирования"),
    "running": ("Աշխատում է", "Running", "Работает"),
    "reported_running": ("Վերջին գրանցված փուլը՝ ընթացքի մեջ", "Last recorded phase: running", "Последняя записанная фаза: в работе"),
    "unknown": ("Անհայտ է", "Unknown", "Неизвестно"),
    "unconfigured": ("Կարգավորված չէ", "Not configured", "Не настроено"),
    "encryption": ("Գաղտնագրում", "Encryption", "Шифрование"),
    "integrity": ("Ամբողջականություն", "Integrity verification", "Проверка целостности"),
    "verified": ("Ստուգվել է հրապարակման պահին", "Verified at publication", "Проверено при публикации"),
    "size": ("Պատճենի չափը", "Backup size", "Размер копии"),
    "engine": ("Տվյալների շտեմարան", "Database engine", "СУБД"),
    "version": ("Հավելվածի տարբերակ", "Application version", "Версия приложения"),
    "schema": ("Ընթացիկ սխեմայի տարբերակ", "Current database schema", "Текущая схема базы"),
    "archive_schema": ("Պատճենի սխեմա", "Archive schema", "Схема копии"),
    "capture_source": ("Պատճենի աղբյուր", "Backup evidence source", "Источник данных о копии"),
    "restore_source": ("Վերականգնման աղբյուր", "Restore evidence source", "Источник данных о восстановлении"),
    "scope_unknown": ("Գործառնական մատյան · շտեմարանը չի հաստատվել", "Operational catalog · database scope unverified", "Операционный журнал · область базы не подтверждена"),
    "no_backup": ("Պատճեն գրանցված չէ", "No backup recorded", "Копии не зафиксированы"),
    "no_restore": ("Վերականգնում չի ստուգվել", "No restore verified", "Восстановление не проверено"),
    "restored": ("Վերջին հաջող փորձնական վերականգնումը", "Last verified restore", "Последнее проверенное восстановление"),
    "duration": ("Պահուստավորման տևողություն", "Backup duration", "Время резервирования"),
    "recovery_time": ("Վերականգնման տևողություն", "Recovery duration", "Время восстановления"),
    "offsite": ("Արտաքին պահոց", "Off-site storage", "Внешнее хранилище"),
    "schedule": ("Ավտոմատ պահուստավորում", "Automatic backups", "Автоматическое резервирование"),
    "every": ("Հաճախականություն (օր)", "Frequency (days)", "Интервал (дни)"),
    "time": ("Ժամ", "Scheduled time", "Время запуска"),
    "zone": ("Ժամային գոտի", "Time zone", "Часовой пояс"),
    "keep": ("Պահպանման ժամկետ (օր)", "Retention (days)", "Срок хранения (дни)"),
    "confirm": ("Հաստատում եմ գործողությունը", "I confirm this action", "Подтверждаю действие"),
    "save": ("Պահպանել", "Save settings", "Сохранить настройки"),
    "backup": ("Ստեղծել պահուստային պատճեն", "Create backup", "Создать копию"),
    "restore": ("Ստուգել վերականգնումը", "Verify isolated restore", "Проверить восстановление"),
    "history": ("Կատարման պատմություն", "Execution history", "История операций"),
    "queued": ("Հերթում է", "Queued", "В очереди"),
    "retry": ("Կրկնափորձ", "Retry pending", "Ожидается повтор"),
    "success": ("Հաջողված է", "Succeeded", "Успешно"),
    "failed": ("Ձախողվել է", "Failed", "Ошибка"),
    "missing": ("Հասանելի չէ", "Unavailable", "Недоступно"),
    "empty": ("Գործողություններ չկան", "No operations recorded", "Операций пока нет"),
    "error": ("Գործողությունը հասանելի չէ։ Ստուգեք կարգավորումները և պատմությունը։",
              "This action is unavailable. Check settings and execution history.",
              "Действие недоступно. Проверьте настройки и историю операций."),
    "date": ("Ժամը (UTC)", "Time (UTC)", "Время (UTC)"),
    "result": ("Արդյունք", "Result", "Результат"),
    "operation": ("Գործողություն", "Operation", "Операция"),
    "isolation": ("Վերականգնումը փորձարկվում է մեկուսացված միջավայրում։", "Restore verification runs in an isolated environment.",
                  "Восстановление проверяется в изолированной среде."),
}
CAUSES = {
    "integrity": ("Ամբողջականության ստուգում", "Integrity check", "Проверка целостности"),
    "key": ("Գաղտնագրման բանալի", "Encryption key", "Ключ шифрования"),
    "media": ("Մեդիա ֆայլեր", "Media assets", "Медиафайлы"),
    "restore": ("Վերականգնում", "Restore", "Восстановление"),
    "schema": ("Սխեմայի համատեղելիություն", "Schema compatibility", "Совместимость схемы"),
    "snapshot": ("Շտեմարանի պատճեն", "Database snapshot", "Снимок базы данных"),
    "tools": ("Պահուստավորման գործիքներ", "Backup tools", "Инструменты резервирования"),
    "destination": ("Մեկուսացված նպատակակետ", "Isolated destination", "Изолированное назначение"),
    "storage": ("Պահոցի տարածք", "Storage capacity", "Место в хранилище"),
    "interrupted": ("Ընդհատված է", "Interrupted", "Прервано"),
}


def label(locale, key):
    words = CAUSES[key.removeprefix("cause_")] if key.startswith("cause_") else WORDS[key]
    return escape(words[("hy", "en", "ru").index(locale)])


def format_date(value):
    return datetime.fromtimestamp(value, UTC).strftime("%Y-%m-%d %H:%M:%S") if value else None


def page(locale, instance, error=False):
    t = lambda name: label(locale, name)
    style = '<link rel="stylesheet" href="/system-health.css"><link rel="stylesheet" href="/backup-center.css">'
    if instance is None:
        return style + f'<p role="alert">{t("missing")}</p>'
    with instance.state() as state:
        history, settings, pending = state["history"], state["settings"], state["job"]
    monitor = observability.ACTIVE
    if monitor is not None and monitor.directory == instance.monitor_dir:
        snapshot = monitor.snapshot()
        migration, worker = snapshot["migration"], snapshot["backup_worker"]["state"]
    else:
        worker = "unknown"
        try:
            with database.transaction() as db:
                migration = observability.current_migration(db)
        except Exception:
            migration = None
    health = observability.scoped_marker(instance.monitor_dir / "recovery.json")
    key_ready = recovery.archive.key_status()
    encryption = "AES-256-GCM" if key_ready else t("failed" if os.getenv("BACKUP_KEY_FILE") else "unconfigured")
    backups = [row for row in history if row["action"] == "backup" and row["outcome"] == "success"
               and instance.available(row["id"])]
    last = next(iter(backups), {})
    restored = next((row for row in history if row["action"] == "restore" and row["outcome"] == "success"
                     and instance.available(row["archive"])), {})
    integrity = "failed" if "backup_integrity" in health.get("alerts", []) else "verified" if last else "unknown"
    scope = observability.database_scope()

    def source(row, artifact):
        if not row:
            return t("unknown")
        label = (system_admin.title(locale, "operational_source") if row.get("scope") == scope
                 else t("scope_unknown"))
        return f"{label} · {escape(row[artifact])}"

    worker_label = system_admin.title(locale, "worker_failed" if worker == "failed" else worker)
    info = (
        ("last", format_date(last.get("finished")) or t("no_backup")), ("worker", worker_label),
        ("encryption", encryption),
        ("integrity", t(integrity)), ("size", f'{last["size"] / 1048576:.2f} MiB' if last else None),
        ("engine", "PostgreSQL" if recovery.archive.engine() == "postgres" else "SQLite"),
        ("version", instance.version), ("schema", migration),
        ("archive_schema", last.get("schema")),
        ("restored", format_date(restored.get("finished")) or t("no_restore")),
        ("duration", f'{last["seconds"]:.3f} s' if last else None),
        ("recovery_time", f'{restored["seconds"]:.3f} s' if restored else None), ("offsite", t("unconfigured")),
    )
    status = "".join(f"<dt>{t(name)}</dt><dd>{escape(value) if value else t('unknown')}</dd>" for name, value in info)
    status += (f'<dt>{t("capture_source")}</dt><dd>{source(last, "id")}</dd>'
               f'<dt>{t("restore_source")}</dt><dd>{source(restored, "archive")}</dd>')
    checked = " checked" if settings["enabled"] else ""
    confirm = f'<label class="backup-check"><input type="checkbox" name="confirmed" value="1" required> {t("confirm")}</label>'
    form = '<form method="post" action="/admin/backups" class="backup-form">'
    settings_form = (form + '<input type="hidden" name="action" value="settings">'
        f'<label class="backup-check"><input type="checkbox" name="enabled" value="1"{checked}> {t("schedule")}</label>'
        f'<label>{t("every")}<input type="number" min="1" max="30" name="interval" value="{settings["interval"]}" required></label>'
        f'<label>{t("time")}<input type="time" name="time" value="{escape(settings["time"])}" required></label>'
        f'<label>{t("zone")}<input name="timezone" maxlength="64" value="{escape(settings["timezone"])}" required></label>'
        f'<label>{t("keep")}<input type="number" min="1" max="365" name="retention" value="{settings["retention"]}" required></label>'
        + confirm + f'<button class="button primary">{t("save")}</button></form>')
    locked = " disabled" if pending or not key_ready or worker == "disabled" else ""
    backups_form = (form + '<input type="hidden" name="action" value="backup">' + confirm
                    + f'<button class="button primary"{locked}>{t("backup")}</button></form>')
    restore_form = ""
    if backups:
        options = "".join(f'<option value="{row["id"]}">{format_date(row["finished"])} UTC · {row["size"] / 1048576:.2f} MiB</option>'
                          for row in backups[:20])
        restore_form = (f'<p>{t("isolation")}</p>' + form + '<input type="hidden" name="action" value="restore">'
            f'<label>{t("last")}<select name="archive">{options}</select></label>' + confirm
            + f'<button class="button outline"{locked}>{t("restore")}</button></form>')
    rows = []
    for row in history[:25]:
        reason = " · " + t("cause_" + row["error"]) if row.get("error") in CAUSES else ""
        size = f'{row["size"] / 1048576:.2f} MiB' if row.get("size") else t("unknown")
        rows.append(f'<tr><td>{format_date(row["finished"])}</td><td>{t(row["action"])}</td>'
                    f'<td>{t(row["outcome"])}{reason}</td><td>{size}</td></tr>')
    history_table = ('<div class="system-table"><table><thead><tr>'
        + "".join(f"<th>{t(name)}</th>" for name in ("date", "operation", "result", "size"))
        + f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>') if rows else f'<p>{t("empty")}</p>'
    message = f'<p role="alert">{t("error")}</p>' if error else ""
    progress = ""
    if pending:
        phase = pending["phase"]
        if phase == "running" and worker not in ("healthy", "degraded"):
            phase = "reported_running"
        progress = f'<p role="status">{t(pending["action"])} · {t(phase)}</p>'
    return (style + message + progress + '<div class="backup-layout">'
        f'<section class="system-card"><h2>{t("status")}</h2><dl>{status}</dl></section>'
        f'<section class="system-card"><h2>{t("schedule")}</h2>{settings_form}</section>'
        f'<section class="system-card"><h2>{t("backup")}</h2>{backups_form}{restore_form}</section></div>'
        f'<section class="system-card system-feedback"><h2>{t("history")}</h2>{history_table}</section>')
