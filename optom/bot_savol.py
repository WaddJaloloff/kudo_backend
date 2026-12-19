"""Optom bot: kod bog'langach mijozdan telefon, ism va manzilni so'rash; keyin yozgan xabarlarini saqlash.

Javoblar OptomMijoz maydonlariga (telefon, kontakt_ism, manzil) avtomatik yoziladi.
Xabarlar Telegram Bot API orqali yuboriladi (bot jarayonidan ham, Django'dan ham ishlaydi).
"""
import html
import logging
import re

from . import xizmat
from .models import OptomMijoz, OptomXabar

logger = logging.getLogger("optom")

TELEFON = "telefon"
ISM = "ism"
MANZIL = "manzil"
TAYYOR = "tayyor"

SAVOLLAR = {
    TELEFON: "Telefon raqamingizni yuboring: pastdagi <b>«Raqamni yuborish»</b> tugmasini bosing.",
    ISM: "Ismingizni yozing (masalan: <i>Akmal aka, Chilonzor do'koni</i>).",
    MANZIL: "Do'koningiz manzilini yozing (shahar, tuman, mo'ljal).",
}


def _klaviatura(qadam):
    if qadam == TELEFON:
        return {"keyboard": [[{"text": "Raqamni yuborish", "request_contact": True}]],
                "resize_keyboard": True, "one_time_keyboard": True}
    return {"remove_keyboard": True}


def _yubor(chat_id, matn, reply_markup=None):
    xizmat.yubor_markup(xizmat.optom_bot_token(), chat_id, matn, reply_markup)


def keyingi_qadam(m):
    if not m.telefon:
        return TELEFON
    if not m.kontakt_ism:
        return ISM
    if not m.manzil:
        return MANZIL
    return TAYYOR


def sora(m):
    """Keyingi savolni yuboradi (hammasi to'ldirilgan bo'lsa — hech narsa). Qaytaradi: qadam."""
    qadam = keyingi_qadam(m)
    if m.bot_qadam != qadam:
        OptomMijoz.objects.filter(pk=m.pk).update(bot_qadam=qadam)
        m.bot_qadam = qadam
    if qadam != TAYYOR and m.telegram_id:
        _yubor(m.telegram_id, SAVOLLAR[qadam], _klaviatura(qadam))
    return qadam


def _telefon(matn):
    raqam = re.sub(r"[^\d+]", "", matn or "")
    return raqam if len(re.sub(r"\D", "", raqam)) >= 9 else ""


def javob(m, matn="", kontakt_telefon=""):
    """Mijoz javobini joriy savolga yozadi. True — javob sifatida qabul qilindi
    (False bo'lsa — oddiy xabar, chaqiruvchi uni xabar_saqla bilan saqlaydi)."""
    qadam = m.bot_qadam or keyingi_qadam(m)
    matn = (matn or "").strip()
    if qadam == TELEFON:
        tel = _telefon(kontakt_telefon or matn)
        if not tel:
            _yubor(m.telegram_id, "Raqamni pastdagi <b>«Raqamni yuborish»</b> tugmasi bilan yuboring.",
                   _klaviatura(TELEFON))
            return True
        m.telefon = tel[:20]
        m.save(update_fields=["telefon"])
    elif qadam == ISM and matn:
        m.kontakt_ism = matn[:200]
        m.save(update_fields=["kontakt_ism"])
    elif qadam == MANZIL and matn:
        m.manzil = matn[:300]
        m.save(update_fields=["manzil"])
    else:
        return False
    if sora(m) == TAYYOR:
        _yubor(m.telegram_id, "Rahmat! Ma'lumotlaringiz saqlandi.\n\nBuyurtma uchun «Optom do'kon» tugmasini "
                              "bosing. Savolingiz bo'lsa, shu yerga yozing — menejerga yetkaziladi.",
               {"remove_keyboard": True})
        xizmat.adminga(f"Mijoz ma'lumotlari to'ldirildi\nMijoz: {html.escape(m.nomi)}\n"
                       f"Ism: {html.escape(m.kontakt_ism)}\nTelefon: {html.escape(m.telefon)}\n"
                       f"Manzil: {html.escape(m.manzil)}")
    return True


def xabar_saqla(m, matn):
    """Oddiy xabar: saqlanadi va menejer(lar)ga yuboriladi."""
    matn = (matn or "").strip()
    if not matn:
        return None
    x = OptomXabar.objects.create(mijoz=m, matn=matn[:4000])
    xizmat.adminga(f"Mijoz xabari\nMijoz: {html.escape(m.nomi)}"
                   + (f" ({html.escape(m.telefon)})" if m.telefon else "") + f"\n\n{html.escape(matn[:3000])}")
    return x
