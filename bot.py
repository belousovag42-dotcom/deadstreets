# -*- coding: utf-8 -*-
# DEAD STREETS — бот: награды, магазин рангов (Stars), пополнение,
# подтверждение донатов с кнопкой «Вы уверены?» и новости ТГК.
import json, os, threading, requests, telebot
from telebot import types

BOT_TOKEN = os.getenv("8602301760:AAHKum4Wpebenf-Yu-8-vmnzCFaWwIozKlI")
WEBAPP_URL = "https://belousovag42-dotcom.github.io/deadstreets/"
CHANNEL_URL = "https://t.me/Dark_essentiation1"   # ← замени на свой канал ТГК
DB = "ds_balances.json"
LOCK = threading.Lock()
PENDING = {}  # user_id -> tier name (ожидает подтверждения доната)

# Mini App shop catalog: deep-link slug -> (kind, display name, Stars price)
SHOP_ITEMS = {
    "rank_beta": ("rank", "Бета", 7), "rank_strong": ("rank", "Сильный", 20),
    "rank_master": ("rank", "Мастер", 35), "rank_legend": ("rank", "Легенда", 60),
    "rank_omega": ("rank", "Омега", 80),
    "donate_bronze": ("donat", "Донат-Бронза", 30), "donate_silver": ("donat", "Донат-Серебро", 60),
    "donate_gold": ("donat", "Донат-Золото", 100), "donate_platinum": ("donat", "Донат-Платина", 200),
}
STARS_PACKS = {"stars5": (5, 500), "stars10": (10, 1000)}

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

def load():
    try:
        with open(DB, encoding="utf-8") as f: return json.load(f)
    except Exception: return {}
def store(d):
    with open(DB, "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False)
def acc(uid, name="Игрок"):
    with LOCK:
        d = load()
        if str(uid) not in d:
            d[str(uid)] = {"name":name,"gold":0,"wins":0,"rank":"","donat":""}
            store(d)
        return d[str(uid)]
def save_acc(uid, rec):
    with LOCK:
        d = load(); d[str(uid)] = rec; store(d)

def invoice(uid, title, desc, stars, payload):
    bot.send_invoice(uid, title=title, description=desc, payload=payload,
                     provider_token="", currency="XTR",
                     prices=[types.LabeledPrice(label=title, amount=stars)])

@bot.message_handler(commands=["start","help"])
def start(m):
    args = (m.text or "").split(maxsplit=1)
    payload = args[1].strip() if len(args) > 1 else ""
    if payload.startswith("buy_"):
        handle_buy(m.chat.id, payload[4:])
        return
    bot.send_message(m.chat.id,
        "❄ <b>DEAD STREETS</b> — Морозный город мёртвых\\n\\n"
        "Что внутри мини-приложения:\\n"
        "📜 Сюжет: 6 глав, нож в первой, пистолет со второй\\n"
        "🚪 Исследуй локации и собирай предметы\\n"
        "🃏 Дурак (подкидной, переводной, на двоих)\\n"
        "♟ Шахматы против Ришата\\n"
        "⭐ Магазин рангов и донатов через Telegram Stars\\n\\n"
        "Команды: /app /balance /news")

@bot.message_handler(commands=["app"])
def app(m):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("❄ Играть", web_app=types.WebAppInfo(url=WEBAPP_URL)))
    bot.send_message(m.chat.id, "Открываю DEAD STREETS:", reply_markup=kb)

@bot.message_handler(commands=["balance"])
def bal(m):
    r = acc(m.chat.id, m.from_user.first_name or "Игрок")
    bot.send_message(m.chat.id,
        "💰 Золото: <b>%s</b>\n🏆 Победы: %s\n🏅 Ранг: %s\n🎁 Донат: %s"
        % (r["gold"], r["wins"], r["rank"] or "нет", r["donat"] or "нет"))

@bot.message_handler(commands=["news"])
def news(m):
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("📰 Открыть канал", url=CHANNEL_URL))
    bot.send_message(m.chat.id, "Все новости игры и ТГК здесь:", reply_markup=kb)

def handle_buy(uid, what):
    if what.startswith("stars"):
        if what in STARS_PACKS:
            stars, gold = STARS_PACKS[what]
            invoice(uid, "Пополнение баланса", "%d монет DEAD STREETS" % gold, stars, "topup:"+what)
        return
    item = SHOP_ITEMS.get(what)
    if not item:
        bot.send_message(uid, "❌ Неизвестный товар. Открой магазин в DEAD STREETS ещё раз.")
        return
    kind, title, stars = item
    PENDING[uid] = what
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ Да", callback_data="don_yes"),
           types.InlineKeyboardButton("❌ Нет", callback_data="don_no"))
    bot.send_message(uid, "Подтверди покупку?\\n\\n⭐ «%s» за %d Stars." % (title, stars), reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data in ("don_yes","don_no"))
