import os
from dotenv import load_dotenv
load_dotenv()

from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/4.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('SECRET_KEY')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv('DEBUG','False') == 'True'

ALLOWED_HOSTS = [
    "kudo.uz",
    "www.kudo.uz",
    "161.97.93.221",
    "localhost",
    "127.0.0.1",
]
# Qo'shimcha hostlar (masalan dev muhit domeni): vergul bilan
ALLOWED_HOSTS += [h.strip() for h in os.getenv('EXTRA_ALLOWED_HOSTS', '').split(',') if h.strip()]

# Admin panelga HTTPS orqali kirishda CSRF uchun ishonchli manzillar: vergul bilan
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv('CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()]

#Application definition

INSTALLED_APPS = [
    
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'corsheaders',
    'core',
    'optom',
]


CORS_ALLOWED_ORIGINS = os.getenv('CORS_ALLOWED_ORIGINS','https://kudo.uz').split(',')



MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'kudo_backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'kudo_backend.wsgi.application'


# Database
# https://docs.djangoproject.com/en/4.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# Password validation
# https://docs.djangoproject.com/en/4.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/4.2/topics/i18n/

LANGUAGE_CODE = 'uz'

TIME_ZONE = 'Asia/Tashkent'

USE_I18N = True
USE_L10N = True
USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/4.2/howto/static-files/

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# Default primary key field type
# https://docs.djangoproject.com/en/4.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ── Buyurtma boti (@KudoBuyurtmalarBot) ─────────────────────────────
ORDER_BOT_TOKEN = os.getenv("ORDER_BOT_TOKEN", "")
ORDER_BOT_USERNAME = os.getenv("ORDER_BOT_USERNAME", "KudoBuyurtmalarBot")
ORDER_BOT_ADMIN_IDS = [int(x) for x in os.getenv("ORDER_BOT_ADMIN_IDS", "").split(",") if x.strip()]
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
SITE_URL = os.getenv("SITE_URL", "https://kudo.uz")

# ── Payme (kalit bo'lmasa o'chiq) ───────────────────────────────────
PAYME_MERCHANT_ID = os.getenv("PAYME_MERCHANT_ID", "")
PAYME_KEY = os.getenv("PAYME_KEY", "")
PAYME_TEST = os.getenv("PAYME_TEST", "True") == "True"

# ── Billz (kalit bo'lmasa o'chiq) ───────────────────────────────────
BILLZ_ENABLED = os.getenv("BILLZ_ENABLED", "False") == "True"
BILLZ_SECRET_TOKEN = os.getenv("BILLZ_SECRET_TOKEN", "")
BILLZ_SHOP_ID = os.getenv("BILLZ_SHOP_ID", "")
BILLZ_API_URL = os.getenv("BILLZ_API_URL", "https://api-admin.billz.ai")
BILLZ_CASHBOX_ID = os.getenv("BILLZ_CASHBOX_ID", "")
BILLZ_PAYMENT_TYPE_ID = os.getenv("BILLZ_PAYMENT_TYPE_ID", "")
BILLZ_SOTUVNI_YOPISH = os.getenv("BILLZ_SOTUVNI_YOPISH", "True") == "True"  # yetkazilganda sotuvni yopish
BILLZ_BRON_KUN = int(os.getenv("BILLZ_BRON_KUN", "30"))
BILLZ_KATALOG_YANGILASH_DAQIQA = int(os.getenv("BILLZ_KATALOG_YANGILASH_DAQIQA", "10"))  # 0 — o'chiq
BILLZ_MOSLASH_ISTISNO = os.getenv("BILLZ_MOSLASH_ISTISNO", "")  # avtomatik bog'lanmaydigan SKU boshlanishlari, vergul bilan
BILLZ_MAHSULOT_YARATISH = os.getenv("BILLZ_MAHSULOT_YARATISH", "False") == "True"  # admin'da qo'shilsa Billz'da ham

# ── Optom (ulgurji) do'kon — docs/OPTOM.md ─────────────────────────
OPTOM_BOT_TOKEN = os.getenv("OPTOM_BOT_TOKEN", "")          # bo'sh bo'lsa ORDER_BOT_TOKEN ishlatiladi
OPTOM_BOT_USERNAME = os.getenv("OPTOM_BOT_USERNAME", "")
OPTOM_WEBAPP_URL = os.getenv("OPTOM_WEBAPP_URL", "")        # bo'sh bo'lsa SITE_URL + /optom
OPTOM_ADMIN_CHAT_ID = os.getenv("OPTOM_ADMIN_CHAT_ID", "")  # tasdiqlovchi admin Telegram ID(lar)i, vergul bilan
OPTOM_ADMIN_URL = os.getenv("OPTOM_ADMIN_URL", "")          # admin panel domeni (bo'sh bo'lsa SITE_URL)
OPTOM_PAYME_MERCHANT_ID = os.getenv("OPTOM_PAYME_MERCHANT_ID", "")
OPTOM_PAYME_KEY = os.getenv("OPTOM_PAYME_KEY", "")
OPTOM_PAYME_TEST = os.getenv("OPTOM_PAYME_TEST", "True") == "True"
OPTOM_PAYME_ACCOUNT = os.getenv("OPTOM_PAYME_ACCOUNT", "ariza_id")
OPTOM_UZUM_SERVICE_ID = os.getenv("OPTOM_UZUM_SERVICE_ID", "")
OPTOM_UZUM_LOGIN = os.getenv("OPTOM_UZUM_LOGIN", "")
OPTOM_UZUM_PASSWORD = os.getenv("OPTOM_UZUM_PASSWORD", "")
OPTOM_UZUM_ACCOUNT = os.getenv("OPTOM_UZUM_ACCOUNT", "ariza_id")
OPTOM_UZUM_TOLOV_URL = os.getenv("OPTOM_UZUM_TOLOV_URL", "")  # {ariza_id} {summa} {tiyin}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"core": {"handlers": ["console"], "level": "INFO"},
                "optom": {"handlers": ["console"], "level": "INFO"}},
}

