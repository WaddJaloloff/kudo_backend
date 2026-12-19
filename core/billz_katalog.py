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

from . import billz, billz_moslash
from .models import Avtomobil, BillzTovar, Mahsulot, MahsulotRasmi, MahsulotVarianti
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
def _qoldiqlarni_yoz():
    """BillzTovar qoldiqlaridan saytdagi mahsulot/variant billz_qoldiq'ini hisoblaydi.
    billz_sku avval shtrix-kod (noyob), keyin SKU sifatida qidiriladi."""
    barcode, sku_boyicha = {}, {}
    for t in BillzTovar.objects.filter(billzda_bor=True):
        if t.barcode.strip():
            barcode[t.barcode.strip()] = barcode.get(t.barcode.strip(), 0) + t.qoldiq
        if t.sku.strip():
            sku_boyicha[t.sku.strip()] = sku_boyicha.get(t.sku.strip(), 0) + t.qoldiq
    for model in (Mahsulot, MahsulotVarianti):
        for obj in model.objects.all().only("id", "billz_sku", "billz_qoldiq"):
            k = (obj.billz_sku or "").strip()
            if not k:
                yangi = None
            else:  # SKU bor, Billz'da yo'q -> tugagan (0)
                yangi = barcode[k] if k in barcode else sku_boyicha.get(k, 0)
            if yangi != obj.billz_qoldiq:
                model.objects.filter(pk=obj.pk).update(billz_qoldiq=yangi)


class _Kontekst:
    """Avtomatik bog'lash uchun saytdagi mahsulotlar holati (bir marta o'qiladi)."""

    def __init__(self):
        self.mahsulotlar = {}        # nomi -> Mahsulot
        self.mashinalar = {}         # mahsulot nomi -> {mashina nomlari}
        self.sku_mahsulot = {}       # billz_sku -> Mahsulot
        self.sku_variant = {}        # billz_sku -> MahsulotVarianti
        self.band = {}               # (mahsulot_id, mashina) -> billz_sku
        self.avtomobil = {a.nomi: a for a in Avtomobil.objects.all()}
        for m in Mahsulot.objects.prefetch_related("avtomobillar", "variantlar__avtomobil"):
            if m.billzdan:  # Billz tovaridan avtomatik yaratilgan — nom bo'yicha moslashda ishtirok etmaydi
                if (m.billz_sku or "").strip():
                    self.sku_mahsulot[m.billz_sku.strip()] = m
                continue
            self.mahsulotlar.setdefault(m.nomi, m)
            mash = {a.nomi for a in m.avtomobillar.all()}
            for v in m.variantlar.all():
                mash.add(v.avtomobil.nomi)
                if (v.billz_sku or "").strip():
                    self.sku_variant[v.billz_sku.strip()] = v
                    self.band[(m.id, v.avtomobil.nomi)] = v.billz_sku.strip()
            self.mashinalar.setdefault(m.nomi, set()).update(mash)
            if (m.billz_sku or "").strip():
                self.sku_mahsulot[m.billz_sku.strip()] = m


def _istisno():
    return [x.strip() for x in getattr(settings, "BILLZ_MOSLASH_ISTISNO", "").split(",") if x.strip()]


