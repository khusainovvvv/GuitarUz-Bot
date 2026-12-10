"""@guitaruz_bot — Gitara chalishni oʻrganish (aiogram 3).
Muhit oʻzgaruvchilari: BOT_TOKEN, ADMIN_ID, STORAGE_CHAT_ID (maʼlumotlar saqlanadigan yopiq kanal).
WEBHOOK_URL yoki RENDER_EXTERNAL_URL boʻlsa — webhook rejimi, aks holda polling.
"""
import asyncio, json, logging, os, time
from html import escape as esc

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton as Btn,
                           InputMediaDocument, LabeledPrice, Message, PreCheckoutQuery)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("guitaruz")
TOKEN = os.getenv("BOT_TOKEN")
if not TOKEN:
    raise SystemExit("BOT_TOKEN topilmadi")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
STORAGE_CHAT = int(os.getenv("STORAGE_CHAT_ID", "0"))
BASE_URL = os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL")
PORT = int(os.getenv("PORT", "8080"))
WEBHOOK_PATH = "/webhook"
SECRET = os.getenv("WEBHOOK_SECRET", "guitaruz_secret")
SUPPORT = os.getenv("SUPPORT_USERNAME", "")  # masalan: khusainov (@ belgisiz)

bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

def is_admin(uid):
    return uid == ADMIN_ID

# ---------- Saqlash: yopiq kanaldagi pin qilingan JSON fayl ----------
# Render bepul serverida disk qayta ishga tushganda tozalanadi, shuning uchun
# boʻlimlar, videolar va foydalanuvchilar Telegram kanalida saqlanadi.
DATA = {"sections": [], "users": {}, "next_id": 1, "premium": {}}
STORE_MSG_ID = None
save_lock = asyncio.Lock()

async def load_store():
    global DATA, STORE_MSG_ID
    if not STORAGE_CHAT:
        log.warning("STORAGE_CHAT_ID yoʻq — maʼlumotlar faqat xotirada turadi va oʻchib ketadi!")
        return
    try:
        chat = await bot.get_chat(STORAGE_CHAT)
        pm = chat.pinned_message
        if pm and pm.document:
            f = await bot.download(pm.document)
            DATA.update(json.loads(f.read().decode("utf-8")))
            STORE_MSG_ID = pm.message_id
            DATA.setdefault("premium", {})
            log.info("Maʼlumotlar yuklandi: %d boʻlim, %d foydalanuvchi",
                     len(DATA["sections"]), len(DATA["users"]))
    except Exception as e:
        log.error("Maʼlumotlarni yuklab boʻlmadi: %s", e)

async def save_store():
    global STORE_MSG_ID
    if not STORAGE_CHAT:
        return
    async with save_lock:
        file = BufferedInputFile(json.dumps(DATA, ensure_ascii=False).encode("utf-8"),
                                 filename="guitaruz_data.json")
        try:
            if STORE_MSG_ID:
                await bot.edit_message_media(InputMediaDocument(media=file),
                                             chat_id=STORAGE_CHAT, message_id=STORE_MSG_ID)
            else:
                m = await bot.send_document(STORAGE_CHAT, file, caption="Bot maʼlumotlari — oʻchirmang!")
                await bot.pin_chat_message(STORAGE_CHAT, m.message_id, disable_notification=True)
                STORE_MSG_ID = m.message_id
        except Exception as e:
            log.error("Saqlashda xato: %s", e)

_bg_tasks = set()

def background(coro):
    """Ishni fonda bajaradi: foydalanuvchi javobni kutib qolmaydi."""
    async def safe():
        try:
            await coro
        except Exception as e:
            log.warning("Fon vazifasida xato: %s", e)
    t = asyncio.create_task(safe())
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)

async def add_user(u):
    if str(u.id) not in DATA["users"]:
        DATA["users"][str(u.id)] = u.full_name
        background(save_store())
        background(notify_new_user(u))

async def notify_new_user(u):
    if not ADMIN_ID or u.id == ADMIN_ID:
        return
    text = (f"🆕 <b>Yangi obunachi!</b>\n\n"
            f"👤 <a href=\"tg://user?id={u.id}\">{esc(u.full_name)}</a>\n"
            f"🆔 <code>{u.id}</code>")
    if u.username:
        text += f"\n🔗 @{u.username}"
    text += f"\n\n👥 Jami obunachilar: {len(DATA['users'])}"
    try:
        await bot.send_message(ADMIN_ID, text)
    except Exception as e:
        log.error("Admin'ga xabar yuborilmadi: %s", e)

