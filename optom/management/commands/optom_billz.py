from django.core.management.base import BaseCommand

from core import billz_katalog
from optom import katalog


class Command(BaseCommand):
    help = "Billz katalogini yangilaydi (bog'lanmagan tovarlar mahsulot bo'lib qo'shiladi) va optom jadvalini qayta tuzadi"

    def add_arguments(self, parser):
        parser.add_argument("--billzsiz", action="store_true", help="Billz'ga murojaat qilmasdan faqat optomni qayta tuzish")

    def handle(self, *args, **opts):
        if not opts["billzsiz"]:
            self.stdout.write(str(billz_katalog.yangila()))
        self.stdout.write(f"optom faol qatorlar: {katalog.hammasini_sinxronla()}")
