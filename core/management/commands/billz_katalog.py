"""Billz katalogini olib, saytdagi mahsulotlarga bog'laydi va qoldig'i tugaganlarini yashiradi.

    python manage.py billz_katalog
"""
from django.core.management.base import BaseCommand

from core import billz_katalog


class Command(BaseCommand):
    help = "Billz tovarlarini yangilaydi va saytdagi mahsulotlarga bog'laydi"

    def handle(self, *args, **opts):
        n = billz_katalog.yangila()
        self.stdout.write(self.style.SUCCESS(
            f"{n['jami']} tovar: {n['yangi']} yangi, {n['boglandi']} avtomatik bog'landi, "
            f"{n['boglanmagan']} bog'lanmagan, {n['yashirildi']} mahsulot yashirin (qoldiq 0)"))
