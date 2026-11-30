"""Admin bosh sahifasi (dashboard) statistikasi."""
from collections import Counter
from datetime import timedelta

from django.db.models import Sum
from django.utils import timezone

from .models import Buyurtma, TasdiqlovchiKod, TelegramFoydalanuvchi
from .pricing import som

# Haqiqiy buyurtmalar: botda tasdiqlanmagan qoralama va bekor qilinganlarsiz
FAOL_HOLATLAR = ["yangi", "qabul_qilindi", "tolandi", "yolda", "yetkazildi"]
HOLAT_RANGI = {
    "qoralama": "#94a3b8", "yangi": "#3b82f6", "qabul_qilindi": "#6366f1", "tolandi": "#10b981",
    "yolda": "#f59e0b", "yetkazildi": "#22c55e", "bekor_qilindi": "#ef4444",
}
QATORLAR = 5  # ro'yxatli bloklar bir xil balandlikda bo'lishi uchun


def _foiz_ozgarish(hozir, oldin):
    if not oldin:
        return None
    return round((hozir - oldin) * 100 / oldin)


def _toldir(royxat, n=QATORLAR):
    return list(royxat) + [None] * (n - len(royxat))


def _aktiv_foydalanuvchilar(dan, gacha):
    """Ikkala botdan foydalangan noyob Telegram foydalanuvchilar soni."""
    ids = set(Buyurtma.objects.filter(yaratilgan_vaqti__gte=dan, yaratilgan_vaqti__lt=gacha,
                                      telegram_id__isnull=False).values_list("telegram_id", flat=True))
    ids |= set(TasdiqlovchiKod.objects.filter(tekshirilgan_vaqti__gte=dan, tekshirilgan_vaqti__lt=gacha,
                                              tekshirgan_user__isnull=False)
               .values_list("tekshirgan_user__telegram_id", flat=True))
    return len(ids)


