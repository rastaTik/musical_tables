from datetime import datetime, timezone
from html import escape

from business import LOCALES, Rejected

LABELS = {
    "payments": ("Վճարումների համադրում", "Payment reconciliation", "Сверка платежей"),
    "order": ("Պատվեր", "Order", "Заказ"),
    "service": ("Ծառայություն", "Service", "Услуга"),
    "order_status": ("Պատվերի կարգավիճակ", "Order status", "Статус заказа"),
    "payment_status": ("Վճարման կարգավիճակ", "Payment status", "Статус платежа"),
    "booking_status": ("Ամրագրման կարգավիճակ", "Booking status", "Статус брони"),
    "estimate": ("Սկզբնական գնահատական", "Original estimate", "Исходная оценка"),
    "final": ("Ընթացիկ հաստատված գումար", "Current order total", "Текущая сумма заказа"),
    "deposit_required": ("Պահանջվող կանխավճար", "Required deposit", "Требуемая предоплата"),
    "deposit_actual": ("Ստացված կանխավճար", "Verified deposit received", "Полученная предоплата"),
    "additional_paid": ("Լրացուցիչ կանխավճար", "Additional deposit received", "Дополнительная предоплата"),
    "balance_paid": ("Մնացորդի վճարումներ", "Balance payments received", "Платежи по остатку"),
    "received": ("Ստացված վճարումներ", "Verified payments received", "Полученные платежи"),
    "refunds": ("Վերադարձված գումար", "Confirmed refunds", "Подтверждённые возвраты"),
    "outstanding": ("Մնացորդ", "Outstanding balance", "Остаток к оплате"),
    "guests": ("Հյուրերի քանակ", "Guest count", "Число гостей"),
    "attempts": ("Վճարման փորձեր", "Payment attempts", "Попытки оплаты"),
    "revision": ("Գնային տարբերակ", "Pricing revision", "Версия цены"),
    "provider": ("Մատակարար", "Provider", "Провайдер"),
    "reference": ("Համար", "Reference", "Идентификатор"),
    "purpose": ("Նպատակ", "Purpose", "Назначение"),
    "expected": ("Սպասվող գումար", "Expected amount", "Ожидаемая сумма"),
    "actual": ("Փաստացի ստացված գումար", "Actual verified amount", "Полученная сумма"),
    "status": ("Կարգավիճակ", "Status", "Статус"),
    "time": ("Ժամ (UTC)", "Time (UTC)", "Время (UTC)"),
    "updated": ("Թարմացվել է (UTC)", "Updated (UTC)", "Обновлено (UTC)"),
    "expires": ("Լրանում է (UTC)", "Expires (UTC)", "Истекает (UTC)"),
    "issue": ("Բացառություն", "Exception", "Исключение"),
    "issues": ("Վճարման բացառություններ", "Payment exceptions", "Платёжные исключения"),
    "ledger": ("Վճարումների մատյան", "Financial history", "Финансовая история"),
    "history": ("Պատվերի և լուծումների պատմություն", "Order and resolution history", "История заказа и решений"),
    "reason": ("Պատճառ", "Reason", "Причина"),
    "evidence": ("Հաստատում եմ, որ ստացումը կամ վերադարձը փաստացի կատարվել է։",
                 "I verified that the cash payment or refund has settled.",
                 "Я подтвердил фактическое получение наличных или возврат."),
    "review": ("Նշել որպես դիտարկված", "Mark reviewed", "Отметить проверенным"),
    "retry": ("Կրկնել համադրումը", "Retry reconciliation", "Повторить сверку"),
    "link": ("Կապել հաստատված փորձին", "Link to verified attempt", "Связать с подтверждённой попыткой"),
    "escalate": ("Փոխանցել հետաքննության", "Escalate", "Передать на расследование"),
    "cash": ("Գրանցել ստացված կանխիկը", "Record received cash", "Записать полученные наличные"),
    "refund": ("Գրանցել հաստատված վերադարձը", "Record confirmed refund", "Записать подтверждённый возврат"),
    "original": ("Սկզբնական վճարման համարը", "Original payment ID", "ID исходного платежа"),
    "revise": ("Փոխել պատվերի գինը", "Revise order price", "Изменить цену заказа"),
    "rates": ("Կանխավճարի դրույքաչափեր", "Deposit rates", "Ставки предоплаты"),
    "cash_method": ("Կանխիկ առաքման պահին", "Cash on delivery", "Наличными при доставке"),
    "basis": ("Բազիսային միավորներ", "Basis points", "Базисные пункты"),
    "confirm": ("Հաստատել պատվերը", "Confirm order", "Подтвердить заказ"),
    "pay_balance": ("Վճարել մնացորդը", "Pay balance", "Оплатить остаток"),
    "pay_additional": ("Վճարել լրացուցիչ կանխավճարը", "Pay additional deposit", "Внести дополнительную предоплату"),
    "minor": ("Փոքր դրամական միավորներով", "In minor currency units", "В минимальных единицах валюты"),
    "error": ("Գործողությունը մերժվել է։ Ստուգեք կարգավիճակը և տվյալները։",
              "Action rejected. Check the current status and entered details.",
              "Действие отклонено. Проверьте статус и введённые данные."),
    "test": ("Փորձնական վճարում", "Test payment", "Тестовый платёж"),
    "actor": ("Ադմինիստրատոր", "Administrator", "Администратор"),
    "previous": ("Նախորդ վիճակ", "Previous state", "Предыдущее состояние"),
}

