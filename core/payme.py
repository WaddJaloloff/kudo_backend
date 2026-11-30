"""Payme Merchant API (JSON-RPC) — to'lovni avtomatik tasdiqlash.

PAYME_MERCHANT_ID va PAYME_KEY .env da bo'lmasa, to'lov o'chiq turadi.
Payme kabinetida endpoint: https://<domen>/api/payme/
Hisob (account) maydoni: order_id
"""
import base64
import binascii
import json
import time

from django.conf import settings
from django.db import transaction as db_tx
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import Buyurtma, PaymeTranzaksiya

TIMEOUT_MS = 12 * 60 * 60 * 1000


def yoqilganmi():
    return bool(getattr(settings, "PAYME_MERCHANT_ID", "") and getattr(settings, "PAYME_KEY", ""))


def tolov_havolasi(buyurtma):
    """Payme checkout havolasi (summa tiyinda)."""
    if not yoqilganmi() or not buyurtma.jami_summa:
        return None
    base = "https://test.paycom.uz" if getattr(settings, "PAYME_TEST", True) else "https://checkout.paycom.uz"
    params = f"m={settings.PAYME_MERCHANT_ID};ac.order_id={buyurtma.id};a={buyurtma.jami_summa * 100}"
    return f"{base}/{base64.b64encode(params.encode()).decode()}"


def _now():
    return int(time.time() * 1000)


class PaymeXato(Exception):
    def __init__(self, code, message, data=None):
        self.code, self.message, self.data = code, message, data


def _msg(uz, ru, en):
    return {"uz": uz, "ru": ru, "en": en}


BUYURTMA_TOPILMADI = (-31050, _msg("Buyurtma topilmadi", "Заказ не найден", "Order not found"))
NOTOGRI_SUMMA = (-31001, _msg("Noto'g'ri summa", "Неверная сумма", "Invalid amount"))
TRANZAKSIYA_TOPILMADI = (-31003, _msg("Tranzaksiya topilmadi", "Транзакция не найдена", "Transaction not found"))
BAJARIB_BOLMAYDI = (-31008, _msg("Amalni bajarib bo'lmaydi", "Невозможно выполнить операцию", "Unable to perform operation"))
BAND = (-31052, _msg("Buyurtma uchun boshqa to'lov kutilmoqda", "Заказ ожидает другой оплаты", "Order is busy"))


def _buyurtma(params):
    try:
        order_id = int((params.get("account") or {}).get("order_id"))
        b = Buyurtma.objects.select_for_update().get(pk=order_id)
    except (TypeError, ValueError, Buyurtma.DoesNotExist):
        raise PaymeXato(*BUYURTMA_TOPILMADI, data="order_id")
    if b.holat in ("qoralama", "bekor_qilindi") or b.tolov_holati == "tolandi":
        raise PaymeXato(*BUYURTMA_TOPILMADI, data="order_id")
    if int(params.get("amount", 0)) != b.jami_summa * 100:
        raise PaymeXato(*NOTOGRI_SUMMA)
    return b


def _tx(params):
    try:
        return PaymeTranzaksiya.objects.select_for_update().get(payme_id=params.get("id"))
    except PaymeTranzaksiya.DoesNotExist:
        raise PaymeXato(*TRANZAKSIYA_TOPILMADI)


def _javob(tx):
    return {
        "create_time": tx.yaratilgan_vaqti,
        "perform_time": tx.bajarilgan_vaqti,
        "cancel_time": tx.bekor_vaqti,
        "transaction": str(tx.id),
        "state": tx.holat,
        "reason": tx.sabab,
    }


def check_perform(params):
    _buyurtma(params)
    return {"allow": True}


def create(params):
    try:
        tx = PaymeTranzaksiya.objects.select_for_update().get(payme_id=params.get("id"))
    except PaymeTranzaksiya.DoesNotExist:
        tx = None
    if tx:
        if tx.holat != PaymeTranzaksiya.HOLAT_YARATILDI:
            raise PaymeXato(*BAJARIB_BOLMAYDI)
        if _now() - tx.payme_vaqti > TIMEOUT_MS:
            tx.holat, tx.sabab, tx.bekor_vaqti = PaymeTranzaksiya.HOLAT_BEKOR, 4, _now()
            tx.save()
            raise PaymeXato(*BAJARIB_BOLMAYDI)
        return {"create_time": tx.yaratilgan_vaqti, "transaction": str(tx.id), "state": tx.holat}

    b = _buyurtma(params)
    if b.payme_tranzaksiyalar.filter(holat=PaymeTranzaksiya.HOLAT_YARATILDI).exists():
        raise PaymeXato(*BAND)
    tx = PaymeTranzaksiya.objects.create(
        payme_id=params["id"], buyurtma=b, summa=int(params["amount"]),
        payme_vaqti=int(params.get("time", 0)), yaratilgan_vaqti=_now(),
    )
    return {"create_time": tx.yaratilgan_vaqti, "transaction": str(tx.id), "state": tx.holat}


