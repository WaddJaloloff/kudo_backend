"""Ariza holatlari o'rtasidagi o'tishlar. Har bir o'tish: tarixga yoziladi, kerakli Telegram xabari
yuboriladi va Billz bilan sinxronlanadi. Holatni faqat shu funksiyalar orqali o'zgartiring."""
import html
import logging
import threading

import requests
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from core import billz

from .models import OptomAriza, OptomArizaQatori, OptomMahsulot, OptomTarix, som

logger = logging.getLogger(__name__)
A = OptomAriza


class HolatXatosi(ValueError):
    pass


# ── Telegram ────────────────────────────────────────────────────────
def _yubor(token, chat_id, matn, tugma=None):
    if not token or not chat_id:
        return
    payload = {"chat_id": chat_id, "text": matn, "parse_mode": "HTML", "disable_web_page_preview": True}
    if tugma:
        payload["reply_markup"] = {"inline_keyboard": [[tugma]]}

    def ish():
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=10)
            if not r.ok:
                logger.warning("Optom Telegram xabari: %s %s", r.status_code, r.text[:200])
        except requests.RequestException as exc:
            logger.warning("Optom Telegram ulanish xatosi: %s", exc)

    if getattr(settings, "OPTOM_TELEGRAM_INLINE", False):  # testlar uchun
        ish()
    else:
        threading.Thread(target=ish, daemon=True).start()


def yubor_markup(token, chat_id, matn, reply_markup=None):
    """Istalgan reply_markup bilan (masalan, «raqamni yuborish» tugmasi)."""
    if not token or not chat_id:
        return
    payload = {"chat_id": chat_id, "text": matn, "parse_mode": "HTML", "disable_web_page_preview": True}
    if reply_markup:
        payload["reply_markup"] = reply_markup

    def ish():
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=10)
            if not r.ok:
                logger.warning("Optom Telegram xabari: %s %s", r.status_code, r.text[:200])
        except requests.RequestException as exc:
            logger.warning("Optom Telegram ulanish xatosi: %s", exc)

    if getattr(settings, "OPTOM_TELEGRAM_INLINE", False):
        ish()
    else:
        threading.Thread(target=ish, daemon=True).start()


def optom_bot_token():
    return getattr(settings, "OPTOM_BOT_TOKEN", "") or getattr(settings, "ORDER_BOT_TOKEN", "")


def webapp_url():
    return getattr(settings, "OPTOM_WEBAPP_URL", "") or settings.SITE_URL.rstrip("/") + "/optom"


def admin_url(ariza_id=None):
    base = (getattr(settings, "OPTOM_ADMIN_URL", "") or settings.SITE_URL).rstrip("/")
    return f"{base}/admin/optom/optomariza/" + (f"{ariza_id}/change/" if ariza_id else "")


def adminga(matn, ariza_id=None):
    """Tasdiqlovchi admin(lar)ga: OPTOM_ADMIN_CHAT_ID (vergul bilan bir nechta; foydalanuvchi ID yoki guruh).
    Optom bot orqali yuboriladi — admin botda bir marta /start bosgan bo'lishi kerak."""
    chatlar = [c.strip() for c in (getattr(settings, "OPTOM_ADMIN_CHAT_ID", "")
                                   or getattr(settings, "TELEGRAM_CHAT_ID", "")).split(",") if c.strip()]
    tugma = {"text": "Admin panelda ochish", "url": admin_url(ariza_id)}
    for chat in chatlar:
        _yubor(optom_bot_token(), chat, f"<b>OPTOM</b>\n{matn}", tugma)


def mijozga(ariza, matn):
    tg = ariza.mijoz.telegram_id
    if not tg:
        return
    tugma = {"text": "Arizani ochish", "web_app": {"url": f"{webapp_url()}?ariza={ariza.id}"}}
    _yubor(optom_bot_token(), tg, matn, tugma)


