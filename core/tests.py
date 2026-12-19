import base64
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .models import Avtomobil, Buyurtma, Mahsulot, MahsulotKategoriya, MahsulotVarianti, PaymeTranzaksiya


class BaseData(TestCase):
    def setUp(self):
        self.c = APIClient()
        self.cobalt = Avtomobil.objects.create(nomi="Cobalt", slug="cobalt")
        self.nexia = Avtomobil.objects.create(nomi="Nexia 3", slug="nexia-3")
        self.amort = MahsulotKategoriya.objects.create(nomi="Amortizator", slug="amortizator")
        self.tormoz = MahsulotKategoriya.objects.create(nomi="Tormoz", slug="tormoz")
        self.m = Mahsulot.objects.create(nomi="Amortizator", tavsifi="Umumiy", narx=300000,
                                         mahsulot_kategoriyasi=self.amort)
        self.m.avtomobillar.set([self.cobalt, self.nexia])
        MahsulotVarianti.objects.create(mahsulot=self.m, avtomobil=self.cobalt,
                                        nomi="Amortizator Cobalt", tavsifi="Cobalt uchun", narx=350000)
        self.kolodka = Mahsulot.objects.create(nomi="Kolodka", tavsifi="t", narx=120000,
                                               mahsulot_kategoriyasi=self.tormoz)
        self.kolodka.avtomobillar.set([self.cobalt])
        self.moy = Mahsulot.objects.create(nomi="Moy", tavsifi="t", narx=90000)


class ProductApiTests(BaseData):
    def test_variant_in_product_payload(self):
        data = self.c.get(f"/api/products/{self.m.id}/").json()
        v = {x["avtomobil"]: x for x in data["variantlar"]}
        self.assertEqual(v["Cobalt"]["nomi"], "Amortizator Cobalt")
        self.assertEqual(v["Cobalt"]["narx"], 350000)
        self.assertEqual(data["narx"], 300000)

    def test_recommendations_for_selected_car(self):
        res = self.c.get(f"/api/products/{self.m.id}/tavsiyalar/?mashina=Cobalt").json()
        self.assertEqual([p["id"] for p in res], [self.kolodka.id])
        self.assertEqual(self.c.get(f"/api/products/{self.m.id}/tavsiyalar/?mashina=Nexia 3").json(), [])

    def test_products_are_read_only(self):
        self.assertEqual(self.c.delete(f"/api/products/{self.m.id}/").status_code, 405)

    def test_orders_not_listable(self):
        self.assertEqual(self.c.get("/api/buyurtmalar/").status_code, 404)


