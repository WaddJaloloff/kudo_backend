"""Billz 2.0 bilan ombor qoldig'ini sinxronlash (https://docs.billz.io).

Oqim:
  * buyurtma tasdiqlandi (yangi / qabul qilindi / to'landi / yo'lda) -> Billz'da sotuv-qoralama
    yaratiladi, tovarlar qo'shiladi va u «отложка» (bron) qilinadi: active qoldiq darhol kamayadi;
  * buyurtma bekor qilindi -> bron bekor qilinadi va qoralama o'chiriladi: qoldiq qaytadi;
  * buyurtma yetkazildi -> bron qaytarilib, Billz'da haqiqiy sotuv sifatida to'lanadi
    (BILLZ_SOTUVNI_YOPISH=True bo'lsa; ochiq kassa kerak).
  * sotuv yopilgandan keyin bekor qilinsa, API orqali qaytarish (возврат) yo'q -> holat
    «qaytarish_kerak», hodim Billz'da qo'lda qaytaradi.

Kudo mahsuloti Billz tovariga `billz_sku` (artikul yoki shtrix-kod) orqali bog'lanadi;
varianti bo'lsa variantdagi SKU ustun.

BILLZ_ENABLED=True va BILLZ_SECRET_TOKEN bo'lmaguncha hech narsa yuborilmaydi.
Billz xatosi hech qachon buyurtmani to'xtatmaydi — xato `billz_xato` maydoniga yoziladi.
"""
import logging
import threading
import time
from datetime import timedelta

import requests
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)

BRON_HOLATLARI = ("yangi", "qabul_qilindi", "tolandi", "yolda")
_token = {"value": None, "exp": 0}
_lock = threading.Lock()


class BillzXato(Exception):
    pass


def yoqilganmi():
    return bool(getattr(settings, "BILLZ_ENABLED", False) and getattr(settings, "BILLZ_SECRET_TOKEN", ""))


def _base():
    return getattr(settings, "BILLZ_API_URL", "https://api-admin.billz.ai").rstrip("/")


# ── HTTP ─────────────────────────────────────────────────────────────
def _access_token(yangilash=False):
    with _lock:
        if not yangilash and _token["value"] and _token["exp"] > time.time() + 60:
            return _token["value"]
        resp = requests.post(f"{_base()}/v1/auth/login",
                             json={"secret_token": settings.BILLZ_SECRET_TOKEN}, timeout=15)
        if resp.status_code != 200:
            raise BillzXato(f"login {resp.status_code}: {resp.text[:300]}")
        data = resp.json()["data"]
        _token["value"] = data["access_token"]
        _token["exp"] = time.time() + int(data.get("expires_in") or 3600)
        return _token["value"]


def _sorov(method, path, json=None, params=None, asinxron=False):
    """Billz'ga so'rov. Asinxron metodlar uchun `Billz-Response-Channel: HTTP` qo'shiladi
    va konvertdagi `status_code` tekshiriladi. Natijada konvert yoki oddiy JSON qaytadi."""
    for urinish in range(2):
        headers = {"Authorization": f"Bearer {_access_token(yangilash=urinish > 0)}"}
        if asinxron:
            headers["Billz-Response-Channel"] = "HTTP"
        resp = requests.request(method, f"{_base()}{path}", json=json, params=params,
                                headers=headers, timeout=60)
        if resp.status_code == 401 and urinish == 0:
            continue
        break
    try:
        body = resp.json()
    except ValueError:
        body = {}
    kod = body.get("status_code", resp.status_code) if isinstance(body, dict) else resp.status_code
    if resp.status_code >= 400 or (isinstance(kod, int) and kod >= 400):
        raise BillzXato(f"{method} {path} -> {resp.status_code}/{kod}: {resp.text[:400]}")
    return body


# ── Ma'lumotnomalar ──────────────────────────────────────────────────
def dokonlar():
    return _sorov("GET", "/v1/shop", params={"limit": 100}).get("shops") or []


def kassalar(shop_id=None):
    params = {"limit": 100}
    if shop_id:
        params["shop_id"] = shop_id
    return _sorov("GET", "/v1/cash-box", params=params).get("cash_boxes") or []


def tolov_turlari():
    return _sorov("GET", "/v1/company-payment-type", params={"limit": 100}).get("company_payment_types") or []


