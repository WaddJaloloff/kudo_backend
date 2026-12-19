from unittest import mock

from django.test import override_settings

from . import billz_katalog
from . import billz_moslash
from .models import Avtomobil, BillzTovar, Mahsulot, MahsulotVarianti
from .pricing import SavatXatosi, hisobla
from .tests import BaseData

SHOP = "shop1"


def tovar(pid, nomi, sku="", qoldiq=5, narx=100000, barcode=""):
    return {"id": pid, "name": nomi, "sku": sku, "barcode": barcode,
            "shop_measurement_values": [{"shop_id": SHOP, "active_measurement_value": qoldiq}],
            "shop_prices": [{"shop_id": SHOP, "retail_price": narx}]}


@override_settings(BILLZ_ENABLED=True, BILLZ_SECRET_TOKEN="t", BILLZ_SHOP_ID=SHOP, BILLZ_KATALOG_YANGILASH_DAQIQA=0)
class BillzKatalogTests(BaseData):
    def yangila(self, tovarlar):
        with mock.patch("core.billz.tovarlar", return_value=iter(tovarlar)):
            return billz_katalog.yangila()

    def test_auto_link_by_sku_and_by_name(self):
        self.kolodka.billz_sku = "KL-1"
        self.kolodka.save()
        n = self.yangila([tovar("b1", "Boshqa nom", sku="KL-1", qoldiq=3),
                          tovar("b2", "  moy ", sku="MOY-9", qoldiq=7),
                          tovar("b3", "Billz'dagi yangi tovar", sku="NEW-1")])
        self.assertEqual(n["boglandi"], 2)
        self.assertEqual(n["boglanmagan"], 1)
        self.kolodka.refresh_from_db()
        self.moy.refresh_from_db()
        self.assertEqual(self.kolodka.billz_qoldiq, 3)
        self.assertEqual((self.moy.billz_sku, self.moy.billz_qoldiq), ("MOY-9", 7))
        self.assertEqual(BillzTovar.objects.get(billz_id="b2").mahsulot, self.moy)

    def test_out_of_stock_product_hidden_and_returns(self):
        self.moy.billz_sku = "MOY-9"
        self.moy.save()
        self.yangila([tovar("b2", "Moy", sku="MOY-9", qoldiq=0)])
        ids = [p["id"] for p in self.c.get("/api/products/").json()]
        self.assertNotIn(self.moy.id, ids)
        self.assertIn(self.kolodka.id, ids)  # Billz bilan bog'lanmagan — ko'rinadi
        with self.assertRaises(SavatXatosi):
            hisobla([{"id": self.moy.id, "soni": 1}])

        self.yangila([tovar("b2", "Moy", sku="MOY-9", qoldiq=2)])
        ids = [p["id"] for p in self.c.get("/api/products/").json()]
        self.assertIn(self.moy.id, ids)
        with self.assertRaisesMessage(SavatXatosi, "faqat 2 dona"):
            hisobla([{"id": self.moy.id, "soni": 3}])

    def test_sku_missing_in_billz_hides_product(self):
        self.moy.billz_sku = "YOQ-1"
        self.moy.save()
        self.yangila([])
        self.moy.refresh_from_db()
        self.assertFalse(self.moy.sotuvda)

    def test_variant_out_of_stock_removes_only_that_car(self):
        # self.m: asosiy (Cobalt, Nexia 3) + Cobalt varianti
        v = MahsulotVarianti.objects.get(mahsulot=self.m, avtomobil=self.cobalt)
        v.billz_sku = "AM-COB"
        v.save()
        self.m.billz_sku = "AM"
        self.m.save()
        self.yangila([tovar("x1", "Amortizator", sku="AM", qoldiq=4),
                      tovar("x2", "Amortizator Cobalt", sku="AM-COB", qoldiq=0)])
        data = self.c.get(f"/api/products/{self.m.id}/").json()
        self.assertEqual(data["avtomobillar"], ["Nexia 3"])
        with self.assertRaisesMessage(SavatXatosi, "tugagan"):
            hisobla([{"id": self.m.id, "soni": 1, "mashina_turi": "Cobalt"}])
        hisobla([{"id": self.m.id, "soni": 1, "mashina_turi": "Nexia 3"}])

    def test_manual_link_and_create_product(self):
        self.yangila([tovar("b9", "Shrus", sku="SH-1", qoldiq=6, narx=250000)])
        t = BillzTovar.objects.get(billz_id="b9")
        t.mahsulot = self.kolodka
        t.save()
        billz_katalog.bogla(t)
        self.kolodka.refresh_from_db()
        self.assertEqual((self.kolodka.billz_sku, self.kolodka.billz_qoldiq), ("SH-1", 6))

        t2 = BillzTovar.objects.create(billz_id="b10", nomi="Yangi detal", sku="YD-1", narx=50000, qoldiq=3)
        m = billz_katalog.mahsulot_yarat(t2)
        self.assertEqual((m.nomi, m.narx, m.billz_sku, m.billz_qoldiq, m.sotuvda), ("Yangi detal", 50000, "YD-1", 3, True))

    @override_settings(BILLZ_MAHSULOT_YARATISH=True)
    def test_admin_product_created_in_billz(self):
        m = Mahsulot.objects.create(nomi="Yangi filtr", tavsifi="t", narx=40000)
        with mock.patch("core.billz._sorov", return_value={"status_code": 200, "data": {"id": "bz-new"}}) as s, \
                mock.patch("core.billz_katalog._majburiy_maydonlar", return_value={"product_type_id": "tur"}):
            t = billz_katalog.billzda_yarat(m)
        body = s.call_args.kwargs["json"]
        self.assertEqual(body["product_type_id"], "tur")
        self.assertEqual(len(body["barcode"]), 13)
        self.assertEqual((body["name"], body["sku"]), ("Yangi filtr", f"KUDO-{m.pk}"))
        self.assertEqual(body["shop_prices"], [{"shop_id": SHOP, "retail_price": 40000}])
        m.refresh_from_db()
        self.assertEqual((m.billz_sku, m.billz_qoldiq, m.sotuvda), (body["barcode"], 0, False))
        self.assertEqual(body["sku"], f"KUDO-{m.pk}")
        self.assertEqual(t.mahsulot, m)

    def test_russian_name_links_product_and_car(self):
        spark = Avtomobil.objects.create(nomi="Spark", slug="spark")
        nexia = Avtomobil.objects.create(nomi="Nexia", slug="nexia")
        amo = Mahsulot.objects.create(nomi="Amortizator oldi", tavsifi="t")
        amo.avtomobillar.set([spark, nexia])
        n = self.yangila([tovar("r1", "КУДО  Амортизатор Нексия передний", sku="-94187439", barcode="200001", qoldiq=0),
                          tovar("r2", "КУДО амортизатор Спарк передний комп", sku="95032447", barcode="200002", qoldiq=3),
                          tovar("r3", "KUDO Рычаг Cobalt левый", sku="95940539", barcode="200003")])
        self.assertEqual(n["boglandi"], 2)
        r3 = BillzTovar.objects.get(billz_id="r3")
        # mos kelmagan tovar alohida mahsulot bo'lib qo'shiladi (saytda ham, optomda ham o'chiq)
        self.assertTrue(r3.mahsulot.billzdan)
        self.assertFalse(r3.mahsulot.saytda)
        self.assertFalse(r3.mahsulot.optomda)
        self.assertIn("mahsulot turi yo'q", r3.izoh)
        v = MahsulotVarianti.objects.get(mahsulot=amo, avtomobil=nexia)
        self.assertEqual((v.billz_sku, v.billz_qoldiq), ("200001", 0))
        data = self.c.get(f"/api/products/{amo.id}/").json()
        self.assertEqual(data["avtomobillar"], ["Spark"])
        # qo'lda qayta bog'lash: r2 endi butun mahsulot uchun -> variantdagi kalit tozalanadi
        r2 = BillzTovar.objects.get(billz_id="r2")
        r2.avtomobillar.clear()
        billz_katalog.bogla(r2)
        self.assertEqual(MahsulotVarianti.objects.get(mahsulot=amo, avtomobil=spark).billz_sku, "")
        amo.refresh_from_db()
        self.assertEqual(amo.billz_sku, "200002")


