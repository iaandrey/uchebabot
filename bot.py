import asyncio
import html
import logging
import os

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import Update
from aiohttp import web
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message

import config
import db
import keyboards as kb
import pricing
import texts
import validators

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("uchebabot")

router = Router()


ACTION_LABELS = {
    "start": "🚀 запустил /start",
    "command": "⌨️ команда",
    "message": "💬 сообщение",
    "callback": "🔘 кнопка",
    "order_created": "🛒 оформил заказ",
    "review_created": "⭐ оставил отзыв",
    "admin": "👑 действие администратора",
}


def track_event(user, action: str, detail: str | None = None) -> None:
    try:
        db.log_event(
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            action=action,
            detail=detail,
        )
    except Exception as e:  # noqa: BLE001
        log.warning("Не удалось записать событие: %s", e)


@router.message.outer_middleware()
async def log_message(handler, event: Message, data: dict):
    log.info("message from id=%s @%s: %r", event.from_user.id, event.from_user.username, event.text)
    if event.from_user:
        text = (event.text or "").strip()
        if text.startswith("/start"):
            track_event(event.from_user, "start", text)
        elif text.startswith("/"):
            track_event(event.from_user, "command", text.split()[0])
        else:
            detail = text or f"[{event.content_type}]"
            track_event(event.from_user, "message", detail)
    return await handler(event, data)


@router.callback_query.outer_middleware()
async def log_callback(handler, event: CallbackQuery, data: dict):
    log.info("callback from id=%s: %r", event.from_user.id, event.data)
    if event.from_user:
        track_event(event.from_user, "callback", event.data)
    return await handler(event, data)


@router.errors()
async def log_error(event) -> None:
    log.exception("Ошибка обработки: %r", event.exception)


STATUS_LABELS = {
    "new": "🆕 Новый",
    "in_progress": "🛠 В работе",
    "done": "✅ Готов",
    "rejected": "❌ Отменён",
}


class OrderFlow(StatesGroup):
    shpora_kind = State()
    subject = State()
    topic = State()
    volume = State()
    deadline = State()
    cutout = State()
    contact = State()
    details = State()
    confirm = State()


class ReviewFlow(StatesGroup):
    rating = State()
    comment = State()


STEP_POS = {
    "shpora": {
        "kind": 1, "subject": 2, "topic": 3, "volume": 4,
        "deadline": 5, "cutout": 6, "contact": 7, "details": 8,
    },
    "other": {
        "subject": 1, "topic": 2, "volume": 3,
        "deadline": 4, "contact": 5, "details": 6,
    },
}


def step_label(name: str, service_key: str | None) -> str:
    positions = STEP_POS["shpora" if service_key == "shpora" else "other"]
    return f"<b>Шаг {positions[name]} из {len(positions)}</b>"


# ---------- вспомогательные функции ----------


def esc(value: str) -> str:
    return html.escape(value or "")


def get_admin_id() -> int | None:
    if config.ADMIN_ID:
        return config.ADMIN_ID
    raw = db.get_meta("admin_id")
    return int(raw) if raw else None


def is_admin(user_id: int) -> bool:
    return get_admin_id() == user_id


def prices_text() -> str:
    lines = ["💰 <b>Цены и сроки</b>", "━━━━━━━━━━━━━━━━━━━━", ""]
    for s in texts.SERVICES.values():
        lines.append(f"{s['emoji']} <b>{s['title']}</b> — {s['price']}  ·  {s['eta']}")
    lines.append("")
    lines.append("Цена зависит от объёма работы и срока: чем меньше работы и больше времени, тем дешевле. Точную сумму покажем перед подтверждением заказа.")
    lines.append("✂️ Для шпор есть допуслуга «вырезать шпоры» — <b>+5.00 BYN</b>.")
    lines.append("Для «другой работы» цена — по договорённости.")
    return "\n".join(lines)


def contact_text() -> str:
    if config.MANAGER_USERNAME:
        return (
            "💬 <b>Связаться с менеджером</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n\n"
            f"Напишите нам: @{config.MANAGER_USERNAME}\n"
            "Отвечаем быстро и поможем выбрать услугу."
        )
    return (
        "💬 <b>Связаться с менеджером</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Оформите заказ через каталог — менеджер сам напишет вам в этом чате "
        "и уточнит все детали."
    )


async def show_main(message: Message, text: str | None = None) -> None:
    await message.answer(text or texts.WELCOME, reply_markup=kb.main_menu())


# ---------- базовые команды ----------


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await show_main(message)


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.HOW_IT_WORKS, reply_markup=kb.back_to_menu())


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Оформление отменено. Выберите действие в меню:", reply_markup=kb.main_menu())


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    admin_id = get_admin_id()
    if admin_id is None:
        db.set_meta("admin_id", str(message.from_user.id))
        await message.answer(
            "👑 <b>Вы назначены администратором этого бота.</b>\n"
            "Новые заказы будут приходить вам сюда.\n\n"
            "Команда /admin — список последних заказов и статистика."
        )
        return
    if admin_id != message.from_user.id:
        await message.answer("⛔ Эта команда только для администратора.")
        return
    await message.answer(admin_panel_text(), reply_markup=kb.admin_panel_kb())
    for o in db.get_recent_orders(5):
        await message.answer(
            texts.order_card(o, show_contact=True),
            reply_markup=kb.admin_order_kb(o["id"]),
        )


