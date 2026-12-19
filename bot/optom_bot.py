"""KUDO optom boti — ulgurji mijozlar uchun webview (Telegram Mini App) ochib beradi.

Mijoz /start bosadi -> «Optom do'kon» tugmasi -> webview ochiladi -> tokenni kiritadi.
Ariza holati o'zgarganda xabarlar ham shu bot orqali keladi (optom/xizmat.py).

.env: OPTOM_BOT_TOKEN (bo'lmasa ishga tushmaydi), OPTOM_WEBAPP_URL (bo'sh bo'lsa SITE_URL/optom)
Ishga tushirish: python bot/optom_bot.py   (systemd: deploy/kudo_optom_bot.service)
"""
import logging
import os
import sys

import django
import telebot
from telebot import types

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kudo_backend.settings")
django.setup()

from django.conf import settings  # noqa: E402

from django.db import close_old_connections  # noqa: E402

from optom import bot_savol  # noqa: E402
from optom.models import OptomMijoz  # noqa: E402
from optom.xizmat import webapp_url  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
log = logging.getLogger("optom_bot")

TOKEN = settings.OPTOM_BOT_TOKEN
if not TOKEN:
    sys.exit("OPTOM_BOT_TOKEN .env da yo'q")

bot = telebot.TeleBot(TOKEN, parse_mode="HTML")
TUGMA = "Optom do'kon"
STIKER_FAYL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "optom_salom.webp")
_stiker_id = {"id": None}  # birinchi yuborilgandan keyin Telegram file_id qayta ishlatiladi


def stiker_yubor(chat_id):
    try:
        if _stiker_id["id"]:
            bot.send_sticker(chat_id, _stiker_id["id"], reply_markup=types.ReplyKeyboardRemove())
            return
        with open(STIKER_FAYL, "rb") as f:
            msg = bot.send_sticker(chat_id, f, reply_markup=types.ReplyKeyboardRemove())
        _stiker_id["id"] = msg.sticker.file_id
    except Exception as exc:  # noqa: BLE001 — stiker bo'lmasa ham salom matni ketadi
        log.warning("Stiker yuborilmadi: %s", exc)


def klaviatura():
    # Inline tugma (reply-keyboard emas): faqat shunda webview Telegram initData oladi va mijoz
    # chatga bog'lanadi — admin javob berganda xabar shu orqali keladi.
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton(TUGMA, web_app=types.WebAppInfo(webapp_url())))
    return kb


def _ism(user):
    return " ".join(filter(None, [user.first_name, user.last_name]))


def _username(user):
    return f"@{user.username}" if user.username else ""


def foydalanuvchi(user):
    """Botga yozgan har bir Telegram foydalanuvchi «Optom mijozlar»da ko'rinadi (token kiritgunicha — tokensiz)."""
    return OptomMijoz.telegramdan(user.id, _username(user), _ism(user))


@bot.message_handler(commands=["start", "help"], chat_types=["private"])
def start(m):
    close_old_connections()
    foydalanuvchi(m.from_user)
    stiker_yubor(m.chat.id)
    bot.send_message(
        m.chat.id,
        "Bu <b>KUDO optom</b> do'koni.\n\n"
        f"1. Shu xabar ostidagi <b>«{TUGMA}»</b> tugmasini bosing.\n"
        "2. Sizga berilgan <b>kodni</b> kiriting (bir marta).\n"
        "3. Kerakli mahsulotlar sonini yozing va <b>«Ariza yuborish»</b> ni bosing.\n\n"
        "Arizangizni ko'rib chiqib, shu yerga xabar yuboramiz.",
        reply_markup=klaviatura(),
    )


@bot.message_handler(content_types=["contact"], chat_types=["private"])
def kontakt(m):
    close_old_connections()
    if m.contact.user_id and m.contact.user_id != m.from_user.id:
        bot.send_message(m.chat.id, "O'zingizning raqamingizni «Raqamni yuborish» tugmasi bilan yuboring.")
        return
    mijoz = foydalanuvchi(m.from_user)
    mijoz.bot_qadam = bot_savol.TELEFON
    bot_savol.javob(mijoz, kontakt_telefon=m.contact.phone_number)


@bot.message_handler(func=lambda m: True, chat_types=["private"])
def boshqa(m):
    matn = (m.text or "").strip()
    close_old_connections()
    # Mijoz kodini botga yuborsa — kod shu Telegram akkauntga bog'lanadi va foydalanuvchi bilan birlashadi
    mijoz = OptomMijoz.objects.filter(token=matn).first() if 15 <= len(matn) <= 40 else None
    if mijoz:
        if not mijoz.faol:
            bot.send_message(m.chat.id, "Kirishingiz cheklangan. KUDO menejeriga murojaat qiling.")
            return
        if mijoz.telegram_id and mijoz.telegram_id != m.from_user.id:
            bot.send_message(m.chat.id, "Bu kod avval ishlatilgan. Admindan yangi kod oling!\nhttps://t.me/KUDO_UZB")
            return
        yangi = not mijoz.telegram_id
        mijoz.telegram_id = m.from_user.id
        if m.from_user.username:
            mijoz.telegram_username = _username(m.from_user)
        if not mijoz.kontakt_ism:
            mijoz.kontakt_ism = _ism(m.from_user)[:200]
        mijoz.save()
        if yangi:
            mijoz.birlashtir()
        bot.send_message(m.chat.id, f"{mijoz.nomi}, arizalaringiz bo'yicha xabarlar shu yerga keladi.\n\n"
                                    f"Buyurtma uchun «{TUGMA}» tugmasini bosing", reply_markup=klaviatura())
        bot_savol.sora(mijoz)
        return
    mijoz = foydalanuvchi(m.from_user)
    if not matn:
        return
    if mijoz.token and mijoz.faol and mijoz.bot_qadam and mijoz.bot_qadam != bot_savol.TAYYOR \
            and bot_savol.javob(mijoz, matn):
        return
    bot_savol.xabar_saqla(mijoz, matn)
    if mijoz.token:
        bot.send_message(m.chat.id, "Xabaringiz menejerga yuborildi, tez orada javob beramiz.",
                         reply_markup=klaviatura())
    else:
        bot.send_message(m.chat.id, f"Xabaringiz menejerga yuborildi. Optom buyurtma uchun «{TUGMA}» tugmasini "
                                    "bosing va sizga berilgan kodni kiriting.", reply_markup=klaviatura())


if __name__ == "__main__":
    try:
        bot.set_chat_menu_button(menu_button=types.MenuButtonWebApp(
            type="web_app", text="Optom do'kon", web_app=types.WebAppInfo(webapp_url())))
    except Exception as exc:  # noqa: BLE001
        log.warning("Menyu tugmasini o'rnatib bo'lmadi: %s", exc)
    log.info("Optom bot ishga tushdi: %s", webapp_url())
    bot.infinity_polling(skip_pending=True)