def confirm(c):
    uid = c.message.chat.id
    slug = PENDING.get(uid)
    if c.data == "don_no" or not slug:
        PENDING.pop(uid, None)
        bot.edit_message_text("Оплата отменена.", uid, c.message.message_id)
        return
    item = SHOP_ITEMS.get(slug)
    if not item:
        PENDING.pop(uid, None)
        bot.edit_message_text("Товар больше недоступен.", uid, c.message.message_id)
        return
    kind, title, stars = item
    invoice(uid, "Покупка «%s»" % title, "Покупка в DEAD STREETS", stars, kind+":"+slug)
    PENDING.pop(uid, None)
    bot.edit_message_text("Счёт выставлен ⭐ Оплати — и покупка активируется.", uid, c.message.message_id)

@bot.pre_checkout_query_handler(func=lambda q: True)
def checkout(q):
    payload = q.invoice_payload
    expected = None
    if payload.startswith("topup:"):
        pack = payload.split(":", 1)[1]
        expected = STARS_PACKS.get(pack, (None, None))[0]
    elif payload.startswith("rank:") or payload.startswith("donat:"):
        kind, slug = payload.split(":", 1)
        item = SHOP_ITEMS.get(slug)
        expected = item[2] if item and item[0] == kind else None
    ok = expected is not None and q.currency == "XTR" and q.total_amount == expected
    bot.answer_pre_checkout_query(q.id, ok=ok, error_message=None if ok else "Счёт не прошёл проверку. Открой магазин заново.")

@bot.message_handler(content_types=["successful_payment"])
def paid(m):
    uid = m.chat.id
    r = acc(uid, m.from_user.first_name or "Игрок")
    payload = m.successful_payment.invoice_payload
    if payload.startswith("topup:"):
        pack = payload.split(":", 1)[1]
        gold = STARS_PACKS.get(pack, (0, 0))[1]
        r["gold"] += gold
        save_acc(uid, r)
        bot.send_message(uid, "⭐ +<b>%d</b> золота зачислено! Всего: %s 💰" % (gold, r["gold"]))
    elif payload.startswith("rank:"):
        slug = payload.split(":", 1)[1]
        item = SHOP_ITEMS.get(slug)
        if item and item[0] == "rank":
            r["rank"] = item[1]
            save_acc(uid, r)
            bot.send_message(uid, "🏅 <b>Ранг «%s» активирован!</b>" % item[1])
    elif payload.startswith("donat:"):
        slug = payload.split(":", 1)[1]
        item = SHOP_ITEMS.get(slug)
        if item and item[0] == "donat":
            r["donat"] = item[1]
            r["gold"] += 200
            save_acc(uid, r)
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("📰 Новости игры и ТГК", url=CHANNEL_URL))
            bot.send_message(uid, "🎁 <b>«%s» активирован!</b>\\nБейдж 🎁 доступен в игре.\\n+200 💰 бонус на счёт." % item[1], reply_markup=kb)

@bot.message_handler(content_types=["web_app_data"])
def webapp(m):
    uid = m.chat.id
    data = m.web_app_data.data
    try:
        obj = json.loads(data)
        if isinstance(obj, dict) and "type" in obj: data = obj["type"] + ":" + str(obj.get("reward",""))
        else: return
    except Exception:
        pass
    r = acc(uid, m.from_user.first_name or "Игрок")
    if data.startswith("buy:"):
        handle_buy(uid, data[4:]); return
    if data.startswith("donat:"):
        handle_buy(uid, data[6:]); return
    parts = data.split(":")
    kind = parts[0]
    reward = 0
    try: reward = int(parts[-1]) if len(parts)>1 and parts[-1].isdigit() else 0
    except Exception: reward = 0
    try: obj = json.loads(data)
    except Exception: obj = {}
    if kind == "room_clear":
        r["gold"] += obj.get("reward", reward) or 100
        bot.send_message(uid, "🧟 Зачистка: +%d 💰 (убито %d)" % (obj.get("reward",100), obj.get("kills",0)))
    elif kind == "house_clear":
        r["gold"] += 500
        bot.send_message(uid, "🎬 Первая глава закрыта! Бонус: +500 💰 (зомби убито: %s)" % obj.get("kills","?"))
    elif kind == "durak_win":
        r["gold"] += obj.get("score",300); r["wins"] += 1
        bot.send_message(uid, "🃏 Дурак: +%d 💰" % obj.get("score",300))
    elif kind == "chess_win":
        r["gold"] += obj.get("score",300); r["wins"] += 1
        bot.send_message(uid, "♟ Шахматы: +%d 💰" % obj.get("score",300))
    elif kind == "quest_win":
        r["gold"] += obj.get("bonus",300)
        bot.send_message(uid, "🎆 Финал сюжета: +%d 💰" % obj.get("bonus",300))
    elif kind == "quest_toy":
        r["gold"] += obj.get("bonus",700)
        bot.send_message(uid, "🎄 Квест «Семь игрушек»: +%d 💰" % obj.get("bonus",700))
    elif kind == "monster_kill":
        r["gold"] += obj.get("reward",100)
        bot.send_message(uid, "⚔️ Тварь повержена: +%d 💰" % obj.get("reward",100))
    else:
        r["gold"] += 50
        bot.send_message(uid, "❄ Событие: +50 💰")
    save_acc(uid, r)

print("DEAD STREETS bot запущен")
bot.infinity_polling()
