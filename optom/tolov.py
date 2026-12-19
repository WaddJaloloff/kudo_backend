"""Optom arizalar uchun to'lov: Payme Merchant API (JSON-RPC) va Uzum Bank Merchant API (webhook).

Kalitlar .env da bo'lmaguncha tegishli to'lov usuli o'chiq (tugma ko'rinmaydi).

Payme kabinetida (alohida kassa tavsiya etiladi):
    endpoint:  https://<domen>/api/optom/payme/
    account:   ariza_id   (OPTOM_PAYME_ACCOUNT bilan o'zgartirsa bo'ladi)
Uzum Bank kabinetida:
    webhook:   https://<domen>/api/optom/uzum/   (+ check / create / confirm / reverse / status)
    parametr:  ariza_id   (OPTOM_UZUM_ACCOUNT)
Ikkalasida ham summa tiyinda va arizaning `jami` × 100 ga teng bo'lishi shart; faqat
«Tasdiqlandi — to'lov kutilmoqda» holatidagi arizaga to'lov qabul qilinadi.
"""
import base64
import binascii
import hmac
import json
import time

from django.conf import settings
from django.db import transaction as db_tx
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from . import xizmat
from .models import OptomAriza, OptomTolov

TIMEOUT_MS = 12 * 60 * 60 * 1000
UZUM_TIMEOUT_MS = 30 * 60 * 1000


def _s(nom, default=""):
    return getattr(settings, nom, default)


def _now():
    return int(time.time() * 1000)


# ── Havolalar ───────────────────────────────────────────────────────
def payme_yoqilgan():
    return bool(_s("OPTOM_PAYME_MERCHANT_ID") and _s("OPTOM_PAYME_KEY"))


def uzum_yoqilgan():
    return bool(_s("OPTOM_UZUM_SERVICE_ID") and _s("OPTOM_UZUM_LOGIN") and _s("OPTOM_UZUM_PASSWORD"))


def payme_havola(a):
    if not payme_yoqilgan() or not a.jami:
        return None
    base = "https://test.paycom.uz" if _s("OPTOM_PAYME_TEST", True) else "https://checkout.paycom.uz"
    acc = _s("OPTOM_PAYME_ACCOUNT", "ariza_id")
    params = f"m={_s('OPTOM_PAYME_MERCHANT_ID')};ac.{acc}={a.id};a={a.jami * 100}"
    return f"{base}/{base64.b64encode(params.encode()).decode()}"


def uzum_havola(a):
    """Uzum to'lov sahifasi havolasi shabloni Uzum bilan shartnomadan keyin beriladi:
    OPTOM_UZUM_TOLOV_URL="https://...?serviceId=123&ariza_id={ariza_id}&amount={tiyin}" ."""
    shablon = _s("OPTOM_UZUM_TOLOV_URL")
    if not uzum_yoqilgan() or not shablon or not a.jami:
        return None
    return shablon.format(ariza_id=a.id, summa=a.jami, tiyin=a.jami * 100)


def havolalar(a):
    return {"payme": payme_havola(a), "uzum": uzum_havola(a), "uzum_ilova": uzum_yoqilgan(),
            "summa": a.jami}


def _tolanadigan(ariza_id, tiyin):
    """To'lov uchun arizani qulflab oladi. (ariza, xato_kodi) qaytaradi."""
    try:
        a = OptomAriza.objects.select_for_update().select_related("mijoz").get(pk=int(ariza_id))
    except (TypeError, ValueError, OptomAriza.DoesNotExist):
        return None, "topilmadi"
    if a.holat != OptomAriza.TASDIQLANDI:
        return None, "topilmadi"
    if int(tiyin) != a.jami * 100:
        return None, "summa"
    return a, None


# ═════════════════════════════ PAYME ═════════════════════════════════
class PaymeXato(Exception):
    def __init__(self, code, message, data=None):
        self.code, self.message, self.data = code, message, data


def _m(uz, ru, en):
    return {"uz": uz, "ru": ru, "en": en}


P_TOPILMADI = (-31050, _m("Ariza topilmadi yoki to'lovga tayyor emas", "Заявка не найдена", "Order not found"))
P_SUMMA = (-31001, _m("Noto'g'ri summa", "Неверная сумма", "Invalid amount"))
P_TX_YOQ = (-31003, _m("Tranzaksiya topilmadi", "Транзакция не найдена", "Transaction not found"))
P_MUMKIN_EMAS = (-31008, _m("Amalni bajarib bo'lmaydi", "Невозможно выполнить операцию", "Unable to perform"))
P_BAND = (-31052, _m("Ariza uchun boshqa to'lov kutilmoqda", "Заявка ожидает другой оплаты", "Order is busy"))