def sec(sid):
    return next((s for s in DATA["sections"] if s["id"] == sid), None)

# ---------- Premium ----------
# Narxlar Telegram Stars (⭐) da. Raqamlarni xohlagancha oʻzgartirishingiz mumkin.
PLANS = {
    "p1":  ("1 oy",  30,  50),
    "p3":  ("3 oy",  90,  125),
    "p12": ("12 oy", 365, 500),
}

def premium_until(uid):
    return DATA["premium"].get(str(uid), 0)

def has_premium(uid):
    return is_admin(uid) or premium_until(uid) > time.time()

def fmt_date(ts):
    return time.strftime("%d.%m.%Y", time.localtime(ts))

PREMIUM_OFFER = ("<b>Assalomu alaykum {name}!</b>\n\n"
                 "Bu boʻlimimizda hozirgi kunda trend boʻlayotgan barcha turdagi musiqalar akkordlari va tutoriallari "
                 "mavjud, bu boʻlimimiz orqali siz gitara chalishni tez oʻrganib doʻstlaringizni hayron qoldirishingiz mumkin🤩🎸\n\n"
                 "<b>Obuna boʻlishni istasanggiz pastdagi tugmalardan birini bosing⬇️</b>")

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
    for text, data in [("🎬 Video darslar", "videos"), ("💎 Premium", "premium"), ("📚 Darslar", "lessons"),
                       ("🎸 Akkordlar", "chords"), ("🎵 Sozlash", "tuning"), ("🥁 Ritm", "rhythm"),
                       ("ℹ️ Bot haqida", "about")]:
        b.button(text=text, callback_data=data)
    return b.adjust(2, 2, 2, 1).as_markup()

def back_kb(to="home"):
    b = InlineKeyboardBuilder()
    b.button(text="⬅️ Orqaga", callback_data=to)
    return b.as_markup()

async def show(cb: CallbackQuery, text, kb, video=None):
    try:
        await cb.answer()  # tugmadagi yuklanish belgisini darhol oʻchiradi
    except Exception:
        pass
    msg = cb.message
    if video or msg.video:
        # video xabarni matnga (yoki aksincha) tahrirlab boʻlmaydi: eskisini oʻchirib, yangisini yuboramiz
        if video:
            await msg.answer_video(video, caption=text, reply_markup=kb)
        else:
            await msg.answer(text, reply_markup=kb)
        background(msg.delete())
    else:
        try:
            await msg.edit_text(text, reply_markup=kb)
        except Exception as e:
            if "not modified" in str(e):
                return  # matn oʻzgarmagan — hammasi joyida
            # tahrirlab boʻlmasa, jim qolmasdan yangi xabar yuboramiz va xatoni logga yozamiz
            log.error("edit_text xatosi (%s): %s", cb.data, e)
            await msg.answer(text, reply_markup=kb)

# ---------- Video darslar: koʻrinishlar ----------
def video_menu(uid, prem=False):
    secs = [s for s in DATA["sections"] if s.get("premium", False) == prem]
    b = InlineKeyboardBuilder()
    for s in secs:
        b.button(text=f"📁 {s['title']} ({len(s['videos'])})", callback_data=f"vs_{s['id']}")
    if is_admin(uid):
        b.button(text="➕ Boʻlim qoʻshish", callback_data=f"addsec_{int(prem)}")
    b.button(text="⬅️ Orqaga", callback_data="home")
    if prem:
        head = "<b>💎 Premium</b>\n"
        if not is_admin(uid):
            head += f"Obunangiz {fmt_date(premium_until(uid))} gacha faol.\n"
    else:
        head = "<b>🎬 Video darslar</b>\n"
    text = head + ("Boʻlimni tanlang:" if secs else "Hozircha bu yerda video yoʻq.")
    return text, b.adjust(1).as_markup()

def section_view(sid, uid):
    s = sec(sid)
    if not s:
        return video_menu(uid)
    b = InlineKeyboardBuilder()
    for i, v in enumerate(s["videos"]):
        b.button(text=f"▶️ {v['title']}", callback_data=f"vv_{sid}_{i}")
    if is_admin(uid):
        b.button(text="➕ Video qoʻshish", callback_data=f"addvid_{sid}")
        b.button(text="🗑 Boʻlimni oʻchirish", callback_data=f"delsec_{sid}")
    b.button(text="⬅️ Orqaga", callback_data="premium" if s.get("premium") else "videos")
    text = f"<b>📁 {esc(s['title'])}</b>\n" + ("Videoni tanlang:" if s["videos"] else "Bu boʻlimda hali video yoʻq.")
    return text, b.adjust(1).as_markup()