class CheckoutTests(BaseData):
    def test_checkout_uses_db_prices_and_variant(self):
        res = self.c.post("/api/checkout/", {"mahsulotlar": [
            {"id": self.m.id, "soni": 2, "mashina_turi": "Cobalt"},
            {"id": self.m.id + 0, "soni": 1, "mashina_turi": "Nexia 3"},
            {"id": self.moy.id, "soni": 1},
        ]}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(body["jami_summa"], 2 * 350000 + 300000 + 90000)
        self.assertIn("t.me/KudoBuyurtmalarBot?start=o_", body["bot_url"])
        b = Buyurtma.objects.get(pk=body["id"])
        self.assertEqual(b.holat, "qoralama")
        self.assertEqual(b.mahsulotlar[0]["nomi"], "Amortizator Cobalt")

    def test_car_required_when_product_has_cars(self):
        res = self.c.post("/api/checkout/", {"mahsulotlar": [{"id": self.m.id, "soni": 1}]}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_empty_cart_rejected(self):
        self.assertEqual(self.c.post("/api/checkout/", {"mahsulotlar": []}, format="json").status_code, 400)


@mock.patch("core.telegram_notify.send_status_update")
class StatusSignalTests(BaseData):
    def test_status_message_only_after_confirmation(self, send):
        b = Buyurtma.objects.create(holat="qoralama", telegram_id=1, jami_summa=1)
        b.holat = "yangi"; b.save()
        send.assert_not_called()
        b.holat = "yolda"; b.save()
        send.assert_called_once_with(b.pk, "yolda")


@override_settings(PAYME_MERCHANT_ID="m1", PAYME_KEY="secret")
@mock.patch("core.telegram_notify.send_status_update")
class PaymeTests(BaseData):
    def rpc(self, method, params, key="secret"):
        auth = base64.b64encode(f"Paycom:{key}".encode()).decode()
        return self.c.post("/api/payme/", {"id": 1, "method": method, "params": params},
                           format="json", HTTP_AUTHORIZATION=f"Basic {auth}").json()

    def test_full_payment_flow(self, send):
        b = Buyurtma.objects.create(holat="yangi", jami_summa=1000, telegram_id=5)
        acc = {"order_id": str(b.id)}
        self.assertEqual(self.rpc("CheckPerformTransaction", {"amount": 100000, "account": acc})["result"],
                         {"allow": True})
        self.assertEqual(self.rpc("CheckPerformTransaction", {"amount": 5, "account": acc})["error"]["code"], -31001)
        import time
        now = int(time.time() * 1000)
        r = self.rpc("CreateTransaction", {"id": "p1", "time": now, "amount": 100000, "account": acc})
        self.assertEqual(r["result"]["state"], 1)
        r2 = self.rpc("CreateTransaction", {"id": "p2", "time": now, "amount": 100000, "account": acc})
        self.assertEqual(r2["error"]["code"], -31052)
        self.assertEqual(self.rpc("PerformTransaction", {"id": "p1"})["result"]["state"], 2)
        b.refresh_from_db()
        self.assertEqual((b.tolov_holati, b.holat), ("tolandi", "tolandi"))
        send.assert_called_with(b.pk, "tolandi")
        self.assertEqual(self.rpc("CheckTransaction", {"id": "p1"})["result"]["state"], 2)
        self.assertEqual(self.rpc("CancelTransaction", {"id": "p1", "reason": 5})["result"]["state"], -2)

    def test_bad_auth(self, send):
        self.assertEqual(self.rpc("CheckTransaction", {"id": "x"}, key="bad")["error"]["code"], -32504)

    def test_draft_order_not_payable(self, send):
        b = Buyurtma.objects.create(holat="qoralama", jami_summa=1000)
        r = self.rpc("CheckPerformTransaction", {"amount": 100000, "account": {"order_id": b.id}})
        self.assertEqual(r["error"]["code"], -31050)
        self.assertFalse(PaymeTranzaksiya.objects.exists())


class VariantOnlyCarTests(BaseData):
    """Asosiy mahsulotda yo'q, faqat «Boshqa mashina turi» sifatida qo'shilgan mashina."""

    def setUp(self):
        super().setUp()
        self.damas = Avtomobil.objects.create(nomi="Damas", slug="damas")
        MahsulotVarianti.objects.create(mahsulot=self.m, avtomobil=self.damas, nomi="Amortizator Damas", narx=200000)

    def test_variant_car_listed_in_product(self):
        data = self.c.get(f"/api/products/{self.m.id}/").json()
        self.assertEqual(data["avtomobillar"], ["Cobalt", "Nexia 3", "Damas"])
        self.assertEqual(self.c.get("/api/products/?avtomobil=damas").json()[0]["id"], self.m.id)

    def test_same_product_two_cars_in_one_order(self):
        res = self.c.post("/api/checkout/", {"mahsulotlar": [
            {"id": self.m.id, "soni": 1, "mashina_turi": "Nexia 3"},
            {"id": self.m.id, "soni": 2, "mashina_turi": "Damas"},
        ]}, format="json")
        self.assertEqual(res.status_code, 201, res.content)
        b = Buyurtma.objects.get(pk=res.json()["id"])
        self.assertEqual([(q["mashina_turi"], q["soni"], q["summa"]) for q in b.mahsulotlar],
                         [("Nexia 3", 1, 300000), ("Damas", 2, 400000)])
        self.assertEqual(b.jami_summa, 700000)

    def test_checkout_status_endpoint(self):
        res = self.c.post("/api/checkout/", {"mahsulotlar": [{"id": self.moy.id, "soni": 1}]}, format="json")
        token = res.json()["token"]
        self.assertEqual(self.c.get(f"/api/checkout/{token}/").json(), {"holat": "qoralama"})
        Buyurtma.objects.filter(token=token).update(holat="yangi")
        self.assertEqual(self.c.get(f"/api/checkout/{token}/").json(), {"holat": "yangi"})
        self.assertEqual(self.c.get("/api/checkout/yoq-token/").status_code, 404)


@override_settings(MEDIA_ROOT="/tmp/kudo_test_media")
class AdminImageUploadTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.u = User.objects.create_superuser("admin", "a@a.uz", "pass12345")
        self.client.force_login(self.u)
        self.cobalt = Avtomobil.objects.create(nomi="Cobalt", slug="cobalt")
        self.damas = Avtomobil.objects.create(nomi="Damas", slug="damas")

    @staticmethod
    def _img(name):
        import io
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (10, 10), "red").save(buf, "PNG")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def _post(self, url, data):
        base = {
            "variantlar-TOTAL_FORMS": "1", "variantlar-INITIAL_FORMS": "0",
            "variantlar-MIN_NUM_FORMS": "0", "variantlar-MAX_NUM_FORMS": "1000",
            "xususiyatlar-TOTAL_FORMS": "0", "xususiyatlar-INITIAL_FORMS": "0",
            "xususiyatlar-MIN_NUM_FORMS": "0", "xususiyatlar-MAX_NUM_FORMS": "1000",
        }
        base.update(data)
        return self.client.post(url, base)

    def test_add_product_with_base_and_variant_images(self):
        res = self._post("/admin/core/mahsulot/add/", {
            "nomi": "Amortizator", "tavsifi": "Orqa", "narx": "300000", "saytda": "on", "avtomobillar": [self.cobalt.pk],
            "yangi_rasmlar": [self._img("a.png"), self._img("b.png")],
            "variantlar-0-avtomobil": self.damas.pk, "variantlar-0-nomi": "Amortizator Damas",
            "variantlar-0-narx": "200000", "variantlar-0-tavsifi": "",
            "variantlar-0-yangi_rasmlar": [self._img("c.png"), self._img("d.png"), self._img("e.png")],
        })
        self.assertEqual(res.status_code, 302, res.content.decode()[:3000])
        m = Mahsulot.objects.get(nomi="Amortizator")
        self.assertEqual(m.rasmlar.count(), 2)
        self.assertEqual(m.rasmlar.filter(asosiy=True).count(), 1)
        v = m.variantlar.get()
        self.assertEqual((v.avtomobil, v.narx, v.rasmlar.count()), (self.damas, 200000, 3))

        data = APIClient().get(f"/api/products/{m.id}/").json()
        self.assertEqual(data["avtomobillar"], ["Cobalt", "Damas"])
        self.assertEqual(len(data["variantlar"][0]["rasmlar"]), 3)

        # Tahrirlash: bitta variant rasmini o'chirish va asosiy rasmni almashtirish
        ikkinchi = m.rasmlar.order_by("id").last()
        res = self._post(f"/admin/core/mahsulot/{m.pk}/change/", {
            "nomi": "Amortizator", "tavsifi": "Orqa", "narx": "300000", "saytda": "on", "avtomobillar": [self.cobalt.pk],
            "asosiy_rasm": ikkinchi.pk,
            "variantlar-INITIAL_FORMS": "1",
            "variantlar-0-id": v.pk, "variantlar-0-mahsulot": m.pk,
            "variantlar-0-avtomobil": self.damas.pk, "variantlar-0-nomi": "Amortizator Damas",
            "variantlar-0-narx": "200000", "variantlar-0-tavsifi": "",
            "variantlar-0-ochiriladigan_rasmlar": [v.rasmlar.first().pk],
        })
        self.assertEqual(res.status_code, 302, res.content.decode()[:3000])
        self.assertEqual(v.rasmlar.count(), 2)
        self.assertTrue(m.rasmlar.get(pk=ikkinchi.pk).asosiy)
        self.assertEqual(m.rasmlar.filter(asosiy=True).count(), 1)


class AdminPagesTests(TestCase):
    def setUp(self):
        from django.contrib.auth.models import User
        self.client.force_login(User.objects.create_superuser("a", "a@a.uz", "p12345678"))
        Buyurtma.objects.create(ism="X", holat="yangi", jami_summa=100000,
                                mahsulotlar=[{"nomi": "Moy", "soni": 2, "mashina_turi": "Damas"}])

    def test_dashboard_and_grouped_menu(self):
        res = self.client.get("/admin/")
        self.assertEqual(res.status_code, 200)
        html = res.content.decode()
        for matn in ("Shu oy tushum", "Oxirgi 7 kun aktiv foydalanuvchilar", "HimoyaBot foydalanuvchilari",
                     "Tekshirilgan etiketkalar", "Savdo", "Katalog", "Himoya (etiketkalar)"):
            self.assertIn(matn, html)

    def test_order_status_buttons(self):
        res = self.client.get("/admin/core/buyurtma/?holat__exact=yangi")
        self.assertEqual(res.status_code, 200)
        self.assertIn("Botda tasdiqlanmagan", res.content.decode())


@override_settings(BILLZ_ENABLED=True, BILLZ_SECRET_TOKEN="t", BILLZ_SHOP_ID="shop1",
                   BILLZ_PAYMENT_TYPE_ID="pay1", BILLZ_SYNC_INLINE=True, BILLZ_SOTUVNI_YOPISH=True)
@mock.patch("core.telegram_notify.send_status_update")
class BillzSyncTests(BaseData):
    def setUp(self):
        super().setUp()
        self.m.billz_sku = "AM-1"
        self.m.save()
        self.calls = []

        def fake(method, path, json=None, params=None, asinxron=False):
            self.calls.append((method, path, json))
            if path == "/v2/products":
                return {"products": [{"id": "p-am", "sku": params["search"], "barcode": "",
                                      "shop_measurement_values": [{"shop_id": "shop1", "active_measurement_value": 5}]}]}
            if method == "POST" and path == "/v2/order":
                return {"status_code": 200, "id": "ord1", "data": {"id": "ord1", "order_number": "777"}}
            if path == "/v2/order/ord1" and method == "GET":
                return {"order_detail": {"total_price": 700000,
                                         "order_items": [{"product": {"id": "p-am"}, "measurement_value": 2}]}}
            return {"status_code": 200}

        p = mock.patch("core.billz._sorov", side_effect=fake)
        p.start()
        self.addCleanup(p.stop)

    def _buyurtma(self):
        return Buyurtma.objects.create(
            holat="qoralama",
            mahsulotlar=[{"id": self.m.id, "variant_id": None, "nomi": "Amortizator", "soni": 2, "narx": 300000},
                         {"id": self.moy.id, "variant_id": None, "nomi": "Moy", "soni": 1, "narx": 90000}])

    def paths(self):
        return [(m, p) for m, p, _ in self.calls if p != "/v2/products"]

    def test_confirm_reserves_then_cancel_returns_stock(self, *_):
        b = self._buyurtma()
        self.assertEqual(self.calls, [])  # qoralama — Billz'ga hech narsa ketmaydi
        b.holat = "yangi"
        b.save()
        b.refresh_from_db()
        self.assertEqual(b.billz_holat, "band")
        self.assertEqual(b.billz_order_id, "ord1")
        self.assertIn("Moy", b.billz_xato)  # SKU'siz mahsulot o'tkazib yuborildi
        self.assertEqual(self.paths(), [("POST", "/v2/order"), ("POST", "/v2/order-product/ord1"),
                                        ("GET", "/v2/order/ord1"), ("POST", "/v1/recalculate-order-bill/ord1"),
                                        ("POST", "/v2/order/create_postpone")])
        self.assertEqual(self.calls[2][2], {"product_id": "p-am", "sold_measurement_value": 2})

        self.calls.clear()
        b.holat = "qabul_qilindi"  # qayta bron qilinmaydi
        b.save()
        self.assertEqual(self.paths(), [])

        b.holat = "bekor_qilindi"
        b.save()
        b.refresh_from_db()
        self.assertEqual(b.billz_holat, "bekor")
        self.assertEqual(self.paths(), [("POST", "/v2/order/return-postpone"), ("DELETE", "/v2/order/ord1")])

    def test_delivered_closes_sale(self, *_):
        b = self._buyurtma()
        b.holat = "yangi"
        b.save()
        self.calls.clear()
        b.holat = "yetkazildi"
        b.save()
        b.refresh_from_db()
        self.assertEqual(b.billz_holat, "sotildi")
        pay = [c for c in self.calls if c[1] == "/v2/order-payment/ord1"][0][2]
        self.assertEqual(pay["payments"][0], {"company_payment_type_id": "pay1", "paid_amount": 700000,
                                              "returned_amount": 0})

        b.holat = "bekor_qilindi"
        b.save()
        b.refresh_from_db()
        self.assertEqual(b.billz_holat, "qaytarish_kerak")

    def test_billz_error_does_not_break_order(self, *_):
        from core import billz
        with mock.patch("core.billz._sorov", side_effect=billz.BillzXato("500")):
            b = self._buyurtma()
            b.holat = "yangi"
            b.save()
        b.refresh_from_db()
        self.assertEqual(b.holat, "yangi")
        self.assertEqual(b.billz_holat, "xato")
        self.assertIn("500", b.billz_xato)

    @override_settings(BILLZ_ENABLED=False)
    def test_disabled_sends_nothing(self, *_):
        b = self._buyurtma()
        b.holat = "yangi"
        b.save()
        self.assertEqual(self.calls, [])

    def test_lost_position_is_resent(self, *_):
        from core import billz
        javoblar = [{"p-am": 2}, {"p-am": 2, "p-moy": 1}]
        with mock.patch("core.billz._chekdagi", side_effect=lambda oid: javoblar.pop(0)), \
                mock.patch("core.billz.time.sleep"):
            billz._pozitsiyalarni_qosh("ord1", [("p-am", 2), ("p-moy", 1)])
        adds = [c[2] for c in self.calls if c[1] == "/v2/order-product/ord1"]
        self.assertEqual(adds, [{"product_id": "p-am", "sold_measurement_value": 2},
                                {"product_id": "p-moy", "sold_measurement_value": 1},
                                {"product_id": "p-moy", "sold_measurement_value": 1}])
