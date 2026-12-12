from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Buyurtma


@receiver(pre_save, sender=Buyurtma)
def _eski_holat(sender, instance, **kwargs):
    if instance.pk:
        eski = Buyurtma.objects.filter(pk=instance.pk).values("holat", "tolov_holati").first() or {}
        instance._eski_holat = eski.get("holat")
        instance._eski_tolov = eski.get("tolov_holati")
    else:
        instance._eski_holat = instance._eski_tolov = None


@receiver(post_save, sender=Buyurtma)
def _holat_ozgardi(sender, instance, created, **kwargs):
    from . import billz
    from .telegram_notify import send_status_update

    eski = getattr(instance, "_eski_holat", None)
    # qoralama -> yangi: tasdiq xabarini botning o'zi yuboradi
    if not created and eski and eski != instance.holat and eski != "qoralama":
        send_status_update(instance.pk, instance.holat)

    # Ombor: tasdiqlanganda bron (minus), bekor qilinganda qaytarish (plus), yetkazilganda sotuv
    if eski != instance.holat and instance.holat != "qoralama":
        billz.holat_ozgardi(instance.pk)