def done_kb(sid):
    b = InlineKeyboardBuilder()
    b.button(text="✅ Tayyor", callback_data=f"vdone_{sid}")
    return b.as_markup()

class Adm(StatesGroup):
    sec_title = State()
    video = State()

# ---------- Umumiy handlerlar ----------
@dp.message(CommandStart())
async def start(m: Message, state: FSMContext):
    await state.clear()
    await add_user(m.from_user)
    await m.answer(WELCOME.format(name=esc(m.from_user.first_name)), reply_markup=main_kb())

@dp.message(Command("cancel"))
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Bekor qilindi.", reply_markup=main_kb())

@dp.callback_query(F.data == "home")
async def home(cb: CallbackQuery):
    await show(cb, WELCOME.format(name=esc(cb.from_user.first_name)), main_kb())

# ---------- Video darslar: obunachilar ----------
@dp.callback_query(F.data == "videos")
async def videos(cb: CallbackQuery):
    await show(cb, *video_menu(cb.from_user.id))

async def premium_offer(cb: CallbackQuery):
    b = InlineKeyboardBuilder()
    for key, (name, _, stars) in PLANS.items():
        b.button(text=f"{name} — {stars} ⭐", callback_data=f"buy_{key}")
    b.button(text="⬅️ Orqaga", callback_data="home")
    await show(cb, PREMIUM_OFFER.format(name=esc(cb.from_user.first_name)), b.adjust(1).as_markup())

@dp.callback_query(F.data == "premium")
async def premium(cb: CallbackQuery):
    if has_premium(cb.from_user.id):
        await show(cb, *video_menu(cb.from_user.id, prem=True))
    else:
        await premium_offer(cb)

@dp.callback_query(F.data.startswith("vs_"))
async def section(cb: CallbackQuery):
    s = sec(int(cb.data.split("_")[1]))
    if s and s.get("premium") and not has_premium(cb.from_user.id):
        return await premium_offer(cb)
    await show(cb, *section_view(int(cb.data.split("_")[1]), cb.from_user.id))

@dp.callback_query(F.data.startswith("vv_"))
async def play_video(cb: CallbackQuery):
    _, sid, i = cb.data.split("_")
    sid, i = int(sid), int(i)
    s = sec(sid)
    if not s or i >= len(s["videos"]):
        return await show(cb, *section_view(sid, cb.from_user.id))
    if s.get("premium") and not has_premium(cb.from_user.id):
        return await premium_offer(cb)
    v, n = s["videos"][i], len(s["videos"])
    b = InlineKeyboardBuilder()
    nav = []
    if i > 0:
        nav.append(Btn(text="◀️ Oldingi", callback_data=f"vv_{sid}_{i-1}"))
    if i < n - 1:
        nav.append(Btn(text="Keyingi ▶️", callback_data=f"vv_{sid}_{i+1}"))
    if nav:
        b.row(*nav)
    b.row(Btn(text="📁 Boʻlimga qaytish", callback_data=f"vs_{sid}"))
    if is_admin(cb.from_user.id):
        b.row(Btn(text="🗑 Videoni oʻchirish", callback_data=f"delvid_{sid}_{i}"))
    await show(cb, f"<b>{esc(v['title'])}</b>\n{i+1}/{n}", b.as_markup(), video=v["file_id"])

# ---------- Video darslar: admin ----------
@dp.callback_query(F.data.startswith("addsec_"), F.from_user.id == ADMIN_ID)
async def add_section(cb: CallbackQuery, state: FSMContext):
    await state.set_state(Adm.sec_title)
    await state.update_data(prem=cb.data.endswith("_1"))
    await cb.message.answer("Yangi boʻlim nomini yozing.\nBekor qilish: /cancel")
    await cb.answer()

@dp.message(Adm.sec_title, F.text, ~F.text.startswith("/"), F.from_user.id == ADMIN_ID)
async def save_section(m: Message, state: FSMContext):
    sid = DATA["next_id"]
    DATA["next_id"] += 1
    prem = (await state.get_data()).get("prem", False)
    DATA["sections"].append({"id": sid, "title": m.text.strip()[:60], "videos": [], "premium": prem})
    await save_store()
    await state.clear()
    text, kb = section_view(sid, m.from_user.id)
    await m.answer("✅ Boʻlim yaratildi.\n\n" + text, reply_markup=kb)