def _t(ariza, kim, matn):
    OptomTarix.objects.create(ariza=ariza, kim=kim, matn=matn)


def _holat(ariza, yangi, **maydonlar):
    ariza.holat = yangi
    for k, v in maydonlar.items():
        setattr(ariza, k, v)
    ariza.save()


def _tekshir(ariza, *ruxsat):
    if ariza.holat not in ruxsat:
        raise HolatXatosi(f"Ariza hozir «{ariza.get_holat_display()}» holatida — bu amal mumkin emas")


# ── Mijoz amallari ──────────────────────────────────────────────────
@transaction.atomic
def ariza_yarat(mijoz, qatorlar, izoh=""):
    """qatorlar: [{"mahsulot_id", "birlik", "soni"}]. Narxlar bazadan olinadi."""
    birlashgan = {}
    for q in qatorlar or []:
        try:
            mid, soni = int(q["mahsulot_id"]), int(q.get("soni") or 0)
        except (KeyError, TypeError, ValueError):
            raise HolatXatosi("Noto'g'ri qator")
        birlik = q.get("birlik") or OptomArizaQatori.PACHKA
        if birlik not in (OptomArizaQatori.PACHKA, OptomArizaQatori.DONA):
            raise HolatXatosi("Noto'g'ri birlik")
        if soni < 0 or soni > 100000:
            raise HolatXatosi("Noto'g'ri miqdor")
        if soni:
            birlashgan[(mid, birlik)] = birlashgan.get((mid, birlik), 0) + soni
    if not birlashgan:
        raise HolatXatosi("Hech narsa tanlanmagan")
    mahsulotlar = OptomMahsulot.objects.in_bulk({k[0] for k in birlashgan})
    ariza = A.objects.create(mijoz=mijoz, mijoz_izohi=(izoh or "")[:2000])
    for (mid, birlik), soni in birlashgan.items():
        m = mahsulotlar.get(mid)
        if not m or not m.faol:
            raise HolatXatosi(f"Mahsulot topilmadi: {mid}")
        OptomArizaQatori.objects.create(
            ariza=ariza, mahsulot=m, nomi=m.nomi, birlik=birlik, soni=soni, narx_dona=m.narx_dona,
            asl_birlik=birlik, asl_soni=soni, asl_narx_dona=m.narx_dona,
        )
    ariza.qayta_hisobla()
    A.objects.filter(pk=ariza.pk).update(asl_jami=ariza.jami)
    _t(ariza, "mijoz", "Ariza yubordi" + (f": {izoh}" if izoh else ""))
    transaction.on_commit(lambda: adminga(
        f"Yangi ariza #{ariza.id}\nMijoz: {html.escape(mijoz.nomi)}\n"
        f"Mahsulotlar: {len(birlashgan)} xil\nSumma: {som(ariza.jami)}"
        + (f" ({ariza.chegirma_foiz}% chegirma bilan)" if ariza.chegirma_foiz else "")
        + (f"\nIzoh: {html.escape(izoh)}" if izoh else ""), ariza.id))
    return ariza


@transaction.atomic
def tasdiqlash(ariza, izoh=""):
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.MIJOZDA)
    _holat(ariza, A.TASDIQLANDI, tasdiqlangan_vaqti=timezone.now())
    _t(ariza, "mijoz", "Tasdiqladi" + (f": {izoh}" if izoh else ""))
    transaction.on_commit(lambda: (
        adminga(f"Mijoz arizani tasdiqladi #{ariza.id}\nMijoz: {html.escape(ariza.mijoz.nomi)}\nSumma: {som(ariza.jami)}", ariza.id),
        billz.fonda(billz_sinxronla, ariza.pk, kalit=f"optom-{ariza.pk}"),
    ))
    return ariza


