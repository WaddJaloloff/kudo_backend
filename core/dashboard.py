"""Admin bosh sahifasi uchun statistika."""
from collections import Counter
from datetime import timedelta

from django.db.models import Count, Sum
from django.utils import timezone

from .models import (
    BotMijoz, Buyurtma, Mahsulot, MahsulotVarianti, TasdiqlovchiKod, TelegramFoydalanuvchi,
)
from .pricing import som

# Tasdiqlangan (haqiqiy) buyurtmalar: botda tasdiqlanmagan qoralama va bekor qilinganlarsiz
FAOL_HOLATLAR = ["yangi", "qabul_qilindi", "tolandi", "yolda", "yetkazildi"]
HOLAT_RANGI = {
    "yangi": "info", "qabul_qilindi": "primary", "tolandi": "success", "yolda": "warning",
    "yetkazildi": "success", "bekor_qilindi": "danger", "qoralama": "secondary",
}


def _kun_boshi(dt):
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def statistika():
    now = timezone.localtime()
    bugun = _kun_boshi(now)
    oy_boshi = bugun.replace(day=1)
    hafta_oldin = bugun - timedelta(days=6)
    oy_oldin = now - timedelta(days=30)

    faol = Buyurtma.objects.filter(holat__in=FAOL_HOLATLAR)
    oy_faol = faol.filter(yaratilgan_vaqti__gte=oy_boshi)
    oy_tushum = oy_faol.aggregate(s=Sum("jami_summa"))["s"] or 0
    oy_soni = oy_faol.count()

    holat_soni = dict(Buyurtma.objects.values_list("holat").annotate(n=Count("id")))
    holatlar = [
        {"kod": kod, "nomi": nomi, "soni": holat_soni.get(kod, 0), "rang": HOLAT_RANGI.get(kod, "secondary")}
        for kod, nomi in Buyurtma.HOLAT_CHOICES
    ]

    # Oxirgi 14 kun: kunlik buyurtmalar soni (ustunli grafik)
    kunlar = []
    sanoq = Counter(
        timezone.localtime(t).date()
        for t in faol.filter(yaratilgan_vaqti__gte=bugun - timedelta(days=13)).values_list("yaratilgan_vaqti", flat=True)
    )
    for i in range(13, -1, -1):
        kun = (bugun - timedelta(days=i)).date()
        kunlar.append({"sana": kun.strftime("%d.%m"), "soni": sanoq.get(kun, 0)})
    eng_kop = max([k["soni"] for k in kunlar] + [1])
    for k in kunlar:
        k["foiz"] = round(k["soni"] * 100 / eng_kop)

    # Oxirgi 30 kunda eng ko'p sotilgan mahsulotlar va mashina turlari (buyurtma qatorlari JSON'da)
    mahsulot_soni, mashina_soni = Counter(), Counter()
    for qatorlar in faol.filter(yaratilgan_vaqti__gte=oy_oldin).values_list("mahsulotlar", flat=True):
        for q in qatorlar or []:
            mahsulot_soni[q.get("nomi") or "—"] += int(q.get("soni") or 0)
            if q.get("mashina_turi"):
                mashina_soni[q["mashina_turi"]] += int(q.get("soni") or 0)

    # Botga o'tib, tasdiqlamay qolgan savatlar (oxirgi 30 kun)
    qoralama_30 = Buyurtma.objects.filter(holat="qoralama", yaratilgan_vaqti__gte=oy_oldin).count()
    tasdiq_30 = faol.filter(yaratilgan_vaqti__gte=oy_oldin).count()
    jami_30 = qoralama_30 + tasdiq_30

    kodlar = TasdiqlovchiKod.objects.aggregate(jami=Count("id"))["jami"] or 0
    tekshirilgan = TasdiqlovchiKod.objects.filter(ishlatilgan=True).count()

    return {
        "kartalar": [
            {"nomi": "Bugungi buyurtmalar", "qiymat": faol.filter(yaratilgan_vaqti__gte=bugun).count(),
             "ikon": "fas fa-shopping-bag", "rang": "info", "url": "core/buyurtma/"},
            {"nomi": "Kutilayotgan (yangi)", "qiymat": holat_soni.get("yangi", 0),
             "ikon": "fas fa-bell", "rang": "warning", "url": "core/buyurtma/?holat__exact=yangi"},
            {"nomi": "Shu oy buyurtmalar", "qiymat": oy_soni,
             "ikon": "fas fa-calendar-alt", "rang": "primary", "url": "core/buyurtma/"},
            {"nomi": "Shu oy tushum", "qiymat": som(oy_tushum),
             "ikon": "fas fa-coins", "rang": "success", "url": "core/buyurtma/"},
            {"nomi": "O'rtacha chek (shu oy)", "qiymat": som(oy_tushum // oy_soni) if oy_soni else "—",
             "ikon": "fas fa-receipt", "rang": "secondary", "url": None},
            {"nomi": "Oxirgi 7 kun", "qiymat": faol.filter(yaratilgan_vaqti__gte=hafta_oldin).count(),
             "ikon": "fas fa-chart-line", "rang": "info", "url": None},
            {"nomi": "BuyurtmaBot foydalanuvchilari", "qiymat": BotMijoz.objects.filter(faol=True).count(),
             "ikon": "fab fa-telegram-plane", "rang": "primary", "url": "core/botmijoz/"},
            {"nomi": "HimoyaBot foydalanuvchilari", "qiymat": TelegramFoydalanuvchi.objects.count(),
             "ikon": "fas fa-shield-alt", "rang": "secondary", "url": "core/telegramfoydalanuvchi/"},
            {"nomi": "Tekshirilgan etiketkalar", "qiymat": f"{tekshirilgan} / {kodlar}",
             "ikon": "fas fa-check-double", "rang": "success", "url": "core/tasdiqlovchiset/"},
            {"nomi": "Mahsulotlar", "qiymat": Mahsulot.objects.count(),
             "ikon": "fas fa-box", "rang": "primary", "url": "core/mahsulot/"},
            {"nomi": "Narxi kiritilmagan mahsulotlar", "qiymat": Mahsulot.objects.filter(narx__isnull=True).count(),
             "ikon": "fas fa-exclamation-triangle", "rang": "danger", "url": "core/mahsulot/?narx__isnull=True"},
            {"nomi": "Boshqa mashina turlari", "qiymat": MahsulotVarianti.objects.count(),
             "ikon": "fas fa-car", "rang": "info", "url": None},
        ],
        "holatlar": holatlar,
        "kunlar": kunlar,
        "top_mahsulotlar": mahsulot_soni.most_common(5),
        "top_mashinalar": mashina_soni.most_common(5),
        "konversiya": round(tasdiq_30 * 100 / jami_30) if jami_30 else None,
        "qoralama_30": qoralama_30,
        "tasdiq_30": tasdiq_30,
    }
