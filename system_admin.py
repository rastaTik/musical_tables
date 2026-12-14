"""Read-only localized administrator views for local observability."""
from datetime import date, datetime, time, timedelta, timezone
from html import escape
from urllib.parse import urlencode

from business import LOCALES
import observability as metrics

COPY = {
    "health": ("Համակարգի վիճակ", "System Health", "Состояние системы"),
    "logs": ("Համակարգի մատյան", "System Logs", "Системный журнал"),
    "web": ("Հավելվածի սերվեր", "Application Server", "Сервер приложения"),
    "database": ("Տվյալների բազա", "Database", "База данных"),
    "invoice": ("Հաշիվների մշակում", "Invoice Worker", "Обработчик счетов"),
    "notification": ("Նամակների մշակում", "Email Worker", "Обработчик почты"),
    "monitor": ("Դիտարկում", "Monitor", "Мониторинг"),
    "supervisor": ("Գործընթացների հսկիչ", "Supervisor", "Диспетчер процессов"),
    "healthy": ("Կարգին", "Healthy", "Исправно"),
    "degraded": ("Խափանումներով", "Degraded", "С ограничениями"),
    "unavailable": ("Անհասանելի", "Unavailable", "Недоступно"),
    "unknown": ("Անհայտ", "Unknown", "Нет данных"),
    "disabled": ("Անջատված", "Disabled", "Отключён"),
    "worker_failed": ("Խափանված", "Failed", "Сбой"),
    "running_now": ("Աշխատում է", "Running", "Работает"),
    "no_running_signal": ("Ընթացիկ ազդանշան չկա", "No current running signal", "Нет актуального сигнала работы"),
    "development": ("Մշակման միջավայր", "Development", "Среда разработки"),
    "staging": ("Փակ փորձարկման միջավայր", "Private staging", "Закрытая тестовая среда"),
    "environment": ("Անվտանգության միջավայր", "Security environment", "Среда безопасности"),
    "production": ("Արտադրական ռեժիմ", "Production mode", "Рабочий режим"),
    "mock": ("Փորձնական վճարումներ", "Mock payments", "Имитация платежей"),
    "stripe_test": ("Stripe · փորձնական", "Stripe test", "Stripe · тестовый режим"),
    "payments": ("Վճարման միջավայր", "Payment environment", "Среда платежей"),
    "smtp": ("Արտաքին SMTP", "External SMTP", "Внешний SMTP"),
    "on": ("Միացված", "Enabled", "Включено"),
    "off": ("Անջատված", "Disabled", "Выключено"),
    "version": ("Հավելվածի տարբերակ", "Application version", "Версия приложения"),
    "migration": ("Տվյալների բազայի միգրացիա", "Database migration", "Миграция базы данных"),
    "engine": ("Տվյալների բազայի շարժիչ", "Database engine", "Движок базы данных"),
    "backup": ("Պահուստավորում", "Backup", "Резервирование"),
    "last_backup": ("Վերջին ստուգված պահուստային պատճենը", "Last verified backup", "Последняя проверенная копия"),
    "restore": ("Վերջին ստուգված վերականգնումը", "Last verified restore", "Последнее проверенное восстановление"),
    "operational_source": ("Գործառնական պահուստավորում · ընթացիկ շտեմարան", "Operational backup · current database", "Операционное резервирование · текущая база"),
    "staging_capture": ("Փորձնական շտեմարանի արտահանման ստուգում", "Staging export verification", "Проверка экспорта тестовой базы"),
    "staging_restore": ("Փորձնական շտեմարանի վերականգնման ստուգում", "Staging restore verification", "Проверка восстановления тестовой базы"),
    "backup_process": ("Պահուստավորման մշակիչ", "Backup Worker", "Обработчик резервирования"),
    "uptime": ("Աշխատանքի տևողություն", "Application uptime", "Время работы приложения"),
    "heartbeat": ("Վերջին ազդանշան", "Last heartbeat", "Последний сигнал"),
    "running": ("Աշխատանքային ազդանշան", "Running signal", "Сигнал работы"),
    "success": ("Վերջին հաջող առաջադրանքը", "Last successful job", "Последняя успешная задача"),
    "pending": ("Սպասող առաջադրանքներ", "Pending jobs", "Ожидающие задачи"),
    "age": ("Ամենահին առաջադրանքի տարիքը", "Oldest pending job age", "Возраст старейшей задачи"),
    "failed": ("Ձախողված առաջադրանքներ", "Failed jobs", "Ошибки задач"),
    "retry": ("Կրկնվող առաջադրանքներ", "Awaiting retry", "Ожидают повтора"),
    "leases": ("Ժամկետանց ամրագրումներ", "Expired job leases", "Истёкшие блокировки задач"),
    "uncertain": ("Անորոշ առաքումներ", "Uncertain delivery outcomes", "Неопределённые доставки"),
    "traffic": ("Հարցումներ · վերջին 5 րոպեն", "Requests · last 5 minutes", "Запросы · за 5 минут"),
    "requests": ("Հարցումների նմուշ", "Recent request sample", "Недавние запросы"),
    "errors": ("Սերվերի սխալների բաժին", "Server error rate", "Доля ошибок сервера"),
    "process": ("Հավելվածի գործընթաց", "Application process", "Процесс приложения"),
    "host": ("Հոսթի ռեսուրսներ", "Host resources", "Ресурсы хоста"),
    "cpu": ("Միջին CPU օգտագործում", "Mean process CPU", "Средняя загрузка CPU процесса"),
    "memory": ("Գործընթացի առավելագույն հիշողություն", "Peak process resident memory", "Пиковая память процесса"),
    "load": ("Հոսթի բեռնվածություն · 1 րոպե", "Host load · 1 minute", "Нагрузка хоста · 1 минута"),
    "host_memory": ("Հոսթի ֆիզիկական հիշողություն", "Host physical memory", "Физическая память хоста"),
    "cores": ("Հոսթի տրամաբանական միջուկներ", "Host logical CPUs", "Логические CPU хоста"),
    "disk": ("Մատյանի սկավառակի ազատ ծավալ", "Free space on log volume", "Свободное место на томе журнала"),
    "alerts": ("Ներքին ահազանգեր", "Internal alerts", "Внутренние предупреждения"),
    "events": ("Համակարգի վերջին դեպքեր", "Recent system events", "Недавние системные события"),
    "updated": ("Թարմացվել է", "Updated", "Обновлено"),
    "empty": ("Գրառումներ չկան", "No records", "Записей нет"),
    "severity": ("Կարևորություն", "Severity", "Уровень"),
    "component": ("Բաղադրիչ", "Component", "Компонент"),
    "event": ("Դեպք", "Event", "Событие"),
    "date": ("Ժամ (UTC)", "Time (UTC)", "Время (UTC)"),
    "from": ("Սկսած (UTC)", "From (UTC)", "С даты (UTC)"),
    "to": ("Մինչև (UTC)", "To (UTC)", "По дату (UTC)"),
    "request_id": ("Հարցման նույնացուցիչ", "Request ID", "ID запроса"),
    "all": ("Բոլորը", "All", "Все"),
    "filter": ("Զտել", "Filter", "Фильтр"),
    "previous": ("Նախորդ", "Previous", "Назад"),
    "next": ("Հաջորդ", "Next", "Далее"),
    "invalid": ("Ստուգեք զտիչները։", "Check the filters.", "Проверьте фильтры."),
    "info": ("Տեղեկություն", "Info", "Информация"),
    "warning": ("Զգուշացում", "Warning", "Предупреждение"),
    "error": ("Սխալ", "Error", "Ошибка"),
    "request": ("Հարցում", "Request", "Запрос"),
    "worker_started": ("Մշակիչը գործարկվել է", "Worker started", "Обработчик запущен"),
    "worker_stopped": ("Մշակիչը կանգնել է", "Worker stopped", "Обработчик остановлен"),
    "job_ready": ("Առաջադրանքը պատրաստ է", "Job ready", "Задача готова"),
    "job_failed": ("Առաջադրանքը ձախողվել է", "Job failed", "Ошибка задачи"),
    "job_retry": ("Նշանակվել է կրկնափորձ", "Retry scheduled", "Повтор запланирован"),
    "job_uncertain": ("Արդյունքն անորոշ է", "Outcome uncertain", "Исход неизвестен"),
    "worker_failure": ("Մշակիչի սխալ", "Worker failure", "Ошибка обработчика"),
    "alert_open": ("Նոր ահազանգ", "Alert opened", "Предупреждение открыто"),
    "alert_clear": ("Ահազանգը փակվել է", "Alert cleared", "Предупреждение закрыто"),
    "component_started": ("Բաղադրիչը գործարկվել է", "Component started", "Компонент запущен"),
    "component_exited": ("Բաղադրիչը կանգնել է", "Component exited", "Компонент остановлен"),
    "database_unavailable": ("Տվյալների բազան անհասանելի է", "Database unavailable", "База данных недоступна"),
    "invoice_worker": ("Հաշիվների մշակիչը չի արձագանքում", "Invoice worker is not reporting", "Обработчик счетов не отвечает"),
    "email_worker": ("Նամակների մշակիչը չի արձագանքում", "Email worker is not reporting", "Обработчик почты не отвечает"),
    "invoice_age": ("Հաշիվների հերթը ուշանում է", "Invoice queue is aging", "Задержка в очереди счетов"),
    "email_age": ("Նամակների հերթը ուշանում է", "Email queue is aging", "Задержка в очереди почты"),
    "invoice_failure": ("Հաշիվների կրկնվող ձախողումներ", "Repeated invoice failures", "Повторные ошибки счетов"),
    "email_uncertain": ("SMTP արդյունքն անորոշ է", "Uncertain SMTP delivery", "Неопределённая доставка SMTP"),
    "low_disk": ("Սկավառակի քիչ ազատ ծավալ", "Low disk space", "Мало места на диске"),
    "http_errors": ("Սերվերի սխալների բարձր բաժին", "Elevated application error rate", "Высокая доля ошибок приложения"),
    "expired_lease": ("Ժամկետանց առաջադրանք", "Expired job lease", "Истёкшая блокировка задачи"),
    "backup_failed": ("Պահուստավորումը ձախողվել է", "Backup failed", "Ошибка резервирования"),
    "backup_missed": ("Պլանավորված պահուստային պատճենը բացակայում է", "Scheduled backup missing", "Плановая копия отсутствует"),
    "backup_stale": ("Պահուստային պատճենը հնացած է", "Backup is stale", "Резервная копия устарела"),
    "backup_integrity": ("Պահուստային պատճենի ամբողջականության սխալ", "Backup integrity check failed", "Ошибка целостности копии"),
    "backup_restore": ("Վերականգնման ստուգումը ձախողվել է", "Restore verification failed", "Ошибка проверки восстановления"),
    "backup_worker": ("Պահուստավորման մշակիչը չի արձագանքում", "Backup worker is not reporting", "Обработчик резервирования не отвечает"),
    "backup_storage": ("Պահոցում տարածքը քիչ է", "Low backup storage capacity", "Мало места для резервирования"),
}