@dp.callback_query(F.data.startswith("addvid_"), F.from_user.id == ADMIN_ID)
async def add_video(cb: CallbackQuery, state: FSMContext):
    sid = int(cb.data.split("_")[1])
    await state.set_state(Adm.video)
    await state.update_data(sid=sid)
    await cb.message.answer("Videolarni birma-bir yuboring (istalgancha).\n"
                            "Videoga yozilgan izoh (caption) — uning nomi boʻladi.\n"
                            "Tugatgach «✅ Tayyor» ni bosing.", reply_markup=done_kb(sid))
    await cb.answer()

@dp.message(Adm.video, F.video, F.from_user.id == ADMIN_ID)
async def save_video(m: Message, state: FSMContext):
    sid = (await state.get_data()).get("sid")
    s = sec(sid)
    if not s:
        await state.clear()
        return await m.answer("Boʻlim topilmadi.", reply_markup=main_kb())
    title = (m.caption or f"Video {len(s['videos']) + 1}").strip()[:60]
    s["videos"].append({"file_id": m.video.file_id, "title": title})
    await save_store()
    await m.answer(f"✅ Qoʻshildi: {esc(title)}\nBoʻlimda {len(s['videos'])} ta video. Yana yuboring yoki «✅ Tayyor».",
                   reply_markup=done_kb(sid))

@dp.message(Adm.video, F.from_user.id == ADMIN_ID)
async def not_video(m: Message):
    await m.answer("Iltimos, video yuboring (fayl emas) yoki «✅ Tayyor» ni bosing.")

@dp.callback_query(F.data.startswith("vdone_"), F.from_user.id == ADMIN_ID)
async def video_done(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    text, kb = section_view(int(cb.data.split("_")[1]), cb.from_user.id)
    await cb.message.answer(text, reply_markup=kb)
    await cb.answer()

@dp.callback_query(F.data.startswith("delsec_"), F.from_user.id == ADMIN_ID)
async def del_section_ask(cb: CallbackQuery):
    sid = int(cb.data.split("_")[1])
    s = sec(sid)
    if not s:
        return await show(cb, *video_menu(cb.from_user.id))
    b = InlineKeyboardBuilder()
    b.button(text="✅ Ha, oʻchirilsin", callback_data=f"delsecy_{sid}")
    b.button(text="❌ Yoʻq", callback_data=f"vs_{sid}")
    await show(cb, f"«{esc(s['title'])}» boʻlimi va undagi {len(s['videos'])} ta video oʻchirilsinmi?",
               b.adjust(1).as_markup())

@dp.callback_query(F.data.startswith("delsecy_"), F.from_user.id == ADMIN_ID)
async def del_section(cb: CallbackQuery):
    sid = int(cb.data.split("_")[1])
    s = sec(sid)
    prem = bool(s and s.get("premium"))
    DATA["sections"] = [x for x in DATA["sections"] if x["id"] != sid]
    await save_store()
    await show(cb, *video_menu(cb.from_user.id, prem))

@dp.callback_query(F.data.startswith("delvid_"), F.from_user.id == ADMIN_ID)
async def del_video(cb: CallbackQuery):
    _, sid, i = cb.data.split("_")
    sid, i = int(sid), int(i)
    s = sec(sid)
    if s and i < len(s["videos"]):
        s["videos"].pop(i)
        await save_store()
    await show(cb, *section_view(sid, cb.from_user.id))

# ---------- Premium toʻlov (Telegram Stars) ----------
@dp.callback_query(F.data.startswith("buy_"))
async def buy(cb: CallbackQuery):
    key = cb.data.split("_", 1)[1]
    if key not in PLANS:
        return await cb.answer()
    name, days, stars = PLANS[key]
    await cb.message.answer_invoice(
        title=f"Premium — {name}",
        description=f"«Gitara chalishni oʻrganish» Premium boʻlimiga {name}lik kirish.",
        payload=key, currency="XTR", provider_token="",
        prices=[LabeledPrice(label=f"Premium {name}", amount=stars)])
    await cb.answer()

@dp.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    if q.invoice_payload in PLANS:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Tarif topilmadi, qaytadan urinib koʻring.")

@dp.message(F.successful_payment)
async def paid(m: Message):
    pay = m.successful_payment
    name, days, stars = PLANS.get(pay.invoice_payload, ("", 30, 0))
    uid = str(m.from_user.id)
    start_ts = max(time.time(), DATA["premium"].get(uid, 0))
    DATA["premium"][uid] = start_ts + days * 86400
    await save_store()
    b = InlineKeyboardBuilder()
    b.button(text="💎 Premiumga kirish", callback_data="premium")
    await m.answer(f"✅ Toʻlov qabul qilindi! Premium {fmt_date(DATA['premium'][uid])} gacha faol.",
                   reply_markup=b.as_markup())
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, f"💎 Yangi obuna: {esc(m.from_user.full_name)} "
                                             f"(<code>{uid}</code>) — {name}, {pay.total_amount} ⭐\n"
                                             f"Charge ID: <code>{pay.telegram_payment_charge_id}</code>")
        except Exception:
            pass

