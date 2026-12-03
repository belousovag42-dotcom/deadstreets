# ================= DEAD STREETS BOT (единая сборка) =================
import sqlite3, random, time, json
import telebot
from telebot import types
from telebot.types import LabeledPrice, MenuButtonWebApp, WebAppInfo, ReplyKeyboardMarkup

# ---------- 1. НАСТРОЙКИ ----------
TOKEN = "8602301760:AAFsGGywE7X_7ot7t_-z8LjeqV48ASf2cxw"        # токен от BotFather (в кавычках!)
DEV_ID = 7294623977          # твой Telegram ID (без кавычек!)
MINIAPP_URL = "https://твой_логин.github.io/deadstreets/"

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
    kb.add(types.KeyboardButton(
        "🌆 Открыть DEAD STREETS",
        web_app=WebAppInfo(url=MINIAPP_URL)))
    bot.send_message(m.chat.id,
        "🌆 Мини-приложение DEAD STREETS:\n"
        "нажми кнопку внизу экрана — откроется весь интерфейс города.",
        reply_markup=kb)

# ---------- 2. БАЗА ДАННЫХ ----------
db = sqlite3.connect("game.db", check_same_thread=False)
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY,
  name TEXT,
  username TEXT,
  balance INTEGER DEFAULT 500,
  job TEXT,
  last_work INTEGER DEFAULT 0,
  last_daily INTEGER DEFAULT 0,
  banned INTEGER DEFAULT 0,
  premium_until INTEGER DEFAULT 0,
  donate_rank TEXT,
  admin_level INTEGER DEFAULT 0,
  xp INTEGER DEFAULT 0,
  cases INTEGER DEFAULT 0,
  bank INTEGER DEFAULT 0,
  bank_until INTEGER DEFAULT 0,
  last_rob INTEGER DEFAULT 0,
  last_game_win INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS mutes(user_id INTEGER, until INTEGER);
CREATE TABLE IF NOT EXISTS apps(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  name TEXT,
  text TEXT,
  status TEXT DEFAULT 'new',
  reviewed_by INTEGER);
CREATE TABLE IF NOT EXISTS warns(
  user_id INTEGER,
  reason TEXT,
  by_id INTEGER,
  ts INTEGER);
CREATE TABLE IF NOT EXISTS access_requests(
  request_id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  requested_time INTEGER,
  status TEXT DEFAULT 'pending');