def title(locale, key):
    words = COPY.get(key)
    return escape(words[LOCALES.index(locale)] if words else key)


def timestamp(value):
    if type(value) is int and 0 < value < 253402300799:
        return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return None


def health(locale, data):
    t = lambda key: title(locale, key)
    if not data:
        return f'<p>{t("unknown")}</p>'

    def value(value, format=None):
        return t("unknown") if value is None else escape(format(value) if format else str(value))

    def toggled(value):
        return t("on" if value is True else "off" if value is False else "unknown")

    def card(name, fields, state=None):
        status = f'<span class="system-status {state}">{t("worker_failed" if state == "failed" else state)}</span>' if state else ""
        items = "".join(f"<dt>{t(key)}</dt><dd>{entry}</dd>" for key, entry in fields)
        return f'<section class="system-card"><h2>{t(name)} {status}</h2><dl>{items}</dl></section>'

    def seconds(value):
        return f"{value:.0f} s"

    def mib(value):
        return f"{value/1048576:,.1f} MiB"

    def worker(name, row, *, queue=True):
        running = {True: "running_now", False: "no_running_signal", None: "unknown"}
        fields = [("running", t(running[row["running"]])), ("heartbeat", value(timestamp(row["heartbeat"])))]
        if queue:
            fields.extend((("success", value(timestamp(row.get("success")))), ("pending", value(row.get("pending"))),
                           ("age", value(row.get("age"), seconds)), ("failed", value(row.get("failed"))),
                           ("retry", value(row.get("retry"))), ("leases", value(row.get("leases"))),
                           ("uncertain", value(row.get("uncertain")))))
        return card(name, fields, row["state"])

    def verification(record, source, identity):
        recorded = timestamp(record.get("timestamp"))
        if recorded is None:
            return t("unknown")
        artifact = record.get(identity)
        parts = [escape(recorded), t(source)]
        if isinstance(artifact, str):
            parts.append(escape(artifact))
        return " · ".join(parts)

    r, traffic = data["resources"], data["traffic"]
    operational, staging = data["backup_evidence"], data["staging_evidence"]
    recovery_fields = [(label, verification(operational.get(action, {}), "operational_source", "artifact"))
                       for action, label in (("backup", "last_backup"), ("restore", "restore"))]
    recovery_fields.extend((label, verification(staging[action], label, "digest"))
                           for action, label in (("backup", "staging_capture"), ("restore", "staging_restore"))
                           if staging[action])
    cards = [
        card("web", (("version", value(data["version"])), ("uptime", value(r["uptime"], seconds)),
                     ("environment", t(data["environment"])), ("production", toggled(data["production"])),
                     ("payments", t(data["payment"])), ("smtp", toggled(data["smtp"]))),
             "degraded" if "http_errors" in data["alerts"] else "healthy"),
        card("database", (("engine", value(data["engine"])), ("migration", value(data["migration"])),
                          *recovery_fields), data["database"]),
        *[worker(name, row) for name, row in data["workers"].items()],
        worker("backup_process", data["backup_worker"], queue=False),
        card("traffic", (("requests", value(traffic["requests"])), ("errors", value(traffic["error_rate"], lambda x: f"{x:.1f}%")),
                         ("p50", value(traffic["p50"], lambda x: f"{x:.2f} ms")),
                         ("p95", value(traffic["p95"], lambda x: f"{x:.2f} ms")))),
        card("process", (("cpu", value(r["cpu"], lambda x: f"{x:.1f}%")), ("memory", value(r["memory"], mib)))),
        card("host", (("load", value(r["load"], lambda x: f"{x:.2f}")), ("cores", value(r["cores"])),
                      ("host_memory", value(r["host_memory"], mib)), ("disk", value(r["disk"], mib)))),
    ]
    alarms = "".join(f'<li>{t(alert)}</li>' for alert in data["alerts"])
    events = "".join(f'<li>{value(timestamp(row["timestamp"]))} · {t(row["component"])} · {t(row["event"])}'
                     f'{(" · " + t(row["alert"])) if "alert" in row else ""}</li>' for row in data["events"])
    return (f'<p class="system-updated">{t("updated")} · <time>{value(timestamp(data["timestamp"]))} UTC</time></p>'
            f'<div class="system-grid">{"".join(cards)}</div>'
            f'<div class="system-grid system-feedback"><section class="system-card"><h2>{t("alerts")}</h2>'
            f'<ul>{alarms or "<li>" + t("empty") + "</li>"}</ul></section>'
            f'<section class="system-card"><h2>{t("events")}</h2><ul>{events or "<li>" + t("empty") + "</li>"}</ul></section></div>')


