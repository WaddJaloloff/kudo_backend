from django.db import migrations

POGONALAR = [(10_000_000, 3), (20_000_000, 5), (30_000_000, 7)]


def qosh(apps, schema_editor):
    C = apps.get_model("optom", "OptomChegirma")
    for summa, foiz in POGONALAR:
        C.objects.get_or_create(min_summa=summa, defaults={"foiz": foiz})


class Migration(migrations.Migration):
    dependencies = [("optom", "0001_initial")]
    operations = [migrations.RunPython(qosh, migrations.RunPython.noop)]
