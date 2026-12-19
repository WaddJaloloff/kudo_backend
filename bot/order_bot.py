"""@KudoBuyurtmalarBot — saytdagi savatni Telegramda rasmiylashtirish.

Oqim: sayt -> t.me/KudoBuyurtmalarBot?start=o_<token> -> raqam (tugma yoki yozib) -> manzil
(hozirgi joy / xaritadan Web App / oldingi / yozma; nuqta manzil matniga aylantirilib tasdiqlatiladi) -> tasdiqlash -> admin guruhiga xabar -> (Payme yoqilgan bo'lsa) to'lov havolasi.
Holat o'zgarishlari va rassilka ham shu bot orqali yuboriladi.

Ishga tushirish: python bot/order_bot.py   (systemd: kudo_order_bot)
"""
import html
import json
import logging
import os
import sys

import django
import telebot
from telebot import types
from telebot.apihelper import ApiTelegramException

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kudo_backend.settings")
django.setup()

from django.conf import settings  # noqa: E402
from django.db import close_old_connections, models  # noqa: E402

from core import payme  # noqa: E402
from core.models import Buyurtma  # noqa: E402
from optom.models import OptomMijoz  # noqa: E402  (buyurtma bot foydalanuvchilari ham shu jadvalda)
from core.geokod import manzil_nomi  # noqa: E402
from core.pricing import som  # noqa: E402
from core.telefon import NAMUNA, uz_telefon  # noqa: E402
from core.telegram_notify import buyurtma_matni, send_order_notification  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
log = logging.getLogger("order_bot")

TOKEN = settings.ORDER_BOT_TOKEN
if not TOKEN:
    sys.exit("ORDER_BOT_TOKEN .env da yo'q")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
SITE = settings.SITE_URL.rstrip("/")
HOLAT_NOMI = dict(Buyurtma.HOLAT_CHOICES)


def private(m):
    chat = m.chat if hasattr(m, "chat") else m.message.chat
    return chat.type == "private"


def username(user):
    return f"@{user.username}" if user.username else ""


def mijoz_saqla(user, **extra):
    m = OptomMijoz.telegramdan(user.id, username(user), " ".join(filter(None, [user.first_name, user.last_name])))
    m.buyurtma_botda = True
    m.bot_faol = True
    for k, v in extra.items():
        setattr(m, k, v)
    m.save()
    return m


def mijoz_top(tg_id):
    return OptomMijoz.objects.filter(telegram_id=tg_id).order_by(
        models.F("token").asc(nulls_last=True), "pk").first()


def joriy_qoralama(chat_id, qadam=None):
    qs = Buyurtma.objects.filter(telegram_id=chat_id, holat="qoralama")
    if qadam:
        qs = qs.filter(bot_qadam=qadam)
    return qs.order_by("-yaratilgan_vaqti").first()


def telefon_sora(chat_id, mijoz, xato=None):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add(types.KeyboardButton("📱 Raqamimni yuborish", request_contact=True))
    if mijoz.telefon:
        kb.add(types.KeyboardButton(f"✅ {mijoz.telefon}"))
    if xato == "xorijiy":
        matn = ("❗️ Kechirasiz, biz faqat <b>O'zbekiston raqamlarini</b> (+998) qabul qilamiz.\n\n"
                f"O'zbekistondagi raqamingizni yozing, masalan: <b>{NAMUNA}</b>")
    elif xato == "notogri":
        matn = ("❗️ Raqam to'liq emas yoki xato yozilgan.\n\n"
                f"Raqamni shunday yozing: <b>{NAMUNA}</b>\n(+998 ni yozmasangiz ham bo'ladi)")
    else:
        matn = ("📞 <b>Telefon raqamingizni yuboring</b>\n\n"
                "Pastdagi <b>📱 Raqamimni yuborish</b> tugmasini bosing\n"
                f"yoki raqamni yozing, masalan: <b>{NAMUNA}</b>")
    bot.send_message(chat_id, matn, reply_markup=kb)


