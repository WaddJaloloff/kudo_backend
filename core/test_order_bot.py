"""Buyurtma botining raqam va manzil qadamlari (Telegram chaqiruvlari soxtalashtirilgan)."""
import importlib
import json
import sys
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase, override_settings

from optom.models import OptomMijoz as BotMijoz

from .models import Buyurtma

TG_ID = 555


def xabar(content_type="text", **kw):
    m = SimpleNamespace(chat=SimpleNamespace(id=TG_ID, type="private"),
                        from_user=SimpleNamespace(id=TG_ID, username="u", first_name="Ali", last_name=None),
                        content_type=content_type, text=kw.pop("text", None))
    for k, v in kw.items():
        setattr(m, k, v)
    return m


@override_settings(ORDER_BOT_TOKEN="1:test", SITE_URL="https://kudo.test")
class OrderBotTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with override_settings(ORDER_BOT_TOKEN="1:test", SITE_URL="https://kudo.test"):
            sys.modules.pop("bot.order_bot", None)
            cls.ob = importlib.import_module("bot.order_bot")

    def setUp(self):
        self.yuborildi = []
        p = mock.patch.multiple(self.ob.bot,
                                send_message=mock.Mock(side_effect=lambda c, t, **k: self.yuborildi.append(t)),
                                send_location=mock.Mock(), send_chat_action=mock.Mock())
        p.start()
        self.addCleanup(p.stop)
        g = mock.patch.object(self.ob, "manzil_nomi", return_value="Toshkent, Chilonzor tumani, 1-uy")
        self.geokod = g.start()
        self.addCleanup(g.stop)
        self.b = Buyurtma.objects.create(holat="qoralama", telegram_id=TG_ID, bot_qadam="telefon", token="t1")

    def qadam(self):
        self.b.refresh_from_db()
        return self.b.bot_qadam

    def test_raqam_matn_bilan(self):
        self.ob.text(xabar(text="(90) 007-71-19"))
        self.assertEqual(self.qadam(), "manzil")
        self.assertEqual(self.b.telefon, "+998900077119")
        self.assertEqual(BotMijoz.objects.get(telegram_id=TG_ID).telefon, "+998900077119")

    def test_xorijiy_raqam_rad_etiladi(self):
        self.ob.text(xabar(text="+7 916 123 45 67"))
        self.assertEqual(self.qadam(), "telefon")
        self.assertIn("O'zbekiston raqamlarini", self.yuborildi[-1])

    def test_kontakt_998siz(self):
        c = SimpleNamespace(user_id=TG_ID, phone_number="998900077119", first_name="Ali", last_name="")
        self.ob.contact(xabar("contact", contact=c))
        self.assertEqual(self.qadam(), "manzil")
        self.assertEqual(self.b.telefon, "+998900077119")

    def test_xorijiy_kontakt(self):
        c = SimpleNamespace(user_id=TG_ID, phone_number="+79161234567", first_name="Ali", last_name="")
        self.ob.contact(xabar("contact", contact=c))
        self.assertEqual(self.qadam(), "telefon")

    def test_xaritadan_tanlash_va_moljal(self):
        Buyurtma.objects.filter(pk=self.b.pk).update(bot_qadam="manzil")
        d = SimpleNamespace(data=json.dumps({"lat": 41.31, "lon": 69.28}))
        self.ob.web_app_data(xabar("web_app_data", web_app_data=d))
        self.assertEqual(self.qadam(), "manzil_ok")
        self.ob.bot.send_location.assert_not_called()
        self.geokod.assert_called_once_with(41.31, 69.28)
        self.assertIn("Toshkent, Chilonzor tumani, 1-uy", self.yuborildi[-1])
        self.ob.text(xabar(text="5-xonadon, maktab yonida"))
        self.assertEqual(self.qadam(), "tasdiq")
        self.assertEqual((self.b.latitude, self.b.manzil),
                         (41.31, "Toshkent, Chilonzor tumani, 1-uy, 5-xonadon, maktab yonida"))

    def test_manzil_topilmasa(self):
        Buyurtma.objects.filter(pk=self.b.pk).update(bot_qadam="manzil")
        self.geokod.return_value = ""
        self.ob.location(xabar("location", location=SimpleNamespace(latitude=40.1, longitude=65.3)))
        self.assertIn("Joylashuvingiz qabul qilindi", self.yuborildi[-1])

    def test_hozirgi_joy_ha_va_boshqa_joy(self):
        Buyurtma.objects.filter(pk=self.b.pk).update(bot_qadam="manzil")
        self.ob.location(xabar("location", location=SimpleNamespace(latitude=40.1, longitude=65.3)))
        self.assertEqual(self.qadam(), "manzil_ok")
        self.ob.text(xabar(text=self.ob.BOSHQA_JOY))
        self.assertEqual(self.qadam(), "manzil")
        self.ob.location(xabar("location", location=SimpleNamespace(latitude=40.2, longitude=65.4)))
        self.ob.text(xabar(text=self.ob.HA_SHU_JOY))
        self.assertEqual(self.qadam(), "tasdiq")
        self.assertEqual((self.b.latitude, self.b.longitude, self.b.manzil),
                         (40.2, 65.4, "Toshkent, Chilonzor tumani, 1-uy"))

    def test_yozma_manzil(self):
        Buyurtma.objects.filter(pk=self.b.pk).update(bot_qadam="manzil")
        self.ob.text(xabar(text=self.ob.YOZAMAN))
        self.assertEqual(self.qadam(), "manzil")
        self.ob.text(xabar(text="Chilonzor 9, 12-uy"))
        self.assertEqual(self.qadam(), "tasdiq")
        self.assertIsNone(self.b.latitude)
        self.assertEqual(self.b.manzil, "Chilonzor 9, 12-uy")
