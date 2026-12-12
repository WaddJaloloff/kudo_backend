"""Buyurtma botining Telegram Web App sahifalari."""
from django.shortcuts import render
from django.views.decorators.clickjacking import xframe_options_exempt


@xframe_options_exempt  # Telegram Web (brauzer) Web App'ni iframe ichida ochadi
def xarita(request):
    """Xaritadan manzil tanlash: belgi markazda, odam xaritani suradi va "Shu joyni tanlash"ni bosadi."""
    return render(request, "bot/xarita.html")