# Manzil tugmalari: keksa mijozlar uchun — katta, aniq, har biri alohida qatorda
MEN_TURGAN_JOY = "📍 Men turgan joy"
XARITADAN = "🗺 Xaritadan boshqa joy tanlash"
YOZAMAN = "✍️ Manzilni yozib yuborish"
OLDINGI_MANZIL = "🏠 Oldingi manzil"
HA_SHU_JOY = "✅ Ha, shu joy"
BOSHQA_JOY = "🔄 Boshqa joy tanlash"
ORQAGA = "⬅️ Orqaga"


def _oldingi_bor(mijoz):
    return bool(mijoz and (mijoz.oxirgi_lat is not None or mijoz.manzil))


def xarita_url(mijoz=None):
    """Telegram Web App: xaritada belgini kerakli joyga qo'yish (faqat https'da ishlaydi)."""
    if not SITE.startswith("https://"):
        return None
    url = f"{SITE}/api/bot/xarita/"
    if mijoz and mijoz.oxirgi_lat is not None and mijoz.oxirgi_lon is not None:
        url += f"?lat={mijoz.oxirgi_lat:.6f}&lon={mijoz.oxirgi_lon:.6f}"
    return url


def manzil_sora(chat_id, mijoz=None):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton(MEN_TURGAN_JOY, request_location=True))
    url = xarita_url(mijoz)
    if url:
        kb.add(types.KeyboardButton(XARITADAN, web_app=types.WebAppInfo(url)))
    if _oldingi_bor(mijoz):
        kb.add(types.KeyboardButton(OLDINGI_MANZIL))
    kb.add(types.KeyboardButton(YOZAMAN))
    matn = (
        "📍 <b>Buyurtmani qayerga olib boraylik?</b>\n\n"
        "Pastdagi tugmalardan birini bosing 👇\n\n"
        "📍 <b>Men turgan joy</b> — hozir shu manzilda bo'lsangiz\n"
    )
    if url:
        matn += "🗺 <b>Xaritadan</b> — boshqa joyga olib borish kerak bo'lsa\n"
    else:
        matn += "🗺 Boshqa joy — <b>📎 → Joylashuv</b> orqali xaritada belgilang\n"
    if _oldingi_bor(mijoz):
        oldingi = mijoz.manzil or "xaritadagi nuqta"
        matn += f"🏠 <b>Oldingi manzil</b> — {html.escape(oldingi[:120])}\n"
    matn += "✍️ <b>Yozib yuborish</b> — manzilni so'z bilan yozish"
    bot.send_message(chat_id, matn, reply_markup=kb)


def joy_tasdiqla(chat_id, manzil):
    """Tanlangan joyni matn bilan qaytarib ko'rsatamiz — odam to'g'ri joyni tanlaganiga ishonch hosil qilsin."""
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton(HA_SHU_JOY))
    kb.add(types.KeyboardButton(BOSHQA_JOY))
    if manzil:
        boshi = f"📍 <b>Manzilingiz:</b>\n{html.escape(manzil)}\n\n<b>To'g'rimi?</b>"
    else:
        boshi = "📍 <b>Joylashuvingiz qabul qilindi.</b>"
    bot.send_message(
        chat_id,
        f"{boshi}\n\n"
        "To'g'ri bo'lsa — <b>✅ Ha, shu joy</b> tugmasini bosing.\n\n"
        "Xohlasangiz, uy raqami, xonadon yoki mo'ljalni yozib yuboring\n"
        "(masalan: <i>12-uy, 5-xonadon, maktab yonida</i>).",
        reply_markup=kb,
    )


def _nuqta_qabul(message, b, lat, lon, manzil=""):
    """Xaritadagi nuqta keldi (hozirgi joy, 📎 Joylashuv yoki Web App) — manzil matnini topib, tasdiqlatamiz."""
    if not manzil:
        try:
            bot.send_chat_action(message.chat.id, "find_location")
        except ApiTelegramException:
            pass
        manzil = manzil_nomi(lat, lon)
    b.latitude, b.longitude = lat, lon
    b.manzil = (manzil or "")[:500]
    b.bot_qadam = "manzil_ok"
    b.save(update_fields=["latitude", "longitude", "manzil", "bot_qadam"])
    joy_tasdiqla(message.chat.id, b.manzil)


