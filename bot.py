"""@guitaruz_bot — Gitara chalishni oʻrganish (aiogram 3).
BOT_TOKEN bo'lsa ishlaydi. WEBHOOK_URL yoki RENDER_EXTERNAL_URL bo'lsa — webhook rejimi, aks holda polling.
"""
import asyncio, logging, os, sqlite3

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("BOT_TOKEN topilmadi")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
BASE_URL = os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL")
PORT = int(os.getenv("PORT", "8080"))
WEBHOOK_PATH = "/webhook"
SECRET = os.getenv("WEBHOOK_SECRET", "guitaruz_secret")

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

# ---------- Ma'lumotlar bazasi ----------
db = sqlite3.connect("users.db")
db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT)")

def add_user(u):
    db.execute("INSERT OR IGNORE INTO users VALUES (?, ?)", (u.id, u.full_name))
    db.commit()

# ---------- Kontent ----------
LESSONS = [
    ("1. Gitara tuzilishi",
     "Gitara qismlari: <b>korpus</b> (tana), <b>grif</b> (boʻyin), <b>ladlar</b> (temir chiziqlar orasi), "
     "<b>6 ta tor</b> va <b>kolkalar</b> (sozlash murvatlari).\n\n"
     "Torlar raqami: 1-tor — eng ingichka (e), 6-tor — eng yoʻgʻon (E)."),
    ("2. Toʻgʻri oʻtirish",
     "Gitarani oʻng oyoqqa qoʻying, korpus tanangizga tegib tursin. Chap qoʻl bosh barmogʻi grif orqasida, "
     "barmoqlar torni uchi bilan bosadi. Oʻng qoʻl tovush teshigi ustida erkin harakatlanadi.\n\n"
     "💡 Yelkani boʻshashtiring — qisilgan qoʻl tez charchaydi."),
    ("3. Birinchi akkordlar: Em va Am",
     "Eng oson akkordlar — <b>Em</b> (2 barmoq) va <b>Am</b> (3 barmoq). "
     "Har birini bosib, torlarni bittalab chaling: hamma tor toza jaranglashi kerak.\n\n"
     "Diagrammalarni «🎸 Akkordlar» boʻlimida koʻring."),
    ("4. Akkord almashtirish",
     "Mashq: <b>Em → Am → C → G</b>, har akkordda 4 ta urish.\n"
     "Avval juda sekin, metronom 60 BPM bilan. Toza chiqqach tezlikni oshiring.\n\n"
     "💡 Kuniga 15 daqiqa muntazam mashq — haftada bir 2 soatdan foydaliroq."),
    ("5. Birinchi qoʻshiq naqshi",
     "Mashhur progressiya: <b>G – D – Em – C</b>. Yuzlab qoʻshiqlar shu 4 akkordda.\n"
     "Ritm: ↓ ↓ ↑ ↑ ↓ ↑ (pastga, pastga, yuqoriga, yuqoriga, pastga, yuqoriga)."),
    ("6. Barre: F akkordi",
     "Koʻrsatkich barmoq 1-ladda hamma torni bosadi. Boshida qiyin — bu normal.\n"
     "Barmoqni ladning temiriga yaqinroq qoʻying va tirsakni biroz pastga tushiring."),
]

CHORDS = {  # E A D G B e
    "Em": ("022000", "Eng oson akkord — 2 barmoq."),
    "Am": ("x02210", "6-torni chalmang."),
    "C":  ("x32010", "Halqa barmoq 5-torning 3-ladida."),
    "G":  ("320003", "Toʻliq, baland jaranglaydi."),
    "D":  ("xx0232", "Faqat 4 ta ingichka torni chaling."),
    "Dm": ("xx0231", "D dan farqi — 1-torda 1-lad."),
    "E":  ("022100", "Em ga bitta barmoq qoʻshiladi."),
    "A":  ("x02220", "3 barmoq bir ladda yonma-yon."),
    "F":  ("133211", "Barre: koʻrsatkich barmoq 1-ladni toʻliq bosadi."),
    "Hm": ("x24432", "Barre 2-ladda, 6-torni chalmang."),
}

# Dars raqami (0 dan boshlanadi) -> video file_id.
# file_id olish: botga videoni admin akkauntdan yuboring, bot file_id ni qaytaradi.
VIDEOS = {
    # 0: "BAACAgIAAxkBAA...",
    # 2: "BAACAgIAAxkBAA...",
}

TUNING = ("<b>🎵 Standart sozlash (EADGBE)</b>\n\n"
          "6-tor — E (Mi)\n5-tor — A (Lya)\n4-tor — D (Re)\n3-tor — G (Sol)\n2-tor — B (Si)\n1-tor — e (Mi)\n\n"
          "💡 Telefonga bepul tyuner ilovasini oʻrnating yoki 5-ladda qoʻshni torni tekshiring: "
          "6-torning 5-ladi = ochiq 5-tor (faqat 3-tor uchun 4-lad).")

RHYTHM = ("<b>🥁 Ritm naqshlari</b>\n\n"
          "1) Oddiy 4/4:  ↓  ↓  ↓  ↓\n"
          "2) Pop:  ↓ ↓ ↑ ↑ ↓ ↑\n"
          "3) Sakkizlik:  ↓ ↑ ↓ ↑ ↓ ↑ ↓ ↑\n"
          "4) Vals 3/4:  ↓ ↓ ↓  (birinchisi kuchliroq)\n\n"
          "💡 Qoʻl doim harakatda boʻlsin, torga tegmasa ham.")

ABOUT = "🎸 <b>Gitara chalishni oʻrganish</b>\nNoldan gitara chalishni oʻrgatuvchi bot.\nBosh menyu: /start"
WELCOME = "Salom, {name}! 🎸\nGitara chalishni noldan oʻrganamiz. Boʻlimni tanlang:"

