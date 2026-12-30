# -*- coding: utf-8 -*-
"""
DEAD STREETS — Telegram-бот
============================
Что делает:
  • /start, /help — приветствие и правила
  • /app          — открыть мини-приложение (кнопка WebApp)
  • /balance      — показать баланс золота и ранг
  • принимает данные из мини-приложения (sendData):
      buy:stars5    -> выставляет счёт в Telegram Stars (5 звёзд = 500 золота)
      buy:<Ранг>    -> выставляет счёт за ранг (цена в звёздах)
      {type:'quest_win',...}    -> награда за финал сюжета
      {type:'monster_kill',...} -> награда за тварей
      {type:'durak_win',...}    -> награда за победу в Дураке
      {type:'chess_win',...}    -> награда за победу в шахматах
      {type:'quest_toy',...}    -> награда квеста «Семь игрушек»
  • принимает платежи Telegram Stars (pre_checkout + successful_payment)

Запуск:
  1. Впишите BOT_TOKEN (токен от @BotFather) ниже.
  2. Проверьте WEBAPP_URL (адрес мини-приложения на GitHub Pages).
  3. pip install requests  — единственная зависимость.
  4. python bot.py
"""

import json
import os
import threading
import time
import urllib.parse

import requests

# ================== НАСТРОЙКИ ==================
BOT_TOKEN = "8602301760:AAHKum4Wpebenf-Yu-8-vmnzCFaWwIozKlI"          # от @BotFather, вида 123456:ABC-DEF...
WEBAPP_URL = "https://belousouvag42-dotcom.github.io/deadstreets/"
BALANCE_FILE = "ds_balances.json"

API = "https://api.telegram.org/bot{}/".format(BOT_TOKEN)
OFFSET_FILE = "ds_offset.txt"

# Цены рангов в Telegram Stars (как в магазине игры)
TIERS = {
    "Бета": 7, "Дельта": 13, "Усмиритель": 20, "Альфа": 26,
    "Глава Альфа": 33, "Менеджер": 40, "Прототип": 46,
    "Спонсор бета": 53, "Спонсор": 60, "Альфа спонсор": 66, "Омега": 80,
}
STAR_PACK = {"stars5": {"stars": 5, "gold": 500}}   # 1 звезда = 100 золота

# Награды по сложности (как в игре: easy/normal/hell)
DIFF_REWARD = {"easy": 300, "normal": 600, "hell": 1050}

LOCK = threading.Lock()