def _manzil_saqla(message, b, lat=None, lon=None, manzil=""):
    b.latitude, b.longitude = lat, lon
    b.manzil = (manzil or "")[:500]
    b.bot_qadam = "tasdiq"
    b.save(update_fields=["latitude", "longitude", "manzil", "bot_qadam"])
    OptomMijoz.objects.filter(telegram_id=message.from_user.id).update(
        manzil=b.manzil, oxirgi_lat=b.latitude, oxirgi_lon=b.longitude)
    tasdiq_sora(message.chat.id, b)


def tasdiq_sora(chat_id, b):
    kb = types.InlineKeyboardMarkup()
    kb.row(
        types.InlineKeyboardButton("✅ Tasdiqlash", callback_data=f"ok:{b.id}"),
        types.InlineKeyboardButton("❌ Bekor qilish", callback_data=f"no:{b.id}"),
    )
    bot.send_message(chat_id, "Ma'lumotlar to'g'rimi?", reply_markup=types.ReplyKeyboardRemove())
    bot.send_message(chat_id, buyurtma_matni(b, sarlavha=False), reply_markup=kb)


# ── /start ─────────────────────────────────────────────────────────
@bot.message_handler(commands=["start"], func=private)
def start(message):
    close_old_connections()
    parts = message.text.split(maxsplit=1)
    payload = parts[1] if len(parts) > 1 else ""
    user = message.from_user

    if not payload.startswith("o_"):
        mijoz_saqla(user)
        bot.send_message(
            message.chat.id,
            "Assalomu alaykum! 👋\nBu — <b>KUDO</b> buyurtmalar boti.\n\n"
            f"🛒 Buyurtma berish uchun saytga o'ting: {SITE}\n"
            "📦 Buyurtmalaringiz: /buyurtmalarim",
            disable_web_page_preview=True,
        )
        return

    b = Buyurtma.objects.filter(token=payload[2:]).first()
    if not b:
        bot.send_message(message.chat.id, f"❗️ Buyurtma topilmadi. Saytdan qaytadan urinib ko'ring: {SITE}")
        return
    if b.holat != "qoralama":
        bot.send_message(message.chat.id, f"Bu buyurtma (#{b.id}) allaqachon rasmiylashtirilgan. /buyurtmalarim")
        return
    if b.telegram_id and b.telegram_id != user.id:
        bot.send_message(message.chat.id, "❗️ Bu buyurtma boshqa foydalanuvchiga tegishli.")
        return

    mijoz = mijoz_saqla(user)
    b.telegram_id = user.id
    b.telegram_username = username(user)
    b.bot_qadam = "telefon"
    b.save(update_fields=["telegram_id", "telegram_username", "bot_qadam"])
    bot.send_message(message.chat.id, "🛒 <b>Savatingiz:</b>\n" + buyurtma_matni(b, sarlavha=False))
    telefon_sora(message.chat.id, mijoz)


# ── Telefon ────────────────────────────────────────────────────────
def _telefon_qabul(message, telefon, ism=""):
    """telefon — allaqachon +998XXXXXXXXX ko'rinishida."""
    b = joriy_qoralama(message.chat.id, "telefon")
    if not b:
        return False
    mijoz = mijoz_saqla(message.from_user, telefon=telefon)
    b.telefon = telefon
    b.ism = ism or mijoz.kontakt_ism
    b.bot_qadam = "manzil"
    b.save(update_fields=["telefon", "ism", "bot_qadam"])
    manzil_sora(message.chat.id, mijoz)
    return True


@bot.message_handler(content_types=["contact"], func=private)
def contact(message):
    close_old_connections()
    c = message.contact
    if not joriy_qoralama(message.chat.id, "telefon"):
        bot.send_message(message.chat.id, f"Faol buyurtma yo'q. Saytdan buyurtma bering: {SITE}")
        return
    if c.user_id and c.user_id != message.from_user.id:
        bot.send_message(message.chat.id, "Iltimos, o'z raqamingizni tugma orqali yuboring yoki raqamni yozing.")
        return
    telefon, xato = uz_telefon(c.phone_number)
    if not telefon:
        telefon_sora(message.chat.id, mijoz_saqla(message.from_user), xato)
        return
    ism = " ".join(filter(None, [c.first_name, c.last_name]))
    _telefon_qabul(message, telefon, ism)


