
import os
import sqlite3
import asyncio

from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB = "subscribers.db"

keyboard = [
    ["Наши услуги", "Оставить заявку"],
    ["Акции и предложения", "Связаться с нами"],
    ["Получать акции", "Отписаться от акций"],
]

menu = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

admin_keyboard = ReplyKeyboardMarkup(
    [
        ["Количество подписчиков", "Рассылка клиентам"],
        ["Отмена"],
    ],
    resize_keyboard=True,
)


def init_db():
    with sqlite3.connect(DB) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subscribers (
                user_id INTEGER PRIMARY KEY
            )
        """)


def get_subscribers():
    with sqlite3.connect(DB) as conn:
        return [
            row[0] for row in
            conn.execute("SELECT user_id FROM subscribers").fetchall()
        ]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Здравствуйте! Это официальный бот компании «Дыши Комфортно».\n\n"
        "Проектируем, поставляем и монтируем системы вентиляции "
        "и кондиционирования.\n\n"
        "Выберите нужный раздел:",
        reply_markup=menu,
    )


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    context.user_data["broadcast_mode"] = False

    await update.message.reply_text(
        "Панель администратора:",
        reply_markup=admin_keyboard,
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        context.user_data["broadcast_mode"] = False
        await update.message.reply_text(
            "Действие отменено.",
            reply_markup=admin_keyboard,
        )


async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    contact = update.message.contact
    user = update.effective_user

    if ADMIN_ID:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "Новая заявка из Telegram-бота:\n"
                f"Имя: {user.full_name}\n"
                f"Телефон: {contact.phone_number}\n"
                f"Telegram ID: {user.id}"
            ),
        )

    await update.message.reply_text(
        "Спасибо! Номер передан менеджеру. Мы свяжемся с вами.",
        reply_markup=menu,
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.message
    text = message.text or ""

    # Панель администратора
    if user.id == ADMIN_ID:

        if text == "Количество подписчиков":
            count = len(get_subscribers())
            await message.reply_text(
                f"Подписчиков на рассылку: {count}",
                reply_markup=admin_keyboard,
            )
            return

        if text == "Рассылка клиентам":
            context.user_data["broadcast_mode"] = True
            await message.reply_text(
                "Отправь сюда текст или фотографию с подписью.\n"
                "Я разошлю сообщение всем подписчикам.\n\n"
                "Для отмены нажми «Отмена»."
            )
            return

        if text == "Отмена":
            context.user_data["broadcast_mode"] = False
            await message.reply_text(
                "Отменено.",
                reply_markup=admin_keyboard,
            )
            return

        if context.user_data.get("broadcast_mode"):
            subscribers = get_subscribers()
            sent = 0
            failed = 0

            for chat_id in subscribers:
                try:
                    await context.bot.copy_message(
                        chat_id=chat_id,
                        from_chat_id=message.chat_id,
                        message_id=message.message_id,
                    )
                    sent += 1
                    await asyncio.sleep(0.05)
                except TelegramError:
                    failed += 1

            context.user_data["broadcast_mode"] = False

            await message.reply_text(
                f"Рассылка завершена.\n"
                f"Отправлено: {sent}\n"
                f"Ошибок: {failed}",
                reply_markup=admin_keyboard,
            )
            return

    # Подписка и отписка
    if text == "Получать акции":
        with sqlite3.connect(DB) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO subscribers (user_id) VALUES (?)",
                (user.id,),
            )
        await message.reply_text(
            "Вы подписались на акции и предложения компании.",
            reply_markup=menu,
        )
        return

    if text == "Отписаться от акций":
        with sqlite3.connect(DB) as conn:
            conn.execute(
                "DELETE FROM subscribers WHERE user_id = ?",
                (user.id,),
            )
        await message.reply_text(
            "Вы отписались от рекламных сообщений.",
            reply_markup=menu,
        )
        return

    # Основное меню
    if text == "Наши услуги":
        await message.reply_text(
            "Наши услуги:\n"
            "• Кондиционирование квартир и домов\n"
            "• Вентиляция и приточно-вытяжные установки\n"
            "• Проектирование систем\n"
            "• Поставка оборудования\n"
            "• Монтаж и обслуживание\n\n"
            "Чтобы обсудить ваш объект, нажмите «Оставить заявку»."
        )

    elif text == "Оставить заявку":
        contact_keyboard = ReplyKeyboardMarkup(
            [
                [KeyboardButton(
                    "Отправить мой номер телефона",
                    request_contact=True,
                )],
                ["Назад в меню"],
            ],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
        await message.reply_text(
            "Чтобы менеджер мог связаться с вами, отправьте номер телефона "
            "кнопкой ниже. Он будет передан менеджеру компании.",
            reply_markup=contact_keyboard,
        )

    elif text == "Акции и предложения":
        await message.reply_text(
            "Актуальные акции и специальные предложения компании "
            "пока уточняются. Подпишитесь на акции, чтобы получать новости."
        )

    elif text == "Связаться с нами":
        await message.reply_text(
            "Напишите ваш вопрос или оставьте заявку — менеджер свяжется с вами."
        )

    elif text == "Назад в меню":
        await message.reply_text("Главное меню:", reply_markup=menu)

    else:
        if ADMIN_ID:
            if message.photo:
                await context.bot.copy_message(
                    chat_id=ADMIN_ID,
                    from_chat_id=message.chat_id,
                    message_id=message.message_id,
                )

            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    "Новое сообщение от клиента:\n"
                    f"Имя: {user.full_name}\n"
                    f"Username: @{user.username or 'не указан'}\n"
                    f"ID: {user.id}\n"
                    f"Сообщение: {text or 'Вложение'}"
                ),
            )

        await message.reply_text(
            "Спасибо! Ваше сообщение принято. Менеджер свяжется с вами."
        )


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(
        MessageHandler(
            (filters.TEXT | filters.PHOTO) & ~filters.COMMAND,
            handle_message,
        )
    )

    print("Бот запущен")
    app.run_polling()


if __name__ == "__main__":
    main()