# ---------- Klaviaturalar ----------
def main_kb():
    b = InlineKeyboardBuilder()
    for text, data in [("📚 Darslar", "lessons"), ("🎸 Akkordlar", "chords"),
                       ("🎵 Sozlash", "tuning"), ("🥁 Ritm", "rhythm"), ("ℹ️ Bot haqida", "about")]:
        b.button(text=text, callback_data=data)
    return b.adjust(2).as_markup()

def back_kb(to="home"):
    b = InlineKeyboardBuilder()
    b.button(text="⬅️ Orqaga", callback_data=to)
    return b.as_markup()

async def show(cb: CallbackQuery, text, kb, video=None):
    msg = cb.message
    if video or msg.video:
        # video xabarni matnga (yoki aksincha) tahrirlab bo'lmaydi: eskisini o'chirib, yangisini yuboramiz
        try:
            await msg.delete()
        except Exception:
            pass
        if video:
            await msg.answer_video(video, caption=text, reply_markup=kb)
        else:
            await msg.answer(text, reply_markup=kb)
    else:
        try:
            await msg.edit_text(text, reply_markup=kb)
        except Exception:
            pass  # matn o'zgarmagan bo'lsa
    await cb.answer()

# ---------- Handlerlar ----------
@dp.message(CommandStart())
async def start(m: Message):
    add_user(m.from_user)
    await m.answer(WELCOME.format(name=m.from_user.first_name), reply_markup=main_kb())

@dp.callback_query(F.data == "home")
async def home(cb: CallbackQuery):
    await show(cb, WELCOME.format(name=cb.from_user.first_name), main_kb())

@dp.callback_query(F.data == "lessons")
async def lessons(cb: CallbackQuery):
    b = InlineKeyboardBuilder()
    for i, (title, _) in enumerate(LESSONS):
        b.button(text=title, callback_data=f"lesson_{i}")
    b.button(text="⬅️ Orqaga", callback_data="home")
    await show(cb, "<b>📚 Darslar</b>\nTartib bilan oʻting:", b.adjust(1).as_markup())

@dp.callback_query(F.data.startswith("lesson_"))
async def lesson(cb: CallbackQuery):
    i = int(cb.data.split("_")[1])
    title, text = LESSONS[i]
    b = InlineKeyboardBuilder()
    if i > 0:
        b.button(text="◀️ Oldingi", callback_data=f"lesson_{i-1}")
    if i < len(LESSONS) - 1:
        b.button(text="Keyingi ▶️", callback_data=f"lesson_{i+1}")
    b.button(text="📚 Darslar", callback_data="lessons")
    await show(cb, f"<b>{title}</b>\n\n{text}", b.adjust(2, 1).as_markup(), video=VIDEOS.get(i))

@dp.callback_query(F.data == "chords")
async def chords(cb: CallbackQuery):
    b = InlineKeyboardBuilder()
    for name in CHORDS:
        b.button(text=name, callback_data=f"chord_{name}")
    b.button(text="⬅️ Orqaga", callback_data="home")
    await show(cb, "<b>🎸 Akkordlar</b>\nAkkordni tanlang:", b.adjust(5, 5, 1).as_markup())

@dp.callback_query(F.data.startswith("chord_"))
async def chord(cb: CallbackQuery):
    name = cb.data.split("_", 1)[1]
    frets, tip = CHORDS[name]
    text = (f"<b>{name}</b> akkordi\n<pre>E  A  D  G  B  e\n{'  '.join(frets)}</pre>\n"
            f"x — chalinmaydi, 0 — ochiq tor, raqam — lad\n\n💡 {tip}")
    await show(cb, text, back_kb("chords"))

@dp.callback_query(F.data.in_({"tuning", "rhythm", "about"}))
async def static_pages(cb: CallbackQuery):
    await show(cb, {"tuning": TUNING, "rhythm": RHYTHM, "about": ABOUT}[cb.data], back_kb())

# ---------- Admin ----------
@dp.message(Command("stat"), F.from_user.id == ADMIN_ID)
async def stat(m: Message):
    n = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    await m.answer(f"👥 Foydalanuvchilar: {n}")

@dp.message(Command("send"), F.from_user.id == ADMIN_ID)
async def send_all(m: Message):
    if not m.reply_to_message:
        return await m.answer("Yubormoqchi boʻlgan xabarga reply qilib /send yozing.")
    ok = fail = 0
    for (uid,) in db.execute("SELECT id FROM users").fetchall():
        try:
            await m.reply_to_message.copy_to(uid)
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)
    await m.answer(f"✅ Yuborildi: {ok}\n❌ Xato: {fail}")

@dp.message(F.video, F.from_user.id == ADMIN_ID)
async def get_file_id(m: Message):
    await m.answer(f"🎬 Video file_id:\n<code>{m.video.file_id}</code>\n\nBuni bot.py dagi VIDEOS ga qoʻying.")

# ---------- Ishga tushirish ----------
async def on_startup(bot: Bot):
    await bot.set_webhook(f"{BASE_URL}{WEBHOOK_PATH}", secret_token=SECRET, drop_pending_updates=True)

async def health(request):
    return web.Response(text="OK")

def main():
    if BASE_URL:
        dp.startup.register(on_startup)
        app = web.Application()
        app.router.add_get("/", health)
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=SECRET).register(app, path=WEBHOOK_PATH)
        setup_application(app, dp, bot=bot)
        web.run_app(app, host="0.0.0.0", port=PORT)
    else:
        async def run():
            await bot.delete_webhook(drop_pending_updates=True)
            await dp.start_polling(bot)
        asyncio.run(run())

if __name__ == "__main__":
    main()