def perform(params):
    tx = _tx(params)
    if tx.holat == PaymeTranzaksiya.HOLAT_BAJARILDI:
        return {"transaction": str(tx.id), "perform_time": tx.bajarilgan_vaqti, "state": tx.holat}
    if tx.holat != PaymeTranzaksiya.HOLAT_YARATILDI:
        raise PaymeXato(*BAJARIB_BOLMAYDI)
    if _now() - tx.payme_vaqti > TIMEOUT_MS:
        tx.holat, tx.sabab, tx.bekor_vaqti = PaymeTranzaksiya.HOLAT_BEKOR, 4, _now()
        tx.save()
        raise PaymeXato(*BAJARIB_BOLMAYDI)
    tx.holat, tx.bajarilgan_vaqti = PaymeTranzaksiya.HOLAT_BAJARILDI, _now()
    tx.save()
    b = tx.buyurtma
    b.tolov_holati = "tolandi"
    b.holat = "tolandi"
    b.save()  # signal: mijozga xabar + Billz
    return {"transaction": str(tx.id), "perform_time": tx.bajarilgan_vaqti, "state": tx.holat}


def cancel(params):
    tx = _tx(params)
    if tx.holat in (PaymeTranzaksiya.HOLAT_BEKOR, PaymeTranzaksiya.HOLAT_BEKOR_BAJARILGANDAN_KEYIN):
        return {"transaction": str(tx.id), "cancel_time": tx.bekor_vaqti, "state": tx.holat}
    tx.holat = (PaymeTranzaksiya.HOLAT_BEKOR_BAJARILGANDAN_KEYIN
                if tx.holat == PaymeTranzaksiya.HOLAT_BAJARILDI else PaymeTranzaksiya.HOLAT_BEKOR)
    tx.sabab, tx.bekor_vaqti = params.get("reason"), _now()
    tx.save()
    if tx.holat == PaymeTranzaksiya.HOLAT_BEKOR_BAJARILGANDAN_KEYIN:
        b = tx.buyurtma
        b.tolov_holati = "bekor_qilindi"
        b.save()
    return {"transaction": str(tx.id), "cancel_time": tx.bekor_vaqti, "state": tx.holat}


def check(params):
    return _javob(_tx(params))


def statement(params):
    qs = PaymeTranzaksiya.objects.filter(
        payme_vaqti__gte=int(params.get("from", 0)), payme_vaqti__lte=int(params.get("to", 0))
    ).order_by("payme_vaqti")
    return {"transactions": [
        {"id": t.payme_id, "time": t.payme_vaqti, "amount": t.summa,
         "account": {"order_id": str(t.buyurtma_id)}, **_javob(t)}
        for t in qs
    ]}


METODLAR = {
    "CheckPerformTransaction": check_perform,
    "CreateTransaction": create,
    "PerformTransaction": perform,
    "CancelTransaction": cancel,
    "CheckTransaction": check,
    "GetStatement": statement,
}


def _auth_ok(request):
    header = request.META.get("HTTP_AUTHORIZATION", "")
    if not header.startswith("Basic "):
        return False
    try:
        login, _, key = base64.b64decode(header[6:]).decode().partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return False
    return login == "Paycom" and key == getattr(settings, "PAYME_KEY", "") and bool(key)


@csrf_exempt
def payme_endpoint(request):
    req_id = None
    try:
        body = json.loads(request.body or b"{}")
        req_id = body.get("id")
        if request.method != "POST" or not yoqilganmi():
            raise PaymeXato(-32300, _msg("Faqat POST", "Только POST", "POST only"))
        if not _auth_ok(request):
            raise PaymeXato(-32504, _msg("Ruxsat yo'q", "Недостаточно привилегий", "Insufficient privileges"))
        fn = METODLAR.get(body.get("method"))
        if not fn:
            raise PaymeXato(-32601, _msg("Metod topilmadi", "Метод не найден", "Method not found"))
        with db_tx.atomic():
            result = fn(body.get("params") or {})
        return JsonResponse({"result": result, "id": req_id})
    except PaymeXato as e:
        err = {"code": e.code, "message": e.message}
        if e.data:
            err["data"] = e.data
        return JsonResponse({"error": err, "id": req_id})
    except (ValueError, KeyError):
        return JsonResponse({"error": {"code": -32700, "message": _msg("JSON xato", "Ошибка JSON", "Parse error")}, "id": req_id})
