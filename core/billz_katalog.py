"""Billz katalogi <-> saytdagi mahsulotlar.

* `yangila()` — Billz'dagi barcha tovarlarni BillzTovar jadvaliga oladi, saytdagi mahsulotlarga
  avtomatik bog'laydi (avval SKU/shtrix-kod, keyin aynan bir xil nom bo'yicha), qoldiqlarni yozadi
  va qoldig'i tugagan mahsulotni saytdan yashiradi (`sotuvda=False`).
* `bogla()` — admin qo'lda bog'laganda.
* `mahsulot_yarat()` — Billz tovaridan saytda yangi mahsulot yaratish.
* `billzda_yarat()` — admin'da qo'shilgan mahsulotni Billz'da ham yaratish.

Qoldiq qoidasi: billz_qoldiq None — Billz bilan bog'lanmagan (sotuvda deb hisoblanadi);
0 yoki kam — tugagan yoki Billz'da yo'q (saytda ko'rinmaydi).
"""
import logging
import re

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from . import billz
from .models import BillzTovar, Mahsulot, MahsulotRasmi, MahsulotVarianti
from .pricing import mashina_turlari

logger = logging.getLogger(__name__)


def _norm(matn):
    return re.sub(r"\s+", " ", (matn or "").strip().lower())


def mavjud(qoldiq):
    return qoldiq is None or qoldiq > 0


# ── Saytda ko'rinish ────────────────────────────────────────────────
def sotuvdami(m):
    """Mahsulotning kamida bitta sotiladigan birligi (asosiy yoki mashina turi) omborda bormi."""
    if mashina_turlari(m, faqat_mavjud=False):
        return bool(mashina_turlari(m))
    return mavjud(m.billz_qoldiq)


def sotuvda_yangila(m):
    holat = sotuvdami(m)
    if holat != m.sotuvda:
        Mahsulot.objects.filter(pk=m.pk).update(sotuvda=holat)
        m.sotuvda = holat
    return holat


# ── Billz'dan olish va avtomatik bog'lash ──────────────────────────
def _qoldiqlarni_yoz(shop):
    """BillzTovar qoldiqlaridan saytdagi mahsulot/variant billz_qoldiq'ini hisoblaydi (SKU bo'yicha)."""
    qoldiqlar = {}
    for t in BillzTovar.objects.filter(billzda_bor=True):
        for k in {t.sku.strip(), t.barcode.strip()} - {""}:
            qoldiqlar[k] = qoldiqlar.get(k, 0) + t.qoldiq
    for model in (Mahsulot, MahsulotVarianti):
        for obj in model.objects.all().only("id", "billz_sku", "billz_qoldiq"):
            sku = (obj.billz_sku or "").strip()
            yangi = qoldiqlar.get(sku, 0) if sku else None  # SKU bor, Billz'da yo'q -> tugagan
            if yangi != obj.billz_qoldiq:
                model.objects.filter(pk=obj.pk).update(billz_qoldiq=yangi)


def _avto_bogla(t, mahsulot_nomlari, variant_nomlari, sku_mahsulot, sku_variant):
    for k in {t.sku.strip(), t.barcode.strip()} - {""}:
        if k in sku_variant:
            t.variant, t.mahsulot = sku_variant[k], sku_variant[k].mahsulot
            return True
        if k in sku_mahsulot:
            t.mahsulot = sku_mahsulot[k]
            return True
    if not t.kalit:
        return False
    nom = _norm(t.nomi)
    m_mos = mahsulot_nomlari.get(nom, [])
    v_mos = variant_nomlari.get(nom, [])
    if len(m_mos) + len(v_mos) != 1:  # topilmadi yoki noaniq — qo'lda bog'lanadi
        return False
    if m_mos and not (m_mos[0].billz_sku or "").strip():
        t.mahsulot = m_mos[0]
        Mahsulot.objects.filter(pk=t.mahsulot.pk).update(billz_sku=t.kalit)
        return True
    if v_mos and not (v_mos[0].billz_sku or "").strip():
        t.variant, t.mahsulot = v_mos[0], v_mos[0].mahsulot
        MahsulotVarianti.objects.filter(pk=t.variant.pk).update(billz_sku=t.kalit)
        return True
    return False


