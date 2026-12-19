"""Buyurtma boti (@KudoBuyurtmalarBot) orqali Telegramga xabar yuborish.

- send_order_notification: yangi buyurtmani admin guruhiga yuboradi
- send_status_update: buyurtma holati o'zgarganda mijozga xabar yuboradi
Hammasi fon thread'da ishlaydi — HTTP so'rovni bloklamaydi.
"""
import html
import logging
import threading
from datetime import timedelta, timezone as dt_timezone

import requests
from django.conf import settings

from .pricing import som

logger = logging.getLogger(__name__)
UZT = dt_timezone(timedelta(hours=5))

HOLAT_XABARLARI = {
    "yangi": "🆕 Buyurtmangiz #{id} qabul qilindi. Operator tez orada bog'lanadi.",
    "qabul_qilindi": "✅ Buyurtmangiz #{id} tasdiqlandi va tayyorlanmoqda.",
    "tolandi": "💳 Buyurtma #{id} uchun to'lov qabul qilindi. Rahmat!",
    "yolda": "🚚 Buyurtmangiz #{id} yo'lda. Tez orada yetkaziladi.",
    "yetkazildi": "📦 Buyurtma #{id} yetkazildi. KUDO'ni tanlaganingiz uchun rahmat!",
    "bekor_qilindi": "❌ Buyurtma #{id} bekor qilindi. Savollar bo'lsa, bizga yozing.",
}


def bot_token():
    return (getattr(settings, "ORDER_BOT_TOKEN", "") or "").strip()


def _api(method, payload):
    token = bot_token()
    if not token:
        logger.warning("ORDER_BOT_TOKEN sozlanmagan — Telegram xabari yuborilmadi")
        return None
    try:
        resp = requests.post(f"https://api.telegram.org/bot{token}/{method}", json=payload, timeout=10)
        if not resp.ok:
            logger.error("Telegram %s xatosi: %s %s", method, resp.status_code, resp.text[:300])
        return resp
    except requests.RequestException as exc:
        logger.error("Telegram %s ulanish xatosi: %s", method, exc)
        return None


def _bg(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


def buyurtma_matni(b, sarlavha=True):
    lines = []
    for q in b.mahsulotlar or []:
        car = f" <i>({html.escape(q.get('mashina_turi') or '')})</i>" if q.get("mashina_turi") else ""
        narx = f" — {som(q['summa'])}" if q.get("summa") else ""
        lines.append(f"  — {html.escape(str(q.get('nomi', '')))}{car}\n    <b>{q.get('soni', 1)} ta</b>{narx}")
    text = ""
    if sarlavha:
        vaqt = b.yaratilgan_vaqti.astimezone(UZT).strftime("%d.%m.%Y  %H:%M")
        text += f"🆕 <b>YANGI BUYURTMA #{b.id}</b>\n🕐 <i>{vaqt}</i>\n\n"
    if b.ism:
        text += f"👤 <b>Ismi:</b> {html.escape(b.ism)}\n"
    if b.telefon:
        text += f"📞 <b>Telefon:</b> {html.escape(b.telefon)}\n"
    if b.telegram_username:
        text += f"✈️ <b>Telegram:</b> {html.escape(b.telegram_username)}\n"
    elif b.telegram_id:
        text += f"✈️ <b>Telegram:</b> <a href=\"tg://user?id={b.telegram_id}\">profil</a>\n"
    if b.manzil:
        text += f"📍 <b>Manzil:</b> {html.escape(b.manzil)}\n"
    if b.izoh:
        text += f"💬 <b>Izoh:</b> {html.escape(b.izoh)}\n"
    text += "\n📦 <b>Buyurtma:</b>\n" + "\n".join(lines)
    if b.jami_summa:
        text += f"\n\n💰 <b>Jami: {som(b.jami_summa)}</b>"
    return text


def _send_group(buyurtma_id):
    from .models import Buyurtma

    chat_id = (getattr(settings, "TELEGRAM_CHAT_ID", "") or "").strip()
    if not chat_id:
        logger.warning("TELEGRAM_CHAT_ID sozlanmagan")
        return
    b = Buyurtma.objects.get(pk=buyurtma_id)
    site = (getattr(settings, "SITE_URL", "") or "").rstrip("/")
    rows = []
    if site and "localhost" not in site and "127.0.0.1" not in site:
        rows.append([{"text": "🖥 Panelda ochish", "url": f"{site}/admin/core/buyurtma/{b.id}/change/"}])
    if b.latitude and b.longitude:
        rows.append([
            {"text": "🗺 Google Maps", "url": f"https://www.google.com/maps?q={b.latitude},{b.longitude}"},
            {"text": "🗺 Yandex Maps", "url": f"https://yandex.uz/maps/?pt={b.longitude},{b.latitude}&z=17&l=map"},
        ])
    payload = {"chat_id": chat_id, "text": buyurtma_matni(b), "parse_mode": "HTML"}
    if rows:
        payload["reply_markup"] = {"inline_keyboard": rows}
    _api("sendMessage", payload)
    if b.latitude and b.longitude:
        _api("sendLocation", {"chat_id": chat_id, "latitude": b.latitude, "longitude": b.longitude})


def _send_status(buyurtma_id, holat):
    from .models import Buyurtma

    b = Buyurtma.objects.get(pk=buyurtma_id)
    shablon = HOLAT_XABARLARI.get(holat)
    if not (b.telegram_id and shablon):
        return
    resp = _api("sendMessage", {"chat_id": b.telegram_id, "text": shablon.format(id=b.id)})
    if resp is not None and resp.status_code == 403:  # mijoz botni bloklagan
        from optom.models import OptomMijoz
        OptomMijoz.objects.filter(telegram_id=b.telegram_id, buyurtma_botda=True).update(bot_faol=False)


def send_order_notification(buyurtma_id):
    _bg(_send_group, buyurtma_id)


def send_status_update(buyurtma_id, holat):
    _bg(_send_status, buyurtma_id, holat)