def _avto_bogla(t, ctx):
    """True — bog'landi. t saqlangan bo'lishi kerak (avtomobillar M2M uchun)."""
    kalitlar = {t.sku.strip(), t.barcode.strip()} - {""}
    if any(t.sku.startswith(x) for x in _istisno()):
        return False
    # 1) saytda shu SKU/shtrix-kod allaqachon yozilgan
    for k in kalitlar:
        if k in ctx.sku_variant:
            v = ctx.sku_variant[k]
            t.mahsulot_id = v.mahsulot_id
            t.save(update_fields=["mahsulot"])
            t.avtomobillar.add(v.avtomobil)
            return True
        if k in ctx.sku_mahsulot:
            t.mahsulot = ctx.sku_mahsulot[k]
            t.save(update_fields=["mahsulot"])
            return True
    if not t.kalit:
        return False
    # 2) nomdan: mahsulot turi + mashina(lar)
    nomi, mashinalar, izoh = billz_moslash.mosla(t.nomi, ctx.mashinalar)
    if not nomi:
        # aynan bir xil nomli, hali bog'lanmagan mahsulot (butun mahsulot sifatida)
        mos = [m for n, m in ctx.mahsulotlar.items() if _norm(n) == _norm(t.nomi)]
        if len(mos) == 1 and not (mos[0].billz_sku or "").strip() and (mos[0].id, "") not in ctx.band:
            ctx.band[(mos[0].id, "")] = t.kalit
            t.mahsulot, t.izoh = mos[0], ""
            t.save(update_fields=["mahsulot", "izoh"])
            bogla(t, qoldiq_yoz=False)
            return True
        t.izoh = izoh[:300]
        t.save(update_fields=["izoh"])
        return False
    m = ctx.mahsulotlar[nomi]
    bosh = [x for x in mashinalar if (m.id, x) not in ctx.band]
    if not bosh:
        t.izoh = f"«{nomi}» ({', '.join(mashinalar)}) boshqa Billz tovariga bog'langan"[:300]
        t.save(update_fields=["izoh"])
        return False
    for x in bosh:
        ctx.band[(m.id, x)] = t.kalit
    t.mahsulot = m
    t.izoh = izoh[:300]
    t.save(update_fields=["mahsulot", "izoh"])
    t.avtomobillar.set([ctx.avtomobil[x] for x in bosh if x in ctx.avtomobil])
    bogla(t, qoldiq_yoz=False)
    return True


def yangila():
    """Natija: {"jami", "yangi", "boglandi", "boglanmagan", "yashirildi"}"""
    if not billz.yoqilganmi():
        raise billz.BillzXato("Billz ulanmagan (BILLZ_ENABLED / BILLZ_SECRET_TOKEN)")
    shop = billz.dokon_id()
    hozir = timezone.now()

    tovarlar = []
    jami = yangi = 0
    for p in billz.tovarlar():
        jami += 1
        t, yaratildi = BillzTovar.objects.get_or_create(billz_id=p["id"], defaults={"nomi": p.get("name") or "?"})
        yangi += int(yaratildi)
        t.nomi = (p.get("name") or t.nomi)[:500]
        t.sku = (p.get("sku") or "").strip()[:200]
        t.barcode = (p.get("barcode") or "").strip()[:200]
        t.narx = billz.narx(p, shop, "retail_price")
        optom, turi = billz.optom_narx(p, shop)
        t.optom_narx = optom if turi == "optom" else 0
        t.qoldiq = int(billz.qoldiq(p, shop) or 0)
        t.rasm_url = billz.rasm_url(p)[:500]
        t.billzda_bor = True
        t.yangilangan = hozir
        t.save()
        tovarlar.append(t)
    BillzTovar.objects.exclude(pk__in=[t.pk for t in tovarlar]).update(billzda_bor=False, qoldiq=0)

    # Bog'lanmaganlarni avtomatik bog'lash: qoldig'i borlari birinchi (bir mashinaga ikki tovar to'g'ri kelsa)
    ctx = _Kontekst()
    boglandi = 0
    for t in sorted((t for t in tovarlar if not t.mahsulot_id), key=lambda t: -t.qoldiq):
        if _avto_bogla(t, ctx):
            boglandi += 1

    boglanmagan = BillzTovar.objects.filter(billzda_bor=True, mahsulot__isnull=True).count()
    # Hech bir mahsulotga to'g'ri kelmagan Billz tovarlari ham «Mahsulotlar»da bo'lsin (saytda va optomda o'chiq)
    qoshildi = 0
    for t in BillzTovar.objects.filter(billzda_bor=True, mahsulot__isnull=True):
        if not t.kalit or any(t.sku.startswith(x) for x in _istisno()):
            continue
        mahsulot_yarat(t, avto=True)
        qoshildi += 1

    _qoldiqlarni_yoz()
    yashirildi = 0
    for m in Mahsulot.objects.prefetch_related("variantlar__avtomobil", "avtomobillar"):
        if not sotuvda_yangila(m):
            yashirildi += 1
    logger.info("Billz katalog: %s tovar, %s yangi, %s bog'landi, %s bog'lanmagan, %s yashirin",
                jami, yangi, boglandi, boglanmagan, yashirildi)
    try:
        from optom import katalog as optom_katalog
        optom_katalog.hammasini_sinxronla()
    except Exception as exc:  # noqa: BLE001
        logger.error("Optom katalogini yangilab bo'lmadi: %s", exc)
    return {"jami": jami, "yangi": yangi, "boglandi": boglandi, "boglanmagan": boglanmagan,
            "yashirildi": yashirildi, "qoshildi": qoshildi}


