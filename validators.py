import re

ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
LINK_RE = re.compile(r"(https?://|www\.|t\.me/|@[A-Za-z0-9_]{3,})", re.IGNORECASE)
REPEAT_RE = re.compile(r"(.)\1{9,}")
DIGIT_RE = re.compile(r"\d")
NUMBER_RE = re.compile(r"\d+")
DATE_RE = re.compile(r"^\d{1,2}[.\-/]\d{1,2}(?:[.\-/]\d{2,4})?$")
USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")
PHONE_CLEAN_RE = re.compile(r"[\s\-()]")


def clean_text(raw) -> str:
    if not isinstance(raw, str):
        return ""
    text = ZERO_WIDTH_RE.sub("", raw)
    text = CONTROL_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _letters(text: str) -> int:
    return sum(1 for ch in text if ch.isalpha())


def validate_text(
    raw,
    *,
    min_len: int = 2,
    max_len: int = 200,
    min_letters: int = 2,
    require_digit: bool = False,
    forbid_links: bool = True,
    allow_empty: bool = False,
    digit_pattern: re.Pattern | None = None,
) -> tuple[bool, str, str | None]:
    """Возвращает (ok, очищенный_текст, текст_ошибки)."""
    text = clean_text(raw)
    if not text:
        if allow_empty:
            return True, "", None
        return False, "", "Сообщение пустое. Напишите ответ текстом."
    if text.startswith("/"):
        return (
            False,
            "",
            "Это похоже на команду. Сейчас идёт оформление заказа — "
            "напишите ответ обычным текстом или нажмите «Отмена».",
        )
    if len(text) < min_len:
        return False, "", f"Слишком коротко — нужно минимум {min_len} символа."
    if len(text) > max_len:
        return False, "", f"Слишком длинно — сократите до {max_len} символов."
    if forbid_links and LINK_RE.search(text):
        return (
            False,
            "",
            "Ссылки и @упоминания в анкете не принимаются — опишите словами.",
        )
    if REPEAT_RE.search(text):
        return False, "", "Похоже на случайный набор символов. Напишите, пожалуйста, по-человечески."
    if min_letters and _letters(text) < min_letters and not (
        require_digit and DIGIT_RE.search(text)
    ) and not (digit_pattern and digit_pattern.match(text)):
        return False, "", "Нужно хотя бы одно слово буквами, а не только цифры или значки."
    if require_digit and not DIGIT_RE.search(text):
        return False, "", "Укажите числовое значение — например, «20» или «15 страниц»."
    return True, text, None


def validate_subject(raw):
    return validate_text(raw, min_len=2, max_len=150, min_letters=2)


def validate_topic(raw):
    return validate_text(raw, min_len=2, max_len=250, min_letters=2)


def validate_volume(raw, max_value: int = 100, limit_hint: str = ""):
    ok, text, error = validate_text(raw, min_len=1, max_len=100, min_letters=0, require_digit=True)
    if not ok:
        return ok, text, error
    number = int(NUMBER_RE.search(text).group())
    if number < 1:
        return False, "", "Объём должен быть больше нуля."
    if number > max_value:
        hint = f" {limit_hint}" if limit_hint else ""
        return (
            False,
            "",
            f"Слишком большой объём: максимум {max_value}.{hint} "
            "Если нужно больше — выберите подходящую услугу или напишите об этом в пожеланиях.",
        )
    return True, text, None


def validate_deadline(raw):
    return validate_text(
        raw, min_len=2, max_len=60, min_letters=2, digit_pattern=DATE_RE
    )


def validate_contact(raw) -> tuple[bool, str, str | None]:
    text = clean_text(raw)
    hint = "Укажите @username или номер телефона, например «@ivan_petrov» или «+375291234567»."
    if not text:
        return False, "", "Контакт не указан. " + hint
    if text.startswith("/"):
        return False, "", "Это похоже на команду. Напишите контакт для связи или нажмите «Отмена»."
    candidate = text
    low = candidate.lower()
    if low.startswith("t.me/"):
        candidate = candidate[5:]
    elif low.startswith("https://t.me/"):
        candidate = candidate[13:]
    candidate = candidate.lstrip("@").strip()
    if USERNAME_RE.match(candidate):
        return True, "@" + candidate, None
    phone = PHONE_CLEAN_RE.sub("", text)
    if phone.isdigit() and len(phone) == 11 and phone.startswith("80"):
        phone = "+375" + phone[2:]
    elif phone.isdigit() and len(phone) == 10 and phone.startswith("0"):
        phone = "+375" + phone[1:]
    elif phone.isdigit() and len(phone) == 11 and phone.startswith("8"):
        phone = "+375" + phone[1:]
    if not phone.startswith("+"):
        phone = "+" + phone if phone.isdigit() else phone
    if re.match(r"^\+\d{9,15}$", phone):
        return True, phone, None
    return False, "", "Не похоже на username или телефон. " + hint


def validate_details(raw):
    return validate_text(
        raw,
        min_len=2,
        max_len=700,
        min_letters=0,
        allow_empty=True,
        forbid_links=True,
    )