@dp.message(Command("paysupport"))
async def paysupport(m: Message):
    contact = f"@{SUPPORT}" if SUPPORT else "bot administratori"
    await m.answer(f"Toʻlov boʻyicha savol yoki muammo boʻlsa, {contact} ga yozing. "
                   "Telegram qoʻllab-quvvatlash xizmati bu botdagi xaridlar boʻyicha yordam bera olmaydi.")

@dp.message(Command("givepremium"), F.from_user.id == ADMIN_ID)
async def give_premium(m: Message):
    try:
        _, uid, days = m.text.split()
        start_ts = max(time.time(), DATA["premium"].get(uid, 0))
        DATA["premium"][uid] = start_ts + int(days) * 86400
        await save_store()
        await m.answer(f"✅ {uid} ga premium {fmt_date(DATA['premium'][uid])} gacha berildi.")
    except Exception:
        await m.answer("Format: /givepremium FOYDALANUVCHI_ID KUN\nMasalan: /givepremium 123456789 30")

@dp.message(Command("refund"), F.from_user.id == ADMIN_ID)
async def refund(m: Message):
    try:
        _, uid, charge = m.text.split()
        await bot.refund_star_payment(user_id=int(uid), telegram_payment_charge_id=charge)
        DATA["premium"].pop(uid, None)
        await save_store()
        await m.answer("✅ Stars qaytarildi, premium oʻchirildi.")
    except Exception as e:
        await m.answer(f"Format: /refund FOYDALANUVCHI_ID CHARGE_ID\nXato: {esc(str(e))}")

# ---------- Matnli darslar va boshqa boʻlimlar ----------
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
    await show(cb, f"<b>{title}</b>\n\n{text}", b.adjust(2, 1).as_markup())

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

# ---------- Admin: statistika va tarqatish ----------
@dp.message(Command("stat"), F.from_user.id == ADMIN_ID)
async def stat(m: Message):
    vids = sum(len(s["videos"]) for s in DATA["sections"])
    active = sum(1 for t in DATA["premium"].values() if t > time.time())
    await m.answer(f"💎 Faol premium: {active}\n👥 Foydalanuvchilar: {len(DATA['users'])}\n📁 Boʻlimlar: {len(DATA['sections'])}\n🎬 Videolar: {vids}")

@dp.message(Command("send"), F.from_user.id == ADMIN_ID)
async def send_all(m: Message):
    if not m.reply_to_message:
        return await m.answer("Yubormoqchi boʻlgan xabarga reply qilib /send yozing.")
    ok = fail = 0
    for uid in list(DATA["users"]):
        try:
            await m.reply_to_message.copy_to(int(uid))
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)
    await m.answer(f"✅ Yuborildi: {ok}\n❌ Xato: {fail}")

@dp.channel_post(F.text == "/id")
async def channel_id(m: Message):
    await m.answer(f"Kanal ID: <code>{m.chat.id}</code>")

@dp.errors()
async def on_error(event):
    log.exception("XATO: %s", event.exception)
    upd = event.update
    try:
        if upd.callback_query:
            await upd.callback_query.message.answer("⚠️ Xatolik yuz berdi, birozdan keyin qayta urinib koʻring.")
    except Exception:
        pass
    return True

# ---------- Ishga tushirish ----------
async def on_startup(bot: Bot):
    await load_store()
    if BASE_URL:
        await bot.set_webhook(f"{BASE_URL}{WEBHOOK_PATH}", secret_token=SECRET, drop_pending_updates=True,
                              allowed_updates=dp.resolve_used_update_types())

async def health(request):
    return web.Response(text="OK")

def main():
    dp.startup.register(on_startup)
    if BASE_URL:
        app = web.Application()
        app.router.add_get("/", health)
        SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=SECRET).register(app, path=WEBHOOK_PATH)
        setup_application(app, dp, bot=bot)
        web.run_app(app, host="0.0.0.0", port=PORT)
    else:
        async def run():
            await bot.delete_webhook(drop_pending_updates=True)
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
        asyncio.run(run())

if __name__ == "__main__":
    main()
