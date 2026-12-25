from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

import texts


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📚 Каталог услуг", callback_data="menu:catalog")],
            [InlineKeyboardButton(text="💰 Цены и сроки", callback_data="menu:prices")],
            [
                InlineKeyboardButton(text="🧾 Мои заказы", callback_data="menu:orders"),
                InlineKeyboardButton(text="⭐ Отзывы", callback_data="menu:reviews"),
            ],
            [
                InlineKeyboardButton(text="❓ Как это работает", callback_data="menu:how"),
                InlineKeyboardButton(text="💬 Связаться", callback_data="menu:contact"),
            ],
        ]
    )


def catalog_menu() -> InlineKeyboardMarkup:
    rows = []
    for key, s in texts.SERVICES.items():
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{s['emoji']} {s['title']} · {s['price']}",
                    callback_data=f"svc:{key}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:main")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def service_card(key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🛒 Заказать", callback_data=f"order:{key}"
                )
            ],
            [
                InlineKeyboardButton(text="⬅️ К услугам", callback_data="menu:catalog"),
                InlineKeyboardButton(text="🏠 Меню", callback_data="menu:main"),
            ],
        ]
    )


def cancel_only() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")]]
    )


def shpora_kind_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📝 Небольшая — от 5.00 BYN", callback_data="kind:small"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📚 Большая — от 7.50 BYN", callback_data="kind:big"
                )
            ],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")],
        ]
    )


def cutout_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✂️ Да, вырезать (+5.00 BYN)", callback_data="cutout:yes"
                )
            ],
            [
                InlineKeyboardButton(
                    text="📄 Нет, не нужно", callback_data="cutout:no"
                )
            ],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")],
        ]
    )


def details_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить / Готово", callback_data="skip_details")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")],
        ]
    )


def confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Подтвердить заказ", callback_data="confirm")],
            [
                InlineKeyboardButton(text="🔄 Заполнить заново", callback_data="restart"),
                InlineKeyboardButton(text="❌ Отмена", callback_data="cancel"),
            ],
        ]
    )


def after_order_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🧾 Мои заказы", callback_data="menu:orders")],
            [InlineKeyboardButton(text="📚 Новый заказ", callback_data="menu:catalog")],
            [InlineKeyboardButton(text="🏠 В меню", callback_data="menu:main")],
        ]
    )


def back_to_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🏠 В меню", callback_data="menu:main")]]
    )


def reviews_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✍️ Оставить отзыв", callback_data="review:add")],
            [InlineKeyboardButton(text="🏠 В меню", callback_data="menu:main")],
        ]
    )


def review_rating_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f"{n} ⭐", callback_data=f"review:rate:{n}")
                for n in range(1, 6)
            ],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="review:cancel")],
        ]
    )


def review_cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="review:cancel")]]
    )


def admin_panel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👥 Пользователи", callback_data="adm:users")],
            [InlineKeyboardButton(text="⭐ Отзывы", callback_data="adm:reviews")],
            [InlineKeyboardButton(text="📜 Журнал действий", callback_data="adm:log")],
        ]
    )


def admin_reviews_kb(reviews: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"🗑 Удалить #{r['id']}",
                callback_data=f"adm:review_del:{r['id']}",
            )
        ]
        for r in reviews
    ]
    rows.append(
        [InlineKeyboardButton(text="⬅️ В панель администратора", callback_data="adm:panel")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_back_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ В панель администратора", callback_data="adm:panel")]
        ]
    )


def admin_users_kb(users: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"👤 {u['full_name'] or u['user_id']}"
                + (f" (@{u['username']})" if u["username"] else ""),
                callback_data=f"adm:user:{u['user_id']}",
            )
        ]
        for u in users
    ]
    rows.append(
        [InlineKeyboardButton(text="⬅️ В панель администратора", callback_data="adm:panel")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_order_kb(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🛠 В работу", callback_data=f"adm:status:{order_id}:in_progress"
                ),
                InlineKeyboardButton(
                    text="✅ Готов", callback_data=f"adm:status:{order_id}:done"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="❌ Отклонить", callback_data=f"adm:status:{order_id}:rejected"
                )
            ],
        ]
    )