def dokon_id():
    sid = getattr(settings, "BILLZ_SHOP_ID", "")
    if sid:
        return sid
    shops = dokonlar()
    if len(shops) == 1:
        return shops[0]["id"]
    raise BillzXato("BILLZ_SHOP_ID ko'rsatilmagan va Billz'da bir nechta do'kon bor")


def tovar_top(sku):
    """SKU yoki shtrix-kod bo'yicha Billz tovarini aniq moslik bilan topadi."""
    sku = (sku or "").strip()
    if not sku:
        return None
    data = _sorov("GET", "/v2/products", params={"search": sku, "limit": 50})
    for p in data.get("products") or []:
        if sku in ((p.get("sku") or "").strip(), (p.get("barcode") or "").strip()):
            return p
    return None


def qoldiq(product, shop_id):
    for s in product.get("shop_measurement_values") or []:
        if s.get("shop_id") == shop_id:
            return s.get("active_measurement_value") or 0
    return 0


def tovarlar(limit=100, maks_sahifa=200):
    """Billz'dagi barcha tovarlar (sahifalab)."""
    for sahifa in range(1, maks_sahifa + 1):
        data = _sorov("GET", "/v2/products", params={"limit": limit, "page": sahifa})
        products = data.get("products") or []
        yield from products
        if len(products) < limit:
            return


def narx(product, shop_id, maydon=None):
    """Tovarning do'kondagi sotuv narxi (so'm). `maydon` — shop_prices ichidagi kalit
    (standart: settings.BILLZ_NARX_MAYDONI yoki retail_price)."""
    maydon = maydon or getattr(settings, "BILLZ_NARX_MAYDONI", "") or "retail_price"
    narxlar = product.get("shop_prices") or []
    tanlangan = next((p for p in narxlar if p.get("shop_id") == shop_id), narxlar[0] if narxlar else None)
    qiymat = (tanlangan or {}).get(maydon)
    if qiymat in (None, "") and maydon != "retail_price":
        qiymat = (tanlangan or {}).get("retail_price")
    try:
        return int(round(float(qiymat or 0)))
    except (TypeError, ValueError):
        return 0


def optom_narx(product, shop_id):
    """Optom narx: Billz'dagi wholesale_price (do'kon bo'yicha, 0 dan katta bo'lsa), aks holda chakana narx.
    Natija: (narx, "optom" | "chakana")."""
    for s in product.get("product_supplier_stock") or []:
        if s.get("shop_id") in (shop_id, None, "") and float(s.get("wholesale_price") or 0) > 0:
            return int(round(float(s["wholesale_price"]))), "optom"
    return narx(product, shop_id, "retail_price"), "chakana"


def rasm_url(product):
    for k in ("main_image_url_full", "main_image_url"):
        if product.get(k):
            return product[k]
    for r in product.get("photos") or []:
        if isinstance(r, dict) and (r.get("photo_url") or r.get("url")):
            return r.get("photo_url") or r.get("url")
    return ""


# ── Kudo -> Billz moslash ────────────────────────────────────────────
def qator_sku(q):
    from .models import Mahsulot, MahsulotVarianti

    if q.get("variant_id"):
        v = MahsulotVarianti.objects.filter(pk=q["variant_id"]).only("billz_sku").first()
        if v and v.billz_sku:
            return v.billz_sku.strip()
    m = Mahsulot.objects.filter(pk=q.get("id")).only("billz_sku").first()
    return (m.billz_sku or "").strip() if m else ""


# ── Amallar ──────────────────────────────────────────────────────────
def _saqla(b, **kw):
    """Billz maydonlarini saqlaydi. `b` — Buyurtma yoki billz_* maydonlari bor boshqa model (OptomAriza)."""
    kw.setdefault("billz_yangilangan", timezone.now())
    type(b).objects.filter(pk=b.pk).update(**kw)
    for k, v in kw.items():
        setattr(b, k, v)


def _chekdagi(order_id):
    detail = _sorov("GET", f"/v2/order/{order_id}")
    out = {}
    for i in (detail.get("order_detail") or {}).get("order_items") or []:
        pid = (i.get("product") or {}).get("id")
        if pid:
            out[pid] = i.get("measurement_value")
    return out