def yangila():
    """Natija: {"jami", "yangi", "boglandi", "boglanmagan", "yashirildi"}"""
    if not billz.yoqilganmi():
        raise billz.BillzXato("Billz ulanmagan (BILLZ_ENABLED / BILLZ_SECRET_TOKEN)")
    shop = billz.dokon_id()
    hozir = timezone.now()

    mahsulot_nomlari, sku_mahsulot = {}, {}
    for m in Mahsulot.objects.all():
        mahsulot_nomlari.setdefault(_norm(m.nomi), []).append(m)
        if (m.billz_sku or "").strip():
            sku_mahsulot[m.billz_sku.strip()] = m
    variant_nomlari, sku_variant = {}, {}
    for v in MahsulotVarianti.objects.select_related("mahsulot", "avtomobil"):
        if v.nomi:
            variant_nomlari.setdefault(_norm(v.nomi), []).append(v)
        if (v.billz_sku or "").strip():
            sku_variant[v.billz_sku.strip()] = v

    jami = yangi = boglandi = 0
    korilgan = []
    for p in billz.tovarlar():
        jami += 1
        t, yaratildi = BillzTovar.objects.get_or_create(billz_id=p["id"], defaults={"nomi": p.get("name") or "?"})
        yangi += int(yaratildi)
        t.nomi = (p.get("name") or t.nomi)[:500]
        t.sku = (p.get("sku") or "").strip()[:200]
        t.barcode = (p.get("barcode") or "").strip()[:200]
        t.narx = billz.narx(p, shop, "retail_price")
        t.qoldiq = int(billz.qoldiq(p, shop) or 0)
        t.rasm_url = billz.rasm_url(p)[:500]
        t.billzda_bor = True
        t.yangilangan = hozir
        if not t.mahsulot_id and _avto_bogla(t, mahsulot_nomlari, variant_nomlari, sku_mahsulot, sku_variant):
            boglandi += 1
        t.save()
        korilgan.append(t.pk)
    BillzTovar.objects.exclude(pk__in=korilgan).update(billzda_bor=False, qoldiq=0)

    _qoldiqlarni_yoz(shop)
    yashirildi = 0
    for m in Mahsulot.objects.prefetch_related("variantlar__avtomobil", "avtomobillar"):
        if not sotuvda_yangila(m):
            yashirildi += 1
    boglanmagan = BillzTovar.objects.filter(billzda_bor=True, mahsulot__isnull=True).count()
    logger.info("Billz katalog: %s tovar, %s yangi, %s bog'landi, %s bog'lanmagan, %s yashirin",
                jami, yangi, boglandi, boglanmagan, yashirildi)
    return {"jami": jami, "yangi": yangi, "boglandi": boglandi, "boglanmagan": boglanmagan,
            "yashirildi": yashirildi}


# ── Qo'lda bog'lash ────────────────────────────────────────────────
@transaction.atomic
def bogla(t):
    """Admin BillzTovar'ga mahsulot/variant tanlaganda: saytdagi obyektga SKU va qoldiqni yozadi."""
    if t.variant_id:
        t.mahsulot_id = t.variant.mahsulot_id
        BillzTovar.objects.filter(pk=t.pk).update(mahsulot_id=t.mahsulot_id)
        MahsulotVarianti.objects.filter(pk=t.variant_id).update(billz_sku=t.kalit, billz_qoldiq=t.qoldiq)
    elif t.mahsulot_id:
        Mahsulot.objects.filter(pk=t.mahsulot_id).update(billz_sku=t.kalit, billz_qoldiq=t.qoldiq)
    if t.mahsulot_id:
        sotuvda_yangila(Mahsulot.objects.get(pk=t.mahsulot_id))


def mahsulot_yarat(t):
    """Billz tovaridan saytda yangi mahsulot (nom, narx, rasm, SKU, qoldiq) yaratadi va bog'laydi."""
    if t.mahsulot_id:
        return t.mahsulot
    m = Mahsulot.objects.create(nomi=t.nomi[:200], tavsifi=t.nomi, narx=t.narx or None,
                                billz_sku=t.kalit, billz_qoldiq=t.qoldiq)
    if t.rasm_url:
        try:
            r = requests.get(t.rasm_url, timeout=20)
            r.raise_for_status()
            nom = (t.rasm_url.rsplit("/", 1)[-1].split("?")[0] or "billz.jpg")[-80:]
            MahsulotRasmi.objects.create(mahsulot=m, asosiy=True, rasm=ContentFile(r.content, name=nom))
        except Exception as exc:  # noqa: BLE001 — rasmsiz ham mahsulot yaratiladi
            logger.warning("Billz rasmi yuklanmadi (%s): %s", t.rasm_url, exc)
    t.mahsulot = m
    t.save(update_fields=["mahsulot"])
    sotuvda_yangila(m)
    return m