# ── Admin ko'rinishi ──────────────────────────────────────────────
JAZZMIN_SETTINGS = {
    "site_title": "KUDO admin",
    "site_header": "KUDO",
    "site_brand": "KUDO admin",
    "welcome_sign": "KUDO boshqaruv paneli",
    "changeform_format": "horizontal_tabs",
    "changeform_format_overrides": {"core.mahsulot": "single", "optom.optomariza": "single"},
    # Menyu bo'limlari (core/admin.py dagi ADMIN_BOLIMLARI) va tartibi
    "order_with_respect_to": [
        "savdo", "savdo.buyurtma", "savdo.botmijoz", "savdo.paymetranzaksiya",
        "katalog", "katalog.mahsulot", "katalog.billztovar", "katalog.mahsulotkategoriya", "katalog.avtomobil",
        "optom", "optom.optomariza", "optom.optommijoz", "optom.optommahsulot", "optom.optomchegirma",
        "optom.optomtolov",
        "himoya", "himoya.tasdiqlovchiset", "himoya.telegramfoydalanuvchi",
        "auth",
    ],
    "icons": {
        "savdo": "fas fa-shopping-cart",
        "savdo.buyurtma": "fas fa-receipt",
        "savdo.botmijoz": "fab fa-telegram-plane",
        "savdo.paymetranzaksiya": "fas fa-credit-card",
        "katalog": "fas fa-boxes",
        "katalog.mahsulot": "fas fa-box",
        "katalog.billztovar": "fas fa-link",
        "katalog.mahsulotkategoriya": "fas fa-tags",
        "katalog.avtomobil": "fas fa-car",
        "optom": "fas fa-warehouse",
        "optom.optomariza": "fas fa-file-invoice",
        "optom.optommijoz": "fas fa-user-tie",
        "optom.optommahsulot": "fas fa-table",
        "optom.optomchegirma": "fas fa-percent",
        "optom.optomtolov": "fas fa-money-check",
        "himoya": "fas fa-shield-alt",
        "himoya.tasdiqlovchiset": "fas fa-qrcode",
        "himoya.telegramfoydalanuvchi": "fas fa-user-shield",
        "auth": "fas fa-users-cog",
        "auth.user": "fas fa-user",
        "auth.group": "fas fa-users",
    },
}
# Chap menyu qotirilgan va o'zi alohida scroll bo'ladi; kontent alohida scroll
JAZZMIN_UI_TWEAKS = {
    "sidebar_fixed": True,
    "navbar_fixed": True,
    "sidebar_nav_child_indent": True,
}