def dashboard(content):
    return ('<link rel="stylesheet" href="/system-health.css"><script src="/system-health.js" defer></script>'
            '<section id="system-health-data" data-system-refresh="/admin/system-health?view=partial">'
            + content + "</section>")


def log_filters(query):
    def item(name):
        return query.get(name, [""])[0]

    result, invalid = {}, False
    for name, allowed in (("severity", metrics.LEVELS), ("component", metrics.COMPONENTS)):
        value = item(name)
        if value in allowed:
            result[name] = value
        elif value:
            invalid = True
    req = item("request_id")
    if req:
        if metrics.ID.fullmatch(req):
            result["request_id"] = req
        else:
            invalid = True
    bounds = {}
    for name, target in (("start", "since"), ("end", "before")):
        value = item(name)
        if value:
            try:
                day = date.fromisoformat(value)
                if day.isoformat() != value:
                    raise ValueError()
                point = day + timedelta(days=1) if name == "end" else day
                bounds[target] = int(datetime.combine(point, time(), timezone.utc).timestamp())
                result[name] = value
            except (OverflowError, ValueError):
                invalid = True
    if bounds.get("since", 0) >= bounds.get("before", 253402300799):
        invalid = True
    value = item("page")
    page = min(1000, max(1, int(value))) if value.isdecimal() and len(value) <= 4 else 1
    return result, bounds, page, invalid