def _p_ariza(params):
    acc = (params.get("account") or {}).get(_s("OPTOM_PAYME_ACCOUNT", "ariza_id"))
    a, xato = _tolanadigan(acc, params.get("amount", 0))
    if xato == "summa":
        raise PaymeXato(*P_SUMMA)
    if not a:
        raise PaymeXato(*P_TOPILMADI, data=_s("OPTOM_PAYME_ACCOUNT", "ariza_id"))
    return a


def _p_tx(params):
    try:
        return OptomTolov.objects.select_for_update().get(tizim="payme", tashqi_id=params.get("id"))
    except OptomTolov.DoesNotExist:
        raise PaymeXato(*P_TX_YOQ)


def _p_javob(tx):
    return {"create_time": tx.yaratilgan_vaqti, "perform_time": tx.bajarilgan_vaqti,
            "cancel_time": tx.bekor_vaqti, "transaction": str(tx.id), "state": tx.holat, "reason": tx.sabab}


def _p_eskirdi(tx):
    if _now() - tx.tashqi_vaqt > TIMEOUT_MS:
        tx.holat, tx.sabab, tx.bekor_vaqti = OptomTolov.BEKOR, 4, _now()
        tx.save()
        raise PaymeXato(*P_MUMKIN_EMAS)


def p_check_perform(params):
    _p_ariza(params)
    return {"allow": True}


def p_create(params):
    tx = OptomTolov.objects.select_for_update().filter(tizim="payme", tashqi_id=params.get("id")).first()
    if tx:
        if tx.holat != OptomTolov.YARATILDI:
            raise PaymeXato(*P_MUMKIN_EMAS)
        _p_eskirdi(tx)
        return {"create_time": tx.yaratilgan_vaqti, "transaction": str(tx.id), "state": tx.holat}
    a = _p_ariza(params)
    if a.tolovlar.filter(holat=OptomTolov.YARATILDI).exists():
        raise PaymeXato(*P_BAND)
    tx = OptomTolov.objects.create(tizim="payme", tashqi_id=params["id"], ariza=a, summa=int(params["amount"]),
                                   tashqi_vaqt=int(params.get("time", 0)), yaratilgan_vaqti=_now())
    return {"create_time": tx.yaratilgan_vaqti, "transaction": str(tx.id), "state": tx.holat}


def p_perform(params):
    tx = _p_tx(params)
    if tx.holat == OptomTolov.BAJARILDI:
        return {"transaction": str(tx.id), "perform_time": tx.bajarilgan_vaqti, "state": tx.holat}
    if tx.holat != OptomTolov.YARATILDI:
        raise PaymeXato(*P_MUMKIN_EMAS)
    _p_eskirdi(tx)
    tx.holat, tx.bajarilgan_vaqti = OptomTolov.BAJARILDI, _now()
    tx.save()
    try:
        xizmat.tolandi(tx.ariza, "payme")
    except xizmat.HolatXatosi:
        raise PaymeXato(*P_MUMKIN_EMAS)  # atomic ichida — tx saqlanmaydi
    return {"transaction": str(tx.id), "perform_time": tx.bajarilgan_vaqti, "state": tx.holat}


def p_cancel(params):
    tx = _p_tx(params)
    if tx.holat in (OptomTolov.BEKOR, OptomTolov.BEKOR_BAJARILGANDAN_KEYIN):
        return {"transaction": str(tx.id), "cancel_time": tx.bekor_vaqti, "state": tx.holat}
    bajarilgan = tx.holat == OptomTolov.BAJARILDI
    tx.holat = OptomTolov.BEKOR_BAJARILGANDAN_KEYIN if bajarilgan else OptomTolov.BEKOR
    tx.sabab, tx.bekor_vaqti = params.get("reason"), _now()
    tx.save()
    if bajarilgan:
        xizmat.tolov_bekor(tx.ariza)
    return {"transaction": str(tx.id), "cancel_time": tx.bekor_vaqti, "state": tx.holat}


def p_check(params):
    return _p_javob(_p_tx(params))


def p_statement(params):
    qs = OptomTolov.objects.filter(tizim="payme", tashqi_vaqt__gte=int(params.get("from", 0)),
                                   tashqi_vaqt__lte=int(params.get("to", 0))).order_by("tashqi_vaqt")
    acc = _s("OPTOM_PAYME_ACCOUNT", "ariza_id")
    return {"transactions": [{"id": t.tashqi_id, "time": t.tashqi_vaqt, "amount": t.summa,
                              "account": {acc: str(t.ariza_id)}, **_p_javob(t)} for t in qs]}


