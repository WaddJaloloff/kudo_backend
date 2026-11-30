"""Billz integratsiyasi — buyurtma to'langanda hodimlar qo'lda qiladigan ishlarni avtomatlashtirish:
sotuvni qayd etish, to'lovni qayd etish, ombor qoldig'ini kamaytirish, fiskal chek.

BILLZ_ENABLED=True va BILLZ_SECRET_TOKEN bo'lmaguncha hech narsa yuborilmaydi.
ESLATMA: Billz API kaliti va hujjati olingach, `_sotuv_payload` va endpoint yo'llari
Billz bergan hujjat bo'yicha tekshirilib, aniqlashtirilishi kerak.
"""
import logging
import threading

import requests
from django.conf import settings

logger = logging.getLogger(__name__)


def yoqilganmi():
    return bool(getattr(settings, "BILLZ_ENABLED", False) and getattr(settings, "BILLZ_SECRET_TOKEN", ""))


def _base():
    return getattr(settings, "BILLZ_API_URL", "https://api-admin.billz.ai").rstrip("/")


def _access_token():
    resp = requests.post(f"{_base()}/v1/auth/login",
                         json={"secret_token": settings.BILLZ_SECRET_TOKEN}, timeout=15)
    resp.raise_for_status()
    return resp.json()["data"]["access_token"]


def _sotuv_payload(b):
    # TODO(Billz hujjati): mahsulotlarni Billz SKU/ID bilan moslash, do'kon (shop_id) va kassa ID.
    return {
        "shop_id": getattr(settings, "BILLZ_SHOP_ID", ""),
        "external_id": f"kudo-{b.id}",
        "customer_phone": b.telefon,
        "items": [{"name": q["nomi"], "quantity": q["soni"], "price": q.get("narx") or 0}
                  for q in b.mahsulotlar],
        "payments": [{"type": "payme", "amount": b.jami_summa}],
        "send_fiscal_receipt": True,
    }


def _yubor(buyurtma_id):
    from .models import Buyurtma

    b = Buyurtma.objects.get(pk=buyurtma_id)
    if b.billz_yuborildi:
        return
    try:
        token = _access_token()
        resp = requests.post(f"{_base()}/v2/orders", json=_sotuv_payload(b),
                             headers={"Authorization": f"Bearer {token}"}, timeout=20)
        resp.raise_for_status()
        Buyurtma.objects.filter(pk=b.pk).update(billz_yuborildi=True)
        logger.info("Billz: buyurtma #%s yuborildi", b.id)
    except Exception as exc:  # Billz xatosi buyurtmani to'xtatmasligi kerak
        logger.error("Billz: buyurtma #%s yuborilmadi: %s", b.id, exc)


def sotuvni_yubor(buyurtma_id):
    if not yoqilganmi():
        logger.info("Billz o'chiq — buyurtma #%s yuborilmadi", buyurtma_id)
        return
    threading.Thread(target=_yubor, args=(buyurtma_id,), daemon=True).start()