def statistika():
    now = timezone.localtime()
    bugun = now.replace(hour=0, minute=0, second=0, microsecond=0)
    oy_boshi = bugun.replace(day=1)
    otgan_oy_boshi = (oy_boshi - timedelta(days=1)).replace(day=1)
    otgan_oy_shu_kun = otgan_oy_boshi + (now - oy_boshi)  # o'tgan oyning xuddi shu davri
    hafta = now - timedelta(days=7)
    oldingi_hafta = now - timedelta(days=14)

    faol = Buyurtma.objects.filter(holat__in=FAOL_HOLATLAR)

    def tushum(dan, gacha):
        return faol.filter(yaratilgan_vaqti__gte=dan, yaratilgan_vaqti__lt=gacha).aggregate(
            s=Sum("jami_summa"))["s"] or 0

    oy_tushum = tushum(oy_boshi, now)
    otgan_tushum = tushum(otgan_oy_boshi, otgan_oy_shu_kun)

    himoya_jami = TelegramFoydalanuvchi.objects.count()
    himoya_yangi = TelegramFoydalanuvchi.objects.filter(yaratilgan_vaqti__gte=hafta).count()

    kod_jami = TasdiqlovchiKod.objects.count()
    kod_tekshirilgan = TasdiqlovchiKod.objects.filter(ishlatilgan=True).count()
    kod_hafta = TasdiqlovchiKod.objects.filter(ishlatilgan=True, tekshirilgan_vaqti__gte=hafta).count()

    aktiv = _aktiv_foydalanuvchilar(hafta, now)
    aktiv_oldin = _aktiv_foydalanuvchilar(oldingi_hafta, hafta)

    kpi = [
        {"nomi": "Shu oy tushum", "qiymat": som(oy_tushum), "ikon": "fas fa-wallet", "rang": "emerald",
         "ozgarish": _foiz_ozgarish(oy_tushum, otgan_tushum), "izoh": "o'tgan oyning shu davriga nisbatan",
         "url": "core/buyurtma/"},
        {"nomi": "Oxirgi 7 kun aktiv foydalanuvchilar", "qiymat": aktiv, "ikon": "fas fa-user-check",
         "rang": "blue", "ozgarish": _foiz_ozgarish(aktiv, aktiv_oldin), "izoh": "oldingi 7 kunga nisbatan",
         "url": None},
        {"nomi": "HimoyaBot foydalanuvchilari", "qiymat": himoya_jami, "ikon": "fas fa-shield-alt",
         "rang": "violet", "ozgarish": None, "izoh": f"+{himoya_yangi} ta shu hafta",
         "url": "core/telegramfoydalanuvchi/"},
        {"nomi": "Tekshirilgan etiketkalar", "qiymat": f"{kod_tekshirilgan:,}".replace(",", " "),
         "ikon": "fas fa-qrcode", "rang": "amber", "ozgarish": None,
         "izoh": f"{kod_jami:,} tadan · +{kod_hafta} shu hafta".replace(",", " "),
         "progress": round(kod_tekshirilgan * 100 / kod_jami, 1) if kod_jami else 0,
         "url": "core/tasdiqlovchiset/"},
    ]

    # Oxirgi 14 kun: kunlik buyurtmalar soni va tushum
    kunlik_son, kunlik_summa = Counter(), Counter()
    for t, s in faol.filter(yaratilgan_vaqti__gte=bugun - timedelta(days=13)).values_list(
            "yaratilgan_vaqti", "jami_summa"):
        kun = timezone.localtime(t).date()
        kunlik_son[kun] += 1
        kunlik_summa[kun] += s or 0
    kunlar = []
    for i in range(13, -1, -1):
        kun = (bugun - timedelta(days=i)).date()
        kunlar.append({"sana": kun.strftime("%d.%m"), "soni": kunlik_son[kun], "summa": som(kunlik_summa[kun]),
                       "bugun": i == 0})
    eng_kop = max([k["soni"] for k in kunlar] + [1])
    for k in kunlar:
        k["foiz"] = max(3, round(k["soni"] * 100 / eng_kop)) if k["soni"] else 0
    jami_14 = sum(kunlik_son.values())

    # Holatlar bo'yicha taqsimot
    holat_soni = Counter(Buyurtma.objects.values_list("holat", flat=True))
    jami_holat = sum(v for k, v in holat_soni.items() if k != "qoralama") or 1
    holatlar = [
        {"kod": kod, "nomi": nomi, "soni": holat_soni.get(kod, 0), "rang": HOLAT_RANGI.get(kod, "#94a3b8"),
         "foiz": round(holat_soni.get(kod, 0) * 100 / jami_holat) if kod != "qoralama" else None}
        for kod, nomi in Buyurtma.HOLAT_CHOICES
    ]

    # Oxirgi 30 kun: eng ko'p sotilgan mahsulotlar va mashina turlari
    mahsulot_soni, mashina_soni = Counter(), Counter()
    for qatorlar in faol.filter(yaratilgan_vaqti__gte=now - timedelta(days=30)).values_list("mahsulotlar", flat=True):
        for q in qatorlar or []:
            mahsulot_soni[q.get("nomi") or "—"] += int(q.get("soni") or 0)
            if q.get("mashina_turi"):
                mashina_soni[q["mashina_turi"]] += int(q.get("soni") or 0)

    holat_nomi = dict(Buyurtma.HOLAT_CHOICES)
    oxirgilar = [
        {"id": b.id, "kim": b.ism or b.telegram_username or b.telefon or "—", "summa": som(b.jami_summa),
         "holat": holat_nomi.get(b.holat, b.holat), "rang": HOLAT_RANGI.get(b.holat, "#94a3b8"),
         "vaqt": timezone.localtime(b.yaratilgan_vaqti).strftime("%d.%m %H:%M")}
        for b in Buyurtma.objects.exclude(holat="qoralama").order_by("-yaratilgan_vaqti")[:QATORLAR]
    ]

    return {
        "kpi": kpi,
        "kunlar": kunlar,
        "jami_14": jami_14,
        "holatlar": holatlar,
        "oxirgilar": _toldir(oxirgilar),
        "top_mahsulotlar": _toldir(mahsulot_soni.most_common(QATORLAR)),
        "top_mashinalar": _toldir(mashina_soni.most_common(QATORLAR)),
    }
