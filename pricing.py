import re
from datetime import date

BASE_PRICES = {
    "shpora": 7.50,
    "presentation": 15.00,
    "report": 10.00,
    "other": None,
}

SHOPRA_KINDS = {
    "small": {"title": "Небольшая", "base": 5.00},
    "big": {"title": "Большая", "base": 7.50},
}

CUTOUT_PRICE = 5.00
CUTOUT_SERVICES = {"shpora"}

NUMBER_RE = re.compile(r"\d+")
DATE_RE = re.compile(r"(\d{1,2})[.\-/](\d{1,2})(?:[.\-/](\d{2,4}))?")
IN_DAYS_RE = re.compile(r"через\s+(\d+)\s*(дн|день|дня|недел|месяц)", re.IGNORECASE)
WEEKDAYS = [
    ("понедельник", 0),
    ("вторник", 1),
    ("сред", 2),
    ("четверг", 3),
    ("пятниц", 4),
    ("суббот", 5),
    ("воскресен", 6),
]

# (порог количества, множитель): до порога включительно
VOLUME_TIERS = {
    "shpora": [(10, 1.0), (25, 1.4), (None, 2.0)],
    "presentation": [(8, 1.0), (15, 1.4), (None, 2.0)],
    "report": [(5, 1.0), (12, 1.4), (None, 2.0)],
    "other": [(5, 1.0), (15, 1.4), (None, 2.0)],
}


def parse_volume(volume_text: str) -> int:
    m = NUMBER_RE.search(volume_text or "")
    return int(m.group()) if m else 0


def parse_days(deadline_text: str, today: date | None = None) -> int:
    today = today or date.today()
    text = (deadline_text or "").lower()

    if "сегодня" in text or "срочно" in text:
        return 0
    if "послезавтра" in text:
        return 2
    if "завтра" in text:
        return 1

    m = IN_DAYS_RE.search(text)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        if unit.startswith("недел"):
            return n * 7
        if unit.startswith("месяц"):
            return n * 30
        return n

    if "через месяц" in text or "месяц" in text:
        return 30
    if "через неделю" in text or "недел" in text:
        return 7

    m = DATE_RE.search(text)
    if m:
        day, month, year = int(m.group(1)), int(m.group(2)), m.group(3)
        try:
            y = int(year) if year else today.year
            if y < 100:
                y += 2000
            target = date(y, month, day)
            if not year and (target - today).days < -180:
                target = date(y + 1, month, day)
            return max((target - today).days, 0)
        except ValueError:
            pass

    for name, wd in WEEKDAYS:
        if name in text:
            diff = (wd - today.weekday()) % 7
            return diff if diff else 7

    return 7


def urgency_multiplier(days: int) -> float:
    if days <= 1:
        return 5 / 3
    if days <= 3:
        return 1.5
    if days <= 7:
        return 1.25
    if days <= 14:
        return 1.1
    return 1.0


def volume_multiplier(service: str, amount: int) -> float:
    tiers = VOLUME_TIERS.get(service, VOLUME_TIERS["other"])
    for limit, mult in tiers:
        if limit is None or amount <= limit:
            return mult
    return tiers[-1][1]


def calculate_price(
    service: str,
    volume_text: str,
    deadline_text: str,
    cutout: bool = False,
    shpora_kind: str | None = None,
    today: date | None = None,
) -> float | None:
    if service == "shpora":
        base = SHOPRA_KINDS.get(shpora_kind or "big", SHOPRA_KINDS["big"])["base"]
    else:
        base = BASE_PRICES.get(service)
    if base is None:
        return None
    amount = parse_volume(volume_text)
    days = parse_days(deadline_text, today)
    price = base * volume_multiplier(service, amount) * urgency_multiplier(days)
    if cutout and service in CUTOUT_SERVICES:
        price += CUTOUT_PRICE
    return round(price, 2)


def format_price(price: float | None) -> str:
    if price is None:
        return "по договорённости"
    return f"{price:.2f} BYN"
