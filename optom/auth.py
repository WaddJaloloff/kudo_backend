"""Token bilan kirish. Mijoz webview'ga tokenni bir marta kiritadi, keyin u brauzerda saqlanadi va
har so'rovda `X-Optom-Token` sarlavhasida yuboriladi."""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from django.utils import timezone
from rest_framework import authentication, exceptions, permissions
from rest_framework.throttling import SimpleRateThrottle

from .models import OptomMijoz


CHEKLANGAN = "Kirishingiz cheklangan. KUDO menejeriga murojaat qiling."


class OptomFoydalanuvchi:
    """DRF uchun `request.user` o'rnida: mijozni o'rab turadi."""

    is_authenticated = True
    is_anonymous = False

    def __init__(self, mijoz):
        self.mijoz = mijoz


class TokenAuth(authentication.BaseAuthentication):
    def authenticate(self, request):
        token = (request.META.get("HTTP_X_OPTOM_TOKEN") or "").strip()
        if not token:
            return None
        mijoz = OptomMijoz.objects.filter(token=token).first()
        if not mijoz:
            raise exceptions.AuthenticationFailed("Kod noto'g'ri. Iltimos, tekshirib qayta kiriting.")
        if not mijoz.faol:
            raise exceptions.AuthenticationFailed(CHEKLANGAN)
        return OptomFoydalanuvchi(mijoz), token

    def authenticate_header(self, request):
        return "Optom"


class MijozKerak(permissions.BasePermission):
    def has_permission(self, request, view):
        return isinstance(getattr(request, "user", None), OptomFoydalanuvchi)


class KirishThrottle(SimpleRateThrottle):
    """Token taxmin qilishga urinishlarni cheklash (IP bo'yicha)."""

    scope = "optom_kirish"
    rate = "20/hour"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def telegram_tekshir(init_data, bot_token, max_yosh=24 * 3600):
    """Telegram WebApp initData imzosini tekshiradi. To'g'ri bo'lsa user dict, aks holda None."""
    if not init_data or not bot_token:
        return None
    try:
        juftlar = dict(parse_qsl(init_data, strict_parsing=True))
    except ValueError:
        return None
    imzo = juftlar.pop("hash", "")
    satr = "\n".join(f"{k}={v}" for k, v in sorted(juftlar.items()))
    sir = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    kutilgan = hmac.new(sir, satr.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(kutilgan, imzo):
        return None
    if max_yosh and time.time() - int(juftlar.get("auth_date", 0)) > max_yosh:
        return None
    try:
        return json.loads(juftlar.get("user") or "{}") or None
    except ValueError:
        return None


def kirish_qayd(mijoz, init_data, bot_token):
    """Kirishni qayd etadi; Telegram ma'lumoti to'g'ri bo'lsa — xabar yuborish uchun telegram_id bog'lanadi."""
    mijoz.oxirgi_kirish = timezone.now()
    maydonlar = ["oxirgi_kirish"]
    user = telegram_tekshir(init_data, bot_token)
    if user and user.get("id"):
        mijoz.telegram_id = int(user["id"])
        mijoz.telegram_username = f"@{user['username']}" if user.get("username") else ""
        maydonlar += ["telegram_id", "telegram_username"]
    mijoz.save(update_fields=maydonlar)
