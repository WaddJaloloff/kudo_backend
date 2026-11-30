"""@KudoBuyurtmalarBot — saytdagi savatni Telegramda rasmiylashtirish.

Oqim: sayt -> t.me/KudoBuyurtmalarBot?start=o_<token> -> raqam (1 tugma) -> lokatsiya (1 tugma)
-> tasdiqlash -> admin guruhiga xabar -> (Payme yoqilgan bo'lsa) to'lov havolasi.
Holat o'zgarishlari va rassilka ham shu bot orqali yuboriladi.

Ishga tushirish: python bot/order_bot.py   (systemd: kudo_order_bot)
"""
import html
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
from django.db import close_old_connections  # noqa: E402

from core import payme  # noqa: E402
from core.models import BotMijoz, Buyurtma  # noqa: E402
from core.pricing import som  # noqa: E402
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
    m, _ = BotMijoz.objects.get_or_create(telegram_id=user.id)
    m.telegram_username = username(user)
    m.faol = True
    for k, v in extra.items():
        setattr(m, k, v)
    if not m.ism:
        m.ism = " ".join(filter(None, [user.first_name, user.last_name]))
    m.save()
    return m


def joriy_qoralama(chat_id, qadam=None):
    qs = Buyurtma.objects.filter(telegram_id=chat_id, holat="qoralama")
    if qadam:
        qs = qs.filter(bot_qadam=qadam)
    return qs.order_by("-yaratilgan_vaqti").first()


def telefon_sora(chat_id, mijoz):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add(types.KeyboardButton("📱 Raqamimni yuborish", request_contact=True))
    if mijoz.telefon:
        kb.add(types.KeyboardButton(f"✅ {mijoz.telefon}"))
    bot.send_message(chat_id, "📞 Telefon raqamingizni yuboring — pastdagi tugmani bosing.", reply_markup=kb)


OLDINGI_MANZIL = "🏠 Oldingi manzil"


def manzil_sora(chat_id, mijoz=None):
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True)
    kb.add(types.KeyboardButton("📍 Hozirgi joylashuvimni yuborish", request_location=True))
    oldingi = ""
    if mijoz and (mijoz.oxirgi_lat is not None or mijoz.oxirgi_manzil):
        oldingi = mijoz.oxirgi_manzil or "xaritadagi nuqta"
        kb.add(types.KeyboardButton(OLDINGI_MANZIL))
    matn = (
        "📍 <b>Yetkazib berish manzili</b>\n\n"
        "• Hozir turgan joyingiz — pastdagi <b>📍 tugmani</b> bosing\n"
        "• Boshqa joy — <b>📎 → Joylashuv</b> ni ochib, xaritada nuqtani belgilang yoki manzilni qidiring\n"
        "• Yoki manzilni <b>matn bilan</b> yozing (ko'cha, uy, mo'ljal)"
    )
    if oldingi:
        matn += f"\n• <b>{OLDINGI_MANZIL}</b>: {html.escape(oldingi[:120])}"
    bot.send_message(chat_id, matn, reply_markup=kb)


def _manzil_saqla(message, b, lat=None, lon=None, manzil=""):
    if lat is not None:
        b.latitude, b.longitude = lat, lon
    b.manzil = (manzil or "")[:500]
    b.bot_qadam = "tasdiq"
    b.save(update_fields=["latitude", "longitude", "manzil", "bot_qadam"])
    BotMijoz.objects.filter(telegram_id=message.from_user.id).update(
        oxirgi_manzil=b.manzil, oxirgi_lat=b.latitude, oxirgi_lon=b.longitude)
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
    b = joriy_qoralama(message.chat.id, "telefon")
    if not b:
        return False
    if not telefon.startswith("+"):
        telefon = "+" + telefon
    mijoz = mijoz_saqla(message.from_user, telefon=telefon)
    b.telefon = telefon
    b.ism = ism or mijoz.ism
    b.bot_qadam = "manzil"
    b.save(update_fields=["telefon", "ism", "bot_qadam"])
    manzil_sora(message.chat.id, mijoz)
    return True


@bot.message_handler(content_types=["contact"], func=private)
def contact(message):
    close_old_connections()
    c = message.contact
    if c.user_id and c.user_id != message.from_user.id:
        bot.send_message(message.chat.id, "Iltimos, o'z raqamingizni tugma orqali yuboring.")
        return
    ism = " ".join(filter(None, [c.first_name, c.last_name]))
    if not _telefon_qabul(message, c.phone_number, ism):
        bot.send_message(message.chat.id, f"Faol buyurtma yo'q. Saytdan buyurtma bering: {SITE}")


# ── Lokatsiya: hozirgi joy (tugma) yoki xaritadan tanlangan nuqta / joy (venue) ──
@bot.message_handler(content_types=["location", "venue"], func=private)
def location(message):
    close_old_connections()
    b = joriy_qoralama(message.chat.id, "manzil")
    if not b:
        return
    if message.content_type == "venue":
        v = message.venue
        manzil = ", ".join(filter(None, [v.title, v.address]))
        _manzil_saqla(message, b, v.location.latitude, v.location.longitude, manzil)
    else:
        _manzil_saqla(message, b, message.location.latitude, message.location.longitude)


# ── Matn (saqlangan raqam yoki yozma manzil) ───────────────────────
@bot.message_handler(content_types=["text"], func=lambda m: private(m) and not m.text.startswith("/"))
def text(message):
    close_old_connections()
    b = joriy_qoralama(message.chat.id)
    if not b:
        bot.send_message(message.chat.id, f"🛒 Buyurtma berish uchun saytga o'ting: {SITE}\n📦 /buyurtmalarim",
                         disable_web_page_preview=True)
        return
    if b.bot_qadam == "telefon":
        mijoz = BotMijoz.objects.filter(telegram_id=message.from_user.id).first()
        if mijoz and mijoz.telefon and message.text.strip() == f"✅ {mijoz.telefon}":
            _telefon_qabul(message, mijoz.telefon)
        else:
            telefon_sora(message.chat.id, mijoz or mijoz_saqla(message.from_user))
    elif b.bot_qadam == "manzil":
        mijoz = BotMijoz.objects.filter(telegram_id=message.from_user.id).first()
        if message.text.strip() == OLDINGI_MANZIL and mijoz and (mijoz.oxirgi_lat is not None or mijoz.oxirgi_manzil):
            _manzil_saqla(message, b, mijoz.oxirgi_lat, mijoz.oxirgi_lon, mijoz.oxirgi_manzil)
            return
        if len(message.text.strip()) < 5:
            manzil_sora(message.chat.id, mijoz)
            return
        b.latitude = b.longitude = None
        _manzil_saqla(message, b, manzil=message.text.strip())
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
    for mijoz in BotMijoz.objects.filter(faol=True).iterator():
        try:
            bot.copy_message(mijoz.telegram_id, message.chat.id, message.reply_to_message.message_id)
            ok += 1
        except ApiTelegramException as e:
            xato += 1
            if e.error_code == 403:
                BotMijoz.objects.filter(pk=mijoz.pk).update(faol=False)
    bot.send_message(message.chat.id, f"✅ Yuborildi: {ok}\n⚠️ Yetmadi: {xato}")


if __name__ == "__main__":
    log.info("Order bot ishga tushdi")
    bot.infinity_polling(skip_pending=True)
