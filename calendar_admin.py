import calendar
import html
import json
from datetime import date

from booking_calendar import ACTIVE, REASONS, SERVICES, Availability
from business import LOCALES, la_today

COPY = {
    "all": ("Բոլոր ծառայությունները", "All services", "Все услуги"),
    "custom": ("Անհատական քեյթրինգ", "Custom Catering", "Индивидуальный кейтеринг"),
    "boards": ("Հեղինակային տախտակներ", "Signature Boards", "Фирменные сеты"),
    "seasonal": ("Սեզոնային առաջարկներ", "Seasonal Offers", "Сезонные предложения"),
    "weddings": ("Հարսանեկան քեյթրինգ", "Wedding Catering", "Свадебный кейтеринг"),
    "available": ("Հասանելի", "Available", "Доступно"),
    "partial": ("Մասամբ ամրագրված", "Partially booked", "Частично занято"),
    "full": ("Տեղ չկա", "Fully booked", "Мест нет"),
    "closed": ("Փակ", "Closed", "Закрыто"),
    "confirmed": ("Հաստատված", "Confirmed", "Подтверждено"),
    "awaiting_confirmation": ("Սպասում է զանգի", "Awaiting phone confirmation", "Ожидает звонка"),
    "held": ("Ժամանակավոր պահում", "Temporary holds", "Временные брони"),
    "capacity": ("Տարողություն", "Capacity", "Лимит"),
    "remaining": ("Մնացել է", "Remaining", "Осталось"),
    "today": ("Այսօր", "Today", "Сегодня"),
    "month": ("Ամիս", "Month", "Месяц"),
    "year": ("Տարի", "Year", "Год"),
    "previous": ("Նախորդ ամիս", "Previous month", "Предыдущий месяц"),
    "next": ("Հաջորդ ամիս", "Next month", "Следующий месяц"),
    "view": ("Դիտել", "View", "Показать"),
    "manage": ("Օրերի կառավարում", "Manage dates", "Управление датами"),
    "method": ("Մեկ օրվա համար նշեք սկիզբը։ Միջակայքի համար նշեք նաև ավարտը։ Առանձին օրերը նշեք օրացույցում։",
               "Enter a start date for one day, add an end date for a range, or check several dates in the calendar.",
               "Укажите начало для одного дня, добавьте конец для диапазона или отметьте несколько дней в календаре."),
    "start": ("Սկզբի ամսաթիվ", "Start date", "Дата начала"),
    "end": ("Ավարտի ամսաթիվ (միջակայքի համար)", "End date (for a range)", "Дата окончания (для диапазона)"),
    "select": ("Նշել մի քանի օր", "Select multiple dates", "Выбрать несколько дат"),
    "reason": ("Ներքին պատճառ", "Internal reason", "Внутренняя причина"),
    "booked": ("Տեղ չկա", "Fully booked", "Мест нет"),
    "staff": ("Աշխատակազմը հասանելի չէ", "Staff unavailable", "Персонал недоступен"),
    "private": ("Մասնավոր միջոցառում", "Private event", "Частное мероприятие"),
    "holiday": ("Տոնական փակում", "Holiday closure", "Праздничный выходной"),
    "vacation": ("Արձակուրդ", "Vacation", "Отпуск"),
    "other": ("Այլ", "Other", "Другое"),
    "message": ("Հաճախորդի հաղորդագրություն", "Customer message", "Сообщение клиенту"),
    "block": ("Փակել ընտրված օրերը", "Block selected dates", "Закрыть выбранные даты"),
    "reopen": ("Վերաբացել ընտրված օրերը", "Reopen selected dates", "Открыть выбранные даты"),
    "override": ("Օրվա սահմանաչափ (դատարկը՝ ըստ լռելյայնի)", "Date capacity (blank uses default)", "Лимит дня (пусто — по умолчанию)"),
    "save": ("Պահպանել", "Save", "Сохранить"),
    "defaults": ("Օրական լռելյայն սահմանաչափեր", "Default daily capacities", "Дневные лимиты по умолчанию"),
    "warning": ("Ստուգել եմ ընտրված օրերի ամրագրումները։ Փակումը չի չեղարկում դրանք։",
                "I reviewed reservations on the selected dates. Closing dates leaves existing orders in place.",
                "Я проверил брони на выбранные даты. Закрытие сохраняет существующие заказы."),
    "confirm": ("Հաստատե՞լ ընտրված օրերի փոփոխությունը։", "Apply this change to the selected dates?", "Применить изменение к выбранным датам?"),
    "orders": ("Դիտել օրվա պատվերները", "Review reservations for this date", "Просмотреть брони на эту дату"),
    "existing": ("Այս օրը կան գործող ամրագրումներ կամ ժամանակավոր պահումներ։ Փակումը դրանք չի ջնջի։",
                 "This date has active reservations or holds. Closing it leaves those records in place.",
                 "На эту дату есть активные брони или резервы. Закрытие сохранит эти записи."),
    "cancel_notice": ("Հաստատում եմ չեղարկումը։ Կանխավճարը պետք է առանձին կարգավորել։",
                      "I confirm the cancellation. Any verified deposit must be reconciled separately.",
                      "Подтверждаю отмену. Полученную предоплату нужно урегулировать отдельно."),
    "cancel": ("Չեղարկել պատվերը", "Cancel reservation", "Отменить бронь"),
    "window": ("Օրացույցը Լոս Անջելեսի ժամանակով է։ Հաճախորդի ընտրությունը կախված է նաև ծառայության առաքման օրերից։",
               "Calendar uses Los Angeles time. Service fulfillment schedules also apply to customer bookings.",
               "Календарь использует время Лос-Анджелеса. Для клиентов также действуют графики доставки услуг."),
    "demo": ("Փորձնական օրինակ", "Development fixture", "Тестовый пример"),
    "error": ("Չհաջողվեց պահպանել փոփոխությունը։ Ստուգեք տվյալները և ամրագրումները։",
              "The change could not be saved. Check the dates, capacity and reservation acknowledgment.",
              "Не удалось сохранить изменения. Проверьте даты, лимит и подтверждение просмотра броней."),
}
WEEKDAYS = (("Երկ", "Երք", "Չրք", "Հնգ", "Ուրբ", "Շբթ", "Կիր"),
            ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
            ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"))
MONTHS = (
    "Հունվար Փետրվար Մարտ Ապրիլ Մայիս Հունիս Հուլիս Օգոստոս Սեպտեմբեր Հոկտեմբեր Նոյեմբեր Դեկտեմբեր".split(),
    "January February March April May June July August September October November December".split(),
    "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split(),
)


def label(locale, key):
    return COPY[key][LOCALES.index(locale)]


def render(db, query, locale, editable, timestamp):
    t = lambda key: label(locale, key)
    today = la_today()
    try:
        month = date(int(query.get("year", [today.year])[0]), int(query.get("month", [today.month])[0]), 1)
        if not 2 <= month.year <= 9998:
            raise ValueError
    except ValueError:
        month = today.replace(day=1)
    scope = query.get("service", ["all"])[0]
    scope = scope if scope in SERVICES else "all"
    days = calendar.monthrange(month.year, month.month)[1]
    availability = Availability(db, month.isoformat(), month.replace(day=days).isoformat(), timestamp)
    selected = query.get("date", [""])[0]
    if selected not in {month.replace(day=i).isoformat() for i in range(1, days + 1)}:
        selected = today.isoformat() if today.replace(day=1) == month else month.isoformat()

    def link(day, selected_day=""):
        return f'/admin/calendar?year={day.year}&amp;month={day.month}&amp;service={scope}' + (f'&amp;date={selected_day}#date-management' if selected_day else "")

    def scopes(current):
        return "".join(f'<option value="{key}"{" selected" if key == current else ""}>{t(key)}</option>' for key in SERVICES)

    previous = month.replace(month=month.month - 1) if month.month > 1 else date(month.year - 1, 12, 1)
    following = month.replace(month=month.month + 1) if month.month < 12 else date(month.year + 1, 1, 1)
    months = "".join(f'<option value="{i}"{" selected" if i == month.month else ""}>{name}</option>'
                     for i, name in enumerate(MONTHS[LOCALES.index(locale)], 1))
    body = (f'<link rel="stylesheet" href="/calendar-admin.css"><div class="actions">'
            f'<a href="{link(previous)}">{t("previous")}</a><a href="{link(today)}">{t("today")}</a>'
            f'<a href="{link(following)}">{t("next")}</a></div><form class="actions" action="/admin/calendar">'
            f'<label>{t("month")}<select name="month">{months}</select></label>'
            f'<label>{t("year")}<input name="year" type="number" min="2" max="9998" value="{month.year}"></label>'
            f'<label>{t("all")}<select name="service">{scopes(scope)}</select></label><button>{t("view")}</button></form>')
    body += f'<p>{t("window")}</p>'
    body += '<ul class="calendar-legend">' + "".join(f'<li class="cal-{key}">{t(key)}</li>' for key in ("available", "partial", "full", "closed")) + "</ul>"
    body += '<div class="admin-month">' + "".join(f'<strong>{day}</strong>' for day in WEEKDAYS[LOCALES.index(locale)]) + '<span></span>' * month.weekday()
    fixtures = {row["event_date"] for row in db.execute(
        "SELECT event_date FROM calendar_fixtures WHERE event_date BETWEEN ? AND ?",
        (month.isoformat(), month.replace(day=days).isoformat()),
    )}
    for number in range(1, days + 1):
        event_date = month.replace(day=number)
        day = event_date.isoformat()
        counts, limit, closed, _ = availability.summary(day, scope)
        remaining = availability.remaining(day, () if scope == "all" else (scope,))
        closed = closed or availability.closed(day, ())
        state = "closed" if closed or event_date <= today else "full" if not remaining else "partial" if sum(counts.values()) else "available"
        current = ' aria-current="date"' if selected == day else ""
        body += f'<div class="cal-day cal-{state}"><a href="{link(month, day)}"{current}>{number} · {t(state)}</a>'
        if day in fixtures:
            body += f'<small>{t("demo")}</small>'
        body += "".join(f'<small>{t(key)} {counts[key]}</small>' for key in ACTIVE)
        body += f'<small>{t("capacity")} {limit} · {t("remaining")} {remaining}</small>'
        if editable and event_date > today:
            body += f'<label><input type="checkbox" value="{day}" data-calendar-date> {t("select")}</label>'
        body += '</div>'
    body += f'</div><section id="date-management" class="date-management"><h2>{t("manage")} · {selected}</h2>'
    records = db.execute("SELECT id,flow,status FROM orders WHERE event_date=? ORDER BY created", (selected,)).fetchall()
    existing = len(availability.orders.get(selected, []))
    if existing:
        body += f'<p role="status"><strong>{existing}</strong> · {t("existing")}</p>'
    body += f'<h3>{t("orders")}</h3><ul>' + "".join(
        f'<li><a href="/admin/orders/{row["id"]}">{row["id"]}</a> · {t(row["flow"])} · {t(row["status"]) if row["status"] in ACTIVE else html.escape(row["status"])}</li>'
        for row in records) + "</ul>"
    body += '<ul>' + "".join(f'<li>{t(key)} · {t("closed" if availability.closed(selected, () if key == "all" else (key,)) else "available")} · '
                             f'{t("remaining")} {availability.remaining(selected, () if key == "all" else (key,))}</li>' for key in SERVICES) + '</ul>'
    if not editable:
        return body + '</section>'
    rule = availability.rules.get((selected, scope))
    override = rule["capacity"] if rule and rule["capacity"] is not None else availability.legacy.get(selected, "") if scope == "all" else ""
    reason = rule["reason"] if rule else ""
    messages = json.loads(rule["message"]) if rule else {}
    body += f'<p>{t("method")}</p>'
    body += (f'<form method="post" action="/admin/calendar" data-calendar-form data-confirm="{t("confirm")}">'
             f'<input type="hidden" name="selected"><input type="hidden" name="service" value="{scope}"><p>{t(scope)}</p>'
             f'<label>{t("start")}<input type="date" name="date" required value="{selected}"></label>'
             f'<label>{t("end")}<input type="date" name="end"></label>'
             f'<label>{t("reason")}<select name="reason"><option value="">—</option>')
    body += "".join(f'<option value="{key}"{" selected" if key == reason else ""}>{t(key)}</option>' for key in REASONS if key)
    body += '</select></label>'
    for code, name in zip(LOCALES, ("Հայերեն", "English", "Русский")):
        body += f'<label>{t("message")} · {name}<input name="message_{code}" maxlength="250" value="{html.escape(messages.get(code, ""))}"></label>'
    body += (f'<label><input type="checkbox" name="acknowledged" value="1"> {t("warning")}</label>'
             f'<div class="actions"><button name="operation" value="block">{t("block")}</button>'
             f'<button name="operation" value="reopen">{t("reopen")}</button></div>'
             f'<label>{t("override")}<input name="limit" type="number" min="0" max="100" value="{override}"></label>'
             f'<button name="operation" value="capacity">{t("save")}</button></form></section><h2>{t("defaults")}</h2>')
    for service in SERVICES:
        body += (f'<form method="post" action="/admin/calendar" class="actions"><input type="hidden" name="service" value="{service}">'
                 f'<label>{t(service)}<input name="limit" required type="number" min="0" max="100" value="{availability.defaults[service]}"></label>'
                 f'<button name="operation" value="defaults">{t("save")}</button></form>')
    return body + '<script src="/calendar-admin.js" defer></script>'