def _pozitsiyalarni_qosh(order_id, qatorlar, urinishlar=5):
    """Billz ketma-ket order-product hodisalaridan ba'zisini yo'qotib qo'yadi — shuning uchun
    har biri yuborilgach chek o'qilib, tushmay qolgan pozitsiyalar qayta yuboriladi."""
    kerak = {}
    for product_id, soni in qatorlar:
        kerak[product_id] = kerak.get(product_id, 0) + soni
    yetishmaydi = dict(kerak)
    for urinish in range(urinishlar):
        for product_id, soni in yetishmaydi.items():
            _sorov("POST", f"/v2/order-product/{order_id}",
                   json={"product_id": product_id, "sold_measurement_value": soni}, asinxron=True)
            if len(yetishmaydi) > 1:
                time.sleep(0.5)
        bor = _chekdagi(order_id)
        yetishmaydi = {pid: n for pid, n in kerak.items() if bor.get(pid) != n}
        if not yetishmaydi:
            return
        logger.warning("Billz: %s chekda yetishmayotgan pozitsiyalar, qayta: %s", order_id, yetishmaydi)
        time.sleep(1 + urinish)
    raise BillzXato(f"Billz chekiga pozitsiyalar tushmadi: {yetishmaydi}")


def _izoh(b):
    return getattr(b, "billz_izoh", None) or f"Kudo buyurtma #{b.id}"


def _qatorlar(b):
    """[{"nomi", "soni", "sku"}] — model o'zi bersa (billz_qatorlar), aks holda Buyurtma JSON'idan."""
    if hasattr(b, "billz_qatorlar"):
        return b.billz_qatorlar()
    return [{"nomi": q.get("nomi"), "soni": q.get("soni"), "sku": qator_sku(q)} for q in b.mahsulotlar or []]


def _bron(b):
    shop = dokon_id()
    qatorlar, ogohlar = [], []
    for q in _qatorlar(b):
        sku = (q.get("sku") or "").strip()
        if not sku:
            ogohlar.append(f"«{q.get('nomi')}» uchun Billz SKU yo'q")
            continue
        p = tovar_top(sku)
        if not p:
            ogohlar.append(f"«{q.get('nomi')}»: Billz'da SKU {sku} topilmadi")
            continue
        qatorlar.append((p["id"], int(q.get("soni") or 1)))
    if not qatorlar:
        raise BillzXato("; ".join(ogohlar) or "Billz'ga yuboriladigan mahsulot yo'q")

    body = {"shop_id": shop}
    if getattr(settings, "BILLZ_CASHBOX_ID", ""):
        body["cashbox_id"] = settings.BILLZ_CASHBOX_ID
    env = _sorov("POST", "/v2/order", json=body, asinxron=True)
    order_id = env.get("id") or (env.get("data") or {}).get("id")
    if not order_id:
        raise BillzXato(f"Billz sotuv ID qaytarmadi: {env}")
    # ID darhol saqlanadi — keyingi qadam yiqilsa ham qoralamani topib o'chirsa bo'ladi
    _saqla(b, billz_order_id=order_id,
           billz_order_number=str((env.get("data") or {}).get("order_number") or ""))
    try:
        _pozitsiyalarni_qosh(order_id, qatorlar)
        # Oxirgi qo'shilgan pozitsiya bron'ga tushishi uchun chek avval sinxron qayta hisoblanadi
        # (aks holda create_postpone oxirgi order-product hodisasidan oldin ishlab ketadi)
        _sorov("POST", f"/v1/recalculate-order-bill/{order_id}")
        kun = int(getattr(settings, "BILLZ_BRON_KUN", 30))
        muddat = (timezone.now() + timedelta(days=kun)).strftime("%Y-%m-%d %H:%M:%S")
        _sorov("POST", "/v2/order/create_postpone", asinxron=True,
               json={"order_id": order_id, "time": muddat, "comment": _izoh(b)})
    except Exception:
        try:
            _sorov("DELETE", f"/v2/order/{order_id}", asinxron=True)
            _saqla(b, billz_order_id="", billz_order_number="")
        except Exception as exc:  # noqa: BLE001
            logger.error("Billz: #%s qoralamani o'chirib bo'lmadi: %s", b.id, exc)
        raise
    _saqla(b, billz_holat="band", billz_xato="; ".join(ogohlar))
    logger.info("Billz: #%s bron qilindi (order %s)", b.id, order_id)


