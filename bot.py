import os
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))

keyboard = [
    ["Наши услуги", "Оставить заявку"],
    ["Акции и предложения", "Связаться с нами"],
]

menu = ReplyKeyboardMarkup(
    keyboard,
    resize_keyboard=True
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Здравствуйте! Это официальный бот компании «Дыши Комфортно».\n\n"
        "Проектируем, поставляем и монтируем системы вентиляции "
        "и кондиционирования.\n\n"
        "Выберите нужный раздел:",
        reply_markup=menu,
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text or ""

    if text == "Наши услуги":
        await update.message.reply_text(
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
            [[KeyboardButton("Отправить мой номер телефона", request_contact=True)],
             ["Назад в меню"]],
            resize_keyboard=True,
            one_time_keyboard=True,
        )
        await update.message.reply_text(
            "Чтобы менеджер мог связаться с вами, отправьте номер телефона "
            "кнопкой ниже. Он будет передан менеджеру компании.",
            reply_markup=contact_keyboard,
        )

    elif text == "Акции и предложения":
        await update.message.reply_text(
            "Актуальные акции и специальные предложения компании "
            "пока уточняются. Оставьте заявку, и менеджер расскажет подробнее."
        )

    elif text == "Связаться с нами":
        await update.message.reply_text(
            "Напишите ваш вопрос или оставьте заявку — менеджер свяжется с вами."
        )

    elif text == "Назад в меню":
        await update.message.reply_text("Главное меню:", reply_markup=menu)

    else:
        user = update.effective_user
        if ADMIN_ID:
            await context.bot.send_message(
                chat_id=ADMIN_ID,
                text=(
                    "Новое сообщение от клиента:\n"
                    f"Имя: {user.full_name}\n"
                    f"Username: @{user.username or 'не указан'}\n"
                    f"ID: {user.id}\n"
                    f"Сообщение: {text}"
                ),
            )
        await update.message.reply_text(
            "Спасибо! Ваше сообщение принято. Менеджер свяжется с вами."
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


def main():
    if not TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.CONTACT, handle_contact))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("Бот запущен")
    app.run_polling()


if __name__ == "__main__":
    main()
