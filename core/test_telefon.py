from django.test import SimpleTestCase, TestCase

from .telefon import uz_telefon


class UzTelefonTests(SimpleTestCase):
    def test_turli_yozuvlar_bir_formatga(self):
        for kirish in [
            "+998900077119", "998900077119", "+998 90 007 71 19", "+998 (90) 007-71-19",
            "(90) 007-71-19", "90-007-71-19", "900077119", "90 007 71 19", "0900077119",
            "8 90 007 71 19", "00998900077119", " +998-90-007-7119 ", "+90 007 71 19",
        ]:
            with self.subTest(kirish=kirish):
                self.assertEqual(uz_telefon(kirish), ("+998900077119", None))

    def test_xorijiy(self):
        for kirish in ["+7 916 123 45 67", "79161234567", "+90 532 123 45 67", "+1 202 555 0143", "+992 93 123 4567"]:
            with self.subTest(kirish=kirish):
                self.assertEqual(uz_telefon(kirish), (None, "xorijiy"))

    def test_notogri(self):
        for kirish in ["", "salom", "12345", "90 007 71", "+998 90 007 71", "+998 10 007 71 19", "1900077119"]:
            with self.subTest(kirish=kirish):
                self.assertEqual(uz_telefon(kirish)[0], None)
                self.assertEqual(uz_telefon(kirish)[1], "notogri")


class BotXaritaSahifasi(TestCase):
    def test_sahifa_ochiladi(self):
        r = self.client.get("/api/bot/xarita/?lat=41.3&lon=69.2")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Shu joyni tanlash")
        self.assertNotIn("X-Frame-Options", r.headers)


class ManzilMatniTests(SimpleTestCase):
    def test_toshkent(self):
        from .geokod import manzil_matni
        a = {'house_number': '1', 'locality': 'Chilonzor 9 kvartal', 'neighbourhood': 'Chilonzor-9',
             'suburb': 'Chilonzor', 'district': 'Chilonzor Tumani', 'city': 'Toshkent', 'country': 'Oʻzbekiston'}
        self.assertEqual(manzil_matni(a), "Toshkent, Chilonzor tumani, Chilonzor 9 kvartal, 1-uy")

    def test_samarqand_moljal_bilan(self):
        from .geokod import manzil_matni
        a = {'amenity': 'Ipak Yoli banki', 'house_number': '18', 'road': "Amir Temur ko'chasi",
             'neighbourhood': 'Ko‘ksaroy mahallasi', 'city': 'Samarqand shahri', 'state': 'Samarqand viloyati'}
        self.assertEqual(manzil_matni(a), "Samarqand shahri, Ko‘ksaroy mahallasi, Amir Temur ko'chasi, "
                                          "18-uy, Ipak Yoli banki yonida")

    def test_bosh(self):
        from .geokod import manzil_matni
        self.assertEqual(manzil_matni(None), "")
