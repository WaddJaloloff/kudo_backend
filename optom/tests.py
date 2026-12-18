import base64
import hashlib
import hmac
import json
import time
from unittest import mock
from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.models import Mahsulot

from . import xizmat
from .auth import telegram_tekshir
from .models import TOKEN_UZUNLIGI, OptomAriza, OptomArizaQatori, OptomMahsulot, OptomMijoz, OptomTolov

TEST = dict(
    OPTOM_TELEGRAM_INLINE=True, ORDER_BOT_TOKEN="", OPTOM_BOT_TOKEN="",
    OPTOM_PAYME_MERCHANT_ID="m1", OPTOM_PAYME_KEY="pkey",
    OPTOM_UZUM_SERVICE_ID="77", OPTOM_UZUM_LOGIN="uz", OPTOM_UZUM_PASSWORD="uzp",
    OPTOM_UZUM_TOLOV_URL="https://uzum.test/pay?ariza_id={ariza_id}&amount={tiyin}",
    BILLZ_ENABLED=False,
)


@override_settings(**TEST)
class Asos(TestCase):
    def setUp(self):
        self.c = APIClient()
        self.mijoz = OptomMijoz.objects.create(ism="Ali aka do'koni")
        self.m1 = OptomMahsulot.objects.create(nomi="Amortizator", narx_dona=100_000, pachka_soni=10)
        self.m2 = OptomMahsulot.objects.create(nomi="Kolodka", narx_dona=50_000, pachka_soni=20)
        self.yashirin = OptomMahsulot.objects.create(nomi="Yashirin", narx_dona=1, faol=False)

    def auth(self, mijoz=None):
        self.c.credentials(HTTP_X_OPTOM_TOKEN=(mijoz or self.mijoz).token)

    def ariza(self, qatorlar=None):
        self.auth()
        r = self.c.post("/api/optom/arizalar/", {"qatorlar": qatorlar or [
            {"mahsulot_id": self.m1.id, "birlik": "pachka", "soni": 10},  # 100 dona × 100k = 10 mln
            {"mahsulot_id": self.m2.id, "birlik": "dona", "soni": 4},     # 200k
        ], "izoh": "tezroq"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return OptomAriza.objects.get(pk=r.json()["id"])


class TokenTests(Asos):
    def test_token_avtomatik_unikal(self):
        b = OptomMijoz.objects.create(ism="Boshqa")
        self.assertEqual(len(self.mijoz.token), TOKEN_UZUNLIGI)
        self.assertNotEqual(self.mijoz.token, b.token)
        self.assertFalse(set("0O1lI") & set(self.mijoz.token))

    def test_kirish(self):
        r = self.c.post("/api/optom/kirish/", {"token": self.mijoz.token}, format="json")
        self.assertEqual(r.json()["mijoz"]["ism"], "Ali aka do'koni")
        self.assertEqual(self.c.post("/api/optom/kirish/", {"token": "xato"}, format="json").status_code, 401)
        self.mijoz.faol = False
        self.mijoz.save()
        self.assertEqual(self.c.post("/api/optom/kirish/", {"token": self.mijoz.token}, format="json").status_code, 401)

    def test_faolsizlantirilgan_mijoz_darhol_chiqariladi(self):
        self.auth()
        self.assertEqual(self.c.get("/api/optom/katalog/").status_code, 200)
        OptomMijoz.objects.filter(pk=self.mijoz.pk).update(faol=False)
        r = self.c.get("/api/optom/katalog/")
        self.assertEqual(r.status_code, 401)
        self.assertIn("cheklangan", r.json()["detail"])

    def test_tokensiz_katalog_yopiq(self):
        self.assertIn(self.c.get("/api/optom/katalog/").status_code, (401, 403))
        self.c.credentials(HTTP_X_OPTOM_TOKEN="notogri")
        self.assertEqual(self.c.get("/api/optom/katalog/").status_code, 401)

    def test_telegram_initdata(self):
        bot = "123:ABC"
        data = {"auth_date": str(int(time.time())), "user": json.dumps({"id": 555, "username": "ali"})}
        satr = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        sir = hmac.new(b"WebAppData", bot.encode(), hashlib.sha256).digest()
        data["hash"] = hmac.new(sir, satr.encode(), hashlib.sha256).hexdigest()
        self.assertEqual(telegram_tekshir(urlencode(data), bot)["id"], 555)
        self.assertIsNone(telegram_tekshir(urlencode(data), "boshqa:bot"))
        with override_settings(OPTOM_BOT_TOKEN=bot):
            self.c.post("/api/optom/kirish/", {"token": self.mijoz.token, "init_data": urlencode(data)}, format="json")
        self.mijoz.refresh_from_db()
        self.assertEqual(self.mijoz.telegram_id, 555)

    def test_bir_kod_bitta_telegram(self):
        bot = "123:ABC"

        def init(uid):
            data = {"auth_date": str(int(time.time())), "user": json.dumps({"id": uid})}
            satr = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
            sir = hmac.new(b"WebAppData", bot.encode(), hashlib.sha256).digest()
            data["hash"] = hmac.new(sir, satr.encode(), hashlib.sha256).hexdigest()
            return urlencode(data)

        with override_settings(OPTOM_BOT_TOKEN=bot):
            # Telegram'siz (brauzerda) kirib bo'lmaydi
            r = self.c.post("/api/optom/kirish/", {"token": self.mijoz.token}, format="json")
            self.assertEqual(r.status_code, 403)
            # Birinchi Telegram akkaunt bog'lanadi
            r = self.c.post("/api/optom/kirish/", {"token": self.mijoz.token, "init_data": init(1)}, format="json")
            self.assertEqual(r.status_code, 200)
            # Ikkinchi akkaunt: "avval ishlatilgan"
            r = self.c.post("/api/optom/kirish/", {"token": self.mijoz.token, "init_data": init(2)}, format="json")
            self.assertEqual(r.status_code, 403)
            self.assertIn("avval ishlatilgan", r.json()["detail"])
            self.assertIn("t.me/KUDO_UZB", r.json()["detail"])
            # API so'rovlari ham faqat o'sha akkauntdan
            self.c.credentials(HTTP_X_OPTOM_TOKEN=self.mijoz.token, HTTP_X_OPTOM_TG=init(1))
            self.assertEqual(self.c.get("/api/optom/katalog/").status_code, 200)
            self.c.credentials(HTTP_X_OPTOM_TOKEN=self.mijoz.token, HTTP_X_OPTOM_TG=init(2))
            self.assertEqual(self.c.get("/api/optom/katalog/").status_code, 401)
            self.c.credentials(HTTP_X_OPTOM_TOKEN=self.mijoz.token)
            self.assertEqual(self.c.get("/api/optom/katalog/").status_code, 401)


class KatalogTests(Asos):
    def test_katalog(self):
        self.auth()
        d = self.c.get("/api/optom/katalog/").json()
        self.assertEqual([m["nomi"] for m in d["mahsulotlar"]], ["Amortizator", "Kolodka"])
        self.assertEqual(d["mahsulotlar"][0]["pachka_narx"], 1_000_000)
        self.assertEqual([(c["min_summa"], c["foiz"]) for c in d["chegirmalar"]],
                         [(10_000_000, 3), (20_000_000, 5), (30_000_000, 7)])


class ArizaTests(Asos):
    def test_ariza_chegirma_bilan(self):
        a = self.ariza()
        self.assertEqual(a.summa, 10_200_000)
        self.assertEqual(a.chegirma_foiz, 3)
        self.assertEqual(a.jami, 10_200_000 - 306_000)
        self.assertEqual(a.asl_jami, a.jami)
        self.assertEqual(a.holat, "yangi")

    def test_chegirma_pogonalari(self):
        for soni, foiz in [(9, 0), (20, 5), (30, 7), (50, 7)]:
            a = self.ariza([{"mahsulot_id": self.m1.id, "birlik": "pachka", "soni": soni}])
            self.assertEqual(a.chegirma_foiz, foiz, soni)

    def test_notogri_ariza(self):
        self.auth()
        for q in ([], [{"mahsulot_id": self.yashirin.id, "soni": 1}], [{"mahsulot_id": self.m1.id, "soni": 0}]):
            r = self.c.post("/api/optom/arizalar/", {"qatorlar": q}, format="json")
            self.assertEqual(r.status_code, 400, q)

    def test_boshqa_mijoz_arizasini_kormaydi(self):
        a = self.ariza()
        boshqa = OptomMijoz.objects.create(ism="B")
        self.auth(boshqa)
        self.assertEqual(self.c.get(f"/api/optom/arizalar/{a.id}/").status_code, 404)
        self.assertEqual(self.c.get("/api/optom/arizalar/").json(), [])

    def admin_ozgartiradi(self, a):
        q1, q2 = a.qatorlar.order_by("id")
        q1.soni = 20  # oshirdi
        q1.admin_izohi = "aksiya"
        q1.save()
        q2.soni = 0  # olib tashladi
        q2.save()
        OptomArizaQatori.objects.create(ariza=a, mahsulot=self.m2, birlik="pachka", soni=1)  # taklif
        a.admin_izohi = "Kolodka faqat pachkada"
        a.save()
        a.qayta_hisobla()

    def test_toliq_oqim(self):
        a = self.ariza()
        xizmat.korib_chiqilmoqda(a)
        self.admin_ozgartiradi(a)
        # admin ishlayotganda mijoz o'zgarishlarni ko'rmaydi
        d = self.c.get(f"/api/optom/arizalar/{a.id}/").json()
        self.assertFalse(d["ozgarishlar_korinadi"])
        self.assertEqual(len(d["qatorlar"]), 2)
        self.assertEqual(d["jami"], 10_200_000 - 306_000)

        xizmat.mijozga_yuborish(a)
        d = self.c.get(f"/api/optom/arizalar/{a.id}/").json()
        self.assertEqual(d["holat"], "mijozda")
        self.assertEqual([q["ozgarish"] for q in d["qatorlar"]], ["ozgardi", "olib_tashlandi", "yangi"])
        self.assertEqual(d["summa"], 20 * 10 * 100_000 + 20 * 50_000)  # 21 mln
        self.assertEqual(d["chegirma_foiz"], 5)
        self.assertEqual(d["admin_izohi"], "Kolodka faqat pachkada")
        self.assertIsNone(d["tolov"])

        # mijoz admin taklifini o'zi olib tashlaydi (faqat yangi taklifni)
        yangi = next(q for q in d["qatorlar"] if q["ozgarish"] == "yangi")
        eski = next(q for q in d["qatorlar"] if q["ozgarish"] == "ozgardi")
        self.assertEqual(self.c.post(f"/api/optom/arizalar/{a.id}/taklif/{eski['id']}/olib-tashlash/").status_code, 400)
        d = self.c.post(f"/api/optom/arizalar/{a.id}/taklif/{yangi['id']}/olib-tashlash/").json()
        self.assertEqual([q["ozgarish"] for q in d["qatorlar"]], ["ozgardi", "olib_tashlandi"])
        self.assertEqual(d["summa"], 20_000_000)

        # mijoz qaytaradi -> admin qayta yuboradi -> mijoz tasdiqlaydi
        self.assertEqual(self.c.post(f"/api/optom/arizalar/{a.id}/qaytarish/", {"izoh": ""}).status_code, 400)
        r = self.c.post(f"/api/optom/arizalar/{a.id}/qaytarish/", {"izoh": "15 pachka bo'lsin"})
        self.assertEqual(r.json()["holat"], "qaytarildi")
        self.assertEqual(self.c.post(f"/api/optom/arizalar/{a.id}/tasdiqlash/").status_code, 400)
        xizmat.mijozga_yuborish(a)
        r = self.c.post(f"/api/optom/arizalar/{a.id}/tasdiqlash/")
        d = r.json()
        self.assertEqual(d["holat"], "tasdiqlandi")
        self.assertTrue(d["tolov"]["payme"].startswith("https://test.paycom.uz/"))
        self.assertIn(f"ariza_id={a.id}", d["tolov"]["uzum"])
        self.assertTrue(len(d["tarix"]) >= 5)


def basic(login, parol):
    return "Basic " + base64.b64encode(f"{login}:{parol}".encode()).decode()


class TolovTests(Asos):
    def tasdiqlangan(self):
        a = self.ariza()
        xizmat.mijozga_yuborish(a)
        xizmat.tasdiqlash(a)
        a.refresh_from_db()
        return a

    def payme(self, method, params, key="pkey"):
        return self.c.post("/api/optom/payme/", {"method": method, "params": params, "id": 1}, format="json",
                           HTTP_AUTHORIZATION=basic("Paycom", key)).json()

    def test_payme_oqim(self):
        a = self.tasdiqlangan()
        tiyin = a.jami * 100
        self.assertEqual(self.payme("CheckPerformTransaction", {"amount": tiyin, "account": {"ariza_id": a.id}},
                                    key="xato")["error"]["code"], -32504)
        self.assertEqual(self.payme("CheckPerformTransaction", {"amount": tiyin + 1, "account": {"ariza_id": a.id}})
                         ["error"]["code"], -31001)
        self.assertTrue(self.payme("CheckPerformTransaction", {"amount": tiyin, "account": {"ariza_id": a.id}})
                        ["result"]["allow"])
        now = int(time.time() * 1000)
        r = self.payme("CreateTransaction", {"id": "p1", "time": now, "amount": tiyin, "account": {"ariza_id": a.id}})
        self.assertEqual(r["result"]["state"], 1)
        r = self.payme("PerformTransaction", {"id": "p1"})
        self.assertEqual(r["result"]["state"], 2)
        a.refresh_from_db()
        self.assertEqual((a.holat, a.tolov_usuli), ("tolandi", "payme"))
        # to'langan ariza qayta to'lanmaydi
        self.assertEqual(self.payme("CheckPerformTransaction", {"amount": tiyin, "account": {"ariza_id": a.id}})
                         ["error"]["code"], -31050)
        r = self.payme("CancelTransaction", {"id": "p1", "reason": 5})
        self.assertEqual(r["result"]["state"], -2)
        a.refresh_from_db()
        self.assertEqual(a.holat, "tasdiqlandi")

    def test_tasdiqlanmagan_ariza_tolanmaydi(self):
        a = self.ariza()
        r = self.payme("CheckPerformTransaction", {"amount": a.jami * 100, "account": {"ariza_id": a.id}})
        self.assertEqual(r["error"]["code"], -31050)

    def uzum(self, amal, body, parol="uzp"):
        return self.c.post(f"/api/optom/uzum/{amal}", {"serviceId": 77, "timestamp": 1, **body}, format="json",
                           HTTP_AUTHORIZATION=basic("uz", parol))

    def test_uzum_oqim(self):
        a = self.tasdiqlangan()
        tiyin = a.jami * 100
        self.assertEqual(self.uzum("check", {"params": {"ariza_id": a.id}}, parol="x").json()["errorCode"], "10001")
        r = self.uzum("check", {"params": {"ariza_id": str(a.id)}})
        self.assertEqual(r.json()["status"], "OK")
        self.assertEqual(self.uzum("create", {"transId": "u1", "amount": tiyin - 100,
                                              "params": {"ariza_id": a.id}}).json()["errorCode"], "10011")
        r = self.uzum("create", {"transId": "u1", "amount": tiyin, "params": {"ariza_id": a.id}})
        self.assertEqual(r.json()["status"], "CREATED")
        self.assertEqual(self.uzum("create", {"transId": "u1", "amount": tiyin, "params": {"ariza_id": a.id}})
                         .json()["errorCode"], "10010")
        r = self.uzum("confirm", {"transId": "u1"})
        self.assertEqual(r.json()["status"], "CONFIRMED")
        a.refresh_from_db()
        self.assertEqual((a.holat, a.tolov_usuli), ("tolandi", "uzum"))
        self.assertEqual(self.uzum("confirm", {"transId": "u1"}).json()["errorCode"], "10016")
        self.assertEqual(self.uzum("status", {"transId": "u1"}).json()["status"], "CONFIRMED")
        r = self.uzum("reverse", {"transId": "u1"})
        self.assertEqual(r.json()["status"], "REVERSED")
        a.refresh_from_db()
        self.assertEqual(a.holat, "tasdiqlandi")
        self.assertEqual(OptomTolov.objects.get(tashqi_id="u1").holat, OptomTolov.BEKOR_BAJARILGANDAN_KEYIN)


@override_settings(**{**TEST, "BILLZ_ENABLED": True, "BILLZ_SECRET_TOKEN": "t", "BILLZ_SYNC_INLINE": True})
class BillzTests(Asos):
    def test_billz_bron_bekor_sotuv(self):
        self.m1.billz_sku = "SKU-1"
        self.m1.save()
        a = self.ariza([{"mahsulot_id": self.m1.id, "birlik": "pachka", "soni": 2}])
        xizmat.mijozga_yuborish(a)
        with mock.patch("core.billz._bron") as bron:
            def f(x):
                from core import billz
                self.assertEqual(x.billz_qatorlar(), [{"nomi": "Amortizator", "soni": 20, "sku": "SKU-1"}])
                billz._saqla(x, billz_holat="band", billz_order_id="o1")
            bron.side_effect = f
            with self.captureOnCommitCallbacks(execute=True):
                xizmat.tasdiqlash(a)
            bron.assert_called_once()
        a.refresh_from_db()
        self.assertEqual(a.billz_holat, "band")
        with mock.patch("core.billz._bekor") as bekor, self.captureOnCommitCallbacks(execute=True):
            xizmat.admin_bekor(a, "omborda yo'q")
        bekor.assert_called_once()

    def test_yakunlanganda_sotuv_yopiladi(self):
        a = self.ariza()
        xizmat.mijozga_yuborish(a)
        with mock.patch("core.billz._bron"), self.captureOnCommitCallbacks(execute=True):
            xizmat.tasdiqlash(a)
        OptomAriza.objects.filter(pk=a.pk).update(billz_holat="band", billz_order_id="o1")
        xizmat.tolandi(a, "naqd")
        with mock.patch("core.billz._sot") as sot, self.captureOnCommitCallbacks(execute=True):
            xizmat.yakunlash(a)
        sot.assert_called_once()


@override_settings(**TEST)
class AdminTests(Asos):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser("adm", "a@a.uz", "p")
        self.client.force_login(self.admin)

    def test_admin_sahifalar(self):
        a = self.ariza()
        Mahsulot.objects.create(nomi="Saytdagi", tavsifi="t", narx=5000)
        for url in ("/admin/optom/optomariza/", f"/admin/optom/optomariza/{a.id}/change/",
                    "/admin/optom/optommijoz/", f"/admin/optom/optommijoz/{self.mijoz.id}/change/",
                    "/admin/optom/optommahsulot/", "/admin/optom/optomchegirma/", "/admin/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)
        a.refresh_from_db()
        self.assertEqual(a.holat, "korilmoqda")
        self.client.post("/admin/optom/optommahsulot/import/")
        self.assertTrue(OptomMahsulot.objects.filter(nomi="Saytdagi", faol=False).exists())

    def test_admin_mijoz_yaratish_token(self):
        r = self.client.post("/admin/optom/optommijoz/add/", {"ism": "Vali", "telefon": "", "izoh": ""})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(OptomMijoz.objects.get(ism="Vali").token), TOKEN_UZUNLIGI)

    def test_admin_tahrirlab_yuboradi(self):
        a = self.ariza()
        q1, q2 = a.qatorlar.order_by("id")
        data = {
            "admin_izohi": "Ko'rib chiqdik",
            "qatorlar-TOTAL_FORMS": "3", "qatorlar-INITIAL_FORMS": "2",
            "qatorlar-MIN_NUM_FORMS": "0", "qatorlar-MAX_NUM_FORMS": "1000",
            "qatorlar-0-id": q1.id, "qatorlar-0-ariza": a.id, "qatorlar-0-mahsulot": self.m1.id,
            "qatorlar-0-birlik": "pachka", "qatorlar-0-soni": "5", "qatorlar-0-narx_dona": "100000",
            "qatorlar-0-admin_izohi": "",
            "qatorlar-1-id": q2.id, "qatorlar-1-ariza": a.id, "qatorlar-1-mahsulot": self.m2.id,
            "qatorlar-1-birlik": "dona", "qatorlar-1-soni": "4", "qatorlar-1-narx_dona": "45000",
            "qatorlar-1-admin_izohi": "chegirma narx",
            "qatorlar-2-ariza": a.id, "qatorlar-2-mahsulot": self.m2.id, "qatorlar-2-birlik": "pachka",
            "qatorlar-2-soni": "1", "qatorlar-2-narx_dona": "", "qatorlar-2-admin_izohi": "",
            "_yuborish": "1",
        }
        r = self.client.post(f"/admin/optom/optomariza/{a.id}/change/", data)
        self.assertEqual(r.status_code, 302, r.content[:3000])
        a.refresh_from_db()
        self.assertEqual(a.holat, "mijozda")
        self.assertEqual(a.summa, 5 * 10 * 100_000 + 4 * 45_000 + 20 * 50_000)
        self.assertEqual([q.ozgarish for q in a.qatorlar.order_by("id")], ["ozgardi", "ozgardi", "yangi"])
        # yuborilgandan keyin tahrir yopiq
        self.assertNotContains(self.client.get(f"/admin/optom/optomariza/{a.id}/change/"), 'name="_yuborish"')


def _billz_tovar(sku, nomi, chakana, optom=0, qoldiq=5):
    return {"id": sku, "sku": sku, "barcode": "", "name": nomi, "main_image_url_full": "https://cdn/x.jpg",
            "shop_measurement_values": [{"shop_id": "S", "active_measurement_value": qoldiq}],
            "shop_prices": [{"shop_id": "S", "retail_price": chakana}],
            "product_supplier_stock": [{"shop_id": "S", "wholesale_price": optom}]}


@override_settings(**{**TEST, "BILLZ_ENABLED": True, "BILLZ_SECRET_TOKEN": "t", "BILLZ_SHOP_ID": "S",
                      "BILLZ_SYNC_INLINE": True})
class BillzNarxTests(Asos):
    def test_narx_qoldiq_va_yangi_tovar(self):
        from . import billz_narx
        self.m1.billz_sku = "SKU-1"
        self.m1.save()
        tovarlar = [_billz_tovar("SKU-1", "Amortizator", 300_000, optom=250_000, qoldiq=6),
                    _billz_tovar("SKU-2", "Radiator", 500_000, qoldiq=3)]
        with mock.patch("core.billz.tovarlar", return_value=iter(tovarlar)):
            n = billz_narx.yangila()
        self.assertEqual((n["yangilandi"], n["qoshildi"], n["chakana"]), (1, 1, 1))
        self.m1.refresh_from_db()
        self.assertEqual((self.m1.narx_dona, self.m1.billz_qoldiq), (250_000, 6))
        yangi = OptomMahsulot.objects.get(billz_sku="SKU-2")
        self.assertEqual((yangi.narx_dona, yangi.nomi, yangi.faol), (500_000, "Radiator", True))
        self.assertEqual(yangi.rasm_manzil(), "https://cdn/x.jpg")
        # qayta yangilash takror qo'shmaydi
        with mock.patch("core.billz.tovarlar", return_value=iter(tovarlar)):
            n = billz_narx.yangila()
        self.assertEqual((n["yangilandi"], n["qoshildi"]), (2, 0))

    def test_admin_tugmasi(self):
        User.objects.create_superuser("a", "a@a.uz", "p")
        self.c.login(username="a", password="p")
        with mock.patch("core.billz.tovarlar", return_value=iter([_billz_tovar("SKU-9", "Kolodka", 70_000)])):
            r = self.c.post("/admin/optom/optommahsulot/billz/", follow=True)
        self.assertContains(r, "yangi qo&#x27;shildi: 1")
        self.assertContains(r, "Narxlarni Billz")


@override_settings(**{**TEST, "BILLZ_ENABLED": True, "BILLZ_SECRET_TOKEN": "t", "BILLZ_SHOP_ID": "S",
                      "BILLZ_SYNC_INLINE": True, "BILLZ_MOSLASH_ISTISNO": "KUDO-OPT"})
class BillzTakrorSkuTests(Asos):
    def test_takror_sku_shtrix_kod_bilan_ajratiladi(self):
        from . import billz_narx
        a = {**_billz_tovar("X-1", "Nexia", 100_000), "barcode": "111"}
        b = {**_billz_tovar("X-1", "Matiz", 200_000), "barcode": "222"}
        c = {**_billz_tovar("KUDO-OPT-1", "Eski", 1), "barcode": "333"}
        with mock.patch("core.billz.tovarlar", return_value=iter([a, b, c])):
            n = billz_narx.yangila()
        self.assertEqual(n["qoshildi"], 2)
        self.assertEqual(OptomMahsulot.objects.get(billz_sku="222").narx_dona, 200_000)
        self.assertFalse(OptomMahsulot.objects.filter(nomi="Eski").exists())
        with mock.patch("core.billz.tovarlar", return_value=iter([a, b])):
            n = billz_narx.yangila()
        self.assertEqual((n["yangilandi"], n["qoshildi"]), (2, 0))