def admin_panel_text() -> str:
    stats = db.get_stats()
    activity = db.get_activity_stats()
    reviews = db.get_review_stats()
    reviews_line = (
        f"⭐ Отзывов: <b>{reviews['count']}</b> · средняя оценка: <b>{reviews['avg']:.1f}</b>"
        if reviews["count"]
        else "⭐ Отзывов пока нет"
    )
    return "\n".join(
        [
            "👑 <b>Панель администратора</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"Всего заказов: <b>{stats['total']}</b>",
            f"🆕 Новых: {stats['new']}",
            f"🛠 В работе: {stats['in_progress']}",
            f"✅ Готово: {stats['done']}",
            f"❌ Отклонено: {stats['rejected']}",
            "",
            f"👥 Пользователей: <b>{activity['users']}</b> (новых сегодня: {activity['new_today']})",
            f"🟢 Активных сегодня: {activity['active_today']} · за 7 дней: {activity['active_week']}",
            f"🚀 Запусков /start: {activity['visits']} · действий всего: {activity['events']}",
            reviews_line,
            "",
            "Нажмите «Пользователи», «Отзывы» или «Журнал действий», чтобы увидеть, кто и как пользовался ботом.",
        ]
    )


def user_label(u: dict) -> str:
    name = esc(u.get("full_name") or "без имени")
    if u.get("username"):
        name += f" (@{esc(u['username'])})"
    return name


def user_card_text(u: dict) -> str:
    lines = [
        f"👤 <b>{esc(u.get('full_name') or 'Без имени')}</b>"
        + (f" (@{esc(u['username'])})" if u.get("username") else ""),
        "━━━━━━━━━━━━━━━━━━━━",
        f"ID: <code>{u['user_id']}</code>",
        f"Первый визит: {u['first_seen']}",
        f"Последняя активность: {u['last_seen']}",
        f"Запусков /start: <b>{u['visits']}</b>",
        f"Всего действий: <b>{u['actions']}</b>",
        f"Заказов: <b>{u.get('orders', 0)}</b>",
    ]
    events = db.get_user_events(u["user_id"], limit=15)
    if events:
        lines.append("")
        lines.append("<b>Последние действия:</b>")
        for e in events:
            lines.append(f"· {e['created_at']} — {event_text(e, short=True)}")
    return "\n".join(lines)


def event_text(e: dict, short: bool = False) -> str:
    label = ACTION_LABELS.get(e["action"], e["action"])
    detail = e.get("detail") or ""
    if e["action"] == "callback":
        detail = callback_label(detail)
    if detail:
        label += f": {esc(detail[:120])}"
    if short:
        return label
    who = user_label(e)
    return f"{esc(e['created_at'])} · {who} · id <code>{e['user_id']}</code>\n   {label}"


def callback_label(data: str) -> str:
    parts = data.split(":")
    if data.startswith("svc:") and len(parts) == 2:
        svc = texts.SERVICES.get(parts[1])
        return "выбрал услугу " + (svc["title"] if svc else parts[1])
    if data.startswith("order:") and len(parts) == 2:
        svc = texts.SERVICES.get(parts[1])
        return "начал заказ " + (svc["title"] if svc else parts[1])
    mapping = {
        "menu:main": "меню",
        "menu:catalog": "каталог услуг",
        "menu:prices": "цены и сроки",
        "menu:how": "как это работает",
        "menu:reviews": "отзывы",
        "menu:contact": "связаться",
        "menu:orders": "мои заказы",
        "confirm": "подтвердил заказ",
        "cancel": "отменил",
        "restart": "заполнить заново",
        "skip_details": "пропустил пожелания",
    }
    if data in mapping:
        return mapping[data]
    if data.startswith("kind:"):
        return "вид шпоры: " + ("большая" if data == "kind:big" else "небольшая")
    if data.startswith("cutout:"):
        return "вырезать шпоры: " + ("да" if data == "cutout:yes" else "нет")
    if data == "review:add":
        return "хочет оставить отзыв"
    if data == "review:cancel":
        return "отменил отзыв"
    if data.startswith("review:rate:"):
        return "выбрал оценку " + data.split(":")[2] + " из 5"
    if data.startswith("adm:status:"):
        return "сменил статус заказа"
    if data.startswith("adm:review_del:"):
        return "удалил отзыв #" + data.split(":")[2]
    if data == "adm:reviews":
        return "отзывы"
    if data.startswith("adm:"):
        return "админ-раздел"
    return data


