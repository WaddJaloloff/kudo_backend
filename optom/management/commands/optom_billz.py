from django.core.management.base import BaseCommand

from optom import billz_narx


class Command(BaseCommand):
    help = "Optom jadvalidagi narx, qoldiq va rasmlarni Billz'dan yangilaydi"

    def add_arguments(self, parser):
        parser.add_argument("--qoshmaslik", action="store_true", help="Jadvalda yo'q Billz tovarlarini qo'shmaslik")

    def handle(self, *args, **opts):
        n = billz_narx.yangila(yangilarini_qosh=not opts["qoshmaslik"])
        self.stdout.write(str(n))
