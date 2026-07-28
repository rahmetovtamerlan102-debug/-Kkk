#!/usr/bin/env python3
import os
import re
import logging
import requests
import tempfile
import threading
import time
import asyncio
import sqlite3
from datetime import datetime
from flask import Flask, request, jsonify
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, filters, CallbackQueryHandler, ContextTypes
from dotenv import load_dotenv

load_dotenv()

# ========== НАСТРОЙКИ ==========
BOT_TOKEN = os.getenv("BOT_TOKEN")
PORT = int(os.getenv("PORT", 10000))
DB_PATH = os.path.expanduser("~/antidox_fssp_new/fns.db")

if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN must be set in environment")

logging.basicConfig(level=logging.INFO)

# ========== FLASK API ==========
flask_app = Flask(__name__)

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn

def search_db(query, search_type):
    conn = get_db()
    cur = conn.cursor()
    results = []

    if search_type == 'phone':
        q = re.sub(r'\D', '', query)
        cur.execute("""
            SELECT full_name, phone, inn, birth_date, address, passport_series_number
            FROM fns_data
            WHERE phone = ? OR phone LIKE ? OR phone LIKE ?
            LIMIT 30
        """, (q, f"%{q}%", f"{q}%"))
        results = cur.fetchall()
    elif search_type == 'name':
        cur.execute("""
            SELECT full_name, phone, inn, birth_date, address, passport_series_number
            FROM fns_data
            WHERE full_name = ? COLLATE NOCASE OR full_name LIKE ? COLLATE NOCASE
            LIMIT 30
        """, (query, f"%{query}%"))
        results = cur.fetchall()
    elif search_type == 'inn':
        q = re.sub(r'\D', '', query)
        cur.execute("""
            SELECT full_name, phone, inn, birth_date, address, passport_series_number
            FROM fns_data
            WHERE inn = ? OR inn LIKE ?
            LIMIT 30
        """, (q, f"%{q}%"))
        results = cur.fetchall()
    else:
        conn.close()
        return []

    conn.close()
    return [dict(row) for row in results]

def format_result(results, query):
    if not results:
        return {"query": query, "found": 0, "records": []}
    
    formatted = {
        "query": query,
        "found": len(results),
        "records": []
    }
    
    for r in results[:10]:
        record = {}
        for key, val in r.items():
            if val and key.lower() not in ["source", "data"]:
                record[key] = val
        formatted["records"].append(record)
    
    return formatted

@flask_app.route('/')
def index():
    return jsonify({"status": "ok", "service": "InfoHunt Bot & API"})

@flask_app.route('/ping')
def ping():
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})

@flask_app.route('/stats')
def stats():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM fns_data")
    count = cur.fetchone()[0]
    conn.close()
    return jsonify({"table": "fns_data", "rows": count})

@flask_app.route('/search')
def search():
    q = request.args.get('q', '').strip()
    t = request.args.get('type', 'auto').lower()
    
    if not q:
        return jsonify({"error": "Missing 'q' parameter"}), 400
    
    if t == 'auto':
        if re.fullmatch(r'\d{10,12}', re.sub(r'\D', '', q)):
            t = 'phone'
        elif re.search(r'[а-яА-Я]', q) or ' ' in q:
            t = 'name'
        else:
            t = 'name'
    
    results = search_db(q, t)
    formatted = format_result(results, q)
    formatted["type"] = t
    
    return jsonify(formatted)

def run_flask():
    flask_app.run(host='0.0.0.0', port=PORT, debug=False)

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
    url = f"http://localhost:{PORT}/search"
    try:
        resp = requests.get(url, params={"q": query, "type": search_type}, timeout=30)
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
    # Запускаем Flask API в отдельном потоке
    flask_thread = threading.Thread(target=run_flask, daemon=True)
    flask_thread.start()

    time.sleep(2)  # Даём API время запуститься

    # Запускаем бота
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()

if __name__ == "__main__":
    main()