class BillzMoslashTests(BaseData):
    MASH = {"Amortizator oldi": {"Nexia", "Nexia 3", "Spark"}, "Granata tashqi": {"Nexia SOHC", "Nexia DOHC", "Spark"},
            "Benzonasos motorchik": {"Nexia", "Matiz"}, "Benzonasos Damas": {"Damas"},
            "Svecha 3 kontakt": {"Nexia", "Damas", "Tico"}}

    def test_cases(self):
        m = billz_moslash.mosla
        self.assertEqual(m("KUDO Амортизатор Нексия 3 передний комп", self.MASH)[:2], ("Amortizator oldi", ["Nexia 3"]))
        self.assertEqual(m("КУДО  Граната наружная Нексия донс", self.MASH)[:2], ("Granata tashqi", ["Nexia DOHC"]))
        self.assertEqual(m("Кудо Бензонасос Нексия/Матиз", self.MASH)[:2], ("Benzonasos motorchik", ["Nexia", "Matiz"]))
        self.assertEqual(m("Кудо Бензонасос Дамас", self.MASH)[:2], ("Benzonasos Damas", ["Damas"]))
        nomi, mash, _ = m("Кудо Свеча TICO/DAMAS/NEXIA SONS 3 контакт", self.MASH)
        self.assertEqual((nomi, set(mash)), ("Svecha 3 kontakt", {"Tico", "Damas", "Nexia"}))
        self.assertIsNone(m("KUDO Рычаг Cobalt левый", self.MASH)[0])
