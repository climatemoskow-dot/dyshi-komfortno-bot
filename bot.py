
import os
import re
import sqlite3
import asyncio
from io import BytesIO

from openpyxl import load_workbook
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
        ["Количество подписчиков", "Количество клиентов"],
        ["Совпадения с Telegram"],
        ["Загрузить базу Excel", "Рассылка клиентам"],
        ["Отмена"],
    ],
    resize_keyboard=True,
)


def db():
    return sqlite3.connect(DB)


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS subscribers (
                user_id INTEGER PRIMARY KEY
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT,
                phone TEXT UNIQUE,
                email TEXT,
                telegram_id INTEGER
            )
        """)


def normalize_phone(value):
    if not value:
        return ""

    if isinstance(value, float) and value.is_integer():
        value = int(value)

    digits = re.sub(r"\D", "", str(value))

    if len(digits) == 10:
        digits = "7" + digits
    elif len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]

    return digits


def get_subscribers():
    with db() as conn:
        return [
            row[0] for row in
            conn.execute("SELECT user_id FROM subscribers").fetchall()
        ]


def get_client_count():
    with db() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM clients"
        ).fetchone()[0]


def get_matched_client_count():
    with db() as conn:
        return conn.execute(
            "SELECT COUNT(*) FROM clients WHERE telegram_id IS NOT NULL"
        ).fetchone()[0]


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Здравствуйте! Это официальный бот компании «Дыши Комфортно».\n\n"
        "Проектируем, поставляем и монтируем системы вентиляции "
        "и кондиционирования.\n\nВыберите нужный раздел:",
        reply_markup=menu,
    )


async def admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    context.user_data.clear()
    await update.message.reply_text(
        "Панель администратора:",
        reply_markup=admin_keyboard,
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id == ADMIN_ID:
        context.user_data.clear()
        await update.message.reply_text(
            "Действие отменено.",
            reply_markup=admin_keyboard,
        )


async def handle_contact(update: Update, context: ContextTypes.DEFAULT_TYPE):
    contact = update.message.contact
    user = update.effective_user

    if contact.user_id and contact.user_id != user.id:
        await update.message.reply_text(
            "Пожалуйста, отправьте именно свой номер телефона."
        )
        return

    phone = normalize_phone(contact.phone_number)

    if not phone:
        await update.message.reply_text(
            "Не удалось распознать номер телефона. Попробуйте ещё раз."
        )
        return

    with db() as conn:
        conn.execute("""
            INSERT INTO clients (name, phone, telegram_id)
            VALUES (?, ?, ?)
            ON CONFLICT(phone) DO UPDATE SET
                telegram_id = excluded.telegram_id
        """, (user.full_name, phone, user.id))

    if ADMIN_ID:
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                "Клиент поделился контактом:\n"
                f"Имя: {user.full_name}\n"
                f"Телефон: {contact.phone_number}\n"
                f"Telegram ID: {user.id}"
            ),
        )

    await update.message.reply_text(
        "Спасибо! Контакт сохранён. Менеджер сможет связаться с вами.",
        reply_markup=menu,
    )


async def import_excel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.message

    if user.id != ADMIN_ID:
        return

    if not context.user_data.get("awaiting_excel"):
        return

    document = message.document

    if not document or not document.file_name.lower().endswith(".xlsx"):
        await message.reply_text("Пришлите файл Excel в формате .xlsx.")
        return

    if document.file_size and document.file_size > 10 * 1024 * 1024:
        await message.reply_text("Файл слишком большой. Максимум 10 МБ.")
        return

    workbook = None

    try:
        file = await context.bot.get_file(document.file_id)
        buffer = BytesIO()
        await file.download_to_memory(out=buffer)
        buffer.seek(0)

        workbook = load_workbook(
            buffer,
            read_only=True,
            data_only=True,
        )

        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)

        headers = next(rows, None)

        if not headers:
            await message.reply_text("В Excel нет заголовков.")
            return

        def clean_header(value):
            return re.sub(
                r"[^а-яa-z]",
                "",
                str(value or "").lower(),
            )

        header_map = {
            clean_header(value): index
            for index, value in enumerate(headers)
        }

        def find_column(names):
            for name in names:
                if name in header_map:
                    return header_map[name]
            return None

        fio_col = find_column(["фио"])
        surname_col = find_column(["фамилия"])
        first_name_col = find_column(["имя"])
        patronymic_col = find_column(["отчество"])

        phone_col = find_column([
            "телефон",
            "телефонклиента",
            "телефонпоиск",
        ])

        email_col = find_column([
            "email",
            "почта",
            "электроннаяпочта",
            "emailпоиск",
        ])

        if phone_col is None:
            await message.reply_text(
                "Не нашёл столбец с телефоном.\n"
                "Проверьте заголовок первой строки Excel."
            )
            return

        imported = 0
        skipped = 0

        with db() as conn:
            for row in rows:
                if phone_col >= len(row):
                    skipped += 1
                    continue

                phone = normalize_phone(row[phone_col])

                if not phone:
                    skipped += 1
                    continue

                if (
                    fio_col is not None
                    and fio_col < len(row)
                    and row[fio_col]
                ):
                    name = str(row[fio_col]).strip()
                else:
                    name_parts = []

                    for col in [
                        surname_col,
                        first_name_col,
                        patronymic_col,
                    ]:
                        if (
                            col is not None
                            and col < len(row)
                            and row[col]
                        ):
                            name_parts.append(str(row[col]).strip())

                    name = " ".join(name_parts)

                email = ""

                if (
                    email_col is not None
                    and email_col < len(row)
                    and row[email_col]
                ):
                    email = str(row[email_col]).strip()

                conn.execute("""
                    INSERT INTO clients (name, phone, email)
                    VALUES (?, ?, ?)
                    ON CONFLICT(phone) DO UPDATE SET
                        name = CASE
                            WHEN excluded.name != ''
                            THEN excluded.name
                            ELSE clients.name
                        END,
                        email = CASE
                            WHEN excluded.email != ''
                            THEN excluded.email
                            ELSE clients.email
                        END
                """, (name, phone, email))

                imported += 1

        context.user_data["awaiting_excel"] = False

        await message.reply_text(
            "Импорт завершён!\n"
            f"Обработано строк: {imported}\n"
            f"Пропущено строк: {skipped}\n"
            f"Всего клиентов в базе: {get_client_count()}",
            reply_markup=admin_keyboard,
        )

    except Exception as error:
        context.user_data["awaiting_excel"] = False
        await message.reply_text(
            f"Не удалось обработать Excel: {error}",
            reply_markup=admin_keyboard,
        )

    finally:
        if workbook:
            workbook.close()


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.message
    text = message.text or ""

    if user.id == ADMIN_ID:

        if text == "Количество подписчиков":
            await message.reply_text(
                f"Подписчиков на акции: {len(get_subscribers())}",
                reply_markup=admin_keyboard,
            )
            return

        if text == "Количество клиентов":
            await message.reply_text(
                f"Клиентов в базе: {get_client_count()}",
                reply_markup=admin_keyboard,
            )
            return

        if text == "Совпадения с Telegram":
            matched = get_matched_client_count()
            total = get_client_count()
            unmatched = total - matched

            await message.reply_text(
                "Сопоставление клиентов:\n\n"
                f"Всего клиентов: {total}\n"
                f"Есть Telegram: {matched}\n"
                f"Пока не найдены: {unmatched}",
                reply_markup=admin_keyboard,
            )
            return

        if text == "Загрузить базу Excel":
            context.user_data["awaiting_excel"] = True
            context.user_data["broadcast_mode"] = False

            await message.reply_text(
                "Отправьте Excel-файл формата .xlsx.\n"
                "Нужен столбец с телефоном.\n"
                "Для отмены нажмите «Отмена»."
            )
            return

        if text == "Рассылка клиентам":
            context.user_data["broadcast_mode"] = True
            context.user_data["awaiting_excel"] = False

            await message.reply_text(
                "Отправьте текст или фотографию с подписью.\n"
                "Сообщение получат только подписчики на акции.\n"
                "Для отмены нажмите «Отмена»."
            )
            return

        if text == "Отмена":
            context.user_data.clear()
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

    if text == "Получать акции":
        with db() as conn:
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
        with db() as conn:
            conn.execute(
                "DELETE FROM subscribers WHERE user_id = ?",
                (user.id,),
            )

        await message.reply_text(
            "Вы отписались от рекламных сообщений.",
            reply_markup=menu,
        )
        return

    if text == "Наши услуги":
        await message.reply_text(
            "Наши услуги:\n"
            "• Кондиционирование квартир и домов\n"
            "• Вентиляция и приточно-вытяжные установки\n"
            "• Проектирование систем\n"
            "• Поставка оборудования\n"
            "• Монтаж и обслуживание\n\n"
            "Чтобы обсудить объект, нажмите «Оставить заявку»."
        )

    elif text == "Оставить заявку":
        contact_keyboard = ReplyKeyboardMarkup(
            [
                [
                    KeyboardButton(
                        "Отправить мой номер телефона",
                        request_contact=True,
                    )
                ],
                ["Назад в меню"],
            ],
            resize_keyboard=True,
            one_time_keyboard=True,
        )

        await message.reply_text(
            "Чтобы менеджер мог связаться с вами, отправьте номер "
            "телефона кнопкой ниже.",
            reply_markup=contact_keyboard,
        )

    elif text == "Акции и предложения":
        await message.reply_text(
            "Актуальные акции и специальные предложения компании "
            "уточняются. Подпишитесь на акции, чтобы получать новости."
        )

    elif text == "Связаться с нами":
        await message.reply_text(
            "Напишите ваш вопрос или оставьте заявку."
        )

    elif text == "Назад в меню":
        await message.reply_text(
            "Главное меню:",
            reply_markup=menu,
        )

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

    if not ADMIN_ID:
        raise RuntimeError("Не задан ADMIN_ID")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin))
    app.add_handler(CommandHandler("cancel", cancel))

    app.add_handler(
        MessageHandler(filters.CONTACT, handle_contact)
    )

    app.add_handler(
        MessageHandler(filters.Document.ALL, import_excel)
    )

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