@transaction.atomic
def qaytarish(ariza, izoh):
    """Mijoz taklifga rozi emas — izoh bilan adminga qaytaradi."""
    izoh = (izoh or "").strip()
    if not izoh:
        raise HolatXatosi("Nima o'zgartirish kerakligini yozing")
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.MIJOZDA)
    _holat(ariza, A.QAYTARILDI)
    _t(ariza, "mijoz", f"Rozi emas: {izoh}")
    transaction.on_commit(lambda: adminga(
        f"Mijoz arizani qaytardi #{ariza.id}\nMijoz: {html.escape(ariza.mijoz.nomi)}\nIzoh: {html.escape(izoh)}", ariza.id))
    return ariza


@transaction.atomic
def taklifni_olib_tashlash(ariza, qator_id):
    """Mijoz admin taklif qilgan (yangi) mahsulotni o'zi olib tashlaydi. Summa va chegirma qayta hisoblanadi."""
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.MIJOZDA)
    q = ariza.qatorlar.filter(pk=qator_id, asl_soni__isnull=True).first()
    if not q:
        raise HolatXatosi("Faqat biz taklif qilgan mahsulotni olib tashlash mumkin")
    nomi = q.nomi
    q.delete()
    ariza.qayta_hisobla()
    if not ariza.jami:
        raise HolatXatosi("Arizada birorta ham mahsulot qolmaydi — o'rniga arizani bekor qiling")
    _t(ariza, "mijoz", f"Taklifni olib tashladi: {nomi}")
    return ariza


@transaction.atomic
def mijoz_bekor(ariza):
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.YANGI, A.KORILMOQDA, A.MIJOZDA, A.QAYTARILDI, A.TASDIQLANDI)
    _holat(ariza, A.BEKOR)
    _t(ariza, "mijoz", "Bekor qildi")
    transaction.on_commit(lambda: (
        adminga(f"Mijoz arizani bekor qildi #{ariza.id}\nMijoz: {html.escape(ariza.mijoz.nomi)}"),
        billz.fonda(billz_sinxronla, ariza.pk, kalit=f"optom-{ariza.pk}"),
    ))
    return ariza


# ── Admin amallari ──────────────────────────────────────────────────
def korib_chiqilmoqda(ariza):
    if ariza.holat == A.YANGI:
        _holat(ariza, A.KORILMOQDA)


@transaction.atomic
def mijozga_yuborish(ariza):
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, *A.TAHRIR_HOLATLARI)
    ariza.qayta_hisobla()
    if not ariza.jami:
        raise HolatXatosi("Arizada birorta ham mahsulot qolmadi — bekor qiling")
    _holat(ariza, A.MIJOZDA, yuborilgan_vaqti=timezone.now())
    ozgardi = ariza.ozgarishlar_bormi()
    _t(ariza, "admin", "Mijozga yuborildi" + (" (o'zgarishlar bilan)" if ozgardi else "")
       + (f": {ariza.admin_izohi}" if ariza.admin_izohi else ""))
    matn = (f"Arizangiz #{ariza.id} ko'rib chiqildi.\n"
            + ("Biz ba'zi o'zgarishlar kiritdik — ular rangli bilan belgilangan.\n" if ozgardi else "")
            + (f"Izoh: {html.escape(ariza.admin_izohi)}\n" if ariza.admin_izohi else "")
            + f"To'lanadi: <b>{som(ariza.jami)}</b>\n\nIltimos, ochib tasdiqlang")
    transaction.on_commit(lambda: mijozga(ariza, matn))
    return ariza


@transaction.atomic
def admin_bekor(ariza, sabab=""):
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.YANGI, A.KORILMOQDA, A.MIJOZDA, A.QAYTARILDI, A.TASDIQLANDI, A.TOLANDI)
    _holat(ariza, A.BEKOR)
    _t(ariza, "admin", "Bekor qilindi" + (f": {sabab}" if sabab else ""))
    transaction.on_commit(lambda: (
        mijozga(ariza, f"Ariza #{ariza.id} bekor qilindi." + (f"\nSabab: {html.escape(sabab)}" if sabab else "")),
        billz.fonda(billz_sinxronla, ariza.pk, kalit=f"optom-{ariza.pk}"),
    ))
    return ariza


