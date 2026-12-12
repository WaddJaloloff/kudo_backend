"""Billz ulanishini tekshirish va Kudo mahsulotlarini Billz tovarlariga moslash.

    python manage.py billz_tekshir            # do'konlar, kassalar, to'lov turlari, SKU holati
    python manage.py billz_tekshir --avto     # SKU bo'sh mahsulotlarga nomi aynan mos Billz tovarining SKU'sini yozadi
"""
from django.core.management.base import BaseCommand

from core import billz
from core.models import Mahsulot, MahsulotVarianti


class Command(BaseCommand):
    help = "Billz ulanishi va SKU moslashuvini tekshiradi"

    def add_arguments(self, parser):
        parser.add_argument("--avto", action="store_true",
                            help="SKU bo'sh mahsulotlarga nomi aynan mos Billz tovari SKU'sini yozish")

    def handle(self, *args, **opts):
        if not billz.yoqilganmi():
            self.stdout.write(self.style.WARNING("BILLZ_ENABLED=False yoki BILLZ_SECRET_TOKEN yo'q (so'rovlar baribir yuboriladi)"))

        self.stdout.write("== Do'konlar (BILLZ_SHOP_ID) ==")
        for s in billz.dokonlar():
            self.stdout.write(f"  {s['id']}  {s.get('name')}")
        self.stdout.write("== Kassalar (BILLZ_CASHBOX_ID) ==")
        for k in billz.kassalar():
            self.stdout.write(f"  {k.get('id')}  {k.get('name')}  shop={k.get('shop_id')}")
        self.stdout.write("== To'lov turlari (BILLZ_PAYMENT_TYPE_ID) ==")
        for t in billz.tolov_turlari():
            self.stdout.write(f"  {t.get('id')}  {t.get('name')}")

        try:
            shop = billz.dokon_id()
        except billz.BillzXato as exc:
            self.stdout.write(self.style.WARNING(str(exc)))
            shop = None

        nomlar = {}
        if opts["avto"]:
            sahifa = 1
            while True:
                data = billz._sorov("GET", "/v2/products", params={"limit": 100, "page": sahifa})
                for p in data.get("products") or []:
                    nomlar.setdefault((p.get("name") or "").strip().lower(), p)
                if sahifa * 100 >= (data.get("count") or 0):
                    break
                sahifa += 1

        self.stdout.write("== Kudo mahsulotlari ==")
        obyektlar = [(m, str(m)) for m in Mahsulot.objects.all()] + \
                    [(v, f"  └ {v}") for v in MahsulotVarianti.objects.select_related("mahsulot", "avtomobil")]
        for obj, nom in obyektlar:
            sku = obj.billz_sku.strip()
            if not sku and opts["avto"]:
                p = nomlar.get((getattr(obj, "amaldagi_nomi", None) or obj.nomi).strip().lower())
                if p and (p.get("sku") or p.get("barcode")):
                    sku = p.get("sku") or p.get("barcode")
                    type(obj).objects.filter(pk=obj.pk).update(billz_sku=sku)
                    nom += "  [avto]"
            if not sku:
                belgi = "—" if isinstance(obj, MahsulotVarianti) else self.style.WARNING("SKU yo'q")
                self.stdout.write(f"{nom}: {belgi}")
                continue
            p = billz.tovar_top(sku)
            if not p:
                self.stdout.write(self.style.ERROR(f"{nom}: SKU {sku} Billz'da topilmadi"))
            else:
                q = billz.qoldiq(p, shop) if shop else "?"
                self.stdout.write(self.style.SUCCESS(f"{nom}: {sku} -> «{p.get('name')}», qoldiq {q}"))
