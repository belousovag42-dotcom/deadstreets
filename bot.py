# ================= DEAD STREETS — ЕДИНАЯ СБОРКА: БОТ + ИГРА (Pydroid 3 / ПК) =================
import sqlite3, random, time, json, threading, os, queue
import pygame, math, sys
import telebot
from telebot import types
from telebot.types import LabeledPrice, MenuButtonWebApp, WebAppInfo, ReplyKeyboardMarkup

# ---------- 1. НАСТРОЙКИ ----------
TOKEN = "8602301760:AAGF-9AU95RIVg5vnsInNvlDLOE7LkZbudw"   # ← выпусти новый в @BotFather (/revoke)
DEV_ID = 7294623977
MINIAPP_URL = "https://belousovag42-dotcom.github.io/deadstreets/"

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")

# ---------- 1а. ОЖИДАНИЕ СЕТИ ----------
while True:
    try:
        bot.get_me()
        print("✅ Соединение с Telegram установлено")
        break
    except Exception as e:
        print("⏳ Сеть недоступна, повтор через 5 сек:", e)
        time.sleep(5)

# ---------- 1б. КНОПКА МИНИ-ПРИЛОЖЕНИЯ ----------
try:
    bot.set_chat_menu_button(
        menu_button=MenuButtonWebApp(
            text="🌆 DEAD STREETS",
            web_app=WebAppInfo(url=MINIAPP_URL)))
except Exception as e:
    print("Кнопка меню не установлена:", e)

@bot.message_handler(commands=["app", "miniapp"])
def open_miniapp(m):
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("🌆 Открыть DEAD STREETS",
                                 web_app=WebAppInfo(url=MINIAPP_URL)))
    bot.send_message(m.chat.id,
        "🌆 Мини-приложение DEAD STREETS:\nнажми кнопку внизу экрана.",
        reply_markup=kb)

