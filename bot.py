#!/usr/bin/env python3
import os
import re
import logging
import requests
import tempfile
import threading
import time
import asyncio
from datetime import datetime
from flask import Flask, jsonify
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, CallbackQueryHandler, ContextTypes
from dotenv import load_dotenv

load_dotenv()

# ========== НАСТРОЙКИ ==========
BOT_TOKEN = os.getenv("BOT_TOKEN")
API_URL = os.getenv("API_URL", "http://127.0.0.1:5000/search")
PORT = int(os.getenv("PORT", 5000))

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN must be set in environment")

logging.basicConfig(level=logging.INFO)

# ========== Flask для UptimeRobot ==========
flask_app = Flask(__name__)

@flask_app.route('/')
def index():
    return jsonify({"status": "ok", "service": "InfoHunt Bot"})

@flask_app.route('/ping')
def ping():
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})

def run_flask():
    flask_app.run(host='0.0.0.0', port=PORT, debug=False)

# ========== SELF-PING ==========
def self_ping():
    url = f"http://localhost:{PORT}/ping"
    while True:
        try:
            requests.get(url, timeout=5)
            logging.info("Self-ping sent")
        except:
            pass
        time.sleep(600)

# ========== КЛАВИАТУРА ==========
def get_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔍 Как искать?", callback_data="how_to_search")],
        [InlineKeyboardButton("👤 Аккаунт", callback_data="account")],
        [InlineKeyboardButton("ℹ️ Тех.поддержка", callback_data="support")],
        [InlineKeyboardButton("🔄 Мои боты", callback_data="my_bots")],
    ])

def get_back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔙 Назад", callback_data="back_to_main")],
    ])

# ========== ПОИСК ЧЕРЕЗ ЛОКАЛЬНЫЙ API ==========
def search_local(query, search_type="auto"):
    try:
        resp = requests.get(API_URL, params={"q": query, "type": search_type}, timeout=30)
        if resp.status_code == 200:
            return resp.json()
        return {"error": f"API error {resp.status_code}"}
    except Exception as e:
        return {"error": str(e)}

def format_search_result(data):
    if "error" in data:
        return f"❌ Ошибка: {data['error']}"

    query = data.get("query", "—")
    found = data.get("found", 0)
    records = data.get("records", [])

    if not records:
        return f"❌ По запросу '{query}' ничего не найдено."

    answer = f"🔍 *Результаты поиска:*\n"
    answer += f"📋 Найдено: {found}\n\n"

    for i, r in enumerate(records[:10], 1):
        answer += f"*#{i}*\n"
        for key, val in r.items():
            if val:
                answer += f"  {key}: {val}\n"
        answer += "\n"

    if found > 10:
        answer += f"... и ещё {found - 10} записей."

    return answer

# ========== ОБРАБОТЧИКИ ==========
last_processed = {}

async def start(update, context):
    await update.message.reply_text(
        "🔍 *InfoHunt Bot*\n\n"
        "Поиск по ФИО, телефону, ИНН.\n\n"
        "Выберите действие:",
        reply_markup=get_keyboard(),
        parse_mode="Markdown"
    )

async def button_handler(update, context):
    query = update.callback_query
    await query.answer()
    data = query.data
    user_id = update.effective_user.id

    if data == "back_to_main":
        await query.edit_message_text(
            "🔍 *InfoHunt Bot*\n\n"
            "Выберите действие:",
            reply_markup=get_keyboard(),
            parse_mode="Markdown"
        )
        return

    if data == "how_to_search":
        await query.edit_message_text(
            "🔍 *Как работать с поиском?*\n\n"
            "👤 *Физические лица*\n"
            "├ ФИО: Иванов Иван Иванович\n"
            "└ С датой: Иванов Иван Иванович 11.11.1999\n\n"
            "📞 *Контакты*\n"
            "├ Телефон: 79612307060\n"
            "└ E-mail: mail@example.com\n\n"
            "🪪 *Документы*\n"
            "├ Паспорт/ИНН: 771234567890 или I-ОБ00644804\n"
            "└ СНИЛС: 123-456-789 01\n\n"
            "🚘 *Транспорт*\n"
            "├ Госномер: А777АА01\n"
            "└ VIN-код: XTA21120050123456\n\n"
            "🌐 *Интернет и Сеть*\n"
            "└ IP-адрес: 8.8.8.8\n\n"
            "💬 *Социальные сети*\n"
            "├ Telegram: @username или ID\n"
            "└ ВКонтакте: ID 1238377462\n\n"
            "Используйте эти примеры, чтобы убедиться, как работает поиск.",
            reply_markup=get_back_keyboard(),
            parse_mode="Markdown"
        )
        return

    if data == "support":
        await query.edit_message_text(
            "ℹ️ *Тех.поддержка*\n\n"
            "По всем вопросам пишите:\n"
            "@ваш_ник_поддержки\n\n"
            "Или в чат: t.me/ваш_чат",
            reply_markup=get_keyboard(),
            parse_mode="Markdown"
        )
        return

    if data == "account":
        await query.edit_message_text(
            "👤 *Аккаунт*\n\n"
            "🆔 ID: `{}`\n\n"
            "🔍 Доступно запросов: *не ограничено*\n"
            "📅 База данных: FNS\n\n"
            "API: локальный".format(user_id),
            reply_markup=get_keyboard(),
            parse_mode="Markdown"
        )
        return

    if data == "my_bots":
        await query.edit_message_text(
            "🔄 *Мои боты*\n\n"
            "Создайте копию бота за 10 секунд.\n\n"
            "Возможности:\n"
            "— Доход 5% с продаж + 50% от вашей наценки\n"
            "— Авто-рефералы: все новые пользователи вашего зеркала привязываются к вам\n"
            "— Бонус: +3 запроса за первый бот и +1 за каждое новое зеркало",
            reply_markup=get_keyboard(),
            parse_mode="Markdown"
        )
        return

    context.user_data['search_type'] = data
    await query.edit_message_text(
        f"Отправьте данные для поиска по *{data}*",
        parse_mode="Markdown"
    )

async def handle_message(update, context):
    user_id = update.effective_user.id
    text = update.message.text.strip()
    if not text:
        return

    if time.time() - last_processed.get(user_id, 0) < 2:
        return
    last_processed[user_id] = time.time()

    search_type = context.user_data.get('search_type', 'auto')
    q = text

    await update.message.reply_text("⏳ Поиск...")

    data = search_local(q, search_type)

    if "error" in data:
        await update.message.reply_text(f"❌ Ошибка: {data['error']}")
        return

    answer = format_search_result(data)
    await update.message.reply_text(answer, parse_mode="Markdown")

# ========== MAIN ==========
def main():
    # Запускаем Flask
    threading.Thread(target=run_flask, daemon=True).start()
    threading.Thread(target=self_ping, daemon=True).start()

    # Создаём новый event loop для бота
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Запускаем бота
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()

if __name__ == "__main__":
    main()
