"""Optom jadvali endi alohida boshqarilmaydi: u «Mahsulotlar»dagi «Optomda» belgisidan tuziladi.

Har bir mahsulot uchun optom qator(lar):
  * mashina turlari Billz'da alohida tovar bo'lsa (variantda o'z SKU'si bor) — har biri alohida qator;
  * aks holda bitta qator (mahsulotning o'zi).
Narx: mahsulotdagi «Optom narx», bo'lmasa Billz'dagi optom narx, u ham bo'lmasa chakana narx.
"""
import logging

from django.db import transaction
from django.utils import timezone

from core.models import BillzTovar, Mahsulot

from .models import OptomMahsulot

logger = logging.getLogger("optom")


def _billz_narxlar():
    """kalit (shtrix-kod yoki SKU) -> (optom_narx, rasm_url)"""
    natija = {}
    for t in BillzTovar.objects.filter(billzda_bor=True).only("sku", "barcode", "optom_narx", "rasm_url"):
        for k in (t.sku.strip(), t.barcode.strip()):
            if k:
                natija[k] = (t.optom_narx, t.rasm_url)
    return natija


def _birliklar(m):
    """[(variant yoki None, nomi, sku, qoldiq, chakana_narx)]"""
    variantlar = [v for v in m.variantlar.all() if (v.billz_sku or "").strip()]
    natija = [(v, f"{v.amaldagi_nomi} — {v.avtomobil.nomi}", v.billz_sku.strip(), v.billz_qoldiq, v.amaldagi_narx)
              for v in variantlar]
    if (m.billz_sku or "").strip() or not variantlar:
        mashinalar = [a.nomi for a in m.avtomobillar.all()]
        nomi = m.nomi
        if mashinalar and not variantlar:
            nomi = f"{m.nomi} — {', '.join(mashinalar[:3])}{' …' if len(mashinalar) > 3 else ''}"
        natija.insert(0, (None, nomi, (m.billz_sku or "").strip(), m.billz_qoldiq, m.narx))
    return natija


@transaction.atomic
def sinxronla(m, billz_narx=None):
    """Bitta mahsulotning optom qatorlarini yangilaydi. Qaytaradi: faol qatorlar soni."""
    billz_narx = _billz_narxlar() if billz_narx is None else billz_narx
    bor = {(o.variant_id or 0): o for o in OptomMahsulot.objects.filter(mahsulot=m)}
    kerak = set()
    faol = 0
    for v, nomi, sku, qoldiq, chakana in _birliklar(m):
        optom, rasm = billz_narx.get(sku, (0, ""))
        narx = m.optom_narx or optom or chakana or 0
        kalit = v.pk if v else 0
        kerak.add(kalit)
        o = bor.get(kalit)
        if o is None:
            if not m.optomda:
                continue
            o = OptomMahsulot(mahsulot=m, variant=v)
        o.nomi = nomi[:200]
        o.narx_dona = narx
        o.pachka_soni = m.pachka_soni or 1
        o.billz_sku = sku
        o.billz_qoldiq = qoldiq
        o.rasm_url = rasm or o.rasm_url
        o.keladi_sana = m.keladi_sana
        o.faol = bool(m.optomda and narx)
        o.billz_yangilangan = timezone.now()
        o.save()
        faol += int(o.faol)
    # endi kerak bo'lmagan qatorlar (eski arizalarda ishlatilgan bo'lishi mumkin — o'chirilmaydi)
    for kalit, o in bor.items():
        if kalit not in kerak and o.faol:
            OptomMahsulot.objects.filter(pk=o.pk).update(faol=False)
    return faol


def birlashtir():
    """Eski, mahsulotga bog'lanmagan optom qatorlarni (Billz'dan to'g'ridan-to'g'ri qo'shilganlar)
    shu SKU'li mahsulotga bog'laydi va mahsulotda «Optomda» ni yoqadi. Topilmaganlari yashiriladi."""
    sku_m, sku_v = {}, {}
    for m in Mahsulot.objects.prefetch_related("variantlar"):
        if (m.billz_sku or "").strip():
            sku_m[m.billz_sku.strip()] = m
        for v in m.variantlar.all():
            if (v.billz_sku or "").strip():
                sku_v[v.billz_sku.strip()] = v
    boglandi = 0
    for o in OptomMahsulot.objects.filter(mahsulot__isnull=True):
        sku = (o.billz_sku or "").strip()
        v = sku_v.get(sku)
        m = v.mahsulot if v else sku_m.get(sku)
        if not m:
            if o.faol:
                OptomMahsulot.objects.filter(pk=o.pk).update(faol=False)
            continue
        o.mahsulot, o.variant = m, v
        o.save(update_fields=["mahsulot", "variant"])
        ozgardi = []
        if o.faol and not m.optomda:
            m.optomda = True
            ozgardi.append("optomda")
        if o.pachka_soni > 1 and m.pachka_soni == 1:
            m.pachka_soni = o.pachka_soni
            ozgardi.append("pachka_soni")
        if o.keladi_sana and not m.keladi_sana:
            m.keladi_sana = o.keladi_sana
            ozgardi.append("keladi_sana")
        if ozgardi:
            m.save(update_fields=ozgardi)
        boglandi += 1
    return boglandi


def hammasini_sinxronla():
    birlashtir()
    billz_narx = _billz_narxlar()
    faol = 0
    qs = (Mahsulot.objects.filter(optomda=True) | Mahsulot.objects.filter(optom__isnull=False)).distinct()
    for m in qs.prefetch_related("variantlar__avtomobil", "variantlar__mahsulot", "avtomobillar"):
        faol += sinxronla(m, billz_narx)
    logger.info("Optom katalog: %s ta faol qator", faol)
    return faol