def _bekor(b):
    try:
        _sorov("POST", "/v2/order/return-postpone", json={"order_id": b.billz_order_id}, asinxron=True)
    except BillzXato as exc:
        logger.warning("Billz: #%s return-postpone: %s", b.id, exc)
    _sorov("DELETE", f"/v2/order/{b.billz_order_id}", asinxron=True)
    _saqla(b, billz_holat="bekor", billz_xato="")
    logger.info("Billz: #%s bron bekor qilindi, qoldiq qaytdi", b.id)


def _sot(b):
    tolov_id = getattr(settings, "BILLZ_PAYMENT_TYPE_ID", "")
    if not tolov_id:
        raise BillzXato("BILLZ_PAYMENT_TYPE_ID ko'rsatilmagan — sotuv bron holida qoldi")
    _sorov("POST", "/v2/order/return-postpone", json={"order_id": b.billz_order_id}, asinxron=True)
    _sorov("POST", f"/v1/recalculate-order-bill/{b.billz_order_id}")
    detail = _sorov("GET", f"/v2/order/{b.billz_order_id}")
    jami = (detail.get("order_detail") or {}).get("total_price") or 0
    body = {"payments": [{"company_payment_type_id": tolov_id, "paid_amount": jami, "returned_amount": 0}],
            "comment": _izoh(b)}
    if getattr(settings, "BILLZ_CASHBOX_ID", ""):
        body["cashbox_id"] = settings.BILLZ_CASHBOX_ID
    _sorov("POST", f"/v2/order-payment/{b.billz_order_id}", json=body)
    _saqla(b, billz_holat="sotildi", billz_xato="")
    logger.info("Billz: #%s sotuv yopildi (%s so'm)", b.id, jami)


def sinxronla(buyurtma_id):
    """Buyurtma holatiga qarab Billz'dagi holatni moslaydi. Qayta chaqirish xavfsiz."""
    from .models import Buyurtma

    b = Buyurtma.objects.filter(pk=buyurtma_id).first()
    if not b:
        return
    try:
        if b.holat == "bekor_qilindi":
            if b.billz_holat == "band" and b.billz_order_id:
                _bekor(b)
            elif b.billz_holat == "sotildi":
                _saqla(b, billz_holat="qaytarish_kerak",
                       billz_xato="Sotuv yopilgan edi: Billz'da qo'lda «возврат» qiling")
            return

        if b.holat in BRON_HOLATLARI or b.holat == "yetkazildi":
            if b.billz_holat in ("", "xato", "bekor") and not b.billz_order_id:
                _bron(b)
            if (b.holat == "yetkazildi" and b.billz_holat == "band"
                    and getattr(settings, "BILLZ_SOTUVNI_YOPISH", True)):
                _sot(b)
    except Exception as exc:  # Billz xatosi buyurtmani to'xtatmasligi kerak
        logger.error("Billz: buyurtma #%s: %s", b.id, exc)
        holat = b.billz_holat if b.billz_holat in ("band",) else "xato"
        _saqla(b, billz_holat=holat, billz_xato=str(exc)[:1000])


def _ishga_tushir(kalit, fn, obj_id):
    try:
        with _lock_buyurtma(kalit):
            fn(obj_id)
    finally:
        close_old_connections()


_buyurtma_locklar = {}


def _lock_buyurtma(kalit):
    with _lock:
        return _buyurtma_locklar.setdefault(kalit, threading.Lock())


def fonda(fn, obj_id, kalit=None):
    """fn(obj_id) ni fon oqimida (bir obyekt uchun ketma-ket) ishga tushiradi. Billz o'chiq bo'lsa — hech narsa."""
    if not yoqilganmi():
        return
    if getattr(settings, "BILLZ_SYNC_INLINE", False):  # testlar uchun
        fn(obj_id)
        return
    threading.Thread(target=_ishga_tushir, args=(kalit or obj_id, fn, obj_id), daemon=True).start()


def holat_ozgardi(buyurtma_id):
    """Signal chaqiradi: fon oqimida Billz bilan sinxronlaydi."""
    fonda(sinxronla, buyurtma_id)