def logs(locale, monitor, query):
    t = lambda key: title(locale, key)
    params, bounds, page, invalid = log_filters(query)
    fields = []
    for name, choices in (("severity", metrics.LEVELS), ("component", metrics.COMPONENTS)):
        options = "".join(f'<option value="{value}"{" selected" if params.get(name) == value else ""}>{t(value)}</option>'
                          for value in choices)
        fields.append(f'<label>{t(name)}<select name="{name}"><option value="">{t("all")}</option>{options}</select></label>')
    for name, label in (("start", "from"), ("end", "to"), ("request_id", "request_id")):
        kind = "text" if name == "request_id" else "date"
        fields.append(f'<label>{t(label)}<input type="{kind}" name="{name}" maxlength="32" value="{escape(params.get(name, ""))}"></label>')
    rows, pages = [], 1
    if monitor and not invalid:
        selected = {k:v for k,v in params.items() if k not in ("start", "end")}
        rows, pages = monitor.logs.search(**selected, **bounds, page=page)
    headers = "".join(f"<th>{t(key)}</th>" for key in ("date", "severity", "component", "event", "request_id"))
    entries = []
    for row in rows:
        facts = " · ".join(str(row[k]) for k in ("route", "status", "duration_ms", "error", "job_id") if k in row)
        event = t(row["event"]) + (" · " + t(row["alert"]) if "alert" in row else "")
        link = row.get("request_id", "")
        entries.append(f'<tr><td>{timestamp(row["timestamp"])}</td><td>{t(row["severity"])}</td>'
                       f'<td>{t(row["component"])}</td><td>{event}<small>{escape(facts)}</small></td><td>{escape(link)}</td></tr>')
    navigation = []
    for number, label in ((page-1, "previous"), (page+1, "next")):
        if 0 < number <= pages:
            href = "?" + urlencode(dict(params, page=number))
            navigation.append(f'<a class="button outline" href="{escape(href)}">{t(label)}</a>')
    feedback = f'<p role="alert">{t("invalid")}</p>' if invalid else ""
    return ('<link rel="stylesheet" href="/system-health.css"><section class="system-card">'
            '<form class="system-filters" action="/admin/system-logs" method="get">' + "".join(fields)
            + f'<button class="button primary">{t("filter")}</button></form>{feedback}'
            + (f'<div class="system-table"><table><thead><tr>{headers}</tr></thead><tbody>{"".join(entries)}</tbody></table></div>'
               if entries else f'<p>{t("empty" if monitor else "unknown")}</p>')
            + '<nav class="actions">' + "".join(navigation) + "</nav></section>"), dict(params, page=page)