@router.message(Command("stats"))
async def cmd_stats(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Эта команда только для администратора.")
        return
    await message.answer(admin_panel_text(), reply_markup=kb.admin_panel_kb())


# ---------- меню ----------


@router.callback_query(F.data == "menu:main")
async def cb_main(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.message.edit_text(texts.WELCOME, reply_markup=kb.main_menu())
    await cq.answer()


@router.callback_query(F.data == "menu:catalog")
async def cb_catalog(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.message.edit_text(
        "📚 <b>Каталог услуг</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
        "Выберите нужную услугу — покажем детали и цену:",
        reply_markup=kb.catalog_menu(),
    )
    await cq.answer()


@router.callback_query(F.data == "menu:prices")
async def cb_prices(cq: CallbackQuery) -> None:
    await cq.message.edit_text(prices_text(), reply_markup=kb.back_to_menu())
    await cq.answer()


@router.callback_query(F.data == "menu:how")
async def cb_how(cq: CallbackQuery) -> None:
    await cq.message.edit_text(texts.HOW_IT_WORKS, reply_markup=kb.back_to_menu())
    await cq.answer()


def stars(rating: int) -> str:
    rating = max(1, min(5, int(rating)))
    return "⭐" * rating + "☆" * (5 - rating)


def review_author(review: dict) -> str:
    name = esc(review.get("full_name") or "Клиент")
    if review.get("username"):
        name += f" (@{esc(review['username'])})"
    return name


def review_card(review: dict) -> str:
    card = (
        f"{stars(review['rating'])}\n"
        f"«{esc(review['comment'])}»\n"
        f"— {review_author(review)} · {esc(review['created_at'])}"
    )
    if review.get("verified"):
        card += " · ✅ подтверждённый клиент"
    return card


def reviews_text() -> str:
    stats = db.get_review_stats()
    reviews = db.get_reviews(limit=5)
    if not reviews:
        return texts.REVIEWS_EMPTY
    avg = stats["avg"] or 0
    lines = [
        "⭐ <b>Отзывы наших клиентов</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"Средняя оценка: <b>{avg:.1f}</b> из 5 · отзывов: <b>{stats['count']}</b>",
        "",
    ]
    for review in reviews:
        lines.append(review_card(review))
        lines.append("")
    if stats["count"] > len(reviews):
        lines.append(f"<i>Показаны последние {len(reviews)} из {stats['count']}.</i>")
    return "\n".join(lines).strip()


@router.callback_query(F.data == "menu:reviews")
async def cb_reviews(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.message.edit_text(reviews_text(), reply_markup=kb.reviews_kb())
    await cq.answer()


@router.callback_query(F.data == "review:add")
async def cb_review_add(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(ReviewFlow.rating)
    await cq.message.edit_text(
        "⭐ <b>Оставить отзыв</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        "Оцените нашу работу от 1 до 5 звёзд:",
        reply_markup=kb.review_rating_kb(),
    )
    await cq.answer()


@router.callback_query(F.data.startswith("review:rate:"))
async def cb_review_rate(cq: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != ReviewFlow.rating.state:
        await cq.answer("Сначала нажмите «Оставить отзыв»", show_alert=True)
        return
    try:
        rating = int(cq.data.split(":")[2])
    except (IndexError, ValueError):
        rating = 0
    if rating not in range(1, 6):
        await cq.answer("Оценка должна быть от 1 до 5", show_alert=True)
        return
    await state.update_data(rating=rating)
    await state.set_state(ReviewFlow.comment)
    await cq.message.edit_text(
        f"⭐ Оценка: <b>{rating} из 5</b>\n\n"
        "Теперь напишите комментарий: что понравилось, что можно улучшить?",
        reply_markup=kb.review_cancel_kb(),
    )
    await cq.answer()


@router.callback_query(F.data == "review:cancel")
async def cb_review_cancel(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.message.edit_text(reviews_text(), reply_markup=kb.reviews_kb())
    await cq.answer("Отменено")


@router.message(ReviewFlow.comment, F.text)
async def step_review_comment(message: Message, state: FSMContext) -> None:
    comment = (message.text or "").strip()
    if len(comment) < 2:
        await message.answer(
            "Комментарий слишком короткий. Напишите хотя бы пару слов об отзыве:",
            reply_markup=kb.review_cancel_kb(),
        )
        return
    if len(comment) > 1000:
        await message.answer(
            "Комментарий слишком длинный (максимум 1000 символов). Сократите его:",
            reply_markup=kb.review_cancel_kb(),
        )
        return
    data = await state.get_data()
    rating = int(data.get("rating") or 0)
    if rating not in range(1, 6):
        await state.clear()
        await message.answer(
            "Не удалось определить оценку. Начните заново из раздела «Отзывы».",
            reply_markup=kb.back_to_menu(),
        )
        return
    user = message.from_user
    review_id = db.add_review(user.id, user.username, user.full_name, rating, comment)
    await state.clear()
    track_event(user, "review_created", f"оценка {rating}/5")
    await message.answer(
        "🙏 <b>Спасибо за отзыв!</b>\n\n"
        f"Ваша оценка: {stars(rating)}\n"
        "Отзыв уже появился в разделе «Отзывы».",
        reply_markup=kb.reviews_kb(),
    )
    admin_id = get_admin_id()
    if admin_id:
        review = db.get_review(review_id)
        if review:
            admin_text = (
                f"⭐ <b>Новый отзыв #{review_id}</b>\n"
                "━━━━━━━━━━━━━━━━━━━━\n"
                f"👤 {review_author(review)} · id <code>{user.id}</code>\n\n"
                + review_card(review)
            )
            try:
                await message.bot.send_message(admin_id, admin_text)
            except Exception as e:  # noqa: BLE001
                log.warning("Не удалось уведомить администратора об отзыве: %s", e)


@router.callback_query(F.data == "menu:contact")
async def cb_contact(cq: CallbackQuery) -> None:
    await cq.message.edit_text(contact_text(), reply_markup=kb.back_to_menu())
    await cq.answer()


@router.callback_query(F.data == "menu:orders")
async def cb_orders(cq: CallbackQuery) -> None:
    orders = db.get_user_orders(cq.from_user.id, limit=5)
    if not orders:
        await cq.message.edit_text(
            "🧾 <b>Мои заказы</b>\n━━━━━━━━━━━━━━━━━━━━\n\nУ вас пока нет заказов.",
            reply_markup=kb.catalog_menu(),
        )
        await cq.answer()
        return
    await cq.message.edit_text(
        "🧾 <b>Мои заказы</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
        + "\n\n".join(texts.order_card(o) for o in orders),
        reply_markup=kb.back_to_menu(),
    )
    await cq.answer()


@router.callback_query(F.data.startswith("svc:"))
async def cb_service(cq: CallbackQuery) -> None:
    key = cq.data.split(":", 1)[1]
    if key not in texts.SERVICES:
        await cq.answer("Услуга не найдена", show_alert=True)
        return
    await cq.message.edit_text(
        texts.service_card(key), reply_markup=kb.service_card(key)
    )
    await cq.answer()


# ---------- оформление заказа ----------


async def ask_subject(message_or_cq, state: FSMContext) -> None:
    await state.set_state(OrderFlow.subject)
    data = await state.get_data()
    text = (
        f"📚 {step_label('subject', data.get('service_key'))}\n\n"
        "Напишите, по какому предмету нужна работа:" + texts.CANCEL_HINT
    )
    if isinstance(message_or_cq, CallbackQuery):
        await message_or_cq.message.edit_text(text, reply_markup=kb.cancel_only())
    else:
        await message_or_cq.answer(text, reply_markup=kb.cancel_only())


@router.callback_query(F.data.startswith("order:"))
async def cb_order_start(cq: CallbackQuery, state: FSMContext) -> None:
    key = cq.data.split(":", 1)[1]
    if key not in texts.SERVICES:
        await cq.answer("Услуга не найдена", show_alert=True)
        return
    await state.clear()
    await state.update_data(service_key=key)
    if key == "shpora":
        await ask_shpora_kind(cq, state)
    else:
        await ask_subject(cq, state)
    await cq.answer()


async def ask_shpora_kind(message_or_cq, state: FSMContext) -> None:
    await state.set_state(OrderFlow.shpora_kind)
    text = (
        f"📝 {step_label('kind', 'shpora')}\n\n"
        "Какие шпоры нужны?\n\n"
        "📝 <b>Небольшая</b> — для самостоятельной работы: базовые определения "
        "и короткие ответы. <b>от 5.00 BYN</b>\n\n"
        "📚 <b>Большая</b> — объёмная работа, например для подготовки к курсовой. "
        "<b>от 7.50 BYN</b>" + texts.CANCEL_HINT
    )
    if isinstance(message_or_cq, CallbackQuery):
        await message_or_cq.message.edit_text(text, reply_markup=kb.shpora_kind_kb())
    else:
        await message_or_cq.answer(text, reply_markup=kb.shpora_kind_kb())


@router.callback_query(F.data.startswith("kind:"))
async def cb_shpora_kind(cq: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != OrderFlow.shpora_kind.state:
        await cq.answer()
        return
    kind = cq.data.split(":", 1)[1]
    if kind not in ("small", "big"):
        await cq.answer()
        return
    await state.update_data(shpora_kind=kind)
    await ask_subject(cq, state)
    await cq.answer()


@router.callback_query(F.data == "restart")
async def cb_restart(cq: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    key = data.get("service_key")
    if not key:
        await cq.answer("Начните заказ из каталога", show_alert=True)
        return
    kind = data.get("shpora_kind") if key == "shpora" else None
    await state.clear()
    await state.update_data(service_key=key)
    if key == "shpora" and not kind:
        await ask_shpora_kind(cq, state)
    else:
        if kind:
            await state.update_data(shpora_kind=kind)
        await ask_subject(cq, state)
    await cq.answer()


@router.callback_query(F.data == "cancel")
async def cb_cancel(cq: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cq.message.edit_text(
        "❌ Оформление отменено.\n\n" + texts.WELCOME, reply_markup=kb.main_menu()
    )
    await cq.answer()


async def ask_contact(message_or_cq, state: FSMContext) -> None:
    await state.set_state(OrderFlow.contact)
    data = await state.get_data()
    text = (
        f"📞 {step_label('contact', data.get('service_key'))}\n\n"
        "Оставьте контакт для связи: @username в Telegram или номер телефона.\n"
        "Например: «@ivan_petrov» или «+375 (29) 123-45-67».\n"
        "<i>Контакт увидит только менеджер.</i>" + texts.CANCEL_HINT
    )
    if isinstance(message_or_cq, CallbackQuery):
        await message_or_cq.message.edit_text(text, reply_markup=kb.cancel_only())
    else:
        await message_or_cq.answer(text, reply_markup=kb.cancel_only())


async def ask_details(message_or_cq, state: FSMContext) -> None:
    await state.set_state(OrderFlow.details)
    data = await state.get_data()
    text = (
        f"📝 {step_label('details', data.get('service_key'))}\n\n"
        "Добавьте пожелания: оформление, методичка, примеры, особые требования. "
        "Можно прикрепить файлы и документы (методичку, примеры, фото) — "
        "просто отправьте их сюда. Если нечего добавить — нажмите «Пропустить / Готово»."
    )
    if isinstance(message_or_cq, CallbackQuery):
        await message_or_cq.message.edit_text(text, reply_markup=kb.details_kb())
    else:
        await message_or_cq.answer(text, reply_markup=kb.details_kb())


@router.message(OrderFlow.subject)
async def step_subject(message: Message, state: FSMContext) -> None:
    ok, value, error = validators.validate_subject(message.text)
    if not ok:
        await message.answer(
            f"⚠️ {error}\nНапример: «Математический анализ»." + texts.CANCEL_HINT,
            reply_markup=kb.cancel_only(),
        )
        return
    await state.update_data(subject=value)
    await state.set_state(OrderFlow.topic)
    data = await state.get_data()
    await message.answer(
        f"💡 {step_label('topic', data.get('service_key'))}\n\n"
        "Напишите тему или название работы:" + texts.CANCEL_HINT,
        reply_markup=kb.cancel_only(),
    )


@router.message(OrderFlow.topic)
async def step_topic(message: Message, state: FSMContext) -> None:
    ok, value, error = validators.validate_topic(message.text)
    if not ok:
        await message.answer(
            f"⚠️ {error}\nНапример: «Экономика предприятия в современных условиях»."
            + texts.CANCEL_HINT,
            reply_markup=kb.cancel_only(),
        )
        return
    data = await state.get_data()
    service = texts.SERVICES[data["service_key"]]
    await state.update_data(topic=value)
    await state.set_state(OrderFlow.volume)
    await message.answer(
        f"📐 {step_label('volume', data.get('service_key'))}\n\n{service['volume_hint']}"
        + texts.CANCEL_HINT,
        reply_markup=kb.cancel_only(),
    )


VOLUME_LIMITS = {
    ("shpora", "small"): (15, "Для небольших шпор (самостоятельная работа) максимум 15 вопросов. Для большего объёма выберите вид «Большая»."),
    ("shpora", "big"): (100, "Для больших шпор максимум 100 вопросов."),
    ("presentation", None): (60, "Для презентации максимум 60 слайдов."),
    ("report", None): (50, "Для доклада максимум 50 страниц."),
    ("other", None): (100, "Максимум 100 единиц объёма."),
}


@router.message(OrderFlow.volume)
async def step_volume(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    key = data.get("service_key")
    kind = data.get("shpora_kind") if key == "shpora" else None
    max_value, limit_hint = VOLUME_LIMITS.get((key, kind)) or VOLUME_LIMITS.get((key, None)) or (100, "")
    ok, value, error = validators.validate_volume(
        message.text, max_value=max_value, limit_hint=limit_hint
    )
    if not ok:
        await message.answer(
            f"⚠️ {error}\nНапример: «20 вопросов» или «12 слайдов»." + texts.CANCEL_HINT,
            reply_markup=kb.cancel_only(),
        )
        return
    await state.update_data(volume=value)
    await state.set_state(OrderFlow.deadline)
    data = await state.get_data()
    await message.answer(
        f"⏰ {step_label('deadline', data.get('service_key'))}\n\nК какому сроку нужна работа? "
        "Например: «до пятницы» или «20.05»." + texts.CANCEL_HINT,
        reply_markup=kb.cancel_only(),
    )


@router.message(OrderFlow.deadline)
async def step_deadline(message: Message, state: FSMContext) -> None:
    ok, value, error = validators.validate_deadline(message.text)
    if not ok:
        await message.answer(
            f"⚠️ {error}\nНапример: «до пятницы» или «20.05»." + texts.CANCEL_HINT,
            reply_markup=kb.cancel_only(),
        )
        return
    await state.update_data(deadline=value)
    data = await state.get_data()
    if data.get("service_key") == "shpora":
        await state.set_state(OrderFlow.cutout)
        await message.answer(
            f"✂️ {step_label('cutout', 'shpora')}\n\n"
            "Нужно ли вырезать шпоры (нарезать на маленькие шпаргалки для печати)?\n"
            "Это допуслуга — <b>+5.00 BYN</b>." + texts.CANCEL_HINT,
            reply_markup=kb.cutout_kb(),
        )
        return
    await ask_contact(message, state)


@router.message(OrderFlow.contact)
async def step_contact(message: Message, state: FSMContext) -> None:
    ok, value, error = validators.validate_contact(message.text)
    if not ok:
        await message.answer(
            f"⚠️ {error}" + texts.CANCEL_HINT,
            reply_markup=kb.cancel_only(),
        )
        return
    await state.update_data(contact=value)
    await ask_details(message, state)


@router.callback_query(F.data.startswith("cutout:"))
async def cb_cutout(cq: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != OrderFlow.cutout.state:
        await cq.answer()
        return
    choice = cq.data.split(":", 1)[1]
    if choice not in ("yes", "no"):
        await cq.answer()
        return
    await state.update_data(cutout=(choice == "yes"))
    await ask_contact(cq, state)
    await cq.answer("Добавлено: вырезать шпоры ✂️" if choice == "yes" else "Без вырезания")


async def show_confirm(target, state: FSMContext, details: str | None) -> None:
    data = await state.get_data()
    cutout = bool(data.get("cutout"))
    shpora_kind = data.get("shpora_kind") if data["service_key"] == "shpora" else None
    price = pricing.calculate_price(
        data["service_key"], data["volume"], data["deadline"],
        cutout=cutout, shpora_kind=shpora_kind,
    )
    order = {
        "id": "—",
        "service": data["service_key"],
        "shpora_kind": shpora_kind,
        "subject": esc(data["subject"]),
        "topic": esc(data["topic"]),
        "volume": esc(data["volume"]),
        "deadline": esc(data["deadline"]),
        "details": esc(details) if details else None,
        "contact": esc(data.get("contact") or ""),
        "price": price,
        "cutout": cutout,
        "files": data.get("files") or [],
        "status": "new",
    }
    price_note = (
        "Цена рассчитана по объёму и сроку. Итоговую сумму подтвердит менеджер."
        if price is not None
        else "Стоимость обсудим с менеджером после получения заявки."
    )
    summary = (
        "🧾 <b>Проверьте заказ</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
        + texts.order_card(order).replace("🧾 <b>Заказ #—</b>  ·  🆕 Новый\n━━━━━━━━━━━━━━━━━━━━\n", "")
        + f"\n📞 Контакт (видит только менеджер): <b>{esc(data.get('contact') or '')}</b>"
        + f"\n\n{price_note}\n\n"
        "Всё верно?"
    )
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(summary, reply_markup=kb.confirm_kb())
    else:
        await target.answer(summary, reply_markup=kb.confirm_kb())


@router.message(OrderFlow.details, F.text)
async def step_details(message: Message, state: FSMContext) -> None:
    ok, value, error = validators.validate_details(message.text)
    if not ok:
        await message.answer(
            f"⚠️ {error}",
            reply_markup=kb.details_kb(),
        )
        return
    await state.update_data(details=value or None)
    await state.set_state(OrderFlow.confirm)
    await show_confirm(message, state, value or None)


@router.message(OrderFlow.details, F.document | F.photo)
async def step_attach(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    files = list(data.get("files") or [])
    if len(files) >= 10:
        await message.answer(
            "⚠️ Можно прикрепить не больше 10 файлов. Нажмите «Пропустить / Готово».",
            reply_markup=kb.details_kb(),
        )
        return
    if message.document:
        file = {
            "file_id": message.document.file_id,
            "name": message.document.file_name or "документ",
            "kind": "document",
        }
    else:
        file = {"file_id": message.photo[-1].file_id, "name": "фото", "kind": "photo"}
    files.append(file)
    await state.update_data(files=files)
    await message.answer(
        f"📎 Файл прикреплён ({len(files)} из 10). Пришлите ещё файл или напишите "
        "пожелания, затем нажмите «Пропустить / Готово».",
        reply_markup=kb.details_kb(),
    )


@router.callback_query(F.data == "skip_details")
async def cb_skip_details(cq: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != OrderFlow.details.state:
        await cq.answer()
        return
    await state.update_data(details=None)
    await state.set_state(OrderFlow.confirm)
    await show_confirm(cq, state, None)
    await cq.answer()


@router.callback_query(F.data == "confirm")
async def cb_confirm(cq: CallbackQuery, state: FSMContext) -> None:
    if await state.get_state() != OrderFlow.confirm.state:
        await cq.answer("Заказ уже обработан", show_alert=True)
        return
    data = await state.get_data()
    service_key = data.get("service_key")
    required = ("subject", "topic", "volume", "deadline", "contact")
    if service_key not in texts.SERVICES or any(not data.get(k) for k in required):
        await state.clear()
        await cq.message.edit_text(
            "⚠️ Данные заказа потерялись. Пожалуйста, оформите заказ заново.\n\n"
            + texts.WELCOME,
            reply_markup=kb.main_menu(),
        )
        await cq.answer()
        return
    user = cq.from_user
    cutout = bool(data.get("cutout"))
    files = list(data.get("files") or [])
    shpora_kind = data.get("shpora_kind") if service_key == "shpora" else None
    price = pricing.calculate_price(
        service_key, data["volume"], data["deadline"],
        cutout=cutout, shpora_kind=shpora_kind,
    )
    try:
        order_id = db.create_order(
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            service=service_key,
            subject=data["subject"],
            topic=data["topic"],
            volume=data["volume"],
            deadline=data["deadline"],
            details=data.get("details"),
            contact=data.get("contact"),
            price=price,
            cutout=cutout,
            files=files,
            shpora_kind=shpora_kind,
        )
    except Exception:  # noqa: BLE001
        log.exception("Не удалось сохранить заказ")
        await cq.answer("Не получилось сохранить заказ, попробуйте ещё раз", show_alert=True)
        await cq.message.edit_text(
            "⚠️ Не удалось сохранить заказ. Попробуйте подтвердить ещё раз или начните заново.",
            reply_markup=kb.confirm_kb(),
        )
        return
    await state.clear()
    track_event(
        user,
        "order_created",
        f"#{order_id} {texts.SERVICES.get(service_key, {}).get('title', service_key)}",
    )
    order = db.get_order(order_id)
    await cq.message.edit_text(
        "🎉 <b>Заказ оформлен!</b>\n━━━━━━━━━━━━━━━━━━━━\n\n"
        f"Номер заказа: <b>#{order_id}</b>\n"
        "Менеджер получил заявку и скоро напишет вам, чтобы уточнить детали и цену.\n\n"
        + texts.order_card(order),
        reply_markup=kb.after_order_kb(),
    )
    await cq.answer("Заказ оформлен ✅")

    admin_id = get_admin_id()
    if admin_id:
        admin_text = (
            f"🆕 <b>Новый заказ #{order_id}</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"👤 {esc(user.full_name)}"
            + (f" (@{user.username})" if user.username else "")
            + f" · id <code>{user.id}</code>\n\n"
            + texts.order_card(order, show_contact=True)
        )
        try:
            await cq.bot.send_message(
                admin_id, admin_text, reply_markup=kb.admin_order_kb(order_id)
            )
            for f in files:
                try:
                    if f.get("kind") == "photo":
                        await cq.bot.send_photo(
                            admin_id, f["file_id"], caption=f"📎 Фото к заказу #{order_id}"
                        )
                    else:
                        await cq.bot.send_document(
                            admin_id,
                            f["file_id"],
                            caption=f"📎 Файл к заказу #{order_id}",
                        )
                except Exception as e:  # noqa: BLE001
                    log.warning("Не удалось переслать файл админу: %s", e)
        except Exception as e:  # noqa: BLE001
            log.warning("Не удалось уведомить админа: %s", e)


# ---------- админ: смена статуса ----------


@router.callback_query(F.data.startswith("adm:status:"))
async def cb_admin_status(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    parts = cq.data.split(":")
    if len(parts) != 4:
        await cq.answer()
        return
    _, _, order_id_raw, status = parts
    if status not in STATUS_LABELS:
        await cq.answer("Неизвестный статус", show_alert=True)
        return
    order = db.get_order(int(order_id_raw))
    if not order:
        await cq.answer("Заказ не найден", show_alert=True)
        return
    db.set_status(order["id"], status)
    order["status"] = status
    new_text = (
        f"<b>Заказ #{order['id']}</b> · {STATUS_LABELS[status]}\n"
        "━━━━━━━━━━━━━━━━━━━━\n\n"
        + texts.order_card(order, show_contact=True)
    )
    await cq.message.edit_text(new_text, reply_markup=kb.admin_order_kb(order["id"]))
    await cq.answer(f"Статус: {STATUS_LABELS[status]}")

    user_text = (
        f"🔔 <b>Статус заказа #{order['id']} обновлён</b>\n\n"
        f"Новый статус: {STATUS_LABELS[status]}"
    )
    if status == "done":
        user_text += "\n\nРабота готова 🎉 Менеджер свяжется с вами по оплате и выдаче."
    try:
        await cq.bot.send_message(order["user_id"], user_text)
    except Exception as e:  # noqa: BLE001
        log.warning("Не удалось уведомить клиента: %s", e)


# ---------- админ: статистика пользователей ----------


@router.callback_query(F.data == "adm:panel")
async def cb_admin_panel(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    await cq.message.edit_text(admin_panel_text(), reply_markup=kb.admin_panel_kb())
    await cq.answer()


@router.callback_query(F.data == "adm:users")
async def cb_admin_users(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    users = db.get_users(limit=30)
    activity = db.get_activity_stats()
    lines = [
        "👥 <b>Пользователи бота</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        f"Всего: <b>{activity['users']}</b> · новых сегодня: {activity['new_today']}",
        f"Активных сегодня: {activity['active_today']} · за 7 дней: {activity['active_week']}",
        "",
    ]
    if not users:
        lines.append("Пока никто не пользовался ботом.")
    else:
        for i, u in enumerate(users, 1):
            lines.append(
                f"{i}. {user_label(u)} · <code>{u['user_id']}</code>\n"
                f"   заходов: {u['visits']}, действий: {u['actions']}, заказов: {u['orders']}\n"
                f"   был(а): {u['last_seen']}"
            )
        lines.append("")
        lines.append("Нажмите на пользователя, чтобы увидеть его действия.")
    await cq.message.edit_text(
        "\n".join(lines),
        reply_markup=kb.admin_users_kb(users) if users else kb.admin_back_kb(),
    )
    await cq.answer()


@router.callback_query(F.data.startswith("adm:user:"))
async def cb_admin_user(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    try:
        user_id = int(cq.data.split(":")[2])
    except (IndexError, ValueError):
        await cq.answer("Неверный пользователь", show_alert=True)
        return
    user = db.get_user(user_id)
    if not user:
        await cq.answer("Пользователь не найден", show_alert=True)
        return
    await cq.message.edit_text(user_card_text(user), reply_markup=kb.admin_back_kb())
    await cq.answer()


@router.callback_query(F.data == "adm:log")
async def cb_admin_log(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    events = db.get_recent_events(limit=30)
    lines = ["📜 <b>Журнал действий</b>", "━━━━━━━━━━━━━━━━━━━━", ""]
    if not events:
        lines.append("Событий пока нет.")
    else:
        for e in events:
            lines.append(event_text(e))
    text = "\n".join(lines)
    await cq.message.edit_text(text[:4000], reply_markup=kb.admin_back_kb())
    await cq.answer()


def admin_reviews_text(reviews: list[dict]) -> str:
    stats = db.get_review_stats()
    lines = ["⭐ <b>Отзывы</b>", "━━━━━━━━━━━━━━━━━━━━"]
    if not reviews:
        lines.append("")
        lines.append("Отзывов пока нет.")
    else:
        lines.append(
            f"Всего: <b>{stats['count']}</b> · средняя оценка: <b>{(stats['avg'] or 0):.1f}</b>"
        )
        lines.append("")
        for review in reviews:
            lines.append(f"<b>#{review['id']}</b> · {review_card(review)}")
            lines.append("")
        if stats["count"] > len(reviews):
            lines.append(
                f"<i>Показаны последние {len(reviews)} из {stats['count']}.</i>"
            )
    return "\n".join(lines).strip()[:4000]


async def show_admin_reviews(cq: CallbackQuery, notice: str | None = None) -> None:
    reviews = db.get_reviews(limit=10)
    await cq.message.edit_text(
        admin_reviews_text(reviews),
        reply_markup=kb.admin_reviews_kb(reviews) if reviews else kb.admin_back_kb(),
    )
    await cq.answer(notice or "")


@router.callback_query(F.data == "adm:reviews")
async def cb_admin_reviews(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    await show_admin_reviews(cq)


@router.callback_query(F.data.startswith("adm:review_del:"))
async def cb_admin_review_del(cq: CallbackQuery) -> None:
    if not is_admin(cq.from_user.id):
        await cq.answer("⛔ Нет доступа", show_alert=True)
        return
    try:
        review_id = int(cq.data.split(":")[2])
    except (IndexError, ValueError):
        await cq.answer("Неверный отзыв", show_alert=True)
        return
    deleted = db.delete_review(review_id)
    await show_admin_reviews(cq, "Отзыв удалён" if deleted else "Отзыв уже удалён")


# ---------- свободный текст и нестандартный ввод ----------


@router.message(F.text)
async def fallback(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if text.startswith("/"):
        await message.answer(
            "🤔 Неизвестная команда.\n\nДоступные: /start — меню, /help — как это работает, "
            "/cancel — отменить оформление.",
            reply_markup=kb.main_menu(),
        )
        return
    if await state.get_state():
        await message.answer(
            "⚠️ Пожалуйста, ответьте на вопрос выше или нажмите «Отмена».",
            reply_markup=kb.cancel_only(),
        )
        return
    await message.answer(
        "Я вас понял 🙂 Чтобы оформить заказ, выберите услугу в меню.\n\n" + texts.WELCOME,
        reply_markup=kb.main_menu(),
    )


@router.message()
async def fallback_non_text(message: Message, state: FSMContext) -> None:
    if await state.get_state():
        await message.answer(
            "⚠️ Сейчас пришлите ответ текстом. Файлы и документы можно прикрепить "
            "на шаге «Пожелания» (последний шаг заказа).",
            reply_markup=kb.cancel_only(),
        )
        return
    await message.answer(
        "Я понимаю только текст 🙂 Выберите действие в меню командой /start.",
        reply_markup=kb.main_menu(),
    )


@router.callback_query()
async def fallback_callback(cq: CallbackQuery) -> None:
    await cq.answer("Эта кнопка устарела. Откройте меню командой /start", show_alert=True)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    return dp


async def main() -> None:
    if not config.BOT_TOKEN:
        raise SystemExit(
            "Не задан BOT_TOKEN. Откройте файл .env и вставьте токен от @BotFather."
        )
    db.init_db()
    bot = Bot(
        token=config.BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    me = await bot.get_me()
    log.info("Бот запущен: @%s", me.username)
    admin_id = get_admin_id()
    if admin_id:
        try:
            await bot.send_message(
                admin_id,
                "⏳ <b>Бот запущен.</b>\n"
                "Подождите пару секунд, пока он прогреется, — затем можно писать.",
            )
        except Exception:  # noqa: BLE001
            log.warning("Не удалось отправить уведомление о запуске", exc_info=True)
    dp = build_dispatcher()
    if config.WEBHOOK_URL:
        await run_webhook(bot, dp)
        return
    if os.getenv("LOCAL_POLLING", "") != "1":
        log.info(
            "Вебхук не настроен: бот работает в облаке. Локальный запуск ничего "
            "не меняет. Для отладки на этом компьютере временно задайте "
            "LOCAL_POLLING=1 (это отключит облачного бота, пока он запущен)."
        )
        await bot.session.close()
        return
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


async def run_webhook(bot: Bot, dp: Dispatcher) -> None:
    secret = config.WEBHOOK_SECRET

    async def health(request: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def handle_update(request: web.Request) -> web.Response:
        if secret and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != secret:
            return web.Response(status=403)
        try:
            update = Update.model_validate(await request.json(), context={"bot": bot})
        except Exception:  # noqa: BLE001
            log.exception("Некорректный webhook-запрос")
            return web.Response(status=400)
        try:
            await dp.feed_update(bot, update)
        except Exception:  # noqa: BLE001
            log.exception("Ошибка обработки webhook-обновления")
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_post("/webhook", handle_update)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", config.PORT)
    await site.start()
    if not config.SKIP_SET_WEBHOOK:
        await bot.set_webhook(
            config.WEBHOOK_URL,
            secret_token=secret,
            drop_pending_updates=False,
        )
    log.info("Webhook-сервер запущен на порту %s, URL: %s", config.PORT, config.WEBHOOK_URL)
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("Бот остановлен.")