P_METODLAR = {
    "CheckPerformTransaction": p_check_perform, "CreateTransaction": p_create, "PerformTransaction": p_perform,
    "CancelTransaction": p_cancel, "CheckTransaction": p_check, "GetStatement": p_statement,
}


def _basic(request):
    h = request.META.get("HTTP_AUTHORIZATION", "")
    if not h.startswith("Basic "):
        return None, None
    try:
        login, _, parol = base64.b64decode(h[6:]).decode().partition(":")
    except (binascii.Error, UnicodeDecodeError):
        return None, None
    return login, parol


def _teng(a, b):
    return bool(a) and bool(b) and hmac.compare_digest(str(a), str(b))


@csrf_exempt
def payme_endpoint(request):
    req_id = None
    try:
        body = json.loads(request.body or b"{}")
        req_id = body.get("id")
        if request.method != "POST" or not payme_yoqilgan():
            raise PaymeXato(-32300, _m("Faqat POST", "Только POST", "POST only"))
        login, parol = _basic(request)
        if login != "Paycom" or not _teng(parol, _s("OPTOM_PAYME_KEY")):
            raise PaymeXato(-32504, _m("Ruxsat yo'q", "Недостаточно привилегий", "Insufficient privileges"))
        fn = P_METODLAR.get(body.get("method"))
        if not fn:
            raise PaymeXato(-32601, _m("Metod topilmadi", "Метод не найден", "Method not found"))
        with db_tx.atomic():
            result = fn(body.get("params") or {})
        return JsonResponse({"result": result, "id": req_id})
    except PaymeXato as e:
        err = {"code": e.code, "message": e.message}
        if e.data:
            err["data"] = e.data
        return JsonResponse({"error": err, "id": req_id})
    except (ValueError, KeyError, AttributeError):
        return JsonResponse({"error": {"code": -32700, "message": _m("JSON xato", "Ошибка JSON", "Parse error")},
                             "id": req_id})


# ═════════════════════════════ UZUM ══════════════════════════════════
class UzumXato(Exception):
    def __init__(self, kod):
        self.kod = kod


U_RUXSAT, U_JSON, U_PARAM, U_SERVIS = "10001", "10002", "10005", "10006"
U_TOPILMADI, U_TX_BOR, U_SUMMA, U_TX_YOQ = "10007", "10010", "10011", "10014"
U_TX_BEKOR, U_TASDIQLANGAN, U_QAYTARIB_BOLMAYDI, U_QAYTARILGAN = "10015", "10016", "10017", "10018"


def _u_param(params):
    v = (params or {}).get(_s("OPTOM_UZUM_ACCOUNT", "ariza_id"))
    if isinstance(v, dict):
        v = v.get("value")
    return v


def _u_data(a):
    return {"account": {"value": str(a.id)}, "fio": {"value": a.mijoz.nomi}}


def _u_ariza(params, tiyin=None):
    aid = _u_param(params)
    if aid in (None, ""):
        raise UzumXato(U_PARAM)
    try:
        a = OptomAriza.objects.select_for_update().select_related("mijoz").get(pk=int(aid))
    except (TypeError, ValueError, OptomAriza.DoesNotExist):
        raise UzumXato(U_TOPILMADI)
    if a.holat != OptomAriza.TASDIQLANDI:
        raise UzumXato(U_TOPILMADI)
    if tiyin is not None and int(tiyin) != a.jami * 100:
        raise UzumXato(U_SUMMA)
    return a


def _u_tx(body):
    tx = (OptomTolov.objects.select_for_update().select_related("ariza__mijoz")
          .filter(tizim="uzum", tashqi_id=str(body.get("transId") or "")).first())
    if not tx:
        raise UzumXato(U_TX_YOQ)
    return tx


U_HOLAT = {OptomTolov.YARATILDI: "CREATED", OptomTolov.BAJARILDI: "CONFIRMED",
           OptomTolov.BEKOR: "REVERSED", OptomTolov.BEKOR_BAJARILGANDAN_KEYIN: "REVERSED"}


def u_check(body):
    a = _u_ariza(body.get("params"))
    return {"status": "OK", "data": _u_data(a)}