# ── Lokatsiya: hozirgi joy (tugma), 📎 → Joylashuv yoki joy (venue) ──
@bot.message_handler(content_types=["location", "venue"], func=private)
def location(message):
    close_old_connections()
    b = joriy_qoralama(message.chat.id, "manzil") or joriy_qoralama(message.chat.id, "manzil_ok")
    if not b:
        return
    if message.content_type == "venue":
        v = message.venue
        manzil = ", ".join(filter(None, [v.title, v.address]))
        _nuqta_qabul(message, b, v.location.latitude, v.location.longitude, manzil)
    else:
        _nuqta_qabul(message, b, message.location.latitude, message.location.longitude)


# ── Xaritadan tanlash (Web App) ────────────────────────────────────
@bot.message_handler(content_types=["web_app_data"], func=private)
def web_app_data(message):
    close_old_connections()
    b = joriy_qoralama(message.chat.id, "manzil") or joriy_qoralama(message.chat.id, "manzil_ok")
    if not b:
        return
    try:
        d = json.loads(message.web_app_data.data)
        lat, lon = float(d["lat"]), float(d["lon"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        manzil_sora(message.chat.id, mijoz_top(message.from_user.id))
        return
    _nuqta_qabul(message, b, lat, lon)


# ── Matn (raqam, yozma manzil, tugmalar) ───────────────────────────
@bot.message_handler(content_types=["text"], func=lambda m: private(m) and not m.text.startswith("/"))
def text(message):
    close_old_connections()
    b = joriy_qoralama(message.chat.id)
    if not b:
        bot.send_message(message.chat.id, f"🛒 Buyurtma berish uchun saytga o'ting: {SITE}\n📦 /buyurtmalarim",
                         disable_web_page_preview=True)
        return
    t = message.text.strip()
    mijoz = mijoz_top(message.from_user.id)

    if b.bot_qadam == "telefon":
        if mijoz and mijoz.telefon and t == f"✅ {mijoz.telefon}":
            _telefon_qabul(message, mijoz.telefon)
            return
        telefon, xato = uz_telefon(t)
        if telefon:
            _telefon_qabul(message, telefon)
        else:
            telefon_sora(message.chat.id, mijoz or mijoz_saqla(message.from_user), xato)

    elif b.bot_qadam == "manzil":
        if t == OLDINGI_MANZIL and _oldingi_bor(mijoz):
            _manzil_saqla(message, b, mijoz.oxirgi_lat, mijoz.oxirgi_lon, mijoz.manzil)
        elif t == YOZAMAN:
            kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
            kb.add(types.KeyboardButton(ORQAGA))
            bot.send_message(
                message.chat.id,
                "✍️ <b>Manzilingizni yozing:</b> tuman, ko'cha, uy raqami va mo'ljal.\n\n"
                "Masalan: <i>Chilonzor 9-kvartal, 12-uy, 34-xonadon, bozor yonida</i>",
                reply_markup=kb,
            )
        elif t in (ORQAGA, MEN_TURGAN_JOY, XARITADAN, OLDINGI_MANZIL) or len(t) < 5:
            manzil_sora(message.chat.id, mijoz)
        else:
            _manzil_saqla(message, b, manzil=t)

    elif b.bot_qadam == "manzil_ok":
        if t == HA_SHU_JOY or t.lower().strip("!. ") in ("ha", "xa", "ha shu joy", "to'g'ri", "да", "ok"):
            _manzil_saqla(message, b, b.latitude, b.longitude, b.manzil)
        elif t == BOSHQA_JOY:
            b.bot_qadam = "manzil"
            b.save(update_fields=["bot_qadam"])
            manzil_sora(message.chat.id, mijoz)
        else:
            # Uy raqami / mo'ljal yozildi — nuqta saqlanadi, matn qo'shiladi
            manzil = ", ".join(filter(None, [b.manzil, t]))
            _manzil_saqla(message, b, b.latitude, b.longitude, manzil)

    elif b.bot_qadam == "tasdiq":
        tasdiq_sora(message.chat.id, b)


# ── Tasdiqlash / bekor qilish ──────────────────────────────────────
@bot.callback_query_handler(func=lambda c: c.data.split(":")[0] in ("ok", "no"))
def tasdiq(call):
    close_old_connections()
    amal, bid = call.data.split(":")
    b = Buyurtma.objects.filter(pk=bid, telegram_id=call.from_user.id, holat="qoralama").first()
    bot.answer_callback_query(call.id)
    try:
        bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    except ApiTelegramException:
        pass
    if not b:
        bot.send_message(call.message.chat.id, "Bu buyurtma allaqachon yakunlangan. /buyurtmalarim")
        return

    if amal == "no":
        Buyurtma.objects.filter(pk=b.pk).update(holat="bekor_qilindi", bot_qadam="")
        bot.send_message(call.message.chat.id, f"Buyurtma bekor qilindi. Qayta buyurtma: {SITE}")
        return

    b.holat = "yangi"
    b.bot_qadam = ""
    b.save()
    send_order_notification(b.id)

    kb = None
    havola = payme.tolov_havolasi(b)
    matn = f"✅ <b>Buyurtmangiz #{b.id} qabul qilindi!</b>\n"
    if havola:
        kb = types.InlineKeyboardMarkup()
        kb.add(types.InlineKeyboardButton(f"💳 Payme orqali to'lash — {som(b.jami_summa)}", url=havola))
        matn += "To'lovni Payme orqali amalga oshirishingiz mumkin 👇\n"
    else:
        matn += "Operatorimiz tez orada bog'lanib, to'lov va yetkazishni kelishib oladi.\n"
    matn += "\nBuyurtma holati o'zgarganda shu yerda xabar beramiz. 📦 /buyurtmalarim"
    bot.send_message(call.message.chat.id, matn, reply_markup=kb)


# ── Buyurtmalarim ──────────────────────────────────────────────────
@bot.message_handler(commands=["buyurtmalarim"], func=private)
def buyurtmalarim(message):
    close_old_connections()
    qs = (Buyurtma.objects.filter(telegram_id=message.from_user.id)
          .exclude(holat="qoralama").order_by("-yaratilgan_vaqti")[:5])
    if not qs:
        bot.send_message(message.chat.id, f"Hozircha buyurtmalar yo'q. 🛒 {SITE}")
        return
    lines = [f"#{b.id} — {HOLAT_NOMI.get(b.holat, b.holat)}"
             + (f" — {som(b.jami_summa)}" if b.jami_summa else "") for b in qs]
    bot.send_message(message.chat.id, "📦 <b>Oxirgi buyurtmalaringiz:</b>\n" + "\n".join(lines))


# ── Rassilka (faqat adminlar): xabarga reply qilib /rassilka ───────
@bot.message_handler(commands=["rassilka"], func=private)
def rassilka(message):
    close_old_connections()
    if message.from_user.id not in settings.ORDER_BOT_ADMIN_IDS:
        return
    if not message.reply_to_message:
        bot.send_message(message.chat.id, "Yuboriladigan xabarga reply qilib /rassilka yozing.")
        return
    ok = xato = 0
    for mijoz in OptomMijoz.objects.filter(buyurtma_botda=True, bot_faol=True).iterator():
        try:
            bot.copy_message(mijoz.telegram_id, message.chat.id, message.reply_to_message.message_id)
            ok += 1
        except ApiTelegramException as e:
            xato += 1
            if e.error_code == 403:
                OptomMijoz.objects.filter(pk=mijoz.pk).update(bot_faol=False)
    bot.send_message(message.chat.id, f"✅ Yuborildi: {ok}\n⚠️ Yetmadi: {xato}")


if __name__ == "__main__":
    log.info("Order bot ishga tushdi")
    bot.infinity_polling(skip_pending=True)