STATES = {
    "held": ("Սպասում է կանխավճարին", "Awaiting deposit", "Ожидает предоплаты"),
    "expired": ("Պահումն ավարտվել է", "Hold expired", "Срок резерва истёк"),
    "awaiting_confirmation": ("Սպասում է հեռախոսային հաստատման", "Awaiting phone confirmation", "Ожидает подтверждения по телефону"),
    "confirmed": ("Հաստատված է", "Confirmed", "Подтверждено"),
    "preparing": ("Պատրաստվում է", "Preparing", "Готовится"),
    "ready": ("Պատրաստ է առաքման", "Ready for delivery", "Готово к доставке"),
    "out_for_delivery": ("Առաքման ճանապարհին է", "Out for delivery", "В пути"),
    "setting_up": ("Տեղում ձևավորվում է", "Setup in progress", "Идёт подготовка площадки"),
    "delivered": ("Առաքված է", "Delivered", "Доставлено"),
    "completed": ("Ավարտված է", "Completed", "Завершено"),
    "cancelled": ("Չեղարկված է", "Cancelled", "Отменено"),
    "payment_review": ("Վճարումը ստուգվում է", "Payment under review", "Платёж на проверке"),
    "unpaid": ("Չվճարված", "Unpaid", "Не оплачено"),
    "payment_pending": ("Վճարումը ընթացքի մեջ է", "Payment pending", "Платёж в обработке"),
    "deposit_paid": ("Կանխավճարը վճարված է", "Deposit paid", "Предоплата внесена"),
    "online_balance_due": ("Մնացորդը՝ առցանց", "Online balance due", "Остаток к онлайн-оплате"),
    "cash_balance_due": ("Մնացորդը՝ կանխիկ", "Cash balance due", "Остаток к оплате наличными"),
    "paid_in_full": ("Ամբողջությամբ վճարված", "Paid in full", "Полностью оплачено"),
    "payment_failed": ("Վճարումը ձախողվել է", "Payment failed", "Платёж не прошёл"),
    "partially_refunded": ("Մասամբ վերադարձված", "Partially refunded", "Частичный возврат"),
    "refunded": ("Վերադարձված", "Refunded", "Возвращено"),
    "requires_review": ("Ստուգման ենթակա", "Requires review", "Требует проверки"),
    "not_reserved": ("Ամրագրված չէ", "Not reserved", "Не забронировано"),
    "temporarily_held": ("Ժամանակավորապես պահված է", "Temporarily held", "Временная бронь"),
    "reserved": ("Ամրագրված է", "Reserved", "Забронировано"),
    "released": ("Ամրագրումը ազատված է", "Released", "Бронь снята"),
    "fulfilled": ("Կատարված է", "Fulfilled", "Исполнено"),
    "deposit": ("Սկզբնական կանխավճար", "Initial deposit", "Первоначальная предоплата"),
    "additional_deposit": ("Լրացուցիչ կանխավճար", "Additional deposit", "Дополнительная предоплата"),
    "balance": ("Մնացորդ", "Remaining balance", "Остаток"),
    "creating": ("Ստեղծվում է", "Creating", "Создаётся"),
    "pending": ("Սպասվում է", "Pending", "Ожидается"),
    "failed": ("Ձախողված", "Failed", "Ошибка"),
    "invalidated": ("Անվավեր է", "Invalidated", "Аннулировано"),
    "succeeded": ("Ստացված", "Succeeded", "Успешно"),
    "open": ("Բաց", "Open", "Открыто"),
    "reviewed": ("Դիտարկված", "Reviewed", "Проверено"),
    "escalated": ("Հետաքննության մեջ", "Escalated", "На расследовании"),
    "resolved": ("Լուծված", "Resolved", "Решено"),
    "underpayment": ("Պակաս վճարում", "Underpayment", "Недоплата"),
    "overpayment": ("Գերավճար", "Overpayment", "Переплата"),
    "currency_mismatch": ("Արժույթը չի համընկնում", "Currency mismatch", "Валюта не совпадает"),
    "unmatched": ("Չկապված իրադարձություն", "Unmatched event", "Несопоставленное событие"),
    "outdated_price": ("Հին գնային տարբերակ", "Outdated price revision", "Устаревшая версия цены"),
    "cancelled_order": ("Վճարում չեղարկված պատվերի համար", "Payment on cancelled order", "Платёж по отменённому заказу"),
    "expired_attempt": ("Վճարման փորձի ժամկետն անցել է", "Expired payment attempt", "Истёк срок попытки оплаты"),
    "reservation_conflict": ("Ամրագրման խնդիր", "Reservation conflict", "Конфликт брони"),
    "duplicate_payment": ("Կրկնակի վճարում", "Duplicate payment", "Повторный платёж"),
    "transaction_conflict": ("Գործարքի անհամապատասխանություն", "Transaction conflict", "Конфликт транзакции"),
    "legacy_transaction": ("Նախկին գործարք", "Legacy transaction", "Прежняя транзакция"),
    "provider_uncertain": ("Մատակարարի արդյունքը անհայտ է", "Provider result uncertain", "Результат провайдера неизвестен"),
    "applied": ("Կիրառված", "Applied", "Применено"),
    "payment": ("Վճարում", "Payment", "Платёж"),
    "online": ("Առցանց", "Online", "Онлайн"),
}