# ================== ХРАНИЛИЩЕ ==================
def load_balances():
    if os.path.exists(BALANCE_FILE):
        try:
            with open(BALANCE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_balances(data):
    with open(BALANCE_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


BALANCES = load_balances()


def get_user(uid, name=""):
    key = str(uid)
    if key not in BALANCES:
        BALANCES[key] = {"gold": 100, "wins": 0, "rank": "", "name": name}
    if name:
        BALANCES[key]["name"] = name
    return BALANCES[key]


def add_gold(uid, amount, name=""):
    with LOCK:
        u = get_user(uid, name)
        u["gold"] += int(amount)
        save_balances(BALANCES)
        return u["gold"]


def set_rank(uid, rank, name=""):
    with LOCK:
        u = get_user(uid, name)
        u["rank"] = rank
        save_balances(BALANCES)
        return u


# ================== API-ХЕЛПЕРЫ ==================
def call(method, **params):
    try:
        r = requests.post(API + method, json=params, timeout=35)
        return r.json()
    except Exception as e:
        print("[API ошибка]", method, e)
        return {"ok": False, "description": str(e)}


def reply(chat_id, text, keyboard=None):
    payload = {"chat_id": chat_id, "text": text,
               "parse_mode": "HTML",
               "disable_web_page_preview": True}
    if keyboard:
        payload["reply_markup"] = json.dumps(keyboard)
    return call("sendMessage", **payload)


def answer_callback(cid, qid, text):
    return call("answerCallbackQuery", **{"callback_query_id": qid, "text": text})


def open_app_keyboard():
    return {"inline_keyboard": [[{"text": "▶ Открыть DEAD STREETS", "web_app": {"url": WEBAPP_URL}}]]}


def invoice_stars(chat_id, title, description, stars, payload):
    """Счёт в Telegram Stars (валюта XTR), без провайдера."""
    return call("sendInvoice",
                chat_id=chat_id,
                title=title,
                description=description,
                payload=payload,
                currency="XTR",
                prices=[{"label": title, "amount": int(stars)}])


# ================== ОБРАБОТКА ИГРОВЫХ СОБЫТИЙ ==================
def handle_game_event(chat_id, uid, name, data):
    """data — то, что прислал sendData из мини-приложения."""
    if isinstance(data, str):
        text = data.strip()

        if text == "buy:stars5":
            pack = STAR_PACK["stars5"]
            invoice_stars(chat_id, "Пополнение баланса",
                          "500 золота в DEAD STREETS", pack["stars"], "stars5")
            return

        if text.startswith("buy:"):
            tier = text[4:].strip()
            price = TIERS.get(tier)
            if price is None:
                reply(chat_id, "Неизвестный ранг: " + tier)
                return
            invoice_stars(chat_id, "Ранг " + tier,
                          "Ранг DEAD STREETS: " + tier, price, "tier:" + tier)
            return

        reply(chat_id, "Неизвестная команда из игры: " + text)
        return

    if isinstance(data, dict):
        t = data.get("type", "")

        if t == "quest_win":
            bonus = int(data.get("bonus", 300))
            gold = add_gold(uid, bonus, name)
            reply(chat_id, "🎄 Финал сюжета пройден!\n"
                           "Стражей повержено: {}\nПасхалок собрано: {}\n"
                           "+{} 💰 Награда зачислена. Баланс: {} золота."
                  .format(data.get("bosses", 0), data.get("eggs", 0), bonus, gold))

        elif t == "quest_toy":
            bonus = int(data.get("bonus", 700))
            gold = add_gold(uid, bonus, name)
            reply(chat_id, "🎁 Квест «Семь игрушек» закрыт: все 7 на ёлке!\n"
                           "+{} 💰 Баланс: {} золота.".format(bonus, gold))

        elif t == "monster_kill":
            reward = int(data.get("reward", 0))
            gold = add_gold(uid, reward, name)
            reply(chat_id, "🩸 Повержены твари: {}\n+{} 💰 Баланс: {} золота."
                  .format(data.get("monster", "тварь"), reward, gold))

        elif t == "durak_win":
            diff = data.get("diff", "normal")
            score = int(data.get("score", DIFF_REWARD.get(diff, 300)))
            gold = add_gold(uid, score, name)
            u = get_user(uid, name)
            u["wins"] = u.get("wins", 0) + 1
            with LOCK:
                save_balances(BALANCES)
            if diff == "quest":
                reply(chat_id, "🏅 Квест «Чистая победа» в Дураке выполнен!\n"
                               "+{} 💰 Баланс: {} золота.".format(score, gold))
            else:
                reply(chat_id, "🃏 Победа в Дураке ({}).\n+{} 💰 Баланс: {} золота."
                      .format({"easy": "легко", "normal": "нормально",
                               "hell": "кошмар"}.get(diff, diff), score, gold))

        elif t == "chess_win":
            diff = data.get("diff", "normal")
            score = int(data.get("score", DIFF_REWARD.get(diff, 300)))
            gold = add_gold(uid, score, name)
            u = get_user(uid, name)
            u["wins"] = u.get("wins", 0) + 1
            with LOCK:
                save_balances(BALANCES)
            reply(chat_id, "♟ МАТ! Победа в шахматах ({}).\n+{} 💰 Баланс: {} золота."
                  .format({"easy": "легко", "normal": "нормально",
                           "hell": "кошмар"}.get(diff, diff), score, gold))

        else:
            reply(chat_id, "Игровое событие принято, но тип неизвестен: " + str(t))


# ================== КОМАНДЫ ==================
def cmd_start(chat_id, name):
    reply(chat_id,
          "❄ <b>DEAD STREETS — Морозный город</b>\n\n"
          "Привет, {}! Ты в городе мёртвых, и до Нового года\n"
          "осталась одна ночь.\n\n"
          "Команды:\n"
          "/app — открыть игру\n"
          "/balance — золото и ранг\n"
          "/help — правила\n\n"
          "За победу в сюжете, Дураке и шахматах даю золото.\n"
          "Ранги и пополнение — прямо в магазине игры.".format(name),
          open_app_keyboard())


def cmd_app(chat_id):
    reply(chat_id, "▶ Жми кнопку — откроется мини-приложение:",
          open_app_keyboard())


def cmd_balance(chat_id, uid, name):
    u = get_user(uid, name)
    reply(chat_id, "💰 Золото: <b>{}</b>\nПобед: {}\nРанг: {}\n"
          "1 звезда = 100 золота. Пополнение — в магазине игры."
          .format(u["gold"], u.get("wins", 0), u.get("rank") or "нет ранга"))


def cmd_help(chat_id):
    reply(chat_id,
          "📜 <b>Как играть</b>\n\n"
          "• Сюжет — 13 глав, в конце каждой играбельной сцены ждёт босс.\n"
          "• В главе 1 у героя нож, со 2-й — пистолет.\n"
          "• Квест «Семь игрушек»: найди все 7 игрушек и зажги ёлку.\n"
          "• Дурак: подкидной, переводной и на двоих, три сложности.\n"
          "• Шахматы: бот трёх уровней или игра на двоих.\n"
          "• Магазин: ранги за Telegram Stars, 1 звезда = 100 золота.")


# ================== ОСНОВНОЙ ЦИКЛ ==================
def read_offset():
    if os.path.exists(OFFSET_FILE):
        try:
            with open(OFFSET_FILE, "r", encoding="utf-8") as f:
                return int(f.read().strip() or 0)
        except Exception:
            pass
    return 0


def write_offset(v):
    with open(OFFSET_FILE, "w", encoding="utf-8") as f:
        f.write(str(v))


def process_update(upd):
    msg = upd.get("message") or upd.get("edited_message")
    if not msg:
        return
    chat_id = msg["chat"]["id"]
    user = msg.get("from") or {}
    uid = user.get("id", chat_id)
    name = user.get("first_name", "игрок")

    # --- Платёж пришёл ---
    if "successful_payment" in msg:
        sp = msg["successful_payment"]
        payload = sp.get("invoice_payload", "")
        if payload == "stars5":
            gold = add_gold(uid, STAR_PACK["stars5"]["gold"], name)
            reply(chat_id, "⭐ Оплата принята! +500 золота. Баланс: {}".format(gold))
        elif payload.startswith("tier:"):
            tier = payload[5:]
            u = set_rank(uid, tier, name)
            reply(chat_id, "🏅 Ранг «{}» оформлен! Поддержка игры — почёт и уважение в городе мёртвых."
                  .format(tier))
        else:
            reply(chat_id, "⭐ Платёж принят.")
        return

    # --- Данные из WebApp ---
    if "web_app_data" in msg:
        raw = msg["web_app_data"].get("data", "")
        try:
            data = json.loads(raw)
        except Exception:
            data = raw
        handle_game_event(chat_id, uid, name, data)
        return

    # --- Текстовые команды ---
    text = (msg.get("text") or "").strip()
    if text.startswith("/start"):
        cmd_start(chat_id, name)
    elif text.startswith("/app"):
        cmd_app(chat_id)
    elif text.startswith("/balance"):
        cmd_balance(chat_id, uid, name)
    elif text.startswith("/help"):
        cmd_help(chat_id)
    else:
        reply(chat_id, "Не понял команду. Список: /help", open_app_keyboard())


def main():
    if "ВСТАВЬ" in BOT_TOKEN:
        print("!! Впиши BOT_TOKEN от @BotFather в начало файла и запусти снова.")
        return
    me = call("getMe")
    if not me.get("ok"):
        print("!! Токен не принят Telegram:", me.get("description"))
        return
    print("DEAD STREETS бот запущен: @" + me["result"]["username"])
    offset = read_offset()
    while True:
        try:
            r = requests.get(API + "getUpdates",
                             params={"offset": offset, "timeout": 30},
                             timeout=40)
            data = r.json()
        except Exception as e:
            print("[poll ошибка]", e)
            time.sleep(3)
            continue
        for upd in data.get("result", []):
            offset = upd["update_id"] + 1
            write_offset(offset)
            try:
                process_update(upd)
            except Exception as e:
                print("[обработка]", e)


if __name__ == "__main__":
    main()
