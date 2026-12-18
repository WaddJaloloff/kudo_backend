"""Optom jadvalini Billz'dan yangilash: narx, qoldiq, rasm.

Billz tovari optom mahsulotga SKU (artikul yoki shtrix-kod) orqali bog'lanadi:
  * optom mahsulotning o'z `billz_sku` si, bo'lmasa saytdagi mahsulotning `billz_sku` si;
  * jadvalda yo'q Billz tovari `yangilarini_qosh=True` bo'lsa yangi qator sifatida qo'shiladi.

Narx 1 dona uchun: Billz'dagi optom narx (wholesale_price), kiritilmagan bo'lsa — chakana narx.
"""
import logging

from django.conf import settings
from django.utils import timezone

from core import billz

from .models import OptomMahsulot

logger = logging.getLogger("optom")


def _sku(p):
    """Shtrix-kod birinchi: Billz'da artikul (sku) takrorlanishi mumkin, shtrix-kod esa yagona."""
    return [(p.get(k) or "").strip() for k in ("barcode", "sku") if (p.get(k) or "").strip()]


def yangila(yangilarini_qosh=True):
    """Natija: {"yangilandi", "qoshildi", "topilmadi", "billz_tovar"}"""
    if not billz.yoqilganmi():
        raise billz.BillzXato("Billz ulanmagan (BILLZ_ENABLED / BILLZ_SECRET_TOKEN)")
    shop = billz.dokon_id()

    mavjud = {}
    for m in OptomMahsulot.objects.select_related("mahsulot"):
        sku = m.amaldagi_sku()
        if sku:
            mavjud.setdefault(sku, []).append(m)

    istisno = tuple(x.strip() for x in getattr(settings, "BILLZ_MOSLASH_ISTISNO", "").split(",") if x.strip())
    hozir = timezone.now()
    yangilandi, qoshildi, korilgan, jami, chakana = 0, 0, set(), 0, 0
    for p in billz.tovarlar():
        jami += 1
        skular = _sku(p)
        if not skular or (istisno and (p.get("sku") or "").startswith(istisno)):
            continue
        narx, turi = billz.optom_narx(p, shop)
        if turi == "chakana":
            chakana += 1
        qoldiq = int(billz.qoldiq(p, shop) or 0)
        rasm = billz.rasm_url(p)
        topildi = False
        for sku in skular:
            if topildi:
                break
            for m in mavjud.get(sku, []):
                if m.pk in korilgan:
                    continue
                topildi = True
                korilgan.add(m.pk)
                if narx:
                    m.narx_dona = narx
                m.billz_qoldiq = qoldiq
                m.rasm_url = rasm or m.rasm_url
                m.billz_yangilangan = hozir
                m.save(update_fields=["narx_dona", "billz_qoldiq", "rasm_url", "billz_yangilangan"])
                yangilandi += 1
        if not topildi and yangilarini_qosh and narx:
            nomi = (p.get("name") or skular[0])[:200]
            OptomMahsulot.objects.create(
                nomi=nomi, narx_dona=narx, billz_sku=skular[0], rasm_url=rasm, billz_qoldiq=qoldiq,
                billz_yangilangan=hozir, faol=True,
            )
            qoshildi += 1
    topilmadi = OptomMahsulot.objects.exclude(pk__in=korilgan).exclude(billz_yangilangan=hozir).count()
    logger.info("Billz optom: %s tovar, %s yangilandi, %s qo'shildi", jami, yangilandi, qoshildi)
    return {"billz_tovar": jami, "yangilandi": yangilandi, "qoshildi": qoshildi, "topilmadi": topilmadi,
            "chakana": chakana}


_oxirgi = {"vaqt": None}


def kerak_bolsa_fonda(daqiqa=None):
    """Katalog ochilganda chaqiriladi: oxirgi yangilashdan beri `daqiqa` o'tgan bo'lsa fonda yangilaydi."""
    daqiqa = daqiqa if daqiqa is not None else int(getattr(settings, "OPTOM_BILLZ_YANGILASH_DAQIQA", 15))
    if not daqiqa or not billz.yoqilganmi():
        return
    hozir = timezone.now()
    if _oxirgi["vaqt"] and (hozir - _oxirgi["vaqt"]).total_seconds() < daqiqa * 60:
        return
    _oxirgi["vaqt"] = hozir

    def _ish(_):
        try:
            yangila(yangilarini_qosh=False)
        except Exception as exc:  # noqa: BLE001
            logger.error("Billz optom yangilash: %s", exc)

    billz.fonda(_ish, 0, kalit="optom_narx")