# ---------- 2. БАЗА ДАННЫХ ----------
db = sqlite3.connect("game.db", check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT, username TEXT,
  balance INTEGER DEFAULT 500, job TEXT,
  last_work INTEGER DEFAULT 0, last_daily INTEGER DEFAULT 0,
  banned INTEGER DEFAULT 0, premium_until INTEGER DEFAULT 0,
  donate_rank TEXT, admin_level INTEGER DEFAULT 0,
  xp INTEGER DEFAULT 0, cases INTEGER DEFAULT 0,
  bank INTEGER DEFAULT 0, bank_until INTEGER DEFAULT 0,
  last_rob INTEGER DEFAULT 0, last_game_win INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS mutes(user_id INTEGER, until INTEGER);
CREATE TABLE IF NOT EXISTS apps(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT,
  text TEXT, status TEXT DEFAULT 'new', reviewed_by INTEGER);
CREATE TABLE IF NOT EXISTS warns(user_id INTEGER, reason TEXT, by_id INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS access_requests(
  request_id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
  requested_time INTEGER, status TEXT DEFAULT 'pending');
""")
db.commit()

CANON = ["id", "name", "username", "balance", "job", "last_work",
         "last_daily", "banned", "premium_until", "donate_rank", "admin_level",
         "xp", "cases", "bank", "bank_until", "last_rob", "last_game_win"]
DEFAULTS = {"name": "игрок", "username": "", "balance": 500, "job": None,
            "last_work": 0, "last_daily": 0, "banned": 0, "premium_until": 0,
            "donate_rank": None, "admin_level": 0, "xp": 0, "cases": 0,
            "bank": 0, "bank_until": 0, "last_rob": 0, "last_game_win": 0}

def get_user(uid, u=None):
    cols = [r[1] for r in db.execute("PRAGMA table_info(users)")]
    changed = False
    for c in CANON:
        if c not in cols:
            decl = ("TEXT" if c in ("name", "username", "job", "donate_rank")
                    else "INTEGER DEFAULT 0")
            db.execute(f"ALTER TABLE users ADD COLUMN {c} {decl}")
            cols.append(c); changed = True
    if changed:
        db.commit()

    def as_canon(r):
        data = dict(zip(cols, r))
        vals = []
        for c in CANON:
            v = data.get(c, DEFAULTS.get(c))
            if c == "balance" and v is None:
                v = 500
            vals.append(v)
        return tuple(vals)

    row = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if u is not None:
        nm = u.first_name or "игрок"
        un = (u.username or "").lower()
        if row is None:
            db.execute("INSERT INTO users(id, name, username, balance) VALUES(?,?,?,500)",
                       (uid, nm, un))
            db.commit()
            row = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        else:
            cur = as_canon(row)
            if cur[1] != nm or (cur[2] or "") != un:
                db.execute("UPDATE users SET name=?, username=? WHERE id=?", (nm, un, uid))
                db.commit()
                row = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    elif row is None:
        db.execute("INSERT INTO users(id, balance) VALUES(?, 500)", (uid,))
        db.commit()
        row = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return as_canon(row)

def add_balance(uid, amount):
    db.execute("UPDATE users SET balance=balance+? WHERE id=?", (amount, uid))
    db.commit()

def add_xp(uid, amount):
    db.execute("UPDATE users SET xp=xp+? WHERE id=?", (amount, uid))
    db.commit()

def is_premium(uid):
    return get_user(uid)[8] > time.time()

def admin_lvl(uid):
    return get_user(uid)[10] or 0

# ---------- 2а. ПОИСК ИГРОКА ----------
def find_by_username(uname):
    uname = uname.lstrip("@").lower()
    if not uname:
        return None
    row = db.execute("SELECT id FROM users WHERE username=?", (uname,)).fetchone()
    if row:
        return get_user(row[0])
    return None

def resolve_target(arg):
    if not arg:
        return None, None
    if arg.startswith("@"):
        u = find_by_username(arg)
        return (u[0], u) if u else (None, None)
    if arg.isdigit():
        u = get_user(int(arg))
        return (u[0], u)
    u = find_by_username(arg)
    return (u[0], u) if u else (None, None)

def uname_of(uid):
    u = get_user(uid)
    return "@" + u[2] if u[2] else u[1]

def greeting_text():
    hour = (time.gmtime(time.time() + 7 * 3600)).tm_hour   # Кузбасс = UTC+7
    if 5 <= hour < 12:   return "Доброе утро"
    if 12 <= hour < 18:  return "Добрый день"
    if 18 <= hour < 23:  return "Добрый вечер"
    return "Доброй ночи"

# ---------- 3. НАСТРОЙКИ ИГРЫ ----------
JOBS = {"дворник": 50, "курьер": 100, "механик": 250,
        "бармен": 400, "хакер": 900, "банкир": 1500}

TIERS = {
    "Бета":          (7,  7,  None),
    "Дельта":        (13, 7,  None),
    "Усмиритель":    (20, 14, None),
    "Альфа":         (26, 14, None),
    "Глава Альфа":   (33, 14, None),
    "Менеджер":      (40, 14, None),
    "Прототип":      (46, 14, None),
    "Спонсор бета":  (53, 7,  13),
    "Спонсор":       (60, 7,  14),
    "Альфа спонсор": (66, 7,  20),
    "Омега":         (80, 30, 74),
}

ADMIN_RANKS = {1: "стажёр", 2: "админ", 3: "известный админ",
               4: "доверенный админ", 5: "младший модератор",
               6: "модератор", 7: "старший модератор",
               8: "зам. ветеран админа", 9: "ветеран админ",
               10: "зам. главы", 11: "глава", 12: "программист"}

QUOTA = {1: 20, 2: 20, 3: 15, 4: 15, 5: 10, 6: 10, 7: 5, 8: 5, 9: 2, 10: 2, 11: 1, 12: 2}

def quota_free(lvl):
    if lvl not in QUOTA:
        return 10**9
    cnt = db.execute("SELECT COUNT(*) FROM users WHERE admin_level=?", (lvl,)).fetchone()[0]
    return QUOTA[lvl] - cnt

def quota_str(lvl):
    if lvl not in QUOTA:
        return f"{ADMIN_RANKS[lvl]} | без лимита"
    cnt = db.execute("SELECT COUNT(*) FROM users WHERE admin_level=?", (lvl,)).fetchone()[0]
    return f"{ADMIN_RANKS[lvl]} | {cnt}/{QUOTA[lvl]}"

PERMS = {
    1:  ["🧾 /donaters — список донатеров", "👥 /adms — список администрации",
         "🔇 /mute @ник минуты • 🔊 /unmute @ник",
         "⚠️ /warn @ник причина • 📋 /warns @ник • ❌ /unwarn @ник"],
    2:  ["⛔ /ban @ник • 🔓 /unban @ник"],
    3:  ["📥 /apps — заявки • ✅ /accept номер • ❌ /reject номер"],
    4:  ["💰 /give @ник сумма • 📉 /take @ник сумма",
         "🚪 /kick @ник • ♻️ /reset @ник"],
    5:  ["🔇 мут до 7 дней (10080 минут)"],
    6:  ["💼 /setjob @ник работа", "🎁 /givecase @ник количество"],
    7:  ["📋 /banlist — список забаненных"],
    8:  ["📣 /bc текст — рассылка всем игрокам"],
    9:  ["— почётные полномочия —"],
    10: ["🛠 /setadmin @ник уровень (до 7)"],
    11: ["🛠 /setadmin @ник уровень (любой) • 🧰 /sql SELECT ..."],
    12: ["Всё как у зам. главы", "🧰 /spl — запросить у главы доступ к базе"],
}

RULES = """⛓ ЗАКОНЫ ТЕНИ — УСТАВ АДМИНИСТРАЦИИ DEAD STREETS

ГЛАВА I | ВХОД В ТЕНЬ
1.1. Тень не даёт титулов. Она даёт ответственность.
1.2. Все админы равны перед законами Тени.
1.3. Что увидел внутри — остаётся внутри.
1.4. Незнание законов не спасает: вступив в Тень, ты их принял.

ГЛАВА II | ИЕРАРХИЯ
2.1. Путь: стажёр → админ → известный админ → доверенный админ → младший модератор → модератор → старший модератор → зам. ветеран → ветеран → зам. главы → глава. Отдельно — программист, рука Тени у кода.
2.2. Слово старшего — закон. Спор — только в кругу админов.
2.3. Слово главы — последнее.
2.4. Стажёр не банит — наблюдает, мутит и докладывает.
2.5. Самовольная раздача рангов — снятие без разговоров.

ГЛАВА III | КАРА
3.1. Мут — за флуд, оффтоп, оскорбления. От 10 минут до 7 дней.
3.2. Первый мут — мягкий, повтор — вдвое строже, третий — бан.
3.3. Бан — за угрозы, травлю, сливы, рекламу.
3.4. Кара без доказательств — самосуд. Нужен скриншот.
3.5. Личная обида не даёт права на мут.
3.6. Молчаливых наказаний нет — причина оглашается всегда.
3.7. Разбан — только через пересмотр старшими.

ГЛАВА IV | ПОСВЯЩЕНИЕ
4.1. В Тень вписываются через заявку и пять вопросов анкеты.
4.2. Заявку читают от известного админа до старшего модератора.
4.3. Отказ не приговор — через 7 дней можно снова.
4.4. Принятый получает стаж и 14 дней испытания.
4.5. Сломал вайб — вылетает мгновенно.

ГЛАВА V | ОТВЕТСТВЕННОСТЬ ТЕНИ
5.1. Пропал на 14 дней — ступень вниз. На 30 — Тень забывает имя.
5.2. Слив внутренностей круга — вечный бан.
5.3. Монеты — инструмент, не игрушка.
5.4. Трижды превысил полномочия — ранг снимается.
5.5. Уходя, предупреди главу за 3 дня.
5.6. Менять законы могут только глава и зам. главы.
5.7. Программист входит в базу только с разрешения главы."""

STAR_RATE = 100          # 1 звезда = 100 монет
GAME_REWARD_MAX = 1100   # потолок награды за мини-игры
GAME_COOLDOWN = 120
DUEL_SHOOT_TIMEOUT = 10

DUELS = {}
SPL_APPROVED = set()

# ---------- 4. МЕНЮ ----------
def main_menu(uid):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("👤 Профиль", callback_data="m:profile"),
           types.InlineKeyboardButton("💼 Кошелёк", callback_data="m:wallet"))
    kb.add(types.InlineKeyboardButton("⚔️ Дуэль", callback_data="m:duel"),
           types.InlineKeyboardButton("🎰 Казино", callback_data="m:casino"))
    kb.add(types.InlineKeyboardButton("🛒 Магазин", callback_data="m:shop"),
           types.InlineKeyboardButton("🎁 Открыть кейс", callback_data="m:case"))
    kb.add(types.InlineKeyboardButton("💼 Генератор", callback_data="m:gen"),
           types.InlineKeyboardButton("💎 Донаты", callback_data="m:donate"))
    kb.add(types.InlineKeyboardButton("🃏 Мини-игра Дурак", callback_data="m:play_durak"),
           types.InlineKeyboardButton("♟ Мини-игра Шахматы", callback_data="m:play_chess"))
    kb.add(types.InlineKeyboardButton("🧟 Запустить игру", callback_data="m:launch"))
    kb.add(types.InlineKeyboardButton("📜 Устав", callback_data="m:rules"))
    if admin_lvl(uid) > 0 or uid == DEV_ID:
        kb.add(types.InlineKeyboardButton("🛠 Админ-панель", callback_data="m:panel"))
        kb.add(types.InlineKeyboardButton("🎓 Экзамен на повышение", callback_data="m:promote"))
    else:
        kb.add(types.InlineKeyboardButton("📝 Подать заявку", callback_data="m:apply"))
    if uid == DEV_ID:
        kb.add(types.InlineKeyboardButton("🧰 Панель программиста", callback_data="m:dev"))
    return kb

@bot.message_handler(commands=["start", "menu"])
def start(m):
    get_user(m.from_user.id, m.from_user)
    bot.send_message(m.chat.id,
        f"{greeting_text()}! Добро пожаловать на <b>DEAD STREETS</b>! 🏙️\n"
        "Работа: /work • Профессии: /jobs • Топ: /top\n"
        "Казино: /coin /dice /slots /guess • Дуэль: /duel @ник сумма\n"
        "Ограбление: /rob • Банк: /bank • Магазин: /shop\n"
        "Кейсы: /caseopen • Уровень: /level • Донат: /donate • /star\n"
        "Генератор: /gen • Документ: /doc • Устав: /rules\n"
        "Игра: /game • Все команды: /help • Мини-приложение: /app\n"
        "Или жми кнопки ниже:",
        reply_markup=main_menu(m.from_user.id))

@bot.message_handler(commands=["rules"])
def rules_cmd(m):
    bot.send_message(m.chat.id, RULES)

@bot.callback_query_handler(func=lambda c: c.data == "m:rules")
def cb_rules(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, RULES)

@bot.callback_query_handler(func=lambda c: c.data == "m:launch")
def cb_launch(call):
    bot.answer_callback_query(call.id)
    game_cmd(call.message)

@bot.message_handler(commands=["help"])
def help_cmd(m):
    bot.send_message(m.chat.id,
        "📖 <b>Команды DEAD STREETS</b>\n\n"
        "👤 /profile @ник — профиль • /id — свой ID\n"
        "💰 /pay @ник сумма — перевод\n"
        "🔨 /work — работа • /jobs — профессии • /job название\n"
        "🎁 /daily — бонус • /top — топ богачей • /topxp — топ уровней\n"
        "⚔️ /duel @ник сумма — дуэль (кто быстрее нажмёт СТРЕЛЯТЬ)\n"
        "🪙 /coin сумма • 🎲 /dice сумма • 🎰 /slots сумма\n"
        "🎯 /guess ставка число — угадай число (×8)\n"
        "🕵️ /rob — ограбление • 🏦 /bank — вклад\n"
        "🛒 /shop • /buy товар • 🎁 /caseopen\n"
        "💼 /gen [число] — приказ (50–100) • 📄 /doc [число] (100–200)\n"
        "⭐ /level — уровень • 💎 /donate • /star • /dpanel\n"
        "🎮 /game — запустить выживание на экране устройства\n"
        "📜 /rules — устав • 🌆 /app — мини-приложение\n"
        "📝 /apply — заявка в админы\n"
        "🎓 /promote — экзамен на повышение (админы, до 9 ранга)\n\n"
        "🛠 <b>Админам:</b> /panel /adms /warn /warns /unwarn /mute /unmute "
        "/kick /ban /unban /reset /setjob /givecase /give /take /banlist "
        "/apps /accept /reject /bc /donaters\n"
        "🧰 <b>Программисту и главе:</b> /spl — доступ к базе")

@bot.callback_query_handler(func=lambda c: c.data == "m:casino")
def cb_casino(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "🎰 <b>Казино DEAD STREETS</b>\n"
        "🪙 /coin сумма — монетка, шанс 50/50, выигрыш ×2\n"
        "🎲 /dice сумма — кости против бота\n"
        "🎰 /slots сумма — три символа: 3 в ряд ×5, 2 ×2\n"
        "🎯 /guess ставка число — угадай число от 1 до 10, выигрыш ×8")

@bot.callback_query_handler(func=lambda c: c.data == "m:shop")
def cb_shop(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "🛒 Полный список — /shop.\nПокупка: /buy название товара.")

@bot.callback_query_handler(func=lambda c: c.data == "m:case")
def cb_case(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "🎁 Купи кейс в /shop (500 монет) и открывай: /caseopen\n"
        "Шансы: 30% пусто • 40% +200 • 20% +500 • 10% +2000")

@bot.callback_query_handler(func=lambda c: c.data == "m:gen")
def cb_gen(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "💼 /gen [число 50–100] — приказ начальника\n"
        "📄 /doc [число 100–200] — служебный документ")

@bot.callback_query_handler(func=lambda c: c.data == "m:play_durak")
def cb_play_durak(call):
    bot.answer_callback_query(call.id)
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("🃏 Открыть игру Дурак", web_app=WebAppInfo(url=MINIAPP_URL)))
    bot.send_message(call.message.chat.id,
        "🎮 <b>DEAD STREETS | Дурак (мини-игра)</b>\n\n"
        "Режимы: против бота и дуэль на одном устройстве.\n"
        "Сложности: Легко → Нормально → Сложно → Эксперт → ПИЗДА ТЕБЕ.\n"
        "Чем выше сложность — тем больше награда (до 1050 монет).\n"
        "Нажми кнопку ниже, чтобы начать.",
        reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "m:play_chess")
def cb_play_chess(call):
    bot.answer_callback_query(call.id)
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("♟ Открыть игру Шахматы", web_app=WebAppInfo(url=MINIAPP_URL)))
    bot.send_message(call.message.chat.id,
        "♟ <b>DEAD STREETS | Шахматы (мини-игра)</b>\n\n"
        "Полноценные шахматы: шах, мат, пат, превращение пешки.\n"
        "Режимы: против бота и дуэль на одном устройстве.\n"
        "Сложности: Легко → Нормально → Сложно → Эксперт → ПИЗДА ТЕБЕ "
        "(бот просчитывает до 3 ходов вперёд).\n"
        "Награда за победу: до 1050 монет.\n"
        "Нажми кнопку ниже, чтобы начать.",
        reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data == "m:duel")
def cb_duel(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "⚔️ Вызов на дуэль: /duel @ник сумма\n"
        "После принятия — отсчёт 3, 2, 1 и СТРЕЛЯТЬ: кто быстрее нажмёт кнопку, тот и победил 🔫")

# ---------- 5. ПРОФИЛЬ, КОШЕЛЁК, ПЕРЕВОДЫ ----------
def profile_text(uid):
    u = get_user(uid)
    lvl = u[11] // 100
    rank = f" {u[9]} 👑" if u[9] else ""
    arank = f"\n🛠 Админ: {ADMIN_RANKS.get(u[10], '—')}" if u[10] else ""
    prem = ("активен до " + time.strftime("%d.%m.%Y", time.localtime(u[8]))) \
        if is_premium(uid) else "нет"
    nick = f"\n🔗 Юзернейм: @{u[2]}" if u[2] else ""
    return (f"👤 <b>{u[1]}</b>{rank}{nick}\n"
            f"🆔 ID: <code>{u[0]}</code>\n"
            f"⭐ Уровень: {lvl} (опыт {u[11]})\n"
            f"💰 Баланс: {u[3]:,} монет\n"
            f"🏦 В банке: {u[13]:,}\n"
            f"💼 Работа: {u[4] or 'безработный'}\n"
            f"💎 Донат-статус: {prem}{arank}")

def wallet_text(uid):
    u = get_user(uid)
    return (f"💼 <b>Кошелёк {u[1]}</b>\n"
            f"💰 На счету: <b>{u[3]:,}</b> монет\n"
            f"🏦 В банке: <b>{u[13]:,}</b>\n\n"
            "Перевод другу: <code>/pay @ник сумма</code>")

@bot.callback_query_handler(func=lambda c: c.data == "m:profile")
def cb_profile(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, profile_text(call.from_user.id))

@bot.callback_query_handler(func=lambda c: c.data == "m:wallet")
def cb_wallet(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, wallet_text(call.from_user.id))

@bot.message_handler(commands=["profile"])
def profile_cmd(m):
    parts = m.text.split()
    if len(parts) > 1:
        uid, u = resolve_target(parts[1])
        if not u:
            return bot.send_message(m.chat.id,
                f"Игрок {parts[1]} не найден — он должен написать боту /start.")
        return bot.send_message(m.chat.id, profile_text(uid))
    bot.send_message(m.chat.id, profile_text(m.from_user.id))

@bot.message_handler(commands=["id"])
def id_cmd(m):
    if m.reply_to_message:
        uid = m.reply_to_message.from_user.id
        u = get_user(uid, m.reply_to_message.from_user)
        nick = f" (@{u[2]})" if u[2] else ""
        return bot.send_message(m.chat.id,
            f"🆔 ID игрока {u[1]}{nick}: <code>{uid}</code>")
    bot.send_message(m.chat.id, f"🆔 Твой ID: <code>{m.from_user.id}</code>")

@bot.message_handler(commands=["pay"])
def pay(m):
    try:
        parts = m.text.split()
        target, amount = parts[1], int(parts[2])
        sender = get_user(m.from_user.id, m.from_user)
        if amount <= 0:
            return bot.send_message(m.chat.id, "Сумма должна быть больше нуля.")
        if sender[3] < amount:
            return bot.send_message(m.chat.id, "Не хватает монет. 💸")
        uid, tu = resolve_target(target)
        if uid is None:
            return bot.send_message(m.chat.id,
                f"Игрок {target} не найден — он должен написать боту /start.")
        if uid == m.from_user.id:
            return bot.send_message(m.chat.id, "Себе переводить нельзя 🙂")
        add_balance(m.from_user.id, -amount)
        add_balance(uid, amount)
        bot.send_message(m.chat.id,
            f"💸 Перевёл <b>{amount}</b> монет игроку {uname_of(uid)}.")
        try:
            bot.send_message(uid, f"💸 {sender[1]} перевёл тебе {amount} монет!")
        except Exception:
            pass
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: /pay @ник сумма")

# ---------- 6. РАБОТА И БОНУСЫ ----------
def do_work(uid):
    u = get_user(uid)
    if not u[4]:
        return "Сначала выбери профессию: /jobs"
    if time.time() - u[5] < 3600:
        left = int(3600 - (time.time() - u[5]))
        return f"😴 Следующая смена через {left // 60} мин."
    vip = is_premium(uid)
    pay_ = (JOBS[u[4]] + random.randint(-20, 40)) * (2 if vip else 1)
    add_balance(uid, pay_)
    db.execute("UPDATE users SET last_work=? WHERE id=?", (int(time.time()), uid))
    db.commit()
    msg = " (👑 VIP ×2!)" if vip else ""
    return f"🔨 Смена отработана! Заработок: <b>+{pay_}</b> монет{msg}."

def jobs_text():
    return "📜 <b>Профессии</b> (выбрать: /job название):\n" + \
        "\n".join(f"💼 {n} — {p} монет/смена" for n, p in JOBS.items())

def do_daily(uid):
    u = get_user(uid)
    if time.time() - u[6] < 86400:
        left = int(86400 - (time.time() - u[6]))
        return (f"🎁 Бонус уже получен. Следующий через "
                f"{left // 3600} ч. {(left % 3600) // 60} мин.")
    bonus = 400 if is_premium(uid) else 200
    add_balance(uid, bonus)
    db.execute("UPDATE users SET last_daily=? WHERE id=?", (int(time.time()), uid))
    db.commit()
    return f"🎁 Ежедневный бонус: <b>+{bonus}</b> монет!"

@bot.message_handler(commands=["jobs"])
def jobs_cmd(m):
    bot.send_message(m.chat.id, jobs_text())

@bot.message_handler(commands=["job"])
def choose_job(m):
    parts = m.text.split(maxsplit=1)
    if len(parts) < 2 or parts[1].lower() not in JOBS:
        return bot.send_message(m.chat.id, "Такой профессии нет. Список: /jobs")
    db.execute("UPDATE users SET job=? WHERE id=?", (parts[1].lower(), m.from_user.id))
    db.commit()
    bot.send_message(m.chat.id, f"Ты устроился на работу: <b>{parts[1].lower()}</b>! 💼")

@bot.message_handler(commands=["work"])
def work_cmd(m):
    bot.send_message(m.chat.id, do_work(m.from_user.id))

@bot.message_handler(commands=["daily"])
def daily_cmd(m):
    bot.send_message(m.chat.id, do_daily(m.from_user.id))

@bot.message_handler(commands=["top"])
def top_cmd(m):
    rows = db.execute("SELECT name, username, balance, donate_rank FROM users "
                      "WHERE banned=0 ORDER BY balance DESC LIMIT 10").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "Пока пусто — стань первым! 🏆")
    txt = "\n".join(
        f"{i+1}. {('@' + r[1]) if r[1] else r[0]}"
        f"{'👑' if r[3] else ''} — {r[2]:,}" for i, r in enumerate(rows))
    bot.send_message(m.chat.id, f"🏆 <b>Топ богачей:</b>\n{txt}")

@bot.message_handler(commands=["topxp"])
def topxp_cmd(m):
    rows = db.execute("SELECT name, username, xp FROM users "
                      "WHERE banned=0 ORDER BY xp DESC LIMIT 10").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "Опыта пока никто не набрал.")
    txt = "\n".join(
        f"{i+1}. {('@' + r[1]) if r[1] else r[0]} — {r[2]} XP" for i, r in enumerate(rows))
    bot.send_message(m.chat.id, f"⭐ <b>Топ по уровню:</b>\n{txt}")

@bot.message_handler(commands=["level"])
def level_cmd(m):
    u = get_user(m.from_user.id)
    lvl = u[11] // 100
    nxt = (lvl + 1) * 100 - u[11]
    bot.send_message(m.chat.id,
        f"⭐ Твой уровень: <b>{lvl}</b>\n"
        f"Опыт: {u[11]} • До следующего уровня: {nxt} очков")

# ---------- 7. ГЕНЕРАТОР ТЕКСТОВ «НАЧАЛЬНИК» ----------
TOPICS = ["отчёт по продажам", "инвентаризацию склада", "работу с клиентами",
          "чистку подсобки", "график смен", "проверку кассы", "собрание бригады",
          "заявки поставщикам", "охрану территории", "порядок в документах",
          "курс новичков", "ремонт оборудования", "санитарную проверку",
          "план на квартал", "договор с партнёром", "учёт материалов",
          "внешний вид сотрудников", "безопасность объекта",
          "связь с головным офисом", "реорганизацию архива"]
ACTIONS = ["подготовить", "проверить", "согласовать", "сдать", "докладывать",
           "проконтролировать", "оформить", "пересмотреть", "завершить",
           "задокументировать", "довести до конца", "не запускать",
           "ежедневно сверять", "отчитываться по", "не допускать срыва"]
DEADLINES = ["до пятницы", "до конца недели", "до конца смены", "к завтрашнему утру",
             "до 1 числа", "в течение трёх дней", "до конца месяца", "к понедельнику",
             "до конца квартала", "не позднее 18:00"]
PENALTIES = ["замечание в личное дело", "лишение премии", "штраф в размере оклада",
             "понижение в должности", "увольнение по статье",
             "разговор с директором", "вычет из бонуса", "работа в выходные"]
MOTIVES = ["это вопрос выживания компании", "на нас смотрит руководство",
           "конкуренты уже потирают руки", "я не хочу это повторять дважды",
           "репутация фирмы на кону", "у нас нет права на ошибку",
           "клиент не должен увидеть бардак", "проверка может прийти в любой момент"]
OPENINGS = ["Так, слушайте внимательно.", "У меня к вам разговор.",
            "Ставлю вас в известность.", "Внимание, приказ по фирме.",
            "Прежде чем разойдётесь — план на неделю.",
            "Считайте это официальным распоряжением.",
            "Я краток, но жёсток.", "С этого момента."]
ENDINGS = ["Вопросы есть? Вопросов нет — работаем.", "Всё, свободны.",
           "Кто не выполнит — ко мне лично.", "Проверю сам, без исключений.",
           "Время пошло.", "Отчёт на моём столе в срок."]

BOSSTMPL = [
    "Ответственные за {topic} обязаны {action} {deadline}.",
    "Ставлю задачу: {action} {topic} {deadline} — без переносов.",
    "Пункт первый: {topic} должна быть закрыта {deadline}, точка.",
    "Если {topic} сорвётся — последует {penalty}, без вариантов.",
    "Не доводите дело до того, чтобы {topic} легла на мой стол с браком.",
    "Напоминаю: {topic} — не просьба, а поручение, мотивация простая — {motive}.",
    "Требую {action} {topic} и доложить мне лично до конца дня.",
    "Каждый, кто причастен к {topic}, сдаёт мне список выполненного {deadline}.",
    "Провал по {topic} приравнивается к {penalty}.",
    "Считайте, что {topic} — приоритет недели, всё остальное подождёт.",
    "Старшие по направлению докладывают мне ход работ каждый день.",
    "Кто не успевает — поднимает руку заранее, а не после дедлайна.",
    "Двойная проверка: исполнитель проверяет, старший — перепроверяет.",
    "Ни одного оправдания после {deadline} я слушать не буду.",
    "Если план рискует сорваться — звонок мне до истечения срока.",
    "Памятуйте: это на контроле у генерального — мотивация {motive}.",
    "Ведите журнал: кто, что и когда сделал, — {deadline} на стол.",
    "Отчёт в письменном виде, голосовые и «на словах» не считаются.",
    "Итог подводим {deadline}, итоговые таблицы — мне.",
    "Срыв сроков = {penalty}, оспариванию не подлежит.",
]

def gen_boss_sentences(n):
    sents, out = set(), []
    guard = 0
    while len(out) < n and guard < n * 60:
        s = random.choice(BOSSTMPL).format(
            topic=random.choice(TOPICS), action=random.choice(ACTIONS),
            deadline=random.choice(DEADLINES), penalty=random.choice(PENALTIES),
            motive=random.choice(MOTIVES))
        if s not in sents:
            sents.add(s); out.append(s)
        guard += 1
    return out[:n]

def send_long(chat_id, text):
    while text:
        chunk = text[:3500]
        cut = chunk.rfind("\n")
        if cut > 1000:
            chunk = chunk[:cut]
        bot.send_message(chat_id, chunk)
        text = text[len(chunk):].lstrip("\n")
        time.sleep(0.4)

@bot.message_handler(commands=["gen"])
def gen_cmd(m):
    parts = m.text.split()
    n = random.randint(50, 100)
    if len(parts) > 1 and parts[1].isdigit():
        n = max(50, min(100, int(parts[1])))
    body = gen_boss_sentences(n)
    text = (f"💼 <b>ПРИКАЗ №{random.randint(100, 999)}</b>\n"
            f"От: начальник DEAD STREETS\nКому: всему персоналу\n"
            f"Дата: {time.strftime('%d.%m.%Y')}\n\n"
            + random.choice(OPENINGS) + "\n\n"
            + " ".join(body) + "\n\n" + random.choice(ENDINGS))
    send_long(m.chat.id, text)

@bot.message_handler(commands=["doc"])
def doc_cmd(m):
    parts = m.text.split()
    n = random.randint(100, 200)
    if len(parts) > 1 and parts[1].isdigit():
        n = max(100, min(200, int(parts[1])))
    body = gen_boss_sentences(n)
    half = len(body) // 2
    text = (f"📄 <b>СЛУЖЕБНАЯ ЗАПИСКА №{random.randint(1000, 9999)}</b>\n"
            f"Отправитель: администрация DEAD STREETS\n"
            f"Получатель: руководство и персонал\n"
            f"Дата: {time.strftime('%d.%m.%Y')}\n\n"
            f"<b>Раздел 1. Общие положения.</b>\n\n"
            + " ".join(body[:half]) +
            f"\n\n<b>Раздел 2. Ответственность и контроль.</b>\n\n"
            + " ".join(body[half:]) +
            f"\n\n<b>Заключение:</b> документ вступает в силу немедленно.\n"
            f"Подпись: начальник DEAD STREETS _______\n"
            + random.choice(ENDINGS))
    send_long(m.chat.id, text)

# ---------- 8. КАЗИНО ----------
def take_bet(m, uid):
    try:
        bet = int(m.text.split()[1])
        u = get_user(uid)
        if bet <= 0 or u[3] < bet:
            bot.send_message(m.chat.id, f"Ставка не по карману. Баланс: {u[3]:,}. 💸")
            return None
        return bet
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: команда сумма")
        return None

@bot.message_handler(commands=["coin"])
def coin_cmd(m):
    bet = take_bet(m, m.from_user.id)
    if bet is None: return
    add_balance(m.from_user.id, -bet)
    if random.random() < 0.5:
        add_balance(m.from_user.id, bet * 2)
        bot.send_message(m.chat.id, f"🪙 Выпала решка — <b>победа!</b> +{bet} монет.")
    else:
        bot.send_message(m.chat.id, f"🪙 Выпал орёл — ставка {bet} сгорела.")

@bot.message_handler(commands=["dice"])
def dice_cmd(m):
    bet = take_bet(m, m.from_user.id)
    if bet is None: return
    add_balance(m.from_user.id, -bet)
    p, b = random.randint(1, 6), random.randint(1, 6)
    if p > b:
        add_balance(m.from_user.id, bet * 2)
        res = f"🎉 {p} против {b} — победа! +{bet} монет."
    elif p == b:
        add_balance(m.from_user.id, bet)
        res = f"🤝 Ничья {p}:{b} — ставка возвращается."
    else:
        res = f"💸 {p} против {b} — бот забрал ставку."
    bot.send_message(m.chat.id, f"🎲 Ты: {p} • Бот: {b}\n{res}")

@bot.message_handler(commands=["guess"])
def guess_cmd(m):
    try:
        parts = m.text.split()
        bet, num = int(parts[1]), int(parts[2])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /guess ставка число (от 1 до 10)")
    if not 1 <= num <= 10:
        return bot.send_message(m.chat.id, "Число — от 1 до 10.")
    u = get_user(m.from_user.id, m.from_user)
    if bet <= 0 or u[3] < bet:
        return bot.send_message(m.chat.id, f"Ставка не по карману. Баланс: {u[3]:,}. 💸")
    add_balance(m.from_user.id, -bet)
    secret = random.randint(1, 10)
    if num == secret:
        win = bet * 8
        add_balance(m.from_user.id, win)
        bot.send_message(m.chat.id,
            f"🎯 Ты угадал! Было число <b>{secret}</b>.\n"
            f"Выигрыш: <b>+{win}</b> монет (×8)! 💎")
    else:
        bot.send_message(m.chat.id,
            f"🎯 Не угадал. Было число <b>{secret}</b>.\n"
            f"Ставка {bet} сгорела. Город не жалеет никого.")

SLOT_SYMS = ["🍒", "🍋", "💎", "7️⃣", "🎰"]

@bot.message_handler(commands=["slots"])
def slots_cmd(m):
    bet = take_bet(m, m.from_user.id)
    if bet is None: return
    add_balance(m.from_user.id, -bet)
    roll = [random.choice(SLOT_SYMS) for _ in range(3)]
    line = " ".join(roll)
    if roll[0] == roll[1] == roll[2]:
        add_balance(m.from_user.id, bet * 5)
        bot.send_message(m.chat.id, f"🎰 {line}\n🔥 <b>ДЖЕКПОТ!</b> +{bet*4} монет!")
    elif roll[0] == roll[1] or roll[1] == roll[2] or roll[0] == roll[2]:
        add_balance(m.from_user.id, bet * 2)
        bot.send_message(m.chat.id, f"🎰 {line}\n✅ Две в ряд! +{bet} монет.")
    else:
        bot.send_message(m.chat.id, f"🎰 {line}\n💸 Пусто. Ставка {bet} сгорела.")

# ---------- 8а. ДУЭЛЬ ----------
@bot.message_handler(commands=["duel"])
def duel_cmd(m):
    if m.chat.id in DUELS and not DUELS[m.chat.id].get("finished", True):
        return bot.send_message(m.chat.id,
            "Дуэль уже ждёт ответа в этом чате — дождись её окончания.")
    try:
        target_arg, amount = m.text.split()[1], int(m.text.split()[2])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id,
            "⚔️ <b>Вызов на дуэль:</b> /duel @ник сумма\n"
            "Оба ставят монеты, победитель забирает банк.")
    if amount <= 0:
        return bot.send_message(m.chat.id, "Сумма должна быть больше нуля.")
    uid, tu = resolve_target(target_arg)
    if not tu:
        return bot.send_message(m.chat.id,
            f"Игрок {target_arg} не найден — он должен написать боту /start.")
    if uid == m.from_user.id:
        return bot.send_message(m.chat.id, "Драться с самим собой? Это к зеркалу 🙂")
    a, b = get_user(m.from_user.id, m.from_user), get_user(uid)
    if a[3] < amount or b[3] < amount:
        return bot.send_message(m.chat.id, "У одного из бойцов не хватает монет.")

    duel = {"id": f"{m.chat.id}_{int(time.time())}",
            "challenger": m.from_user.id, "target": uid,
            "target_uname": tu[2], "amount": amount,
            "stage": "invite", "finished": False}
    DUELS[m.chat.id] = duel

    bot.send_message(m.chat.id,
        f"Вы вызвали на дуэль этого человека @{tu[2] or tu[1]}.")
    time.sleep(1)

    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("Принять ✅", callback_data=f"duel:yes:{duel['id']}"),
           types.InlineKeyboardButton("Отказаться ❌", callback_data=f"duel:no:{duel['id']}"))
    bot.send_message(m.chat.id,
        f"{greeting_text()}, <b>@{tu[2] or tu[1]}</b>!\n\n"
        f"Вам пришло приглашение на дуэль от <b>{m.from_user.first_name}</b>.\n"
        f"Ставка: <b>{amount}</b> монет с каждого. Победитель забирает банк.\n\n"
        f"Вы его примите или откажитесь?",
        reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("duel:"))
def duel_cb(call):
    chat_id = call.message.chat.id
    d = DUELS.get(chat_id)
    if not d or d["finished"]:
        return bot.answer_callback_query(call.id, "Вызов уже неактуален")
    _, act, duel_id = call.data.split(":")
    if duel_id != d["id"]:
        return bot.answer_callback_query(call.id, "Вызов уже неактуален")
    if call.from_user.id != d["target"]:
        return bot.answer_callback_query(call.id, "Это вызов не тебе!")

    if act == "no":
        bot.answer_callback_query(call.id, "Отказано")
        try:
            bot.edit_message_text(
                f"❌ @{d['target_uname']} отказался от дуэли.",
                chat_id, call.message.message_id)
        except Exception:
            pass
        d["finished"] = True
        return

    if d["stage"] != "invite":
        return bot.answer_callback_query(call.id, "Дуэль уже началась")

    add_balance(d["challenger"], -d["amount"])
    add_balance(d["target"], -d["amount"])
    d["stage"] = "countdown"
    bot.answer_callback_query(call.id, "Принято!")
    try:
        bot.edit_message_text(
            f"@{d['target_uname']} принял ваш запрос!\nДуэль начнётся через...",
            chat_id, call.message.message_id)
    except Exception:
        pass
    threading.Thread(target=duel_countdown, args=(chat_id, d), daemon=True).start()

def duel_countdown(chat_id, d):
    try:
        for n in ("3", "2", "1"):
            time.sleep(1)
            bot.send_message(chat_id, f"⏳ <b>{n}</b>")
        time.sleep(2)
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(
            "🔫 СТРЕЛЯТЬ!!!!", callback_data=f"duel:shoot:{d['id']}"))
        bot.send_message(chat_id,
            "💥 <b>СЕЙЧАСТ!!!!</b>\n<b>СТРЕЛЯТЬ 🔫!!!!</b>", reply_markup=kb)
        d["stage"] = "shoot"
        time.sleep(DUEL_SHOOT_TIMEOUT)
        if not d["finished"]:
            add_balance(d["challenger"], d["amount"])
            add_balance(d["target"], d["amount"])
            bot.send_message(chat_id,
                f"⌛ Никто не выстрелил. Ничья — ставки возвращены "
                f"({d['amount']} монет каждому).")
            d["finished"] = True
    except Exception as e:
        print("Ошибка дуэли:", e)
        d["finished"] = True

@bot.callback_query_handler(func=lambda c: c.data.startswith("duel:shoot:"))
def duel_shoot(call):
    chat_id = call.message.chat.id
    d = DUELS.get(chat_id)
    if not d or d["finished"] or d["stage"] != "shoot":
        return bot.answer_callback_query(call.id)
    if call.from_user.id not in (d["challenger"], d["target"]):
        return bot.answer_callback_query(call.id, "Ты не участник дуэли!")
    d["finished"] = True
    winner = call.from_user.id
    add_balance(winner, d["amount"] * 2)
    wn = get_user(winner)[1]
    bot.answer_callback_query(call.id, "Пиф-паф!")
    try:
        bot.edit_message_text(
            f"🔫 Пиф-паф!\n\n"
            f"🏆 <b>{wn}</b> выстрелил первым и победил!\n"
            f"Банк забран: <b>{d['amount'] * 2}</b> монет.",
            chat_id, call.message.message_id)
    except Exception:
        pass

@bot.message_handler(commands=["rob"])
def rob_cmd(m):
    u = get_user(m.from_user.id, m.from_user)
    if u[7]:
        return bot.send_message(m.chat.id, "Ты забанен — улица тебя не слышит.")
    left = int(3600 - (time.time() - u[15]))
    if left > 0:
        return bot.send_message(m.chat.id,
            f"🕵️ Полиция тебя пасует. Следующее ограбление через {left // 60} мин.")
    db.execute("UPDATE users SET last_rob=? WHERE id=?", (int(time.time()), m.from_user.id))
    db.commit()
    if random.random() < 0.45:
        gain = random.randint(100, 400)
        add_balance(m.from_user.id, gain)
        bot.send_message(m.chat.id,
            f"🕵️ Удачный налёт! В кармане <b>+{gain}</b> монет. Замели? Нет.")
    else:
        loss = min(random.randint(80, 250), u[3])
        add_balance(m.from_user.id, -loss)
        bot.send_message(m.chat.id,
            f"🚨 Патруль накрыл! Отдал {loss} монет и исчез в темноте.")

@bot.message_handler(commands=["bank"])
def bank_cmd(m):
    parts = m.text.split()
    u = get_user(m.from_user.id, m.from_user)
    if len(parts) >= 3 and parts[1] == "put":
        try:
            amt = int(parts[2])
        except ValueError:
            return bot.send_message(m.chat.id, "Формат: /bank put сумма")
        if amt <= 0 or u[3] < amt:
            return bot.send_message(m.chat.id, "Не хватает монет или сумма неверная.")
        add_balance(m.from_user.id, -amt)
        db.execute("UPDATE users SET bank=?, bank_until=? WHERE id=?",
                   (u[13] + amt, int(time.time()) + 43200, m.from_user.id))
        db.commit()
        return bot.send_message(m.chat.id,
            f"🏦 Вложил {amt} монет. Через 12 часов заберёшь с +10%: /bank take")
    if len(parts) >= 2 and parts[1] == "take":
        if u[13] <= 0:
            return bot.send_message(m.chat.id, "Вклад пуст.")
        if time.time() < u[14]:
            left = int(u[14] - time.time())
            return bot.send_message(m.chat.id,
                f"⏳ Вклад ещё созревает: {left // 3600} ч. {(left % 3600) // 60} мин.")
        payout = int(u[13] * 1.1)
        add_balance(m.from_user.id, payout)
        db.execute("UPDATE users SET bank=0 WHERE id=?", (m.from_user.id,))
        db.commit()
        return bot.send_message(m.chat.id,
            f"🏦 Забрал вклад с процентами: <b>+{payout}</b> монет!")
    bot.send_message(m.chat.id,
        f"🏦 <b>Банк</b>\nНа вкладе: {u[13]:,} монет\nСтавка: +10% за 12 часов\n\n"
        f"Вложить: /bank put сумма • Забрать: /bank take")

# ---------- 9. МАГАЗИН ----------
STORE = {
    "чай": (100, "🍵"), "кофе": (300, "☕"), "конфеты": (120, "🍬"),
    "мороженое": (150, "🍦"), "шоколад": (200, "🍫"), "кола": (130, "🥤"),
    "вода": (80, "💧"), "спрайт": (140, "🥤"), "бутерброд": (180, "🥪"),
    "хот-дог": (220, "🌭"), "шаурма": (350, "🌯"), "пицца": (500, "🍕"),
    "бургер": (400, "🍔"), "кейс": (500, "🎁"),
}

def shop_text():
    lines = [f"{em} {name} — {price} монет" for name, (price, em) in STORE.items()]
    return "🛒 <b>Магазин DEAD STREETS</b>\nПокупка: /buy название товара\n\n" + "\n".join(lines)

@bot.message_handler(commands=["shop"])
def shop_cmd(m):
    bot.send_message(m.chat.id, shop_text())

@bot.message_handler(commands=["buy"])
def buy_item(m):
    try:
        item = m.text.split(maxsplit=1)[1].lower()
    except IndexError:
        return bot.send_message(m.chat.id, "Формат: /buy товар. Список: /shop")
    if item not in STORE:
        return bot.send_message(m.chat.id, "Такого товара нет. Список: /shop")
    price, em = STORE[item]
    u = get_user(m.from_user.id, m.from_user)
    if u[3] < price:
        return bot.send_message(m.chat.id,
            f"На «{item}» не хватает. Нужно {price}, у тебя {u[3]:,}. 💸")
    add_balance(m.from_user.id, -price)
    if item == "кофе":
        db.execute("UPDATE users SET last_work=0 WHERE id=?", (m.from_user.id,))
        db.commit()
        bot.send_message(m.chat.id, "☕ Кофе выпит — кулдаун работы сброшен!")
    elif item == "кейс":
        db.execute("UPDATE users SET cases=cases+1 WHERE id=?", (m.from_user.id,))
        db.commit()
        bot.send_message(m.chat.id, "🎁 Кейс куплен! Открывай: /caseopen")
    else:
        add_xp(m.from_user.id, 10)
        bot.send_message(m.chat.id, f"{em} {item} — вкусно! +10 опыта. Приятного аппетита!")

@bot.message_handler(commands=["caseopen"])
def caseopen_cmd(m):
    u = get_user(m.from_user.id, m.from_user)
    if u[12] < 1:
        return bot.send_message(m.chat.id, "Нет кейсов. Купи в /shop за 500 монет.")
    db.execute("UPDATE users SET cases=cases-1 WHERE id=?", (m.from_user.id,))
    db.commit()
    r = random.random()
    if r < 0.30:
        bot.send_message(m.chat.id, "🎁 Кейс открыт… там пусто. Бывает. 😔")
    elif r < 0.70:
        add_balance(m.from_user.id, 200)
        bot.send_message(m.chat.id, "🎁 Кейс открыт: <b>+200</b> монет!")
    elif r < 0.90:
        add_balance(m.from_user.id, 500)
        bot.send_message(m.chat.id, "🎁 Кейс открыт: <b>+500</b> монет! 🔥")
    else:
        add_balance(m.from_user.id, 2000)
        bot.send_message(m.chat.id,
            "🎁 КЕЙС ДЖЕКПОТА! <b>+2000</b> монет! 💎 Город аплодирует.")

# ---------- 10. НАГРАДЫ ИЗ МИНИ-ПРИЛОЖЕНИЯ ----------
@bot.message_handler(content_types=["web_app_data"])
def handle_web_app_data(message):
    raw = message.web_app_data.data or ""
    user_id = message.from_user.id
    get_user(user_id, message.from_user)

    if raw.startswith("buy:"):
        name = raw[4:].strip()
        if name not in TIERS:
            bot.send_message(message.chat.id, "Такого ранга нет.")
            return
        stars, days, renew = TIERS[name]
        u = get_user(user_id)
        is_renewal = (u[9] == name and is_premium(user_id))
        price = renew if (is_renewal and renew) else stars
        kind = "renew" if (is_renewal and renew) else "new"
        try:
            bot.send_invoice(
                message.chat.id,
                title=f"Ранг {name}" + (" (продление)" if kind == "renew" else ""),
                description=f"Статус «{name}» на {days} дней + ×2 к работе и бонусу",
                payload=f"tier:{name}:{days}:{kind}",
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label=name, amount=price)])
        except Exception as e:
            bot.send_message(message.chat.id, f"Не удалось открыть счёт: {e}")
        return

    try:
        data = json.loads(raw)
    except Exception:
        return

    DIFF_LABEL = {"easy": "Легко", "normal": "Нормально", "hard": "Сложно",
                  "expert": "Эксперт", "hell": "ПИЗДА ТЕБЕ"}

    if data.get("type") in ("durak_win", "chess_win"):
        now = int(time.time())
        u = get_user(user_id)
        if u[16] and (now - u[16]) < GAME_COOLDOWN:
            left = GAME_COOLDOWN - (now - u[16])
            return bot.send_message(message.chat.id,
                f"⏳ Награда за партию на перезарядке: {left} сек.")
        reward = min(int(data.get("score", 0)), GAME_REWARD_MAX)
        diff = data.get("diff", "normal")
        add_balance(user_id, reward)
        add_xp(user_id, 10)
        db.execute("UPDATE users SET last_game_win=? WHERE id=?", (now, user_id))
        db.commit()
        diff_txt = DIFF_LABEL.get(diff, diff)
        name_game = "Дурака" if data["type"] == "durak_win" else "шахматы"
        bot.send_message(message.chat.id,
            f"🎮 Партия ({name_game}, {diff_txt}) завершена!\n"
            f"🏆 Награда: <b>+{reward:,}</b> монет • +10 опыта\n"
            f"💰 Баланс: {get_user(user_id)[3]:,} монет")
        return

    if data.get("type") == "monster_kill":
        reward = min(int(data.get("reward", 0)), 400)
        add_balance(user_id, reward)
        add_xp(user_id, 15)
        bot.send_message(message.chat.id,
            f"⚔️ Тварь «{data.get('monster', '?')}» повержена!\n"
            f"🏆 Награда: <b>+{reward:,}</b> монет • +15 опыта\n"
            f"💰 Баланс: {get_user(user_id)[3]:,} монет")
        return

    if data.get("type") == "monster_lose":
        add_balance(user_id, -50)
        bot.send_message(message.chat.id, "☠️ Тварь оказалась сильнее. -50 монет на лечение.")
        return

    if data.get("type") == "quest_win":
        bonus = min(int(data.get("bonus", 200)), 600)
        eggs = int(data.get("eggs", 0))
        add_balance(user_id, bonus)
        add_xp(user_id, 100)
        msg = (f"📖 <b>ПОРТАЛ ЗАКРЫТ!</b>\n"
               f"Боссов повержено: {data.get('bosses', 0)}\n"
               f"Пасхалок собрано: {eggs}/5\n"
               f"🏆 Награда: <b>+{bonus:,}</b> монет • +100 опыта")
        if eggs >= 5:
            msg += "\n🥚 Ты нашёл все рисунки. Город запомнит того, кто смотрел на стены."
        bot.send_message(message.chat.id, msg)
        return

# ---------- 11. ДОНАТЫ (Telegram Stars) ----------
@bot.callback_query_handler(func=lambda c: c.data == "m:donate")
def cb_donate(call):
    bot.answer_callback_query(call.id)
    donate_menu(call.message.chat.id, call.from_user.id)

@bot.message_handler(commands=["donate"])
def donate_cmd(m):
    donate_menu(m.chat.id, m.from_user.id)

def donate_menu(chat_id, uid):
    u = get_user(uid)
    kb = types.InlineKeyboardMarkup(row_width=2)
    for name, (stars, days, renew) in TIERS.items():
        if u[9] == name and is_premium(uid) and renew:
            kb.insert(types.InlineKeyboardButton(
                f"🔄 {name} — продлить {renew}⭐", callback_data=f"buy:{name}"))
        else:
            kb.insert(types.InlineKeyboardButton(
                f"{name} — {stars}⭐ ({days} дн.)", callback_data=f"buy:{name}"))
    bot.send_message(chat_id,
        "💎 <b>Ранги DEAD STREETS</b>\n"
        "Первый раз — полная цена, продление — доплата.\n"
        f"Текущий ранг: <b>{u[9] or 'нет'}</b>\nВыбери уровень:",
        reply_markup=kb)

@bot.message_handler(commands=["star"])
def star_cmd(m):
    stars = 5
    try:
        bot.send_invoice(
            m.chat.id,
            title="Пополнение баланса DEAD STREETS",
            description=f"1 звезда = {STAR_RATE} монет. Купи {stars} звёзд — "
                        f"получи {stars * STAR_RATE} монет!",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=f"{stars} ⭐", amount=stars)],
            start_parameter="ds_star_topup",
            payload=json.dumps({"kind": "topup", "stars": stars}))
    except Exception as e:
        bot.send_message(m.chat.id, f"⚠️ Не удалось открыть счёт: {e}")

@bot.callback_query_handler(func=lambda c: c.data.startswith("buy:"))
def buy_tier(call):
    name = call.data[4:]
    if call.message.chat.type != "private":
        bot.answer_callback_query(call.id, "Счёт работает только в личке с ботом!")
        return
    if name not in TIERS:
        return bot.answer_callback_query(call.id, "Такого ранга нет")
    stars, days, renew = TIERS[name]
    u = get_user(call.from_user.id)
    is_renewal = (u[9] == name and is_premium(call.from_user.id))
    price = renew if (is_renewal and renew) else stars
    kind = "renew" if (is_renewal and renew) else "new"
    bot.answer_callback_query(call.id)
    try:
        bot.send_invoice(
            call.message.chat.id,
            title=f"Ранг {name}" + (" (продление)" if kind == "renew" else ""),
            description=f"Статус «{name}» на {days} дней + ×2 к работе и бонусу",
            payload=f"tier:{name}:{days}:{kind}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=name, amount=price)])
    except Exception as e:
        bot.send_message(call.message.chat.id, f"⚠️ Не удалось открыть счёт: {e}")

@bot.pre_checkout_query_handler(func=lambda q: True)
def checkout(q):
    bot.answer_pre_checkout_query(q.id, ok=True)

@bot.message_handler(content_types=["successful_payment"])
def paid(m):
    sp = m.successful_payment
    payload = sp.invoice_payload
    uid = m.from_user.id
    get_user(uid, m.from_user)

    if payload.startswith("tier:"):
        _, name, days_s, kind = payload.split(":")
        days = int(days_s)
        u = get_user(uid)
        base = u[8] if u[8] > time.time() else int(time.time())
        new_time = base + days * 86400
        db.execute("UPDATE users SET premium_until=?, donate_rank=? WHERE id=?",
                   (new_time, name, uid))
        db.commit()
        bot.send_message(m.chat.id,
            f"🎉 Готово! Ранг <b>{name}</b> активен до "
            f"{time.strftime('%d.%m.%Y %H:%M', time.localtime(new_time))}")
        try:
            bot.send_message(DEV_ID,
                f"💰 Донат: {name} ({'продление' if kind == 'renew' else 'новый'}) "
                f"— {sp.total_amount}⭐ от {uname_of(uid)}")
        except Exception:
            pass
        return

    try:
        pd = json.loads(payload)
        stars = pd["stars"]
    except Exception:
        stars = sp.total_amount
    coins = stars * STAR_RATE
    add_balance(uid, coins)
    bot.send_message(m.chat.id,
        f"✅ <b>Оплата успешна!</b>\n"
        f"💳 Оплачено: {stars} ⭐ звёзд\n"
        f"💰 Начислено: {coins:,} монет\n"
        f"Баланс: {get_user(uid)[3]:,}")
    try:
        bot.send_message(DEV_ID, f"💰 Пополнение: {stars}⭐ от {uname_of(uid)}")
    except Exception:
        pass

# ---------- 12. ДОНАТ-ПАНЕЛЬ ----------
@bot.message_handler(commands=["dpanel"])
def dpanel_cmd(m):
    dpanel(m.chat.id, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data == "m:dpanel")
def cb_dpanel(call):
    bot.answer_callback_query(call.id)
    dpanel(call.message.chat.id, call.from_user.id)

def dpanel(chat_id, uid):
    u = get_user(uid)
    if not is_premium(uid):
        return bot.send_message(chat_id,
            "👑 <b>Донат-панель</b>\nУ тебя пока нет ранга.\n"
            "Купи его в разделе «💎 Донаты» — и панель оживёт!")
    left = int(u[8] - time.time())
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("💎 Купить/продлить ранг", callback_data="m:donate"))
    kb.add(types.InlineKeyboardButton("👤 Профиль", callback_data="m:profile"))
    bot.send_message(chat_id,
        f"👑 <b>Донат-панель</b>\nРанг: <b>{u[9]}</b>\n"
        f"Осталось: <b>{left // 86400} дн. {(left % 86400) // 3600} ч.</b>\n\n"
        f"Активные бонусы:\n• ×2 к работе и ежедневному бонусу\n"
        f"• 👑 рядом с ником в топе\n• доступ к этой панели",
        reply_markup=kb)

# ---------- 13. АДМИН-ПАНЕЛЬ И ЗАЯВКИ ----------
@bot.message_handler(commands=["panel"])
def panel_cmd(m):
    admin_panel(m.chat.id, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data == "m:panel")
def cb_panel(call):
    bot.answer_callback_query(call.id)
    admin_panel(call.message.chat.id, call.from_user.id)

def admin_panel(chat_id, uid):
    lvl = admin_lvl(uid)
    if lvl < 1 and uid != DEV_ID:
        return bot.send_message(chat_id,
            "🚫 Нет доступа.\nХочешь стать админом — подай заявку: /apply")
    show = lvl if lvl >= 1 else 12
    perms = []
    for i in range(1, show + 1):
        perms += PERMS.get(i, [])
    rank_name = ADMIN_RANKS.get(lvl, "разработчик")
    bot.send_message(chat_id,
        f"🛠 <b>Админ-панель DEAD STREETS</b>\nТвой ранг: <b>{rank_name}</b>\n\n"
        f"📊 <b>Лимиты мест:</b>\n" + "\n".join(quota_str(i) for i in range(1, 13)) +
        "\n\nДоступно:\n" + "\n".join(perms))

APP_QS = [
    ("1/5. Был ли у вас опыт (модерации/админки/ботов)?", "yn"),
    ("2/5. Вы разбираетесь в админ-панели?", "yn"),
    ("3/5. Знаете ли вы правила группы?", "yn"),
    ("4/5. Представь, что в чате кто-то устроил волну оффтопа и сорвал "
     "обсуждение лора — как ты быстро восстановишь порядок, не ломая "
     "«теневой» вайб группы?", "text"),
    ("5/5. Назови одно правило, которое ты будешь модерировать строже всего, "
     "и коротко объясни, почему именно оно держит атмосферу улиц в DEAD STREETS.", "text"),
]
APP_STATE = {}

def start_application(chat_id, uid):
    u = get_user(uid)
    if u[10]:
        return bot.send_message(chat_id, "У тебя уже есть админ-ранг — заявка не нужна 🙂")
    row = db.execute("SELECT id FROM apps WHERE user_id=? AND status='new'", (uid,)).fetchone()
    if row:
        return bot.send_message(chat_id, "Твоя заявка уже на рассмотрении. ⏳")
    APP_STATE[uid] = {"step": 0, "answers": []}
    q, qtype = APP_QS[0]
    hint = "\n\n(ответ: да или нет)" if qtype == "yn" else \
        "\n\n(ответь развёрнуто, минимум 20 символов)"
    bot.send_message(chat_id,
        f"📝 <b>Заявка в админы DEAD STREETS</b>\n"
        f"Я задам 5 вопросов. На первые три отвечай «да» или «нет», "
        f"на четвёртый и пятый — текстом.\n\n{q}{hint}")

def finish_application(uid):
    st = APP_STATE.pop(uid)
    u = get_user(uid)
    lines = []
    for i, (q, qtype) in enumerate(APP_QS):
        lines.append(f"❓ {q}\n💬 Ответ: {st['answers'][i]}")
    full_text = "\n\n".join(lines)
    db.execute("INSERT INTO apps(user_id, name, text) VALUES(?,?,?)", (uid, u[1], full_text))
    db.commit()
    nick = f" (@{u[2]})" if u[2] else f" (ID {uid})"
    notify = f"📥 <b>Новая заявка на админство!</b>\nОт: {u[1]}{nick}\n\n{full_text}"
    for (aid,) in db.execute(
            "SELECT id FROM users WHERE admin_level>=3 AND admin_level<=7").fetchall():
        try:
            bot.send_message(aid, notify)
        except Exception:
            pass
    try:
        bot.send_message(DEV_ID, notify)
    except Exception:
        pass
    return ("✅ <b>Заявка отправлена!</b>\n"
            "Её увидят модераторы от «известного админа» до «старшего модератора». "
            "Ждём решения.")

@bot.message_handler(commands=["apply"])
def apply_cmd(m):
    start_application(m.chat.id, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data == "m:apply")
def cb_apply(call):
    bot.answer_callback_query(call.id)
    start_application(call.message.chat.id, call.from_user.id)

@bot.message_handler(
    func=lambda m: m.from_user.id in APP_STATE and not (m.text or "").startswith("/"))
def app_answer(m):
    st = APP_STATE[m.from_user.id]
    q, qtype = APP_QS[st["step"]]
    text = (m.text or "").strip()
    if qtype == "yn":
        t = text.lower().strip("!. ")
        if t not in ("да", "нет"):
            return bot.send_message(m.chat.id, "Отвечай «да» или «нет».")
        st["answers"].append(t)
    else:
        if len(text) < 20:
            return bot.send_message(m.chat.id, "Напиши подробнее — минимум 20 символов.")
        st["answers"].append(text)
    st["step"] += 1
    if st["step"] >= len(APP_QS):
        bot.send_message(m.chat.id, finish_application(m.from_user.id))
    else:
        nq, ntype = APP_QS[st["step"]]
        hint = "\n\n(ответ: да или нет)" if ntype == "yn" else \
            "\n\n(ответь развёрнуто, минимум 20 символов)"
        bot.send_message(m.chat.id, f"Принято! Следующий вопрос:\n\n{nq}{hint}")

@bot.message_handler(commands=["apps"])
def apps_cmd(m):
    if admin_lvl(m.from_user.id) < 3 and m.from_user.id != DEV_ID: return
    rows = db.execute("SELECT id, user_id, name, text FROM apps WHERE status='new'").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "📥 Новых заявок нет.")
    lines = []
    for r in rows:
        un = get_user(r[1])[2]
        lines.append(f"#{r[0]} | {r[2]} ({'@' + un if un else 'ID ' + str(r[1])})\n💬 {r[3][:600]}")
    bot.send_message(m.chat.id, "📥 <b>Заявки на админство:</b>\n\n" + "\n\n".join(lines))

@bot.message_handler(commands=["accept", "reject"])
def review_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 3 and lvl != 12 and m.from_user.id != DEV_ID: return
    try:
        app_id = int(m.text.split()[1])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /accept номер_заявки")
    row = db.execute("SELECT user_id, name, status FROM apps WHERE id=?", (app_id,)).fetchone()
    if not row or row[2] != "new":
        return bot.send_message(m.chat.id, "Такой заявки нет или она уже рассмотрена.")
    ok = m.text.startswith("/accept")
    if ok:
        if quota_free(1) <= 0:
            return bot.send_message(m.chat.id,
                f"⛔ Мест на ранге «стажёр» нет ({QUOTA[1]}/{QUOTA[1]}).\n"
                f"Сначала кто-то должен покинуть ранг.")
        db.execute("UPDATE apps SET status=?, reviewed_by=? WHERE id=?",
                   ("accepted", m.from_user.id, app_id))
        db.commit()
        get_user(row[0])
        db.execute("UPDATE users SET admin_level=1 WHERE id=?", (row[0],))
        db.commit()
        bot.send_message(m.chat.id,
            f"✅ Заявка #{app_id} принята. {uname_of(row[0])} — стажёр.")
        try:
            bot.send_message(row[0], "🎉 Поздравляем! Тебя приняли стажёром. /panel")
        except Exception:
            pass
    else:
        db.execute("UPDATE apps SET status=?, reviewed_by=? WHERE id=?",
                   ("rejected", m.from_user.id, app_id))
        db.commit()
        bot.send_message(m.chat.id, f"❌ Заявка #{app_id} отклонена.")
        try:
            bot.send_message(row[0], "К сожалению, твоя заявка отклонена.")
        except Exception:
            pass

# ---------- 14. ЭКЗАМЕН НА ПОВЫШЕНИЕ ----------
ADV_QS = [
    "1/10. В группе одновременно начался массовый флуд, кто-то выложил запрещённый "
    "контент, а несколько пользователей пишут в личку админу «где модерация?». "
    "Как ты расставишь приоритеты и в какой последовательности будешь действовать "
    "в первые 15 минут?",
    "2/10. Участник регулярно нарушает правила, но у него высокая вовлеченность: "
    "много комментирует, запускает обсуждения, собирает реакции. Как ты будешь "
    "балансировать между активностью и правилами? Дай план из 3–4 шагов.",
    "3/10. Спор двух авторитетных участников быстро накаляется. Какие приёмы "
    "деэскалации ты используешь, чтобы не выглядеть «заминающим проблему», "
    "но и не допустить оскорблений?",
    "4/10. Как ты будешь проверять достоверность жалобы («он спамит», «он "
    "оскорбляет», «он выдаёт себя за админа»), чтобы не банить по первому "
    "сигналу, но и не затягивать с реакцией?",
    "5/10. В группе появился бот-спаммер с однотипными сообщениями и разными "
    "ссылками. Опиши алгоритм: какие инструменты Telegram используешь, кого "
    "уведомляешь, какие данные собираешь для старшего админа.",
    "6/10. Часть пользователей игнорирует закреплённые правила. Что ты сделаешь, "
    "чтобы повысить осведомленность, не превращая чат в «напоминалку» и не "
    "раздражая остальных?",
    "7/10. Как ты организуешь хранение и быстрый доступ к доказательствам "
    "нарушений (скриншоты, ссылки, логи)? Предложи простую и надёжную схему, "
    "которую легко передать другому админу.",
    "8/10. Участник просит раскрыть, кто на него пожаловался. Как ты ответишь, "
    "чтобы сохранить конфиденциальность заявителя?",
    "9/10. Ты хочешь ввести новое правило. Напиши короткий шаблон анонса "
    "(3–4 предложения): причина, срок, последствия, возможность задать вопросы.",
    "10/10. Как ты будешь отслеживать «скрытые» нарушения: сарказм, пассивную "
    "агрессию, систематические перебивания? Приведи 2–3 конкретных маркера.",
]
ADV_STATE = {}

def start_promotion(chat_id, uid):
    lvl = admin_lvl(uid)
    if lvl < 1 and uid != DEV_ID:
        return bot.send_message(chat_id,
            "🚫 Экзамен на повышение доступен только администрации.\nСначала подай заявку: /apply")
    if lvl == 12:
        return bot.send_message(chat_id,
            "🧰 Программист назначается главой лично — экзамен не для этой роли.")
    if lvl >= 9:
        return bot.send_message(chat_id,
            "🎓 Экзамен проходится до 9 ранга (ветеран админ).\n"
            "Дальше — только назначение зам. главы или главой.")
    if uid in ADV_STATE:
        return bot.send_message(chat_id, "Ты уже проходишь экзамен.")
    if quota_free(lvl + 1) <= 0:
        return bot.send_message(chat_id,
            f"⛔ На ранге «{ADMIN_RANKS[lvl + 1]}» нет свободных мест "
            f"({QUOTA[lvl + 1]}/{QUOTA[lvl + 1]}). Сначала должны освободиться.")
    ADV_STATE[uid] = {"step": 0, "answers": []}
    bot.send_message(chat_id,
        f"🎓 <b>Экзамен на повышение</b> (ранг: {ADMIN_RANKS.get(lvl)})\n"
        f"10 вопросов по ситуативной модерации. Отвечай развёрнуто, "
        f"минимум 40 символов на вопрос.\n\n{ADV_QS[0]}")

def finish_promotion(uid):
    st = ADV_STATE.pop(uid)
    u = get_user(uid)
    lines = []
    for i, q in enumerate(ADV_QS):
        lines.append(f"❓ {q}\n💬 {st['answers'][i]}")
    full_text = "\n\n".join(lines)
    nick = f" (@{u[2]})" if u[2] else f" (ID {uid})"
    notify = (f"🎓 <b>Экзамен на повышение</b>\n"
              f"Кандидат: {u[1]}{nick} • текущий ранг: "
              f"{ADMIN_RANKS.get(u[10], '—')} ({u[10]}/12)\n\n{full_text}")
    for (aid,) in db.execute("SELECT id FROM users WHERE admin_level>=8").fetchall():
        try:
            bot.send_message(aid, notify)
        except Exception:
            pass
    try:
        bot.send_message(DEV_ID, notify)
    except Exception:
        pass
    return ("✅ <b>Экзамен сдан на рассмотрение!</b>\n"
            "Ответы ушли зам. ветерана, ветерану и зам. главы. Решение о повышении — за ними.")

@bot.message_handler(commands=["promote"])
def promote_cmd(m):
    start_promotion(m.chat.id, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data == "m:promote")
def cb_promote(call):
    bot.answer_callback_query(call.id)
    start_promotion(call.message.chat.id, call.from_user.id)

@bot.message_handler(
    func=lambda m: m.from_user.id in ADV_STATE and not (m.text or "").startswith("/"))
def adv_answer(m):
    st = ADV_STATE[m.from_user.id]
    text = (m.text or "").strip()
    if len(text) < 40:
        return bot.send_message(m.chat.id, "Развёрнуто, пожалуйста — минимум 40 символов.")
    st["answers"].append(text)
    st["step"] += 1
    if st["step"] >= len(ADV_QS):
        bot.send_message(m.chat.id, finish_promotion(m.from_user.id))
    else:
        bot.send_message(m.chat.id,
            f"Принято. Вопрос {st['step'] + 1}/10:\n\n{ADV_QS[st['step']]}")

# ---------- 15. АДМИН-КОМАНДЫ ----------
@bot.message_handler(commands=["mute", "unmute"])
def adm_mute(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 1 and m.from_user.id != DEV_ID: return
    try:
        parts = m.text.split()
        uid, tu = resolve_target(parts[1])
        if not tu:
            return bot.send_message(m.chat.id,
                f"Игрок {parts[1]} не найден — он должен написать боту /start.")
        if m.text.startswith("/mute"):
            mins = int(parts[2])
            max_mins = 10080 if (lvl >= 5 or lvl == 12 or m.from_user.id == DEV_ID) else 720
            if mins > max_mins:
                mins = max_mins
                bot.send_message(m.chat.id, f"Твой ранг позволяет максимум {max_mins // 60} ч. Ставлю его.")
            db.execute("INSERT INTO mutes VALUES(?,?)", (uid, int(time.time()) + mins * 60))
            bot.send_message(m.chat.id, f"🔇 Игрок {uname_of(uid)} в муте на {mins} мин.")
        else:
            db.execute("DELETE FROM mutes WHERE user_id=?", (uid,))
            bot.send_message(m.chat.id, f"🔊 Мут снят с {uname_of(uid)}.")
        db.commit()
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: /mute @ник минуты, /unmute @ник")

@bot.message_handler(commands=["ban", "unban"])
def adm_ban(m):
    if admin_lvl(m.from_user.id) < 2 and m.from_user.id != DEV_ID: return
    try:
        target = m.text.split()[1]
        uid, tu = resolve_target(target)
        if not tu:
            return bot.send_message(m.chat.id,
                f"Игрок {target} не найден — он должен написать боту /start.")
        val = 1 if m.text.startswith("/ban") else 0
        db.execute("UPDATE users SET banned=? WHERE id=?", (val, uid))
        db.commit()
        bot.send_message(m.chat.id,
            f"{'⛔ Забанен' if val else '✅ Разбанен'}: {uname_of(uid)}")
    except IndexError:
        bot.send_message(m.chat.id, "Формат: /ban @ник или /unban @ник")

@bot.message_handler(commands=["setjob"])
def setjob(m):
    if admin_lvl(m.from_user.id) < 6 and m.from_user.id != DEV_ID: return
    try:
        _, target, job = m.text.split(maxsplit=2)
        job = job.lower()
        if job not in JOBS:
            return bot.send_message(m.chat.id, "Нет такой профессии. /jobs")
        uid, tu = resolve_target(target)
        if not tu:
            return bot.send_message(m.chat.id,
                f"Игрок {target} не найден — он должен написать боту /start.")
        db.execute("UPDATE users SET job=? WHERE id=?", (job, uid))
        db.commit()
        bot.send_message(m.chat.id, f"✅ Игроку {uname_of(uid)} выдана профессия «{job}».")
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: /setjob @ник работа")

@bot.message_handler(commands=["give", "take"])
def adm_money(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 4 and lvl != 12 and m.from_user.id != DEV_ID: return
    try:
        _, target, amount = m.text.split()
        amount = int(amount)
        uid, tu = resolve_target(target)
        if not tu:
            return bot.send_message(m.chat.id,
                f"Игрок {target} не найден — он должен написать боту /start.")
        sign = 1 if m.text.startswith("/give") else -1
        if sign < 0:
            victim = get_user(uid)
            amount = min(amount, victim[3])
        add_balance(uid, sign * amount)
        bot.send_message(m.chat.id,
            f"✅ {'Выдал' if sign > 0 else 'Забрал'} {amount} монет "
            f"{'у ' if sign < 0 else ''}игрока {uname_of(uid)}.")
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: /give @ник сумма или /take @ник сумма")

@bot.message_handler(commands=["donaters"])
def donaters(m):
    if admin_lvl(m.from_user.id) < 1 and m.from_user.id != DEV_ID: return
    rows = db.execute("SELECT name, username, donate_rank, premium_until FROM users "
                      "WHERE premium_until > ?", (int(time.time()),)).fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "Активных донатеров пока нет.")
    txt = "\n".join(
        f"👑 {('@' + r[1]) if r[1] else r[0]} — {r[2]} (до "
        f"{time.strftime('%d.%m', time.localtime(r[3]))})" for r in rows)
    bot.send_message(m.chat.id, f"💎 <b>Активные донатеры:</b>\n{txt}")

@bot.message_handler(commands=["bc"])
def broadcast(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 8 and lvl != 12 and m.from_user.id != DEV_ID: return
    text = m.text.replace("/bc", "", 1).strip()
    if not text:
        return bot.send_message(m.chat.id, "Формат: /bc текст")
    ok = 0
    for (uid,) in db.execute("SELECT id FROM users").fetchall():
        try:
            bot.send_message(uid, f"📣 {text}")
            ok += 1
        except Exception:
            pass
        time.sleep(0.05)
    bot.send_message(m.chat.id, f"📣 Разослано {ok} игрокам.")

@bot.message_handler(commands=["setadmin"])
def setadmin(m):
    lvl_sender = admin_lvl(m.from_user.id)
    is_dev = m.from_user.id == DEV_ID
    if is_dev or lvl_sender >= 11:
        max_target = 12
    elif lvl_sender == 10:
        max_target = 7
    else:
        return
    try:
        _, target, new_lvl = m.text.split()
        new_lvl = int(new_lvl)
        if new_lvl < 1 or new_lvl > max_target:
            return bot.send_message(m.chat.id,
                f"Твой ранг позволяет назначать от 1 до {max_target}.")
        if new_lvl in QUOTA and quota_free(new_lvl) <= 0:
            return bot.send_message(m.chat.id,
                f"⛔ На ранге «{ADMIN_RANKS[new_lvl]}» нет свободных мест "
                f"({QUOTA[new_lvl]}/{QUOTA[new_lvl]}). Лимит мест исчерпан.")
        uid, tu = resolve_target(target)
        if not tu:
            return bot.send_message(m.chat.id,
                f"Игрок {target} не найден — он должен написать боту /start.")
        db.execute("UPDATE users SET admin_level=? WHERE id=?", (new_lvl, uid))
        db.commit()
        extra = (f" ({QUOTA[new_lvl] - quota_free(new_lvl)}/{QUOTA[new_lvl]})"
                 if new_lvl in QUOTA else "")
        bot.send_message(m.chat.id,
            f"✅ Игрок {uname_of(uid)} — теперь {ADMIN_RANKS[new_lvl]}{extra}.")
        if new_lvl == 12:
            try:
                bot.send_message(uid,
                    "🧰 Тебя назначили программистом!\n"
                    "Для доступа к базе напиши: /spl — запрос уйдёт главе.")
            except Exception:
                pass
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: /setadmin @ник уровень (1-12)")

def warn_count(uid):
    return db.execute("SELECT COUNT(*) FROM warns WHERE user_id=?", (uid,)).fetchone()[0]

@bot.message_handler(commands=["warn"])
def warn_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 1 and m.from_user.id != DEV_ID: return
    try:
        parts = m.text.split(maxsplit=2)
        uid, tu = resolve_target(parts[1])
        reason = parts[2] if len(parts) > 2 else "нарушение правил"
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /warn @ник причина")
    if not tu:
        return bot.send_message(m.chat.id,
            f"Игрок {parts[1]} не найден — он должен написать боту /start.")
    db.execute("INSERT INTO warns VALUES(?,?,?,?)",
               (uid, reason, m.from_user.id, int(time.time())))
    db.commit()
    cnt = warn_count(uid)
    if cnt >= 3:
        db.execute("UPDATE users SET banned=1 WHERE id=?", (uid,))
        db.commit()
        bot.send_message(m.chat.id,
            f"⚠️ {uname_of(uid)}: предупреждение №{cnt} — «{reason}».\n"
            f"⛔ Три варна — автоматический бан!")
        try:
            bot.send_message(uid,
                f"⚠️ Тебе выдано предупреждение №{cnt}: {reason}.\nЭто был третий — ты забанен.")
        except Exception:
            pass
    else:
        bot.send_message(m.chat.id,
            f"⚠️ {uname_of(uid)}: предупреждение №{cnt} из 3 — «{reason}».")
        try:
            bot.send_message(uid, f"⚠️ Предупреждение №{cnt} из 3: {reason}.\nТри предупреждения — бан.")
        except Exception:
            pass

@bot.message_handler(commands=["warns"])
def warns_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 1 and m.from_user.id != DEV_ID: return
    try:
        uid, tu = resolve_target(m.text.split()[1])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /warns @ник")
    if not tu:
        return bot.send_message(m.chat.id, "Игрок не найден.")
    rows = db.execute("SELECT reason, ts FROM warns WHERE user_id=? ORDER BY ts",
                      (uid,)).fetchall()
    if not rows:
        return bot.send_message(m.chat.id, f"📋 У {uname_of(uid)} чистая история. Пока что.")
    txt = "\n".join(
        f"{i+1}. «{r[0]}» — {time.strftime('%d.%m %H:%M', time.localtime(r[1]))}"
        for i, r in enumerate(rows))
    bot.send_message(m.chat.id,
        f"📋 <b>Предупреждения {uname_of(uid)}:</b> {len(rows)}/3\n{txt}")

@bot.message_handler(commands=["unwarn"])
def unwarn_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 1 and m.from_user.id != DEV_ID: return
    try:
        uid, tu = resolve_target(m.text.split()[1])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /unwarn @ник")
    if not tu:
        return bot.send_message(m.chat.id, "Игрок не найден.")
    row = db.execute("SELECT rowid FROM warns WHERE user_id=? ORDER BY ts DESC LIMIT 1",
                     (uid,)).fetchone()
    if not row:
        return bot.send_message(m.chat.id, f"У {uname_of(uid)} нет предупреждений.")
    db.execute("DELETE FROM warns WHERE rowid=?", (row[0],))
    db.commit()
    bot.send_message(m.chat.id,
        f"❌ Последнее предупреждение снято: {uname_of(uid)} ({warn_count(uid)}/3).")

@bot.message_handler(commands=["kick"])
def kick_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 4 and lvl != 12 and m.from_user.id != DEV_ID: return
    try:
        uid, tu = resolve_target(m.text.split()[1])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /kick @ник")
    if not tu:
        return bot.send_message(m.chat.id, "Игрок не найден.")
    try:
        bot.kick_chat_member(m.chat.id, uid)
        db.execute("DELETE FROM mutes WHERE user_id=?", (uid,))
        db.commit()
        bot.send_message(m.chat.id, f"🚪 {uname_of(uid)} исключён из чата.")
    except Exception as e:
        bot.send_message(m.chat.id,
            f"Не вышло: бот не админ этого чата или это личка.\n({e})")

@bot.message_handler(commands=["reset"])
def reset_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 4 and lvl != 12 and m.from_user.id != DEV_ID: return
    try:
        uid, tu = resolve_target(m.text.split()[1])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /reset @ник")
    if not tu:
        return bot.send_message(m.chat.id, "Игрок не найден.")
    db.execute("UPDATE users SET last_work=0, last_daily=0, last_rob=0 WHERE id=?", (uid,))
    db.commit()
    bot.send_message(m.chat.id,
        f"♻️ Кулдауны {uname_of(uid)} сброшены — можно работать, брать бонус и грабить прямо сейчас.")

@bot.message_handler(commands=["givecase"])
def givecase_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 6 and lvl != 12 and m.from_user.id != DEV_ID: return
    try:
        _, target, cnt = m.text.split()
        cnt = int(cnt)
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /givecase @ник количество")
    uid, tu = resolve_target(target)
    if not tu:
        return bot.send_message(m.chat.id, "Игрок не найден.")
    db.execute("UPDATE users SET cases=cases+? WHERE id=?", (cnt, uid))
    db.commit()
    bot.send_message(m.chat.id, f"🎁 Выдал {cnt} кейсов игроку {uname_of(uid)}.")
    try:
        bot.send_message(uid, f"🎁 Администрация подарила тебе {cnt} кейсов!")
    except Exception:
        pass

@bot.message_handler(commands=["banlist"])
def banlist_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 7 and lvl != 12 and m.from_user.id != DEV_ID: return
    rows = db.execute("SELECT name, username, id FROM users WHERE banned=1").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "⛔ Забаненных нет — улицы спокойны.")
    txt = "\n".join(f"• {('@' + r[1]) if r[1] else r[0]} (ID {r[2]})" for r in rows)
    bot.send_message(m.chat.id, f"⛔ <b>Забаненные ({len(rows)}):</b>\n{txt}")

@bot.message_handler(commands=["adms"])
def adms_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 1 and m.from_user.id != DEV_ID: return
    rows = db.execute("SELECT name, username, admin_level FROM users "
                      "WHERE admin_level>0 ORDER BY admin_level DESC").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "Администрация пока не набрана.")
    txt = "\n".join(
        f"{ADMIN_RANKS[r[2]]} ({r[2]}) — {('@' + r[1]) if r[1] else r[0]}" for r in rows)
    quotas = "\n".join(quota_str(i) for i in range(1, 13))
    bot.send_message(m.chat.id,
        f"👥 <b>Администрация DEAD STREETS:</b>\n{txt}\n\n📊 <b>Лимиты мест:</b>\n{quotas}")

# ---------- 16. /spl И /sql — ДОСТУП К БАЗЕ ----------
@bot.message_handler(commands=["spl"])
def spl_cmd(m):
    uid = m.from_user.id
    lvl = admin_lvl(uid)
    if uid == DEV_ID or lvl == 11:
        return bot.send_message(m.chat.id,
            "🧰 У тебя уже есть прямой доступ к базе.\nКоманда: /sql SELECT ...")
    if lvl == 12:
        if uid in SPL_APPROVED:
            return bot.send_message(m.chat.id,
                "🧰 Доступ к базе уже открыт главой.\nКоманда: /sql SELECT ...")
        row = db.execute("SELECT request_id FROM access_requests "
                         "WHERE user_id=? AND status='pending'", (uid,)).fetchone()
        if row:
            return bot.send_message(m.chat.id, "🔐 Твой запрос уже на столе у главы. Жди ответа.")
        db.execute("INSERT INTO access_requests(user_id, requested_time, status) "
                   "VALUES(?, ?, 'pending')", (uid, int(time.time())))
        db.commit()
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("✅ Разрешить доступ", callback_data=f"spl:ok:{uid}"))
        kb.add(types.InlineKeyboardButton("❌ Отказать", callback_data=f"spl:no:{uid}"))
        text = (f"🔐 <b>Запрос доступа к базе данных</b>\n\n"
                f"Здравствуйте! Можно ли {uname_of(uid)} получить доступ к базе данных?\n\n"
                f"Ранг запросившего: программист 👨‍💻")
        sent_any = False
        for (cid,) in db.execute("SELECT id FROM users WHERE admin_level=11").fetchall():
            try:
                bot.send_message(cid, text, reply_markup=kb)
                sent_any = True
            except Exception:
                pass
        try:
            bot.send_message(DEV_ID, text, reply_markup=kb)
            sent_any = True
        except Exception:
            pass
        if sent_any:
            bot.send_message(m.chat.id,
                "🔐 Запрос отправлен главе. Как разрешит — напиши /spl ещё раз.")
        else:
            bot.send_message(m.chat.id, "⛔ Глав сейчас нет в системе. Позови главу или разработчика.")
        return
    bot.send_message(m.chat.id,
        "🚫 Команда /spl — только для программиста, главы и разработчика.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("spl:"))
def spl_cb(call):
    decision, uid_s = call.data.split(":")[1], int(call.data.split(":")[2])
    lvl_caller = admin_lvl(call.from_user.id)
    if call.from_user.id != DEV_ID and lvl_caller != 11:
        return bot.answer_callback_query(call.id, "Решение принимает только глава!")
    row = db.execute("SELECT request_id, status FROM access_requests "
                     "WHERE user_id=? AND status='pending'", (uid_s,)).fetchone()
    if not row:
        return bot.answer_callback_query(call.id, "Запрос уже рассмотрен")
    if decision == "ok":
        db.execute("UPDATE access_requests SET status='approved' WHERE request_id=?", (row[0],))
        db.commit()
        SPL_APPROVED.add(uid_s)
        bot.answer_callback_query(call.id, "Доступ разрешён ✅")
        try:
            bot.edit_message_text(
                f"🧰 Доступ к базе для {uname_of(uid_s)} <b>разрешён</b>.\n"
                f"Программист может использовать /sql SELECT ...",
                call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        try:
            bot.send_message(uid_s,
                "🧰 <b>Глава открыл тебе доступ к базе данных!</b>\n"
                "Команда: /sql SELECT ... — только SELECT-запросы.")
        except Exception:
            pass
    else:
        db.execute("UPDATE access_requests SET status='denied' WHERE request_id=?", (row[0],))
        db.commit()
        bot.answer_callback_query(call.id, "Отказано ❌")
        try:
            bot.edit_message_text(
                f"🚫 Глава <b>отказал</b> {uname_of(uid_s)} в доступе к базе.",
                call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        try:
            bot.send_message(uid_s,
                "🚫 Глава отказал в доступе к базе данных.\n"
                "Попробовать снова можно позже — напиши /spl.")
        except Exception:
            pass

@bot.callback_query_handler(func=lambda c: c.data == "m:dev")
def cb_dev(call):
    if call.from_user.id != DEV_ID:
        return bot.answer_callback_query(call.id, "Только для разработчика")
    bot.answer_callback_query(call.id)
    dev_panel(call.message.chat.id)

@bot.message_handler(commands=["dev"])
def dev_cmd(m):
    if m.from_user.id != DEV_ID: return
    dev_panel(m.chat.id)

def dev_panel(chat_id):
    bot.send_message(chat_id,
        "🧰 <b>Панель программиста</b>\n\n"
        "• /sql SELECT ... — запрос к базе (только SELECT)\n"
        "• /stats — статистика\n"
        "• /setadmin @ник уровень — назначить админа (1-12)\n"
        "• /bc текст — рассылка\n"
        "• /spl — управление доступом к базе")

def can_sql(uid):
    if uid == DEV_ID:
        return True
    lvl = admin_lvl(uid)
    if lvl == 11:
        return True
    if lvl == 12 and uid in SPL_APPROVED:
        return True
    return False

@bot.message_handler(commands=["sql"])
def sql_cmd(m):
    if not can_sql(m.from_user.id):
        lvl = admin_lvl(m.from_user.id)
        if lvl == 12:
            return bot.send_message(m.chat.id,
                "🔐 Доступ к базе не открыт. Напиши /spl — запрос уйдёт главе.")
        return bot.send_message(m.chat.id,
            "🚫 Доступ к базе есть только у главы, программиста с разрешением и разработчика.")
    q = m.text.replace("/sql", "", 1).strip()
    if not q.lower().startswith("select"):
        return bot.send_message(m.chat.id, "Разрешены только SELECT-запросы.")
    try:
        rows = db.execute(q).fetchall()
        bot.send_message(m.chat.id,
            f"🧾 Результат ({len(rows)} строк):\n<code>{rows[:20]}</code>")
    except Exception as e:
        bot.send_message(m.chat.id, f"Ошибка SQL: {e}")

@bot.message_handler(commands=["stats"])
def stats_cmd(m):
    if m.from_user.id != DEV_ID: return
    n = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    s = db.execute("SELECT SUM(balance) FROM users").fetchone()[0] or 0
    w = db.execute("SELECT COUNT(*) FROM warns").fetchone()[0]
    bot.send_message(m.chat.id,
        f"📊 Игроков: {n}\n💰 Монет в экономике: {s:,}\n⚠️ Варнов выдано: {w}")

# ---------- 16в. ЗАПУСК ИГРЫ С ТЕЛЕФОНА ----------
GAME_QUEUE = queue.Queue()

@bot.message_handler(commands=["game"])
def game_cmd(m):
    get_user(m.from_user.id, m.from_user)
    bot.send_message(m.chat.id,
        "🎮 Запускаю DEAD STREETS на экране!\n"
        "Игра откроется сразу, бот продолжает работать в фоне. "
        "Очки в конце забега превратятся в монеты.")
    GAME_QUEUE.put((m.from_user.id, m.chat.id))

# ---------- 17. ФОНОВЫЙ ОБРАБОТЧИК ----------
@bot.message_handler(func=lambda m: True)
def all_messages(m):
    row = db.execute("SELECT until FROM mutes WHERE user_id=?", (m.from_user.id,)).fetchone()
    if row and row[0] > time.time():
        try:
            bot.delete_message(m.chat.id, m.message_id)
        except Exception:
            pass
        return
    if row:
        db.execute("DELETE FROM mutes WHERE user_id=?", (m.from_user.id,))
        db.commit()
    get_user(m.from_user.id, m.from_user)
    db.execute("UPDATE users SET xp=xp+2 WHERE id=?", (m.from_user.id,))
    db.commit()

# ================= 18. ИГРОВОЙ ДВИЖОК =================
# ПК: WASD — ходьба, мышь — прицел, ЛКМ/ПРОБЕЛ — выстрел, F — фонарик, R — рестарт
# Телефон: левая половина — джойстик, правая — тап/удержание (прицел + автоогонь),
# кнопка фонарика в правом верхнем углу, на экране смерти — тап для рестарта
pygame.init()

try:
    scr = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
except pygame.error:
    scr = pygame.display.set_mode((1280, 720))
W, H = scr.get_size()
pygame.display.set_caption("DEAD STREETS")
clock = pygame.time.Clock()
FPS = 60

fs = int(min(W, H) / 14)
f_big = pygame.font.SysFont("arial", fs, bold=True)
f_mid = pygame.font.SysFont("arial", max(16, fs // 2), bold=True)
f_sm  = pygame.font.SysFont("arial", max(12, fs // 3))

LEVELS = [
 ("Тёмная кухня",            1, (30,25,20), (80,62,46),  (5,0,1,0), None),
 ("Ночная улица",            1, (16,18,28), (48,50,62),  (6,2,1,0), None),
 ("Больничный коридор",      2, (32,32,34), (72,72,78),  (5,2,2,1), "swoll"),
 ("Супермаркет",             2, (36,31,26), (84,74,62),  (6,3,2,2), None),
 ("Подземная парковка",      3, (24,24,27), (62,62,68),  (7,3,2,2), "hunter"),
 ("Крыша многоэтажки",       3, (14,14,24), (52,52,64),  (6,4,2,2), None),
 ("Затопленная канализация", 4, (18,26,22), (56,62,52),  (7,4,3,3), "chert"),
 ("Заброшенный класс",       4, (30,27,21), (72,62,52),  (6,4,3,3), None),
 ("Подземный бункер",        5, (22,22,24), (60,60,64),  (8,5,3,4), "giant"),
]

def dist(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)

def collide_walls(e, walls):
    for w in walls:
        cx = min(max(e.x, w.left), w.right)
        cy = min(max(e.y, w.top), w.bottom)
        d = math.hypot(e.x - cx, e.y - cy)
        if d < e.r:
            if d < 1:
                e.x += 2; e.y += 2
            else:
                e.x += (e.x - cx) / d * (e.r - d)
                e.y += (e.y - cy) / d * (e.r - d)

def draw_dude(surf, x, y, ang, r, col, limb, big_arm=False, many=False,
              hunched=False, eyes=None, flash=False):
    ca, sa = math.cos(ang), math.sin(ang)
    def P(dx, dy):
        return (x + dx * ca - dy * sa, y + dx * sa + dy * ca)
    hx, hy = P(r * 0.9, 0)
    sx, sy = P(r * 0.2, 0)
    px, py = P(-r * (0.3 if hunched else 0.5), 0)
    for side in (-1, 1):
        kx, ky = P(-r * 0.5, side * r * 0.45)
        fx, fy = P(-r * 1.4, side * r * 0.7)
        pygame.draw.line(surf, limb, (sx if hunched else kx, sy if hunched else ky), (fx, fy), 4)
        pygame.draw.circle(surf, limb, (int(fx), int(fy)), max(3, r // 5))
    pygame.draw.line(surf, col, (sx, sy), (px, py), max(4, r // 2))
    ex, ey = P(r * 0.2, -r * 0.6)
    h2x, h2y = P(r * 1.1, -r * 0.5)
    pygame.draw.line(surf, limb, (sx, sy), (ex, ey), 3)
    pygame.draw.line(surf, limb, (ex, ey), (h2x, h2y), 3)
    pygame.draw.circle(surf, limb, (int(ex), int(ey)), max(3, r // 6))
    pygame.draw.circle(surf, col, (int(hx), int(hy)), max(4, int(r * 0.55)))
    if eyes:
        e1x, e1y = P(r * 1.35, -r * 0.18)
        e2x, e2y = P(r * 1.35, r * 0.18)
        pygame.draw.circle(surf, eyes, (int(e1x), int(e1y)), 3)
        pygame.draw.circle(surf, eyes, (int(e2x), int(e2y)), 3)
    if big_arm:
        jx, jy = P(r * 0.3, r * 0.7)
        ax, ay = P(r * 0.1, r * 1.7)
        bx, by = P(r * 0.0, r * 2.7)
        pygame.draw.line(surf, (70, 85, 45), (jx, jy), (ax, ay), int(r * 0.9))
        pygame.draw.line(surf, (70, 85, 45), (ax, ay), (bx, by), int(r * 0.7))
        pygame.draw.circle(surf, (70, 85, 45), (int(jx), int(jy)), int(r * 0.6))
        pygame.draw.circle(surf, (78, 92, 48), (int(ax), int(ay)), int(r * 0.8))
        pygame.draw.circle(surf, (60, 75, 40), (int(bx), int(by)), int(r * 0.75))
    if many:
        for i in range(3):
            t = i * 0.8 - 0.8
            exx, eyy = P(r * 0.2 + r * math.cos(t) * 0.8, r * 0.5 + r * math.sin(t) * 0.9)
            pygame.draw.line(surf, limb, (sx, sy), (exx, eyy), 3)
            pygame.draw.circle(surf, limb, (int(exx), int(eyy)), max(3, r // 6))
    if flash:
        fx, fy = P(r * 1.2, r * 0.4)
        pygame.draw.circle(surf, (230, 220, 180), (int(fx), int(fy)), 4)

class Player:
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.r = 14
        self.ang = 0
        self.hp = 100
        self.ammo = 60
        self.battery = 100
        self.light = True
        self.cool = 0
        self.hurt = 0
        self.kx = self.ky = 0.0
        self.key = False

    def update(self, keys, walls, mv):
        dx = (keys[pygame.K_d] or keys[pygame.K_RIGHT]) - (keys[pygame.K_a] or keys[pygame.K_LEFT])
        dy = (keys[pygame.K_s] or keys[pygame.K_DOWN]) - (keys[pygame.K_w] or keys[pygame.K_UP])
        if mv is not None:
            dx, dy = mv
        sp = 3.0
        if dx and dy:
            sp *= 0.707
        self.x += dx * sp + self.kx
        self.y += dy * sp + self.ky
        self.kx *= 0.85; self.ky *= 0.85
        self.x = min(max(self.r, self.x), W - self.r)
        self.y = min(max(self.r, self.y), H - self.r)
        collide_walls(self, walls)
        if self.light and self.battery > 0:
            self.battery = max(0, self.battery - 0.05)
            if self.battery == 0:
                self.light = False
        if self.cool > 0: self.cool -= 1
        if self.hurt > 0: self.hurt -= 1

    def draw(self, surf):
        draw_dude(surf, self.x, self.y, self.ang, self.r,
                  (90, 110, 95), (70, 88, 75), flash=self.light)

class Bullet:
    def __init__(self, x, y, ang):
        self.x, self.y = x, y
        self.vx, self.vy = math.cos(ang) * 13, math.sin(ang) * 13
        self.life = 70
    def update(self):
        self.x += self.vx; self.y += self.vy; self.life -= 1
    def draw(self, surf):
        pygame.draw.circle(surf, (255, 230, 140), (int(self.x), int(self.y)), 4)

class ArmProj:
    def __init__(self, x, y, ang):
        self.x, self.y = x, y
        self.vx, self.vy = math.cos(ang) * 5, math.sin(ang) * 5
        self.life = 160
    def update(self):
        self.x += self.vx; self.y += self.vy; self.life -= 1
    def draw(self, surf):
        a = math.atan2(self.vy, self.vx)
        draw_dude(surf, self.x, self.y, a, 8, (110, 80, 90), (90, 62, 70))

ENEMY = {
 "zombie":  dict(hp=3,  sp=0.75, r=14, dmg=10, col=(90,120,80),  limb=(70,95,62)),
 "runner":  dict(hp=2,  sp=2.3,  r=12, dmg=8,  col=(120,110,70), limb=(95,88,55)),
 "skrom":   dict(hp=2,  sp=1.6,  r=12, dmg=8,  col=(150,140,130),limb=(120,112,105)),
 "bloater": dict(hp=8,  sp=0.55, r=22, dmg=14, col=(110,120,70), limb=(85,95,55)),
 "swoll":   dict(hp=60, sp=1.0,  r=26, dmg=18, col=(140,90,70),  limb=(110,70,55), boss=True),
 "hunter":  dict(hp=60, sp=1.1,  r=24, dmg=15, col=(120,80,90),  limb=(95,62,70),  boss=True),
 "chert":   dict(hp=70, sp=1.4,  r=22, dmg=16, col=(150,60,60),  limb=(120,45,45), boss=True),
 "giant":   dict(hp=130,sp=0.7,  r=34, dmg=20, col=(120,110,80), limb=(95,88,62),  boss=True),
}

class Enemy:
    def __init__(self, kind, x, y):
        self.kind = kind
        c = ENEMY[kind]
        self.x, self.y = x, y
        self.r = c["r"]
        self.hp = self.maxhp = c["hp"]
        self.sp = c["sp"]
        self.ang = 0
        self.hit = 0
        self.atk = 0
        self.t = 0
        self.state = 0
        self.dashx = self.dashy = 0.0

    def lit_by(self, pl):
        if not pl.light or pl.battery <= 0:
            return False
        if dist(self, pl) > 320:
            return False
        a = math.atan2(self.y - pl.y, self.x - pl.x)
        diff = abs((a - pl.ang + math.pi) % (2 * math.pi) - math.pi)
        return diff < math.radians(42)

    def update(self, pl, walls, game):
        self.t += 1
        if self.hit > 0: self.hit -= 1
        if self.atk > 0: self.atk -= 1
        d = dist(self, pl)
        self.ang = math.atan2(pl.y - self.y, pl.x - self.x)
        sp = self.sp
        if self.kind == "skrom":
            if self.lit_by(pl):
                sp = -self.sp * 1.2
        elif self.kind == "swoll":
            if self.state == 0:
                if self.t > 150:
                    self.state = 1; self.t = 0
            elif self.state == 1:
                sp = 0
                if self.t > 50:
                    self.state = 2; self.t = 0
            else:
                sp = 6
                if self.t > 30:
                    self.state = 0; self.t = 0
        elif self.kind == "chert":
            if self.state == 0:
                if self.t > 130:
                    self.state = 1; self.t = 0
            elif self.state == 1:
                sp = 0
                if self.t > 45:
                    self.state = 2; self.t = 0
                    self.dashx, self.dashy = math.cos(self.ang) * 9, math.sin(self.ang) * 9
            else:
                self.x += self.dashx; self.y += self.dashy
                if self.t > 25:
                    self.state = 0; self.t = 0
                collide_walls(self, walls)
                self.touch(pl, game, 16)
                return
        elif self.kind == "hunter":
            if self.t % 110 == 0 and d < 600:
                game.arms.append(ArmProj(self.x, self.y, self.ang))
        self.x += math.cos(self.ang) * sp
        self.y += math.sin(self.ang) * sp
        collide_walls(self, walls)
        self.touch(pl, game, self.sp)

    def touch(self, pl, game, speed):
        if dist(self, pl) < self.r + pl.r and self.atk <= 0:
            dmg = ENEMY[self.kind]["dmg"]
            if self.kind == "giant":
                a = math.atan2(pl.y - self.y, pl.x - self.x)
                pl.kx, pl.ky = math.cos(a) * 16, math.sin(a) * 16
                self.atk = 70
            elif speed > 3:
                self.atk = 45
            else:
                self.atk = 50
            game.hurt_player(dmg)

    def damage(self, dmg, game):
        self.hp -= dmg
        self.hit = 6
        if self.hp <= 0:
            game.score += 50 if ENEMY[self.kind].get("boss") else 10
            if self.kind == "bloater":
                for _ in range(2):
                    game.enemies.append(Enemy("runner", self.x + random.uniform(-30, 30),
                                                        self.y + random.uniform(-30, 30)))
            return True
        return False

    def draw(self, surf):
        c = ENEMY[self.kind]
        col = (200, 200, 200) if self.hit > 0 else c["col"]
        eyes = (255, 40, 40) if (self.kind == "chert" and self.state == 1) else None
        draw_dude(surf, self.x, self.y, self.ang, self.r, col, c["limb"],
                  big_arm=(self.kind == "giant"), many=(self.kind == "hunter"),
                  hunched=(self.kind in ("zombie", "runner", "bloater", "giant")),
                  eyes=eyes)

class Item:
    def __init__(self, kind, x, y):
        self.kind = kind
        self.x, self.y = x, y
        self.t = random.uniform(0, 6)
    def update(self): self.t += 0.05
    def draw(self, surf):
        bob = math.sin(self.t) * 3
        x, y = int(self.x), int(self.y + bob)
        if self.kind == "med":
            pygame.draw.rect(surf, (200, 60, 60), (x - 10, y - 8, 20, 16), border_radius=3)
            pygame.draw.rect(surf, (240, 240, 240), (x - 2, y - 5, 4, 10))
            pygame.draw.rect(surf, (240, 240, 240), (x - 5, y - 2, 10, 4))
        elif self.kind == "ammo":
            pygame.draw.rect(surf, (120, 100, 60), (x - 9, y - 6, 18, 12), border_radius=2)
            pygame.draw.rect(surf, (230, 200, 90), (x - 9, y - 6, 18, 4))
        elif self.kind == "batt":
            pygame.draw.rect(surf, (90, 90, 200), (x - 5, y - 9, 10, 18), border_radius=2)
            pygame.draw.rect(surf, (220, 220, 120), (x - 3, y - 12, 6, 3))
        else:
            pygame.draw.circle(surf, (250, 210, 70), (x, y), 6, 3)
            pygame.draw.rect(surf, (250, 210, 70), (x, y - 2, 14, 4))

def make_walls(seed):
    rnd = random.Random(100 + seed)
    walls = []
    for _ in range(7):
        for attempt in range(50):
            if rnd.random() < 0.5:
                w, h = rnd.randint(80, 220), rnd.randint(26, 40)
            else:
                w, h = rnd.randint(26, 40), rnd.randint(80, 200)
            x, y = rnd.randint(240, max(250, W - 280)), rnd.randint(100, max(110, H - 160))
            r = pygame.Rect(x, y, w, h)
            if r.right > W - 160:
                continue
            ok = True
            for o in walls:
                if r.inflate(60, 60).colliderect(o):
                    ok = False; break
            if ok:
                walls.append(r); break
    return walls

def free_spot(rnd, walls, px, py, min_d):
    for _ in range(60):
        x, y = rnd.randint(200, max(210, W - 120)), rnd.randint(70, max(80, H - 70))
        r = pygame.Rect(x - 20, y - 20, 40, 40)
        if any(r.colliderect(w.inflate(30, 30)) for w in walls):
            continue
        if math.hypot(x - px, y - py) < min_d:
            continue
        return x, y
    return rnd.randint(300, max(310, W - 150)), rnd.randint(100, max(110, H - 100))

class Game:
    def __init__(self):
        self.li = 0
        self.state = "intro"
        self.intro_t = 0
        self.score = 0
        self.touch_move_id = None
        self.touch_aim_id = None
        self.move_origin = (0, 0)
        self.move_vec = (0, 0)
        self.aim_pos = None
        self.fl_btn = pygame.Rect(W - 90, 70, 70, 60)
        self.load_level(0)

    def load_level(self, i):
        self.li = i
        name, ch, floor, wall, counts, boss = LEVELS[i]
        self.name, self.chapter = name, ch
        self.floor, self.wallc = floor, wall
        rnd = random.Random(7 + i)
        self.walls = make_walls(i)
        self.player = Player(90, H // 2)
        self.player.key = False
        self.bullets, self.arms = [], []
        self.enemies = []
        for kind, n in zip(("zombie", "runner", "skrom", "bloater"), counts):
            for _ in range(n):
                x, y = free_spot(rnd, self.walls, 90, H // 2, 380)
                self.enemies.append(Enemy(kind, x, y))
        self.boss = Enemy(boss, W - 200, H // 2) if boss else None
        self.boss_spawned = boss is None
        self.items = []
        for kind in ("med", "ammo", "batt"):
            x, y = free_spot(rnd, self.walls, 90, H // 2, 250)
            self.items.append(Item(kind, x, y))
        self.key_item = None
        self.blood = [(rnd.randint(150, max(160, W - 150)), rnd.randint(60, max(70, H - 60)),
                       rnd.randint(8, 26)) for _ in range(14)]
        self.door = pygame.Rect(W - 70, H // 2 - 45, 34, 90)
        self.unlocked = False

    def hurt_player(self, dmg):
        p = self.player
        p.hp -= dmg
        p.hurt = 20
        if p.hp <= 0:
            p.hp = 0
            self.state = "dead"

    def spawn_key(self):
        rnd = random.Random()
        x, y = free_spot(rnd, self.walls, 90, H // 2, 200)
        self.key_item = Item("key", x, y)

    def handle_touch(self):
        for e in self.events:
            if e.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                x, y = e.x * W, e.y * H
                if e.type == pygame.FINGERDOWN:
                    if self.fl_btn.collidepoint(x, y) and self.state == "play":
                        p = self.player
                        if p.battery > 0:
                            p.light = not p.light
                    elif x < W * 0.45 and self.touch_move_id is None:
                        self.touch_move_id = e.touch_id
                        self.move_origin = (x, y)
                    elif self.touch_aim_id is None:
                        self.touch_aim_id = e.touch_id
                        self.aim_pos = (x, y)
                elif e.type == pygame.FINGERMOTION:
                    if e.touch_id == self.touch_move_id:
                        ox, oy = self.move_origin
                        vx, vy = x - ox, y - oy
                        d = math.hypot(vx, vy)
                        if d > 60:
                            vx, vy = vx / d * 60, vy / d * 60
                        self.move_vec = (vx / 60, vy / 60)
                    elif e.touch_id == self.touch_aim_id:
                        self.aim_pos = (x, y)
                elif e.type == pygame.FINGERUP:
                    if e.touch_id == self.touch_move_id:
                        self.touch_move_id = None
                        self.move_vec = (0, 0)
                    elif e.touch_id == self.touch_aim_id:
                        self.touch_aim_id = None
                        self.aim_pos = None

    def update(self):
        p = self.player
        if self.aim_pos:
            p.ang = math.atan2(self.aim_pos[1] - p.y, self.aim_pos[0] - p.x)
        elif pygame.mouse.get_focused() and not self.touch_aim_id:
            mx, my = pygame.mouse.get_pos()
            p.ang = math.atan2(my - p.y, mx - p.x)
        p.update(self.keys_held, self.walls,
                 self.move_vec if self.touch_move_id is not None else None)

        mouse_shot = any(e.type == pygame.MOUSEBUTTONDOWN and e.button == 1
                         for e in self.events)
        shooting = (self.touch_aim_id is not None or self.keys_held[pygame.K_SPACE]
                    or mouse_shot)
        if shooting and p.cool <= 0 and p.ammo > 0:
            p.cool = 11
            p.ammo -= 1
            self.bullets.append(Bullet(p.x + math.cos(p.ang) * 18,
                                       p.y + math.sin(p.ang) * 18, p.ang))
        if any(e.type == pygame.KEYDOWN and e.key == pygame.K_f for e in self.events):
            if p.battery > 0:
                p.light = not p.light

        for b in self.bullets:
            b.update()
            for w in self.walls:
                if w.collidepoint(b.x, b.y):
                    b.life = 0
            for e in self.enemies:
                if b.life > 0 and dist(b, e) < e.r + 6 and e.damage(1, self):
                    self.enemies.remove(e)
                    b.life = 0
            if self.boss and b.life > 0 and dist(b, self.boss) < self.boss.r + 6:
                if self.boss.damage(1, self):
                    self.boss = None
                    self.spawn_key()
                b.life = 0
        self.bullets = [b for b in self.bullets if b.life > 0
                        and 0 < b.x < W and 0 < b.y < H]

        for a in self.arms:
            a.update()
            if dist(a, p) < p.r + 8:
                self.hurt_player(12)
                a.life = 0
            for w in self.walls:
                if w.collidepoint(a.x, a.y):
                    a.life = 0
        self.arms = [a for a in self.arms if a.life > 0]

        for e in list(self.enemies):
            e.update(p, self.walls, self)
        if self.boss:
            self.boss.update(p, self.walls, self)

        if not self.enemies and not self.boss_spawned:
            self.boss_spawned = True
            self.boss = Enemy(LEVELS[self.li][5], W - 200, H // 2)

        if self.key_item:
            self.key_item.update()
            if dist(self.key_item, p) < p.r + 14:
                self.key_item = None
                self.unlocked = True
        for it in self.items:
            it.update()
            if dist(it, p) < p.r + 12:
                if it.kind == "med":  p.hp = min(100, p.hp + 50)
                if it.kind == "ammo": p.ammo += 20
                if it.kind == "batt": p.battery = min(100, p.battery + 60)
                self.items.remove(it)
        if self.unlocked and self.door.collidepoint(p.x, p.y):
            if self.li + 1 < len(LEVELS):
                self.state = "intro"
                self.intro_t = 0
                self.load_level(self.li + 1)
            else:
                self.state = "win"

    def draw_darkness(self):
        p = self.player
        ov = pygame.Surface((W, H), pygame.SRCALPHA)
        ov.fill((6, 8, 14, 220))
        if p.light and p.battery > 0:
            pts = [(p.x, p.y)]
            for i in range(10):
                a = p.ang - 0.72 + 1.44 * i / 9
                pts.append((p.x + math.cos(a) * 330, p.y + math.sin(a) * 330))
            pygame.draw.polygon(ov, (0, 0, 0, 220), pts, special_flags=pygame.BLEND_RGBA_SUB)
        pygame.draw.circle(ov, (0, 0, 0, 130), (int(p.x), int(p.y)), 75,
                           special_flags=pygame.BLEND_RGBA_SUB)
        scr.blit(ov, (0, 0))

    def draw_hud(self):
        p = self.player
        pygame.draw.rect(scr, (30, 30, 30), (16, 14, 204, 22))
        pygame.draw.rect(scr, (200, 50, 50), (18, 16, int(200 * p.hp / 100), 18))
        pygame.draw.rect(scr, (30, 30, 30), (16, 40, 204, 14))
        pygame.draw.rect(scr, (220, 210, 110), (18, 42, int(200 * p.battery / 100), 10))
        scr.blit(f_sm.render(f"HP {p.hp}   Патроны {p.ammo}   Очки {self.score}",
                             True, (230, 230, 230)), (16, 58))
        name_w = f_sm.size(f"ГЛАВА {self.chapter}: {self.name}")[0]
        scr.blit(f_sm.render(f"ГЛАВА {self.chapter}: {self.name}", True, (200, 200, 200)),
                 (W // 2 - name_w // 2, 14))
        col = (230, 220, 150) if (p.light and p.battery > 0) else (120, 120, 120)
        pygame.draw.rect(scr, (40, 40, 40), self.fl_btn, border_radius=10)
        pygame.draw.circle(scr, col, (self.fl_btn.centerx, self.fl_btn.centery - 8), 14, 3)
        pygame.draw.line(scr, col, (self.fl_btn.centerx, self.fl_btn.centery + 2),
                         (self.fl_btn.centerx, self.fl_btn.centery + 18), 4)
        if self.touch_move_id is not None:
            ox, oy = self.move_origin
            pygame.draw.circle(scr, (255, 255, 255), (int(ox), int(oy)), 60, 2)
            mx = int(ox + self.move_vec[0] * 60)
            my = int(oy + self.move_vec[1] * 60)
            pygame.draw.circle(scr, (255, 255, 255), (mx, my), 20, 3)
        if self.unlocked:
            t = "Дверь открыта — иди к зелёной двери!"
            tw = f_sm.size(t)[0]
            scr.blit(f_sm.render(t, True, (120, 230, 120)), (W // 2 - tw // 2, 36))
        boss = self.boss
        if boss:
            pygame.draw.rect(scr, (40, 40, 40), (W // 2 - 200, H - 34, 400, 18))
            pygame.draw.rect(scr, (190, 40, 40),
                             (W // 2 - 198, H - 32, int(396 * boss.hp / boss.maxhp), 14))

    def draw(self):
        p = self.player
        scr.fill(self.floor)
        for x, y, r in self.blood:
            pygame.draw.circle(scr, (70 + self.floor[0] // 2, 20, 20), (x, y), r)
        for w in self.walls:
            pygame.draw.rect(scr, self.wallc, w)
            pygame.draw.rect(scr, tuple(min(255, c + 25) for c in self.wallc), w, 3)
        dc = (80, 200, 80) if self.unlocked else (40, 90, 40)
        pygame.draw.rect(scr, dc, self.door)
        pygame.draw.rect(scr, (20, 40, 20), self.door, 4)
        for it in self.items: it.draw(scr)
        if self.key_item: self.key_item.draw(scr)
        for e in self.enemies: e.draw(scr)
        if self.boss: self.boss.draw(scr)
        for b in self.bullets: b.draw(scr)
        for a in self.arms: a.draw(scr)
        p.draw(scr)
        self.draw_darkness()
        self.draw_hud()
        if p.hurt > 0:
            pygame.draw.rect(scr, (120, 0, 0),
                             (0, 0, W, H), special_flags=pygame.BLEND_RGB_MULT)
            scr.fill((60, 0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def overlay(self, alpha=(0, 0, 0, 160)):
        s = pygame.Surface((W, H), pygame.SRCALPHA)
        s.fill(alpha)
        scr.blit(s, (0, 0))

    def run(self, on_result=None):
        while True:
            self.events = pygame.event.get()
            quit_req = any(e.type == pygame.QUIT or
                           (e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE)
                           for e in self.events)
            if quit_req:
                if on_result:
                    on_result(self.score, self.chapter)
                return   # выходим в лаунчер, бот продолжает работать
            self.handle_touch()
            self.keys_held = pygame.key.get_pressed()
            if self.state == "intro":
                self.intro_t += 1
                self.draw()
                self.overlay()
                t1 = f"ГЛАВА {self.chapter}"
                scr.blit(f_big.render(t1, True, (220, 60, 50)),
                         (W // 2 - f_big.size(t1)[0] // 2, H // 2 - 70))
                scr.blit(f_mid.render(self.name, True, (230, 230, 230)),
                         (W // 2 - f_mid.size(self.name)[0] // 2, H // 2 + 5))
                if self.intro_t > 110:
                    self.state = "play"
            elif self.state == "play":
                self.update()
                self.draw()
            elif self.state == "dead":
                self.draw()
                self.overlay((40, 0, 0, 150))
                t1 = "ВЫ ПОГИБЛИ"
                scr.blit(f_big.render(t1, True, (230, 60, 50)),
                         (W // 2 - f_big.size(t1)[0] // 2, H // 2 - 60))
                t2 = "Тапни или нажми R"
                scr.blit(f_mid.render(t2, True, (230, 230, 230)),
                         (W // 2 - f_mid.size(t2)[0] // 2, H // 2 + 10))
                if any(e.type == pygame.KEYDOWN and e.key == pygame.K_r for e in self.events) \
                   or any(e.type in (pygame.FINGERDOWN, pygame.MOUSEBUTTONDOWN) for e in self.events):
                    self.touch_move_id = self.touch_aim_id = None
                    self.move_vec = (0, 0); self.aim_pos = None
                    self.load_level(self.li)
                    self.state = "play"
            elif self.state == "win":
                scr.fill((10, 12, 10))
                t1 = "ВЫ ВЫЖИЛИ!"
                scr.blit(f_big.render(t1, True, (120, 230, 120)),
                         (W // 2 - f_big.size(t1)[0] // 2, H // 2 - 60))
                t2 = f"Очки: {self.score}"
                scr.blit(f_mid.render(t2, True, (230, 230, 230)),
                         (W // 2 - f_mid.size(t2)[0] // 2, H // 2 + 10))
                if any(e.type in (pygame.FINGERDOWN, pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN)
                       for e in self.events):
                    self.score = 0
                    self.load_level(0)
                    self.state = "intro"
            pygame.display.flip()
            clock.tick(FPS)

# ================= 19. ЛАУНЧЕР И СТАРТ =================
exit_btn = pygame.Rect(W - 220, H - 100, 200, 60)

def award(uid, chat_id):
    def on_result(score, chapter):
        coins = min(score, 1500)
        add_balance(uid, coins)
        add_xp(uid, coins // 10)
        try:
            bot.send_message(chat_id,
                f"🎮 <b>DEAD STREETS</b> — забег завершён!\n"
                f"🏙 Дошёл до главы {chapter}\n"
                f"🏆 Награда: <b>+{coins:,}</b> монет • +{coins // 10} опыта\n"
                f"💰 Баланс: {get_user(uid)[3]:,} монет")
        except Exception:
            pass
    return on_result

def draw_launcher():
    scr.fill((12, 12, 16))
    t = "DEAD STREETS"
    scr.blit(f_big.render(t, True, (220, 60, 50)),
             (W // 2 - f_big.size(t)[0] // 2, H // 2 - 130))
    t2 = "Бот работает в фоне"
    scr.blit(f_mid.render(t2, True, (230, 230, 230)),
             (W // 2 - f_mid.size(t2)[0] // 2, H // 2 - 30))
    t3 = "Напиши боту /game в Telegram"
    scr.blit(f_sm.render(t3, True, (200, 200, 200)),
             (W // 2 - f_sm.size(t3)[0] // 2, H // 2 + 20))
    q = GAME_QUEUE.qsize()
    if q:
        t4 = f"В очереди на игру: {q}"
        scr.blit(f_sm.render(t4, True, (120, 230, 120)),
                 (W // 2 - f_sm.size(t4)[0] // 2, H // 2 + 60))
    pygame.draw.rect(scr, (60, 40, 40), exit_btn, border_radius=10)
    t5 = "Выйти"
    scr.blit(f_sm.render(t5, True, (230, 230, 230)),
             (exit_btn.centerx - f_sm.size(t5)[0] // 2,
              exit_btn.centery - f_sm.size(t5)[1] // 2))

def main_launcher():
    running = True
    while running:
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.MOUSEBUTTONDOWN and exit_btn.collidepoint(e.pos):
                running = False
            elif e.type == pygame.FINGERDOWN and exit_btn.collidepoint(e.x * W, e.y * H):
                running = False
        draw_launcher()
        pygame.display.flip()
        clock.tick(30)
        if not GAME_QUEUE.empty():
            uid, chat_id = GAME_QUEUE.get()
            g = Game()
            g.run(on_result=award(uid, chat_id))
    pygame.quit()

# ---------- 20. ТОЧКА ВХОДА ----------
if __name__ == "__main__":
    print("🚀 Запуск DEAD STREETS: бот в фоне + игра на экране")
    threading.Thread(
        target=bot.infinity_polling,
        kwargs={"timeout": 90, "long_polling_timeout": 90},
        daemon=True).start()
    main_launcher()