""")
db.commit()

CANON = ["id", "name", "username", "balance", "job", "last_work",
         "last_daily", "banned", "premium_until", "donate_rank", "admin_level",
         "xp", "cases", "bank", "bank_until", "last_rob", "last_game_win"]
DEFAULTS = {"name": "игрок", "username": "", "balance": 500, "job": None,
            "last_work": 0, "last_daily": 0, "banned": 0,
            "premium_until": 0, "donate_rank": None, "admin_level": 0,
            "xp": 0, "cases": 0, "bank": 0, "bank_until": 0,
            "last_rob": 0, "last_game_win": 0}

def get_user(uid, u=None):
    cols = [r[1] for r in db.execute("PRAGMA table_info(users)")]
    changed = False
    for c in CANON:
        if c not in cols:
            decl = ("TEXT" if c in ("name", "username", "job", "donate_rank")
                    else "INTEGER DEFAULT 0")
            db.execute(f"ALTER TABLE users ADD COLUMN {c} {decl}")
            cols.append(c)
            changed = True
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
            db.execute("INSERT INTO users(id, name, username, balance) "
                       "VALUES(?,?,?,500)", (uid, nm, un))
            db.commit()
            row = db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        else:
            cur = as_canon(row)
            if cur[1] != nm or (cur[2] or "") != un:
                db.execute("UPDATE users SET name=?, username=? WHERE id=?",
                           (nm, un, uid))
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
    row = db.execute("SELECT id FROM users WHERE username=?",
                     (uname,)).fetchone()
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
}

ADMIN_RANKS = {
    1: "стажёр", 2: "админ", 3: "известный админ",
    4: "доверенный админ", 5: "младший модератор",
    6: "модератор", 7: "старший модератор",
    8: "зам. ветеран админа", 9: "ветеран админ",
    10: "зам. главы", 11: "глава", 12: "программист",
}

QUOTA = {1: 20, 2: 20, 3: 15, 4: 15, 5: 10, 6: 10,
         7: 5, 8: 5, 9: 2, 10: 2, 11: 1, 12: 2}

def quota_free(lvl):
    if lvl not in QUOTA:
        return 10**9
    cnt = db.execute("SELECT COUNT(*) FROM users WHERE admin_level=?",
                     (lvl,)).fetchone()[0]
    return QUOTA[lvl] - cnt

def quota_str(lvl):
    if lvl not in QUOTA:
        return f"{ADMIN_RANKS[lvl]} | без лимита"
    cnt = db.execute("SELECT COUNT(*) FROM users WHERE admin_level=?",
                     (lvl,)).fetchone()[0]
    return f"{ADMIN_RANKS[lvl]} | {cnt}/{QUOTA[lvl]}"

PERMS = {
    1:  ["🧾 /donaters — список донатеров",
         "👥 /adms — список администрации",
         "🔇 /mute @ник минуты • 🔊 /unmute @ник",
         "⚠️ /warn @ник причина • 📋 /warns @ник • ❌ /unwarn @ник"],
    2:  ["⛔ /ban @ник • 🔓 /unban @ник"],
    3:  ["📥 /apps — заявки • ✅ /accept номер • ❌ /reject номер"],
    4:  ["💰 /give @ник сумма — выдать монеты (можно себе)",
         "📉 /take @ник сумма — забрать монеты (можно у себя)",
         "🚪 /kick @ник • ♻️ /reset @ник"],
    5:  ["🔇 мут до 7 дней (10080 минут)"],
    6:  ["💼 /setjob @ник работа",
         "🎁 /givecase @ник количество"],
    7:  ["📋 /banlist — список забаненных"],
    8:  ["📣 /bc текст — рассылка всем игрокам"],
    9:  ["— почётные полномочия —"],
    10: ["🛠 /setadmin @ник уровень (до 7)"],
    11: ["🛠 /setadmin @ник уровень (любой) • полный доступ",
         "🧰 /sql SELECT ... — прямой доступ к базе"],
    12: ["Всё как у зам. главы",
         "🧰 /spl — запросить у главы доступ к базе"],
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

BET = 50
STAR_RATE = 100          # 1 звезда = 100 монет
GAME_REWARD_MAX = 500    # максимум за одну победу в мини-игре
GAME_COOLDOWN = 120      # секунд между победами

R2S = {6: "6", 7: "7", 8: "8", 9: "9", 10: "10",
       11: "В", 12: "Д", 13: "К", 14: "А"}
SUITS = "♠♥♦♣"
GAMES = {}
POKER = {}
DUELS = {}
DURAK_INVITES = {}
SPL_APPROVED = set()

def deck36():
    d = [(r, s) for r in range(6, 15) for s in SUITS]
    random.shuffle(d)
    return d

def fmt(c):
    return f"{R2S[c[0]]}{c[1]}"

def beats(def_card, atk_card, trump):
    if def_card[1] == atk_card[1]:
        return def_card[0] > atk_card[0]
    return def_card[1] == trump and atk_card[1] != trump

def uname_of(uid):
    u = get_user(uid)
    return "@" + u[2] if u[2] else u[1]

def can_sql(uid):
    if uid == DEV_ID:
        return True
    lvl = admin_lvl(uid)
    if lvl == 11:
        return True
    if lvl == 12 and uid in SPL_APPROVED:
        return True
    return False

# ---------- 4. МЕНЮ ----------
def main_menu(uid):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("👤 Профиль", callback_data="m:profile"),
           types.InlineKeyboardButton("💼 Кошелёк", callback_data="m:wallet"))
    kb.add(types.InlineKeyboardButton("🃏 Дурак", callback_data="m:durak"),
           types.InlineKeyboardButton("♠️ Покер", callback_data="m:poker"))
    kb.add(types.InlineKeyboardButton("🎰 Казино", callback_data="m:casino"),
           types.InlineKeyboardButton("🛒 Магазин", callback_data="m:shop"))
    kb.add(types.InlineKeyboardButton("🎁 Открыть кейс", callback_data="m:case"),
           types.InlineKeyboardButton("⚔️ Дуэль", callback_data="m:duel"))
    kb.add(types.InlineKeyboardButton("💼 Генератор", callback_data="m:gen"),
           types.InlineKeyboardButton("💎 Донаты", callback_data="m:donate"))
    kb.add(types.InlineKeyboardButton("🎮 Мини-игра Дурак", callback_data="m:play_durak"),
           types.InlineKeyboardButton("📜 Устав", callback_data="m:rules"))
    if admin_lvl(uid) > 0 or uid == DEV_ID:
        kb.add(types.InlineKeyboardButton("🛠 Админ-панель", callback_data="m:panel"))
        kb.add(types.InlineKeyboardButton("🎓 Экзамен на повышение",
                                          callback_data="m:promote"))
    else:
        kb.add(types.InlineKeyboardButton("📝 Подать заявку", callback_data="m:apply"))
    if uid == DEV_ID:
        kb.add(types.InlineKeyboardButton("🧰 Панель программиста",
                                          callback_data="m:dev"))
    return kb

@bot.message_handler(commands=["start", "menu"])
def start(m):
    get_user(m.from_user.id, m.from_user)
    bot.send_message(m.chat.id,
        "Добро пожаловать на <b>DEAD STREETS</b>! 🏙️\n"
        "Работа: /work • Профессии: /jobs • Топ: /top\n"
        "Казино: /coin /dice /slots /guess • Дуэль: /duel @ник\n"
        "Ограбление: /rob • Банк: /bank • Магазин: /shop\n"
        "Кейсы: /caseopen • Уровень: /level • Донат: /donate • /star\n"
        "Генератор: /gen • Документ: /doc • Устав: /rules\n"
        "Все команды: /help • Мини-приложение: /app\n"
        "Или жми кнопки ниже:",
        reply_markup=main_menu(m.from_user.id))

@bot.message_handler(commands=["rules"])
def rules_cmd(m):
    bot.send_message(m.chat.id, RULES)

@bot.callback_query_handler(func=lambda c: c.data == "m:rules")
def cb_rules(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, RULES)

@bot.message_handler(commands=["help"])
def help_cmd(m):
    bot.send_message(m.chat.id,
        "📖 <b>Команды DEAD STREETS</b>\n\n"
        "👤 /profile @ник — профиль • /id — свой ID\n"
        "💰 /pay @ник сумма — перевод\n"
        "🔨 /work — работа • /jobs — профессии • /job название\n"
        "🎁 /daily — бонус • /top — топ богачей • /topxp — топ уровней\n"
        "🃏 /durak @ник — дурак (приглашение в личку)\n"
        "🎮 Мини-игра Дурак — кнопка в меню (играй, победы приносят монеты)\n"
        "♠️ /poker — покер с ботом\n"
        "🪙 /coin сумма • 🎲 /dice сумма • 🎰 /slots сумма\n"
        "🎯 /guess ставка число — угадай число (×8)\n"
        "⚔️ /duel @ник сумма — дуэль\n"
        "🕵️ /rob — ограбление • 🏦 /bank — вклад\n"
        "🛒 /shop • /buy товар • 🎁 /caseopen\n"
        "💼 /gen [число] — приказ (50–100) • 📄 /doc [число] (100–200)\n"
        "⭐ /level — уровень • 💎 /donate • /star • /dpanel\n"
        "📜 /rules — устав • 🌆 /app — мини-приложение\n"
        "📝 /apply — заявка в админы\n"
        "🎓 /promote — экзамен на повышение (админы, до 9 ранга)\n\n"
        "🛠 <b>Админам:</b> /panel /adms /warn /warns /unwarn /mute /unmute "
        "/kick /ban /unban /reset /setjob /givecase /give /take /banlist "
        "/apps /accept /reject /bc /donaters\n"
        "🧰 <b>Программисту и главе:</b> /spl — доступ к базе")

@bot.callback_query_handler(func=lambda c: c.data == "m:durak")
def cb_durak(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "🃏 /durak @ник — пригласить игрока.\n"
        "Приглашение придёт ему в личку: принять или отказаться.\n"
        "Отказ стоит денег: случайно либо 1000 монет, либо ставка (50).\n"
        "А ещё есть мини-игра Дурак — кнопка «🎮 Мини-игра Дурак» в меню.")

@bot.callback_query_handler(func=lambda c: c.data == "m:poker")
def cb_poker(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id, "♠️ Команда /poker — игра против бота.")

@bot.callback_query_handler(func=lambda c: c.data == "m:casino")
def cb_casino(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "🎰 <b>Казино DEAD STREETS</b>\n"
        "🪙 /coin сумма — монетка, шанс 50/50, выигрыш ×2\n"
        "🎲 /dice сумма — кости против бота, больше — забираешь\n"
        "🎰 /slots сумма — три символа: 3 в ряд ×5, 2 ×2\n"
        "🎯 /guess ставка число — угадай число от 1 до 10, выигрыш ×8")

@bot.callback_query_handler(func=lambda c: c.data == "m:shop")
def cb_shop(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "🛒 Полный список — /shop.\nПокупка: /buy название товара.")

@bot.callback_query_handler(func=lambda c: c.data == "m:case")
def cb_case(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "🎁 Купи кейс в /shop (500 монет) и открывай: /caseopen\n"
        "Шансы: 30% пусто • 40% +200 • 20% +500 • 10% +2000")

@bot.callback_query_handler(func=lambda c: c.data == "m:duel")
def cb_duel(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "⚔️ Вызов на дуэль: /duel @ник сумма\n"
        "Оба ставят монеты, победитель забирает банк.")

@bot.callback_query_handler(func=lambda c: c.data == "m:gen")
def cb_gen(call):
    bot.answer_callback_query(call.id)
    bot.send_message(call.message.chat.id,
        "💼 /gen [число 50–100] — приказ начальника\n"
        "📄 /doc [число 100–200] — служебный документ\n"
        "Без числа — случайный объём внутри диапазона.")

@bot.callback_query_handler(func=lambda c: c.data == "m:play_durak")
def cb_play_durak(call):
    bot.answer_callback_query(call.id)
    kb = ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton(
        "🃏 Открыть игру Дурак", web_app=WebAppInfo(url=MINIAPP_URL)))
    bot.send_message(call.message.chat.id,
        "🎮 <b>DEAD STREETS | Дурак (мини-игра)</b>\n\n"
        "Сыграй партию против бота — победа приносит монеты!\n"
        "Максимум за одну победу: 500 монет + бонус за «чистую» победу.\n"
        "Нажми кнопку ниже, чтобы начать.",
        reply_markup=kb)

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
    bot.send_message(m.chat.id,
        f"🆔 Твой ID: <code>{m.from_user.id}</code>")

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
            return bot.send_message(
                m.chat.id,
                f"Игрок {target} не найден — он должен написать боту /start.")
        if uid == m.from_user.id:
            return bot.send_message(m.chat.id, "Себе переводить нельзя 🙂")
        add_balance(m.from_user.id, -amount)
        add_balance(uid, amount)
        bot.send_message(m.chat.id,
            f"💸 Перевёл <b>{amount}</b> монет игроку {uname_of(uid)}.")
        try:
            bot.send_message(uid,
                f"💸 {sender[1]} перевёл тебе {amount} монет!")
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
    bot.send_message(m.chat.id, f"Ты устроился(ась): <b>{parts[1].lower()}</b>! 💼")

@bot.message_handler(commands=["work"])
def work_cmd(m):
    bot.send_message(m.chat.id, do_work(m.from_user.id))

@bot.message_handler(commands=["daily"])
def daily_cmd(m):
    bot.send_message(m.chat.id, do_daily(m.from_user.id))

@bot.message_handler(commands=["top"])
def top_cmd(m):
    rows = db.execute(
        "SELECT name, username, balance, donate_rank FROM users "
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
        f"{i+1}. {('@' + r[1]) if r[1] else r[0]} — {r[2]} XP"
        for i, r in enumerate(rows))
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
           "Надеюсь, до пятницы этого не потребуется повторять.",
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
    sents = set()
    guard = 0
    while len(sents) < n and guard < n * 60:
        s = random.choice(BOSSTMPL).format(
            topic=random.choice(TOPICS), action=random.choice(ACTIONS),
            deadline=random.choice(DEADLINES), penalty=random.choice(PENALTIES),
            motive=random.choice(MOTIVES))
        sents.add(s)
        guard += 1
    out = list(sents)
    while len(out) < n:
        out.append(random.choice(BOSSTMPL).format(
            topic=random.choice(TOPICS), action=random.choice(ACTIONS),
            deadline=random.choice(DEADLINES), penalty=random.choice(PENALTIES),
            motive=random.choice(MOTIVES)))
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

# ---------- 8. КАЗИНО, ДУЭЛИ, ОГРАБЛЕНИЕ, БАНК ----------
def take_bet(m, uid):
    try:
        bet = int(m.text.split()[1])
        u = get_user(uid)
        if bet <= 0 or u[3] < bet:
            bot.send_message(m.chat.id,
                f"Ставка не по карману. Баланс: {u[3]:,}. 💸")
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
        bot.send_message(m.chat.id,
            f"🪙 Выпала решка — <b>победа!</b> +{bet} монет.")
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
        return bot.send_message(
            m.chat.id, "Формат: /guess ставка число (от 1 до 10)")
    if not 1 <= num <= 10:
        return bot.send_message(m.chat.id, "Число — от 1 до 10.")
    u = get_user(m.from_user.id, m.from_user)
    if bet <= 0 or u[3] < bet:
        return bot.send_message(m.chat.id,
            f"Ставка не по карману. Баланс: {u[3]:,}. 💸")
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

@bot.message_handler(commands=["duel"])
def duel_cmd(m):
    if m.chat.id in DUELS:
        return bot.send_message(m.chat.id, "Дуэль уже ждёт ответа в этом чате.")
    try:
        target, amount = m.text.split()[1], int(m.text.split()[2])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /duel @ник сумма")
    if amount <= 0:
        return bot.send_message(m.chat.id, "Сумма должна быть больше нуля.")
    uid, tu = resolve_target(target)
    if not tu:
        return bot.send_message(
            m.chat.id, f"Игрок {target} не найден — он должен написать боту /start.")
    if uid == m.from_user.id:
        return bot.send_message(m.chat.id, "Драться с самим собой? Это к зеркалу 🙂")
    a, b = get_user(m.from_user.id), get_user(uid)
    if a[3] < amount or b[3] < amount:
        return bot.send_message(m.chat.id, "У одного из бойцов не хватает монет.")
    DUELS[m.chat.id] = (m.from_user.id, uid, amount)
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(
        f"⚔️ Принять дуэль ({amount} монет)",
        callback_data=f"duel:{m.from_user.id}:{amount}"))
    bot.send_message(m.chat.id,
        f"⚔️ {uname_of(m.from_user.id)} вызывает "
        f"{uname_of(uid)} на дуэль на <b>{amount}</b> монет!",
        reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data.startswith("duel:"))
def duel_accept(call):
    chat_id = call.message.chat.id
    pend = DUELS.get(chat_id)
    if not pend:
        return bot.answer_callback_query(call.id, "Вызов уже неактуален")
    challenger, target, amount = pend
    if call.from_user.id != target:
        return bot.answer_callback_query(call.id, "Это вызов не тебе!")
    DUELS.pop(chat_id)
    add_balance(challenger, -amount)
    add_balance(target, -amount)
    winner = random.choice([challenger, target])
    add_balance(winner, amount * 2)
    wn = get_user(winner)[1]
    bot.send_message(chat_id,
        f"⚔️ Дуэль состоялась!\n🏆 <b>{wn}</b> побеждает и забирает {amount*2} монет!")

@bot.message_handler(commands=["rob"])
def rob_cmd(m):
    u = get_user(m.from_user.id, m.from_user)
    if u[7]:
        return bot.send_message(m.chat.id, "Ты забанен — улица тебя не слышит.")
    left = int(3600 - (time.time() - u[15]))
    if left > 0:
        return bot.send_message(m.chat.id,
            f"🕵️ Полиция тебя пасует. Следующее ограбление через {left // 60} мин.")
    db.execute("UPDATE users SET last_rob=? WHERE id=?",
               (int(time.time()), m.from_user.id))
    db.commit()
    if random.random() < 0.45:
        gain = random.randint(100, 400)
        add_balance(m.from_user.id, gain)
        bot.send_message(m.chat.id,
            f"🕵️ Удачный налёт! В кармане <b>+{gain}</b> монет. Замели? Нет.")
    else:
        loss = random.randint(80, 250)
        loss = min(loss, u[3])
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
        f"🏦 <b>Банк</b>\nНа вкладе: {u[13]:,} монет\n"
        f"Ставка: +10% за 12 часов\n\n"
        f"Вложить: /bank put сумма • Забрать: /bank take")

# ---------- 9. МАГАЗИН ----------
STORE = {
    "чай":       (100, "🍵"),
    "кофе":      (300, "☕"),
    "конфеты":   (120, "🍬"),
    "мороженое": (150, "🍦"),
    "шоколад":   (200, "🍫"),
    "кола":      (130, "🥤"),
    "вода":      (80,  "💧"),
    "спрайт":    (140, "🥤"),
    "бутерброд": (180, "🥪"),
    "хот-дог":   (220, "🌭"),
    "шаурма":    (350, "🌯"),
    "пицца":     (500, "🍕"),
    "бургер":    (400, "🍔"),
    "кейс":      (500, "🎁"),
}

def shop_text():
    lines = [f"{em} {name} — {price} монет" for name, (price, em) in STORE.items()]
    return ("🛒 <b>Магазин DEAD STREETS</b>\n"
            "Покупка: /buy название товара\n\n" + "\n".join(lines))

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
        bot.send_message(m.chat.id,
            f"{em} {item} — вкусно! +10 опыта. Приятного аппетита!")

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

# ---------- 10. ДУРАК (PvP, приглашение в личку) ----------
def other(g, uid):
    return g["players"][0] if g["players"][1] == uid else g["players"][1]

@bot.message_handler(commands=["durak"])
def durak_cmd(m):
    if m.chat.id in GAMES:
        return bot.send_message(m.chat.id, "Партия уже идёт — доиграй её.")
    opp = None
    if m.reply_to_message:
        opp = m.reply_to_message.from_user
    elif len(m.text.split()) > 1:
        uid, u = resolve_target(m.text.split()[1])
        if u:
            class FakeU: pass
            fu = FakeU()
            fu.id = uid
            fu.first_name = u[1]
            fu.username = u[2]
            opp = fu
    if opp is None or opp.id == m.from_user.id:
        return bot.send_message(
            m.chat.id, "Кого вызываем? Ответь на сообщение соперника или: /durak @ник")

    invitee = get_user(opp.id, opp)
    if invitee[7]:
        return bot.send_message(m.chat.id, f"{invitee[1]} забанен — игра невозможна.")
    if invitee[3] < BET:
        return bot.send_message(m.chat.id, f"У {invitee[1]} нет {BET} монет на ставку.")
    if opp.id in DURAK_INVITES:
        return bot.send_message(m.chat.id, "У этого игрока уже есть непринятое приглашение.")

    get_user(m.from_user.id, m.from_user)
    DURAK_INVITES[opp.id] = (m.chat.id, m.from_user.id)
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ Принять", callback_data="dkv:ok"),
           types.InlineKeyboardButton("❌ Отказаться", callback_data="dkv:no"))
    try:
        bot.send_message(opp.id,
            f"🃏 <b>Тебя позвали играть в дурака!</b>\n\n"
            f"Игрок: <b>{uname_of(m.from_user.id)}</b>\n"
            f"Ставка: {BET} монет с каждого, банк {BET*2}.\n"
            f"Игра пройдёт в чате, откуда был вызов.\n\n"
            f"⚠️ За отказ штраф: случайно либо <b>1000</b> монет, "
            f"либо ставка ({BET}).",
            reply_markup=kb)
        bot.send_message(m.chat.id,
            f"📬 Приглашение отправлено в личку игроку {uname_of(opp.id)}. Ждём ответ.")
    except Exception:
        DURAK_INVITES.pop(opp.id, None)
        bot.send_message(m.chat.id,
            f"Не удалось написать в личку игроку {uname_of(opp.id)} — "
            f"он должен первым написать боту /start.")

@bot.callback_query_handler(func=lambda c: c.data.startswith("dkv:"))
def durak_invite_cb(call):
    invitee_id = call.from_user.id
    pend = DURAK_INVITES.get(invitee_id)
    if not pend:
        return bot.answer_callback_query(call.id, "Приглашение уже неактуально")
    chat_id, challenger_id = pend
    u = get_user(invitee_id, call.from_user)

    if call.data == "dkv:ok":
        DURAK_INVITES.pop(invitee_id)
        bot.answer_callback_query(call.id, "Принято!")
        try:
            bot.edit_message_text(
                f"🃏 Ты принял вызов от {uname_of(challenger_id)}. Игра началась!",
                call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        class FakeU: pass
        fu = FakeU()
        fu.id = invitee_id
        fu.first_name = u[1]
        fu.username = u[2]
        challenger_u = get_user(challenger_id)
        chu = FakeU()
        chu.id = challenger_id
        chu.first_name = challenger_u[1]
        chu.username = challenger_u[2]
        durak_start(chat_id, chu, fu)
    else:
        DURAK_INVITES.pop(invitee_id)
        bot.answer_callback_query(call.id, "Отказано")
        penalty = random.choice([1000, BET])
        penalty = min(penalty, u[3])
        add_balance(invitee_id, -penalty)
        try:
            bot.edit_message_text(
                f"❌ Ты отказался от игры с {uname_of(challenger_id)}.\n"
                f"💸 Штраф: <b>-{penalty}</b> монет.",
                call.message.chat.id, call.message.message_id)
        except Exception:
            pass
        try:
            bot.send_message(challenger_id,
                f"🃏 {uname_of(invitee_id)} отказался от игры в дурака.\n"
                f"Он заплатил штраф {penalty} монет.")
        except Exception:
            pass
        bot.send_message(chat_id,
            f"🃏 {uname_of(invitee_id)} отказался от партии. Штраф: {penalty} монет.")

def durak_start(chat_id, a, b):
    for u in (a, b):
        gu = get_user(u.id, u)
        if gu[7]:
            return bot.send_message(chat_id, f"{gu[1]} забанен — игра невозможна.")
        if gu[3] < BET:
            return bot.send_message(chat_id, f"У {gu[1]} нет {BET} монет на ставку.")
    for u in (a, b):
        add_balance(u.id, -BET)
    deck = deck36()
    hands = {a.id: [deck.pop() for _ in range(6)],
             b.id: [deck.pop() for _ in range(6)]}
    trump = deck[-1][1] if deck else random.choice(SUITS)
    def max_trump(cards):
        ts = [c[0] for c in cards if c[1] == trump]
        return max(ts) if ts else 0
    atk = a.id if max_trump(hands[a.id]) >= max_trump(hands[b.id]) else b.id
    GAMES[chat_id] = {"players": [a.id, b.id], "hands": hands, "deck": deck,
                      "trump": trump, "attacker": atk,
                      "defender": other({"players": [a.id, b.id]}, atk),
                      "table": [], "phase": "attack", "msg_id": None}
    bot.send_message(chat_id,
        f"🃏 <b>Дурак!</b> Ставка {BET} монет с каждого, банк {BET*2}.\n"
        f"Козырь: <b>{trump}</b>")
    durak_render(chat_id)

def durak_end(chat_id, winner):
    GAMES.pop(chat_id)
    add_balance(winner, BET * 2)
    bot.send_message(chat_id,
        f"🏆 <b>{get_user(winner)[1]}</b> победил в дураке и забирает {BET*2} монет!")

def durak_check_end(chat_id):
    g = GAMES[chat_id]
    if g["deck"]:
        return False
    for pid in g["players"]:
        if not g["hands"][pid]:
            durak_end(chat_id, pid)
            return True
    return False

def durak_refill(chat_id):
    g = GAMES[chat_id]
    for pid in g["players"]:
        while len(g["hands"][pid]) < 6 and g["deck"]:
            g["hands"][pid].append(g["deck"].pop())

def durak_render(chat_id):
    g = GAMES.get(chat_id)
    if not g:
        return
    names = {pid: uname_of(pid) for pid in g["players"]}
    lines = [f"🃏 <b>ДУРАК</b> | Козырь: <b>{g['trump']}</b> | Колода: {len(g['deck'])}"]
    for pid in g["players"]:
        hs = " ".join(f"<code>{fmt(c)}</code>" for c in g["hands"][pid]) or "пусто"
        lines.append(f"{names[pid]}: {hs}")
    tstr = " ".join(
        fmt(x[0]) + ("/" + fmt(x[1]) if x[1] else "/?") for x in g["table"]) or "пусто"
    lines.append(f"\nСтол: {tstr}")
    kb = types.InlineKeyboardMarkup(row_width=3)
    if g["phase"] == "attack":
        lines.append(f"⚔️ Атакует: <b>{names[g['attacker']]}</b>")
        ranks_on = {x[0] for pair in g["table"] for x in pair if x}
        for i, c in enumerate(g["hands"][g["attacker"]]):
            if not g["table"] or c[0] in ranks_on:
                kb.insert(types.InlineKeyboardButton(
                    fmt(c), callback_data=f"dk:atk:{i}"))
        if g["table"] and all(x[1] for x in g["table"]):
            kb.add(types.InlineKeyboardButton("Бито ✅", callback_data="dk:done"))
        lines.append("Подкинь карту того же ранга или нажми Бито."
                     if g["table"] else "Выбери карту для атаки.")
    else:
        lines.append(f"🛡 Отбивается: <b>{names[g['defender']]}</b>")
        last = next(x for x in reversed(g["table"]) if not x[1])
        for i, c in enumerate(g["hands"][g["defender"]]):
            if beats(c, last[0], g["trump"]):
                kb.insert(types.InlineKeyboardButton(
                    fmt(c), callback_data=f"dk:cov:{i}"))
        kb.add(types.InlineKeyboardButton("Взять 🖐", callback_data="dk:take"))
    text = "\n".join(lines)
    if g["msg_id"]:
        try:
            bot.edit_message_text(text, chat_id, g["msg_id"],
                                  reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass
    else:
        sent = bot.send_message(chat_id, text, reply_markup=kb)
        g["msg_id"] = sent.message_id

@bot.callback_query_handler(func=lambda c: c.data.startswith("dk:"))
def durak_cb(call):
    chat_id = call.message.chat.id
    g = GAMES.get(chat_id)
    if not g:
        return bot.answer_callback_query(call.id, "Партия уже завершена")
    uid = call.from_user.id
    _, act, idx_s = call.data.split(":")
    idx = int(idx_s)
    if g["phase"] == "attack" and uid == g["attacker"] and act == "atk":
        hand = g["hands"][uid]
        if idx >= len(hand):
            return bot.answer_callback_query(call.id)
        c = hand[idx]
        ranks_on = {x[0] for pair in g["table"] for x in pair if x}
        if g["table"] and c[0] not in ranks_on:
            return bot.answer_callback_query(call.id, "Ранг должен совпадать со столом!")
        if len(g["table"]) >= 6 or len(g["table"]) >= len(g["hands"][g["defender"]]):
            return bot.answer_callback_query(call.id, "Стол переполнен — жми Бито!")
        hand.pop(idx)
        g["table"].append([c, None])
        g["phase"] = "defense"
        bot.answer_callback_query(call.id)
        if not durak_check_end(chat_id):
            durak_render(chat_id)
    elif g["phase"] == "defense" and uid == g["defender"] and act == "cov":
        hand = g["hands"][uid]
        if idx >= len(hand):
            return bot.answer_callback_query(call.id)
        last = next(x for x in reversed(g["table"]) if not x[1])
        if not beats(hand[idx], last[0], g["trump"]):
            return bot.answer_callback_query(call.id, "Эта карта не бьёт!")
        last[1] = hand.pop(idx)
        g["phase"] = "attack"
        bot.answer_callback_query(call.id)
        if not durak_check_end(chat_id):
            durak_render(chat_id)
    elif g["phase"] == "attack" and uid == g["attacker"] and act == "done":
        if not (g["table"] and all(x[1] for x in g["table"])):
            return bot.answer_callback_query(call.id)
        g["table"] = []
        g["attacker"], g["defender"] = g["defender"], g["attacker"]
        bot.answer_callback_query(call.id, "Бито!")
        durak_refill(chat_id)
        if not durak_check_end(chat_id):
            durak_render(chat_id)
    elif g["phase"] == "defense" and uid == g["defender"] and act == "take":
        for pair in g["table"]:
            g["hands"][uid].append(pair[0])
            if pair[1]:
                g["hands"][uid].append(pair[1])
        g["table"] = []
        g["phase"] = "attack"
        bot.answer_callback_query(call.id, "Взял карты 🖐")
        durak_refill(chat_id)
        if not durak_check_end(chat_id):
            durak_render(chat_id)

# ---------- 11. ПОКЕР ----------
HAND_NAMES = ["Старшая карта", "Пара", "Две пары", "Тройка", "Стрит",
              "Флеш", "Фулл-хаус", "Каре", "Стрит-флеш"]
MULT = [0, 1, 2, 3, 5, 8, 12, 25, 100]

def eval_hand(cards):
    ranks = sorted([c[0] for c in cards], reverse=True)
    suits = [c[1] for c in cards]
    counts = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1
    vals = sorted(counts.values(), reverse=True)
    flush = len(set(suits)) == 1
    straight = ranks == [14, 5, 4, 3, 2] or \
        all(ranks[i] - ranks[i+1] == 1 for i in range(4))
    if flush and straight: return 8
    if 4 in vals: return 7
    if 3 in vals and 2 in vals: return 6
    if flush: return 5
    if straight: return 4
    if 3 in vals: return 3
    if vals.count(2) >= 2: return 2
    if 2 in vals: return 1
    return 0

def send_poker(chat_id):
    p = POKER[chat_id]
    cards_line = " ".join(
        ("✅" if i in p["sel"] else "") + f"<code>{fmt(c)}</code>"
        for i, c in enumerate(p["hand"]))
    cat = eval_hand(p["hand"])
    text = (f"♠️ <b>ПОКЕР</b> | Ставка {BET}\n"
            f"Игрок: {uname_of(p['uid'])}\nРука: {cards_line}\n"
            f"Комбинация: <b>{HAND_NAMES[cat]}</b>\n\n"
            "Отметь карты, которые хочешь поменять (до 5), "
            "затем «Менять». Или оставь руку как есть.")
    kb = types.InlineKeyboardMarkup(row_width=5)
    for i in range(5):
        kb.insert(types.InlineKeyboardButton(
            f"{'✅' if i in p['sel'] else i+1}", callback_data=f"pk:{i}"))
    kb.add(types.InlineKeyboardButton("🔄 Менять", callback_data="pk:go"),
           types.InlineKeyboardButton("🚫 Оставить", callback_data="pk:skip"))
    if p.get("msg_id"):
        try:
            bot.edit_message_text(text, chat_id, p["msg_id"],
                                  reply_markup=kb, parse_mode="HTML")
        except Exception:
            pass
    else:
        sent = bot.send_message(chat_id, text, reply_markup=kb)
        p["msg_id"] = sent.message_id

@bot.message_handler(commands=["poker"])
def poker_cmd(m):
    if m.chat.id in POKER:
        return bot.send_message(m.chat.id, "Рука уже идёт — доиграй её.")
    u = get_user(m.from_user.id, m.from_user)
    if u[7]:
        return bot.send_message(m.chat.id, "Ты забанен.")
    if u[3] < BET:
        return bot.send_message(m.chat.id, f"Нужно минимум {BET} монет.")
    add_balance(m.from_user.id, -BET)
    deck = deck36()
    POKER[m.chat.id] = {"uid": m.from_user.id, "deck": deck,
                        "hand": [deck.pop() for _ in range(5)],
                        "sel": set(), "msg_id": None}
    send_poker(m.chat.id)

@bot.callback_query_handler(func=lambda c: c.data.startswith("pk:"))
def poker_cb(call):
    chat_id = call.message.chat.id
    p = POKER.get(chat_id)
    if not p or call.from_user.id != p["uid"]:
        return bot.answer_callback_query(call.id)
    if call.data in ("pk:go", "pk:skip"):
        bot.answer_callback_query(call.id)
        for i in sorted(p["sel"]):
            p["hand"][i] = p["deck"].pop()
        bot_hand = [p["deck"].pop() for _ in range(5)]
        counts = {}
        for c in bot_hand:
            counts[c[0]] = counts.get(c[0], 0) + 1
        keep = [i for i, c in enumerate(bot_hand) if counts[c[0]] >= 2]
        if not keep:
            order = sorted(range(5), key=lambda i: bot_hand[i][0])
            keep = order[2:]
        for i in range(5):
            if i not in keep:
                bot_hand[i] = p["deck"].pop()
        pc, bc = eval_hand(p["hand"]), eval_hand(bot_hand)
        if pc > bc:
            add_balance(p["uid"], BET * MULT[pc])
        elif pc == bc:
            add_balance(p["uid"], BET)
        POKER.pop(chat_id)
        pl = " ".join(f"<code>{fmt(c)}</code>" for c in p["hand"])
        bl = " ".join(f"<code>{fmt(c)}</code>" for c in bot_hand)
        res = (f"🎉 Победа! Выигрыш +{BET*MULT[pc]} монет!" if pc > bc
               else "🤝 Ничья — ставка возвращается." if pc == bc
               else "💸 Бот выиграл, ставка сгорела.")
        bot.send_message(chat_id,
            f"Твоя рука: {pl}\nКомбинация: <b>{HAND_NAMES[pc]}</b>\n\n"
            f"Рука бота: {bl}\nКомбинация: <b>{HAND_NAMES[bc]}</b>\n\n{res}")
    else:
        i = int(call.data[3:])
        if i in p["sel"]:
            p["sel"].discard(i)
        else:
            p["sel"].add(i)
        bot.answer_callback_query(call.id)
        send_poker(chat_id)

# ---------- 12. МИНИ-ИГРА ДУРАК ИЗ МИНИ-ПРИЛОЖЕНИЯ ----------
@bot.message_handler(content_types=["web_app_data"])
def handle_web_app_data(message):
    try:
        data = json.loads(message.web_app_data.data)
    except Exception:
        return

    # --- Донат из мини-приложения ---
    if data.get("type") == "star_donate":
        stars = data.get("stars", 0)
        coins = data.get("coins", 0)
        if stars <= 0 or coins <= 0:
            return bot.reply_to(message, "❌ Ошибка данных.")
        price = stars * 100
        payload = json.dumps({"kind": "webapp", "stars": stars, "coins": coins})
        try:
            bot.send_invoice(
                message.chat.id,
                title=f"Пакет доната: {stars} звёзд",
                description=f"Начислено: {coins:,} игровых монет.",
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label=f"{stars} ⭐", amount=price)],
                start_parameter=f"ds_star_{stars}",
                payload=payload)
        except Exception as e:
            bot.send_message(message.chat.id, f"⚠️ Не удалось открыть счёт: {e}")
        return

    # --- Победа в мини-игре Дурак ---
    if data.get("type") == "durak_win":
        user_id = message.from_user.id   # берём ID из сообщения, не из данных!
        score = data.get("score", 0)
        cards_left = data.get("cards_left", 0)

        u = get_user(user_id, message.from_user)

        # ЗАЩИТА 1: лимит на выигрыш за раз
        if score > GAME_REWARD_MAX:
            print(f"⚠️ Попытка читерства! ID {user_id}: запрошено {score}")
            return

        # ЗАЩИТА 2: кулдаун
        now = int(time.time())
        if u[16] and (now - u[16]) < GAME_COOLDOWN:
            left = GAME_COOLDOWN - (now - u[16])
            return bot.send_message(message.chat.id,
                f"⏳ Награда за игру ещё на перезарядке: {left} сек.")

        reward = score
        if cards_left == 0:
            reward += 50
        reward = min(reward, GAME_REWARD_MAX + 50)

        add_balance(user_id, reward)
        add_xp(user_id, 10)
        db.execute("UPDATE users SET last_game_win=? WHERE id=?", (now, user_id))
        db.commit()

        u2 = get_user(user_id)
        bot.send_message(message.chat.id,
            f"🃏 <b>Победа в Дурака!</b>\n\n"
            f"🏆 Награда: <b>+{reward:,}</b> монет • +10 опыта\n"
            f"🎮 Карт у соперника осталось: {cards_left}\n"
            f"💰 Баланс: {u2[3]:,} монет")
        return

# ---------- 13. ДОНАТЫ (Telegram Stars) ----------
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
            prices=[LabeledPrice(label=f"{stars} ⭐", amount=stars * 100)],
            start_parameter="ds_star_topup",
            payload=json.dumps({"kind": "topup", "stars": stars}))
    except Exception as e:
        bot.send_message(m.chat.id, f"⚠️ Не удалось открыть счёт: {e}")

@bot.callback_query_handler(func=lambda c: c.data.startswith("buy:"))
def buy(call):
    name = call.data[4:]
    if call.message.chat.type != "private":
        bot.answer_callback_query(call.id,
            "Счёт работает только в личке с ботом!")
        return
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

    # Ранг из донат-меню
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
                f"💰 Донат: {name} ({'продление' if kind=='renew' else 'новый'}) "
                f"— {sp.total_amount}⭐ от {uname_of(uid)}")
        except Exception:
            pass
        return

    # Пополнение из /star или мини-приложения
    try:
        pd = json.loads(payload)
        if pd.get("kind") == "topup":
            stars = pd["stars"]
            coins = stars * STAR_RATE
        elif pd.get("kind") == "webapp":
            stars = pd["stars"]
            coins = pd["coins"]
        else:
            raise ValueError
    except Exception:
        stars = sp.total_amount // 100
        coins = stars * STAR_RATE

    add_balance(uid, coins)
    bot.send_message(m.chat.id,
        f"✅ <b>Оплата успешна!</b>\n"
        f"💳 Оплачено: {stars} ⭐ звёзд\n"
        f"💰 Начислено: {coins:,} монет\n"
        f"Баланс: {get_user(uid)[3]:,}")
    try:
        bot.send_message(DEV_ID,
            f"💰 Пополнение: {stars}⭐ от {uname_of(uid)}")
    except Exception:
        pass

# ---------- 14. ДОНАТ-ПАНЕЛЬ ----------
@bot.callback_query_handler(func=lambda c: c.data == "m:dpanel")
def cb_dpanel(call):
    bot.answer_callback_query(call.id)
    dpanel(call.message.chat.id, call.from_user.id)

@bot.message_handler(commands=["dpanel"])
def dpanel_cmd(m):
    dpanel(m.chat.id, m.from_user.id)

def dpanel(chat_id, uid):
    u = get_user(uid)
    if not is_premium(uid):
        return bot.send_message(chat_id,
            "👑 <b>Донат-панель</b>\nУ тебя пока нет ранга.\n"
            "Купи его в разделе «💎 Донаты» — и панель оживёт!")
    left = int(u[8] - time.time())
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("💎 Купить/продлить ранг",
                                      callback_data="m:donate"))
    kb.add(types.InlineKeyboardButton("👤 Профиль", callback_data="m:profile"))
    bot.send_message(chat_id,
        f"👑 <b>Донат-панель</b>\n"
        f"Ранг: <b>{u[9]}</b>\n"
        f"Осталось: <b>{left // 86400} дн. {(left % 86400) // 3600} ч.</b>\n\n"
        f"Активные бонусы:\n"
        f"• ×2 к работе и ежедневному бонусу\n"
        f"• 👑 рядом с ником в топе\n"
        f"• доступ к этой панели",
        reply_markup=kb)

# ---------- 15. АДМИН-ПАНЕЛЬ И ЗАЯВКИ-АНКЕТА ----------
@bot.callback_query_handler(func=lambda c: c.data == "m:panel")
def cb_panel(call):
    bot.answer_callback_query(call.id)
    admin_panel(call.message.chat.id, call.from_user.id)

@bot.message_handler(commands=["panel"])
def panel_cmd(m):
    admin_panel(m.chat.id, m.from_user.id)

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
        f"🛠 <b>Админ-панель DEAD STREETS</b>\n"
        f"Твой ранг: <b>{rank_name}</b>\n\n"
        f"📊 <b>Лимиты мест:</b>\n" +
        "\n".join(quota_str(i) for i in range(1, 13)) + "\n\n"
        f"Доступно:\n" + "\n".join(perms))

APP_QS = [
    ("1/5. Был ли у вас опыт (модерации/админки/ботов)?", "yn"),
    ("2/5. Вы разбираетесь в админ-панели?", "yn"),
    ("3/5. Знаете ли вы правила группы?", "yn"),
    ("4/5. Представь, что в чате кто-то устроил волну оффтопа "
     "и сорвал обсуждение лора — как ты быстро восстановишь порядок, "
     "не ломая «теневой» вайб группы?", "text"),
    ("5/5. Назови одно правило, которое ты будешь модерировать строже всего, "
     "и коротко объясни, почему именно оно держит атмосферу улиц "
     "в DEAD STREETS.", "text"),
]
APP_STATE = {}

def start_application(chat_id, uid):
    u = get_user(uid)
    if u[10]:
        return bot.send_message(chat_id,
            "У тебя уже есть админ-ранг — заявка не нужна 🙂")
    row = db.execute("SELECT id FROM apps WHERE user_id=? AND status='new'",
                     (uid,)).fetchone()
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
    db.execute("INSERT INTO apps(user_id, name, text) VALUES(?,?,?)",
               (uid, u[1], full_text))
    db.commit()
    nick = f" (@{u[2]})" if u[2] else f" (ID {uid})"
    notify = (f"📥 <b>Новая заявка на админство!</b>\n"
              f"От: {u[1]}{nick}\n\n{full_text}")
    for (aid,) in db.execute(
            "SELECT id FROM users WHERE admin_level>=3 AND admin_level<=7"
    ).fetchall():
        try:
            bot.send_message(aid, notify)
        except Exception:
            pass
    try:
        bot.send_message(DEV_ID, notify)
    except Exception:
        pass
    return ("✅ <b>Заявка отправлена!</b>\n"
            "Её увидят модераторы от «известного админа» до "
            "«старшего модератора». Ждём решения.")

@bot.message_handler(commands=["apply"])
def apply_cmd(m):
    start_application(m.chat.id, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data == "m:apply")
def cb_apply(call):
    bot.answer_callback_query(call.id)
    start_application(call.message.chat.id, call.from_user.id)

@bot.message_handler(
    func=lambda m: m.from_user.id in APP_STATE
    and not (m.text or "").startswith("/"))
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
            return bot.send_message(
                m.chat.id, "Напиши подробнее — минимум 20 символов.")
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
    rows = db.execute("SELECT id, user_id, name, text FROM apps "
                      "WHERE status='new'").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "📥 Новых заявок нет.")
    lines = []
    for r in rows:
        un = get_user(r[1])[2]
        lines.append(f"#{r[0]} | {r[2]} ({'@' + un if un else 'ID ' + str(r[1])})"
                     f"\n💬 {r[3][:600]}")
    bot.send_message(m.chat.id,
        f"📥 <b>Заявки на админство:</b>\n\n" + "\n\n".join(lines))

@bot.message_handler(commands=["accept", "reject"])
def review_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 3 and lvl != 12 and m.from_user.id != DEV_ID: return
    try:
        app_id = int(m.text.split()[1])
    except (ValueError, IndexError):
        return bot.send_message(m.chat.id, "Формат: /accept номер_заявки")
    row = db.execute("SELECT user_id, name, status FROM apps WHERE id=?",
                     (app_id,)).fetchone()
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
            f"✅ Заявка #{app_id} принята. {uname_of(row[0])} — стажёр "
            f"({QUOTA[1] - quota_free(1)}/{QUOTA[1]} мест занято).")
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

# ---------- 16. ЭКЗАМЕН НА ПОВЫШЕНИЕ (до 9 ранга) ----------
ADV_QS = [
    "1/10. В группе одновременно начался массовый флуд, кто-то выложил "
    "запрещённый контент, а несколько пользователей пишут в личку админу "
    "«где модерация?». Как ты расставишь приоритеты и в какой "
    "последовательности будешь действовать в первые 15 минут?",
    "2/10. Участник регулярно нарушает правила, но у него высокая "
    "вовлечённость: много комментирует, запускает обсуждения, собирает "
    "реакции. Как ты будешь балансировать между активностью и правилами? "
    "Дай план из 3–4 шагов.",
    "3/10. Спор двух авторитетных участников быстро накаляется. Какие "
    "приёмы деэскалации ты используешь, чтобы не выглядеть «заминающим "
    "проблему», но и не допустить оскорблений?",
    "4/10. Как ты будешь проверять достоверность жалобы («он спамит», "
    "«он оскорбляет», «он выдаёт себя за админа»), чтобы не банить по "
    "первому сигналу, но и не затягивать с реакцией?",
    "5/10. В группе появился бот-спаммер с однотипными сообщениями и "
    "разными ссылками. Опиши алгоритм: какие инструменты Telegram "
    "используешь, кого уведомляешь, какие данные собираешь для "
    "старшего админа.",
    "6/10. Часть пользователей игнорирует закреплённые правила. Что ты "
    "сделаешь, чтобы повысить осведомлённость, не превращая чат в "
    "«напоминалку» и не раздражая остальных?",
    "7/10. Как ты организуешь хранение и быстрый доступ к доказательствам "
    "нарушений (скриншоты, ссылки, логи)? Предложи простую и надёжную "
    "схему, которую легко передать другому админу.",
    "8/10. Участник просит раскрыть, кто на него пожаловался. Как ты "
    "ответишь, чтобы сохранить конфиденциальность заявителя?",
    "9/10. Ты хочешь ввести новое правило. Напиши короткий шаблон анонса "
    "(3–4 предложения): причина, срок, последствия, возможность задать вопросы.",
    "10/10. Как ты будешь отслеживать «скрытые» нарушения: сарказм, "
    "пассивную агрессию, систематические перебивания? Приведи 2–3 "
    "конкретных маркера.",
]
ADV_STATE = {}

def start_promotion(chat_id, uid):
    lvl = admin_lvl(uid)
    if lvl < 1 and uid != DEV_ID:
        return bot.send_message(chat_id,
            "🚫 Экзамен на повышение доступен только администрации.\n"
            "Сначала подай заявку: /apply")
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
    for (aid,) in db.execute(
            "SELECT id FROM users WHERE admin_level>=8").fetchall():
        try:
            bot.send_message(aid, notify)
        except Exception:
            pass
    try:
        bot.send_message(DEV_ID, notify)
    except Exception:
        pass
    return ("✅ <b>Экзамен сдан на рассмотрение!</b>\n"
            "Ответы ушли зам. ветерана, ветерану и зам. главы. "
            "Решение о повышении — за ними.")

@bot.message_handler(commands=["promote"])
def promote_cmd(m):
    start_promotion(m.chat.id, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data == "m:promote")
def cb_promote(call):
    bot.answer_callback_query(call.id)
    start_promotion(call.message.chat.id, call.from_user.id)

@bot.message_handler(
    func=lambda m: m.from_user.id in ADV_STATE
    and not (m.text or "").startswith("/"))
def adv_answer(m):
    st = ADV_STATE[m.from_user.id]
    text = (m.text or "").strip()
    if len(text) < 40:
        return bot.send_message(m.chat.id,
            "Развёрнуто, пожалуйста — минимум 40 символов.")
    st["answers"].append(text)
    st["step"] += 1
    if st["step"] >= len(ADV_QS):
        bot.send_message(m.chat.id, finish_promotion(m.from_user.id))
    else:
        bot.send_message(m.chat.id,
            f"Принято. Вопрос {st['step'] + 1}/10:\n\n{ADV_QS[st['step']]}")

# ---------- 17. АДМИН-КОМАНДЫ ----------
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
                bot.send_message(m.chat.id,
                    f"Твой ранг позволяет максимум {max_mins // 60} ч. Ставлю его.")
            db.execute("INSERT INTO mutes VALUES(?,?)",
                       (uid, int(time.time()) + mins * 60))
            bot.send_message(m.chat.id,
                f"🔇 Игрок {uname_of(uid)} в муте на {mins} мин.")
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
            return bot.send_message(
                m.chat.id, f"Игрок {target} не найден — он должен написать боту /start.")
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
            return bot.send_message(
                m.chat.id, f"Игрок {target} не найден — он должен написать боту /start.")
        db.execute("UPDATE users SET job=? WHERE id=?", (job, uid))
        db.commit()
        bot.send_message(m.chat.id,
            f"✅ Игроку {uname_of(uid)} выдана профессия «{job}».")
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
            return bot.send_message(
                m.chat.id, f"Игрок {target} не найден — он должен написать боту /start.")
        sign = 1 if m.text.startswith("/give") else -1
        if sign < 0:
            victim = get_user(uid)
            amount = min(amount, victim[3])
        add_balance(uid, sign * amount)
        bot.send_message(m.chat.id,
            f"✅ {'Выдал' if sign > 0 else 'Забрал'} {amount} монет "
            f"{'у' if sign < 0 else ''}игроку {uname_of(uid)}.")
    except (ValueError, IndexError):
        bot.send_message(m.chat.id, "Формат: /give @ник сумма или /take @ник сумма")

@bot.message_handler(commands=["donaters"])
def donaters(m):
    if admin_lvl(m.from_user.id) < 1 and m.from_user.id != DEV_ID: return
    rows = db.execute("SELECT name, username, donate_rank, premium_until "
                      "FROM users WHERE premium_until > ?",
                      (int(time.time()),)).fetchall()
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
            return bot.send_message(
                m.chat.id, f"Твой ранг позволяет назначать от 1 до {max_target}.")
        if new_lvl in QUOTA and quota_free(new_lvl) <= 0:
            return bot.send_message(
                m.chat.id,
                f"⛔ На ранге «{ADMIN_RANKS[new_lvl]}» нет свободных мест "
                f"({QUOTA[new_lvl]}/{QUOTA[new_lvl]}). Лимит мест исчерпан.")
        uid, tu = resolve_target(target)
        if not tu:
            return bot.send_message(
                m.chat.id, f"Игрок {target} не найден — он должен написать боту /start.")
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
    return db.execute("SELECT COUNT(*) FROM warns WHERE user_id=?",
                      (uid,)).fetchone()[0]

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
        return bot.send_message(
            m.chat.id, f"Игрок {parts[1]} не найден — он должен написать боту /start.")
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
            bot.send_message(uid, f"⚠️ Тебе выдано предупреждение №{cnt}: {reason}.\n"
                                  "Это был третий — ты забанен.")
        except Exception:
            pass
    else:
        bot.send_message(m.chat.id,
            f"⚠️ {uname_of(uid)}: предупреждение №{cnt} из 3 — «{reason}».")
        try:
            bot.send_message(uid,
                f"⚠️ Предупреждение №{cnt} из 3: {reason}.\n"
                f"Три предупреждения — бан.")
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
    rows = db.execute("SELECT reason, ts FROM warns WHERE user_id=? "
                      "ORDER BY ts", (uid,)).fetchall()
    if not rows:
        return bot.send_message(m.chat.id,
            f"📋 У {uname_of(uid)} чистая история. Пока что.")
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
    row = db.execute("SELECT rowid FROM warns WHERE user_id=? "
                     "ORDER BY ts DESC LIMIT 1", (uid,)).fetchone()
    if not row:
        return bot.send_message(m.chat.id, f"У {uname_of(uid)} нет предупреждений.")
    db.execute("DELETE FROM warns WHERE rowid=?", (row[0],))
    db.commit()
    bot.send_message(m.chat.id,
        f"❌ Последнее предупреждение снято: {uname_of(uid)} "
        f"({warn_count(uid)}/3).")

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
    db.execute("UPDATE users SET last_work=0, last_daily=0, last_rob=0 WHERE id=?",
               (uid,))
    db.commit()
    bot.send_message(m.chat.id,
        f"♻️ Кулдауны {uname_of(uid)} сброшены — можно работать, "
        f"брать бонус и грабить прямо сейчас.")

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
    rows = db.execute("SELECT name, username, id FROM users "
                      "WHERE banned=1").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "⛔ Забаненных нет — улицы спокойны.")
    txt = "\n".join(
        f"• {('@' + r[1]) if r[1] else r[0]} (ID {r[2]})" for r in rows)
    bot.send_message(m.chat.id,
        f"⛔ <b>Забаненные ({len(rows)}):</b>\n{txt}")

@bot.message_handler(commands=["adms"])
def adms_cmd(m):
    lvl = admin_lvl(m.from_user.id)
    if lvl < 1 and m.from_user.id != DEV_ID: return
    rows = db.execute("SELECT name, username, admin_level FROM users "
                      "WHERE admin_level>0 ORDER BY admin_level DESC").fetchall()
    if not rows:
        return bot.send_message(m.chat.id, "Администрация пока не набрана.")
    txt = "\n".join(
        f"{ADMIN_RANKS[r[2]]} ({r[2]}) — "
        f"{('@' + r[1]) if r[1] else r[0]}" for r in rows)
    quotas = "\n".join(quota_str(i) for i in range(1, 13))
    bot.send_message(m.chat.id,
        f"👥 <b>Администрация DEAD STREETS:</b>\n{txt}\n\n"
        f"📊 <b>Лимиты мест:</b>\n{quotas}")

# ---------- 18. /spl — ДОСТУП ПРОГРАММИСТА К БАЗЕ ----------
@bot.message_handler(commands=["spl"])
def spl_cmd(m):
    uid = m.from_user.id
    lvl = admin_lvl(uid)
    if uid == DEV_ID or lvl == 11:
        return bot.send_message(m.chat.id,
            "🧰 У тебя уже есть прямой доступ к базе.\n"
            "Команда: /sql SELECT ... — только SELECT-запросы.")
    if lvl == 12:
        if uid in SPL_APPROVED:
            return bot.send_message(m.chat.id,
                "🧰 Доступ к базе уже открыт главой.\n"
                "Команда: /sql SELECT ...")
        row = db.execute("SELECT request_id FROM access_requests "
                         "WHERE user_id=? AND status='pending'",
                         (uid,)).fetchone()
        if row:
            return bot.send_message(m.chat.id,
                "🔐 Твой запрос уже на столе у главы. Жди ответа.")
        db.execute("INSERT INTO access_requests(user_id, requested_time, status) "
                   "VALUES(?, ?, 'pending')", (uid, int(time.time())))
        db.commit()
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton("✅ Разрешить доступ",
                                          callback_data=f"spl:ok:{uid}"))
        kb.add(types.InlineKeyboardButton("❌ Отказать",
                                          callback_data=f"spl:no:{uid}"))
        text = (f"🔐 <b>Запрос доступа к базе данных</b>\n\n"
                f"Здравствуйте! Можно ли {uname_of(uid)} получить доступ "
                f"к базе данных?\n\n"
                f"Ранг запросившего: программист 👨‍💻")
        sent_any = False
        for (cid,) in db.execute(
                "SELECT id FROM users WHERE admin_level=11").fetchall():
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
            bot.send_message(m.chat.id,
                "⛔ Глав сейчас нет в системе. Позови главу или разработчика.")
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
                     "WHERE user_id=? AND status='pending'",
                     (uid_s,)).fetchone()
    if not row:
        return bot.answer_callback_query(call.id, "Запрос уже рассмотрен")
    if decision == "ok":
        db.execute("UPDATE access_requests SET status='approved' WHERE request_id=?",
                   (row[0],))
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
        db.execute("UPDATE access_requests SET status='denied' WHERE request_id=?",
                   (row[0],))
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

# ---------- 19. ПАНЕЛЬ ПРОГРАММИСТА И /sql ----------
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

@bot.message_handler(commands=["sql"])
def sql_cmd(m):
    if not can_sql(m.from_user.id):
        lvl = admin_lvl(m.from_user.id)
        if lvl == 12:
            return bot.send_message(m.chat.id,
                "🔐 Доступ к базе не открыт. Напиши /spl — запрос уйдёт главе.")
        return bot.send_message(m.chat.id,
            "🚫 Доступ к базе есть только у главы, программиста "
            "с разрешением и разработчика.")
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

# ---------- 20. ФОНОВЫЙ ОБРАБОТЧИК (всегда последним!) ----------
@bot.message_handler(func=lambda m: True)
def all_messages(m):
    row = db.execute("SELECT until FROM mutes WHERE user_id=?",
                     (m.from_user.id,)).fetchone()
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

# ---------- 21. ЗАПУСК С ПЕРЕЗАПУСКОМ ПРИ ОБРЫВАХ СЕТИ ----------
while True:
    try:
        bot.infinity_polling(timeout=90, long_polling_timeout=90)
    except Exception as e:
        print("🔁 Соединение потеряно, перезапуск через 5 сек:", e)
        time.sleep(5)