# ── Qo'lda bog'lash ────────────────────────────────────────────────
@transaction.atomic
def bogla(t, qoldiq_yoz=True):
    """BillzTovar'ning mahsulot / mashina turlari tanlovini saytga yozadi:
    mashina turlari tanlangan bo'lsa — har biri uchun variant (bo'lmasa yaratiladi) ga, aks holda
    mahsulotning o'ziga shu tovarning shtrix-kodi yoziladi. Avvalgi bog'lanishlar tozalanadi."""
    kalit = t.kalit
    mashinalar = list(t.avtomobillar.all()) if t.mahsulot_id else []
    yangi_variantlar = []
    if t.mahsulot_id and mashinalar:
        for a in mashinalar:
            v, _ = MahsulotVarianti.objects.get_or_create(mahsulot_id=t.mahsulot_id, avtomobil=a)
            yangi_variantlar.append(v.pk)
    # eski bog'lanishlarni tozalash (shu tovarning kaliti yozilgan, endi tanlanmagan joylar)
    eski = set()
    for v in MahsulotVarianti.objects.filter(billz_sku=kalit).exclude(pk__in=yangi_variantlar):
        eski.add(v.mahsulot_id)
        MahsulotVarianti.objects.filter(pk=v.pk).update(billz_sku="", billz_qoldiq=None)
    asosiy_qs = Mahsulot.objects.filter(billz_sku=kalit)
    if t.mahsulot_id and not mashinalar:
        asosiy_qs = asosiy_qs.exclude(pk=t.mahsulot_id)
    for m_id in asosiy_qs.values_list("pk", flat=True):
        eski.add(m_id)
    asosiy_qs.update(billz_sku="", billz_qoldiq=None)

    if yangi_variantlar:
        MahsulotVarianti.objects.filter(pk__in=yangi_variantlar).update(billz_sku=kalit, billz_qoldiq=t.qoldiq)
    elif t.mahsulot_id:
        Mahsulot.objects.filter(pk=t.mahsulot_id).update(billz_sku=kalit, billz_qoldiq=t.qoldiq)
    if qoldiq_yoz:
        for m_id in eski | ({t.mahsulot_id} if t.mahsulot_id else set()):
            m = Mahsulot.objects.prefetch_related("variantlar__avtomobil", "avtomobillar").get(pk=m_id)
            sotuvda_yangila(m)


def billz_rasmini_yukla(m, url):
    """Billz rasmini mahsulotning asosiy rasmi sifatida saqlaydi (rasmi bo'lmasa)."""
    if not url or m.rasmlar.exists():
        return False
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        nom = (url.rsplit("/", 1)[-1].split("?")[0] or "billz.jpg")[-80:]
        MahsulotRasmi.objects.create(mahsulot=m, asosiy=True, rasm=ContentFile(r.content, name=nom))
        return True
    except Exception as exc:  # noqa: BLE001 — rasmsiz ham ishlaydi
        logger.warning("Billz rasmi yuklanmadi (%s): %s", url, exc)
        return False


def mahsulot_yarat(t, avto=False):
    """Billz tovaridan yangi mahsulot (nom, narx, SKU, qoldiq) yaratadi va bog'laydi.
    avto=True — Billz katalogidan avtomatik: saytda ham, optomda ham o'chiq; rasm saytga chiqarilganda yuklanadi."""
    if t.mahsulot_id:
        return t.mahsulot
    m = Mahsulot.objects.create(nomi=t.nomi[:200], tavsifi=t.nomi, narx=t.narx or None,
                                billz_sku=t.kalit, billz_qoldiq=t.qoldiq, saytda=not avto, billzdan=avto)
    if not avto:
        billz_rasmini_yukla(m, t.rasm_url)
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
    shtrix = body["barcode"]
    Mahsulot.objects.filter(pk=m.pk).update(billz_sku=shtrix, billz_qoldiq=0)
    m.billz_sku, m.billz_qoldiq = shtrix, 0
    t = None
    if billz_id:
        t, _ = BillzTovar.objects.update_or_create(
            billz_id=billz_id,
            defaults={"nomi": m.nomi[:500], "sku": sku, "barcode": shtrix, "narx": m.narx or 0, "qoldiq": 0,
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