@transaction.atomic
def tolandi(ariza, usul, izoh=""):
    """To'lov tizimi (yoki admin «naqd») chaqiradi."""
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.TASDIQLANDI)
    _holat(ariza, A.TOLANDI, tolov_usuli=usul, tolangan_vaqti=timezone.now())
    _t(ariza, "tizim", f"To'landi ({dict(A.TOLOV_USULLARI).get(usul, usul)})" + (f": {izoh}" if izoh else ""))
    transaction.on_commit(lambda: (
        adminga(f"To'lov keldi #{ariza.id}\nMijoz: {html.escape(ariza.mijoz.nomi)}\nSumma: {som(ariza.jami)} — {usul}"),
        mijozga(ariza, f"Ariza #{ariza.id} uchun to'lov qabul qilindi. Rahmat! Tez orada tayyorlaymiz."),
        billz.fonda(billz_sinxronla, ariza.pk, kalit=f"optom-{ariza.pk}"),
    ))
    return ariza


def tolov_bekor(ariza):
    """To'lov tizimi to'langan tranzaksiyani qaytardi."""
    if ariza.holat == A.TOLANDI:
        _holat(ariza, A.TASDIQLANDI, tolov_usuli="", tolangan_vaqti=None)
        _t(ariza, "tizim", "To'lov qaytarildi")
        transaction.on_commit(lambda: adminga(f"To'lov qaytarildi #{ariza.id}"))


@transaction.atomic
def yakunlash(ariza):
    ariza = A.objects.select_for_update().get(pk=ariza.pk)
    _tekshir(ariza, A.TOLANDI)
    _holat(ariza, A.YAKUNLANDI)
    _t(ariza, "admin", "Topshirildi")
    transaction.on_commit(lambda: (
        mijozga(ariza, f"Ariza #{ariza.id} topshirildi. KUDO'ni tanlaganingiz uchun rahmat!"),
        billz.fonda(billz_sinxronla, ariza.pk, kalit=f"optom-{ariza.pk}"),
    ))
    return ariza


# ── Billz ───────────────────────────────────────────────────────────
BILLZ_BRON = (A.TASDIQLANDI, A.TOLANDI)


def billz_sinxronla(ariza_id):
    """Tasdiqlandi/to'landi -> bron (qoldiq kamayadi); bekor -> qaytadi; yakunlandi -> sotuv yopiladi.
    Qayta chaqirish xavfsiz. Xato arizani to'xtatmaydi — billz_xato ga yoziladi."""
    a = A.objects.filter(pk=ariza_id).select_related("mijoz").first()
    if not a:
        return
    try:
        if a.holat == A.BEKOR:
            if a.billz_holat == "band" and a.billz_order_id:
                billz._bekor(a)
            elif a.billz_holat == "sotildi":
                billz._saqla(a, billz_holat="qaytarish_kerak",
                             billz_xato="Sotuv yopilgan edi: Billz'da qo'lda «возврат» qiling")
            return
        if a.holat in BILLZ_BRON or a.holat == A.YAKUNLANDI:
            if a.billz_holat in ("", "xato", "bekor") and not a.billz_order_id:
                billz._bron(a)
            if (a.holat == A.YAKUNLANDI and a.billz_holat == "band"
                    and getattr(settings, "BILLZ_SOTUVNI_YOPISH", True)):
                billz._sot(a)
    except Exception as exc:  # noqa: BLE001
        logger.error("Billz: optom ariza #%s: %s", a.id, exc)
        billz._saqla(a, billz_holat=a.billz_holat if a.billz_holat == "band" else "xato",
                     billz_xato=str(exc)[:1000])