def u_create(body):
    tid = str(body.get("transId") or "")
    if not tid:
        raise UzumXato(U_PARAM)
    if OptomTolov.objects.filter(tizim="uzum", tashqi_id=tid).exists():
        raise UzumXato(U_TX_BOR)
    a = _u_ariza(body.get("params"), body.get("amount", 0))
    if a.tolovlar.filter(holat=OptomTolov.YARATILDI, tizim="uzum").exists():
        # avvalgi tugallanmagan urinish — eskirganlarini bekor qilamiz
        a.tolovlar.filter(holat=OptomTolov.YARATILDI, tizim="uzum").update(holat=OptomTolov.BEKOR,
                                                                           bekor_vaqti=_now())
    tx = OptomTolov.objects.create(tizim="uzum", tashqi_id=tid, ariza=a, summa=int(body["amount"]),
                                   tashqi_vaqt=int(body.get("timestamp") or 0), yaratilgan_vaqti=_now())
    return {"transId": tid, "status": "CREATED", "transTime": tx.yaratilgan_vaqti,
            "data": _u_data(a), "amount": tx.summa}


def u_confirm(body):
    tx = _u_tx(body)
    if tx.holat == OptomTolov.BAJARILDI:
        raise UzumXato(U_TASDIQLANGAN)
    if tx.holat != OptomTolov.YARATILDI:
        raise UzumXato(U_TX_BEKOR)
    if _now() - tx.yaratilgan_vaqti > UZUM_TIMEOUT_MS:
        tx.holat, tx.bekor_vaqti = OptomTolov.BEKOR, _now()
        tx.save()
        raise UzumXato(U_TX_BEKOR)
    tx.holat, tx.bajarilgan_vaqti = OptomTolov.BAJARILDI, _now()
    tx.save()
    try:
        xizmat.tolandi(tx.ariza, "uzum")
    except xizmat.HolatXatosi:
        raise UzumXato(U_TOPILMADI)
    return {"transId": tx.tashqi_id, "status": "CONFIRMED", "confirmTime": tx.bajarilgan_vaqti,
            "data": _u_data(tx.ariza), "amount": tx.summa}


def u_reverse(body):
    tx = _u_tx(body)
    if tx.holat in (OptomTolov.BEKOR, OptomTolov.BEKOR_BAJARILGANDAN_KEYIN):
        raise UzumXato(U_QAYTARILGAN)
    if tx.holat == OptomTolov.BAJARILDI and tx.ariza.holat not in (OptomAriza.TOLANDI,):
        raise UzumXato(U_QAYTARIB_BOLMAYDI)  # topshirilgan ariza — qaytarib bo'lmaydi
    bajarilgan = tx.holat == OptomTolov.BAJARILDI
    tx.holat = OptomTolov.BEKOR_BAJARILGANDAN_KEYIN if bajarilgan else OptomTolov.BEKOR
    tx.bekor_vaqti = _now()
    tx.save()
    if bajarilgan:
        xizmat.tolov_bekor(tx.ariza)
    return {"transId": tx.tashqi_id, "status": "REVERSED", "reverseTime": tx.bekor_vaqti,
            "data": _u_data(tx.ariza), "amount": tx.summa}


def u_status(body):
    tx = _u_tx(body)
    return {"transId": tx.tashqi_id, "status": U_HOLAT[tx.holat], "transTime": tx.yaratilgan_vaqti,
            "confirmTime": tx.bajarilgan_vaqti or None, "reverseTime": tx.bekor_vaqti or None,
            "data": _u_data(tx.ariza), "amount": tx.summa}


U_METODLAR = {"check": u_check, "create": u_create, "confirm": u_confirm, "reverse": u_reverse, "status": u_status}


@csrf_exempt
def uzum_endpoint(request, amal):
    service_id = _s("OPTOM_UZUM_SERVICE_ID")
    body = {}
    try:
        if request.method != "POST" or not uzum_yoqilgan():
            raise UzumXato(U_RUXSAT)
        login, parol = _basic(request)
        if not (_teng(login, _s("OPTOM_UZUM_LOGIN")) and _teng(parol, _s("OPTOM_UZUM_PASSWORD"))):
            raise UzumXato(U_RUXSAT)
        try:
            body = json.loads(request.body or b"{}")
        except ValueError:
            raise UzumXato(U_JSON)
        if str(body.get("serviceId")) != str(service_id):
            raise UzumXato(U_SERVIS)
        fn = U_METODLAR.get(amal)
        if not fn:
            raise UzumXato(U_PARAM)
        with db_tx.atomic():
            natija = fn(body)
        return JsonResponse({"serviceId": body.get("serviceId"), "timestamp": _now(), **natija})
    except UzumXato as e:
        return JsonResponse({"serviceId": body.get("serviceId") if isinstance(body, dict) else None,
                             "transId": body.get("transId") if isinstance(body, dict) else None,
                             "status": "FAILED", "errorCode": e.kod}, status=400)
    except (KeyError, TypeError, ValueError, AttributeError):
        return JsonResponse({"status": "FAILED", "errorCode": U_JSON}, status=400)