def tr(locale, key):
    return (LABELS.get(key) or STATES.get(key) or (key, key, key))[LOCALES.index(locale)]


def amount(value, currency="usd"):
    whole, fractional = divmod(abs(value), 100)
    return f"{'-' if value < 0 else ''}{currency.upper()} {whole:,}.{fractional:02}"


def date(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def table(locale, columns, rows, translate=tr):
    head = "".join(f"<th>{escape(translate(locale, col))}</th>" for col in columns)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table-scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def form(locale, action, hidden, fields, button=None):
    inputs = "".join(f'<input type="hidden" name="{key}" value="{escape(str(value))}">' for key, value in hidden.items())
    return (f'<form method="post" action="{action}">{inputs}{fields}'
            f'<button>{escape(tr(locale, button or hidden.get("operation", "")))}</button></form>')


def field(locale, name, label, attributes="required maxlength=160"):
    return f'<label>{escape(tr(locale, label))}<input name="{name}" {attributes}></label>'


def settings_row(locale, method, rate):
    return form(locale, "/admin/payments", {"operation": "rates", "method": method},
                f'<p>{tr(locale, "cash_method" if method == "cash" else "online")}</p>' +
                field(locale, "rate", "basis", f'type="number" min="1" max="10000" required value="{rate}"') +
                field(locale, "reason", "reason"), "rates")


def reason(data):
    value = data.get("reason", "").strip()
    if not 1 <= len(value) <= 500:
        raise Rejected("payment_state")
    return value


def render(db, locale, timestamp, order_id=None):
    from reconciliation import booking_state, get_order

    params = (order_id,) if order_id else ()
    where = " WHERE order_id=?" if order_id else ""
    attempts = db.execute("SELECT * FROM payment_attempts" + where + " ORDER BY created DESC LIMIT 100", params)
    entries = db.execute("SELECT * FROM financial_entries" + where + " ORDER BY created DESC LIMIT 100", params)
    legacy = db.execute("SELECT * FROM payments" + (" WHERE order_id=? AND " if order_id else " WHERE ") +
                        "NOT EXISTS (SELECT 1 FROM financial_entries WHERE provider='legacy' AND financial_entries.reference=payments.reference)"
                        " ORDER BY created DESC LIMIT 100", params)
    issues = db.execute("SELECT * FROM payment_exceptions" + where + " ORDER BY CASE WHEN status IN ('open','escalated') THEN 0 ELSE 1 END,created DESC LIMIT 100", params)
    t = lambda key: escape(tr(locale, key))
    esc = lambda value: escape(str(value)) if value is not None else "—"

    def link(value):
        return f'<a href="/admin/orders/{esc(value)}">{esc(value)}</a>' if value else "—"

    def attempts_rows():
        for row in attempts:
            state = "expired" if row["status"] in ("creating", "pending") and timestamp >= row["expires"] else row["status"]
            yield (link(row["order_id"]), esc(row["id"]), esc(row["provider"]), t(row["purpose"]), esc(row["revision"]), esc(amount(row["amount"], row["currency"])),
                   t(state), t(row["reconciliation"]), t(row["failure"]), esc(row["transaction_id"] or row["session_id"]),
                   esc(date(row["created"])), esc(date(row["modified"])), esc(date(row["expires"])))

    def entry_rows():
        for row in entries:
            yield (link(row["order_id"]), esc(row["id"]), esc(row["reference"]), esc(row["provider"]), t(row["kind"]),
                   t(row["purpose"]), esc(amount(row["amount"], row["currency"])), esc(date(row["created"])))
        for row in legacy:
            yield (link(row["order_id"]), esc(row["reference"]), esc(row["reference"]), "legacy", t("payment"),
                   t("deposit"), esc(amount(row["amount"], row["currency"])), esc(date(row["created"])))

    def issue_rows():
        for row in issues:
            event = db.execute("SELECT * FROM verified_payment_events WHERE provider=? AND event_id=?",
                               (row["provider"], row["event_id"])).fetchone()
            payment = db.execute("SELECT amount,currency FROM payment_attempts WHERE id=?", (row["attempt_id"],)).fetchone()
            order = get_order(db, row["order_id"]) if row["order_id"] else None
            controls = ""
            if row["status"] in ("open", "escalated"):
                for action in ("review", "retry", "link", "escalate"):
                    if action == "link" and row["code"] != "unmatched":
                        continue
                    if action == "retry" and row["code"] not in ("unmatched", "reservation_conflict", "expired_attempt"):
                        continue
                    inputs = field(locale, "reason", "reason")
                    if action == "link":
                        inputs += field(locale, "target_attempt", "attempts")
                    controls += form(locale, "/admin/payments", {"operation": action, "exception": row["id"]}, inputs)
            actual = amount(event["amount"], event["currency"])
            yield (link(row["order_id"]) if row["order_id"] else esc(event["order_reference"]), t(row["code"]), esc(event["transaction_id"] or event["event_id"]),
                   esc(amount(payment["amount"], payment["currency"])) if payment else "—", esc(actual),
                   t(order["status"]) if order else "—", t(booking_state(order, timestamp)) if order else "—",
                   t(row["status"]), esc(date(event["occurred"])), esc(date(row["modified"])), controls)

    history = db.execute("SELECT * FROM financial_audit" + where + " ORDER BY created DESC LIMIT 100", params)
    rows = ((link(row["order_id"]), esc(row["exception_id"]), t(row["action"]), esc(row["actor"]),
             t(row["previous"]), t(row["current"]), esc(row["reason"]), esc(date(row["created"]))) for row in history)
    return (
        f'<h2>{t("issues")}</h2>' + table(locale, ("order","issue","reference","expected","actual","order_status","booking_status","status","time","updated","reason"), issue_rows()) +
        f'<h2>{t("attempts")}</h2>' + table(locale, ("order","reference","provider","purpose","revision","expected","status","issue","reason","reference","time","updated","expires"), attempts_rows()) +
        f'<h2>{t("ledger")}</h2>' + table(locale, ("order","original","reference","provider","status","purpose","actual","time"), entry_rows()) +
        f'<h2>{t("history")}</h2>' + table(locale, ("order","issue","purpose","actor","previous","status","reason","time"), rows)
    )