# ── Saytdan Billz'ga ───────────────────────────────────────────────
def ean13(n):
    """Sayt mahsuloti uchun ichki shtrix-kod: 29 + 10 xonali ID + nazorat raqami."""
    asos = f"29{int(n):010d}"
    summa = sum(int(r) * (3 if i % 2 else 1) for i, r in enumerate(asos))
    return asos + str((10 - summa % 10) % 10)


_malumotnoma = {}


def _majburiy_maydonlar():
    """Billz POST /v2/product ularsiz 500 qaytaradi: tovar turi («Товар») va standart o'lchov birligi."""
    if not _malumotnoma:
        turlar = billz._sorov("GET", "/v2/product-type", params={"limit": 50}).get("product_types") or []
        tur = next((t for t in turlar if (t.get("name") or "").lower() in ("товар", "tovar", "product")),
                   turlar[0] if turlar else None)
        birliklar = billz._sorov("GET", "/v2/measurement-unit", params={"limit": 50}).get("measurement_units") or []
        birlik = next((b for b in birliklar if b.get("is_default")), birliklar[0] if birliklar else None)
        _malumotnoma.update({"product_type_id": (tur or {}).get("id", ""),
                             "measurement_unit_id": (birlik or {}).get("id", "")})
    return {k: v for k, v in _malumotnoma.items() if v}


def billzda_yarat(m):
    """Admin'da qo'shilgan, SKU'si yo'q mahsulotni Billz'da yaratadi (qoldiq 0, narx saytdagidek).
    SKU: KUDO-<id>. Natija: BillzTovar yoki None (o'chiq bo'lsa)."""
    if not billz.yoqilganmi() or not getattr(settings, "BILLZ_MAHSULOT_YARATISH", False):
        return None
    if (m.billz_sku or "").strip():
        return None
    shop = billz.dokon_id()
    sku = f"KUDO-{m.pk}"
    body = {"name": m.nomi, "sku": sku, "barcode": ean13(m.pk), "description": m.tavsifi or "",
            "measurement_type": "COUNTABLE", "is_variative": False, "is_divisible": False,
            **_majburiy_maydonlar()}
    if m.narx:
        body["shop_prices"] = [{"shop_id": shop, "retail_price": m.narx}]
        body["retail_price"] = m.narx
    env = billz._sorov("POST", "/v2/product", json=body, asinxron=True)
    billz_id = (env.get("data") or {}).get("id") or env.get("id")
    Mahsulot.objects.filter(pk=m.pk).update(billz_sku=sku, billz_qoldiq=0)
    m.billz_sku, m.billz_qoldiq = sku, 0
    t = None
    if billz_id:
        t, _ = BillzTovar.objects.update_or_create(
            billz_id=billz_id,
            defaults={"nomi": m.nomi[:500], "sku": sku, "barcode": sku, "narx": m.narx or 0, "qoldiq": 0,
                      "mahsulot": m, "billzda_bor": True, "yangilangan": timezone.now()})
    sotuvda_yangila(m)
    logger.info("Billz: mahsulot #%s Billz'da yaratildi (%s)", m.pk, sku)
    return t


# ── Fonda yangilash (katalog ochilganda) ───────────────────────────
_oxirgi = {"vaqt": None}


def kerak_bolsa_fonda(daqiqa=None):
    daqiqa = daqiqa if daqiqa is not None else int(getattr(settings, "BILLZ_KATALOG_YANGILASH_DAQIQA", 10))
    if not daqiqa or not billz.yoqilganmi():
        return
    hozir = timezone.now()
    if _oxirgi["vaqt"] and (hozir - _oxirgi["vaqt"]).total_seconds() < daqiqa * 60:
        return
    _oxirgi["vaqt"] = hozir

    def _ish(_):
        try:
            yangila()
        except Exception as exc:  # noqa: BLE001
            logger.error("Billz katalog yangilash: %s", exc)

    billz.fonda(_ish, 0, kalit="billz_katalog")
