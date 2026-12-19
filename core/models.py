
import random
from django.db import models
from django.utils.crypto import get_random_string
from django.db import models



class Avtomobil(models.Model):
    nomi = models.CharField("Avtomobil nomi", max_length=150)
    slug = models.SlugField("URL nomi", unique=True)

    def __str__(self):
        return self.nomi

    class Meta:
        verbose_name = "Avtomobil"
        verbose_name_plural = "Avtomobillar"

class MahsulotKategoriya(models.Model):
    nomi = models.CharField("Kategoriya nomi", max_length=150)
    slug = models.SlugField("URL nomi", unique=True)

    def __str__(self):
        return self.nomi

    class Meta:
        verbose_name = "Kategoriyasi "
        verbose_name_plural = "Kategoriyalari "
        

class Mahsulot(models.Model):

    mahsulot_kategoriyasi = models.ForeignKey(
        MahsulotKategoriya,
        on_delete=models.PROTECT,
        verbose_name="Kategoriyasi ",
        null=True,
        blank=True
    )

    avtomobillar = models.ManyToManyField(
        Avtomobil,
        related_name="mahsulotlar",
        verbose_name="Mashina turi (asosiy mahsulot)",
        blank=True,
        help_text="Asosiy mahsulot ma'lumoti (nom, rasm, narx) shu mashinalar uchun ko'rsatiladi. "
                  "Boshqa mashina uchun farqli nom/rasm/narx bo'lsa — pastdagi «Boshqa mashina turi» orqali qo'shing.",
    )

    nomi = models.CharField("Nomi", max_length=200)
    tavsifi = models.TextField("Tavsifi")
    narx = models.PositiveIntegerField(
        "Narxi (so'm)", null=True, blank=True,
        help_text="Mashina turi varianti uchun alohida narx kiritilmasa, shu narx ishlatiladi",
    )
    billz_sku = models.CharField(
        "Billz SKU", max_length=100, blank=True, default="",
        help_text="Billz'dagi tovar artikuli (SKU) yoki shtrix-kodi — buyurtmada ombor qoldig'i shu tovardan kamayadi",
    )
    billz_qoldiq = models.IntegerField("Billz qoldig'i", null=True, blank=True, editable=False)
    sotuvda = models.BooleanField(
        "Saytda ko'rinadi", default=True, editable=False,
        help_text="Billz'da qoldiq tugasa avtomatik o'chadi, qoldiq kelsa yana yoqiladi",
    )
    # Qayerda sotiladi (admin bir bosishda yoqadi/o'chiradi)
    saytda = models.BooleanField(
        "kudo.uz'da", default=True,
        help_text="Chakana saytda ko'rsatish. Billz'da qoldiq tugasa baribir yashiriladi",
    )
    optomda = models.BooleanField("Optomda", default=False, help_text="Optom do'kon jadvalida ko'rsatish")
    pachka_soni = models.PositiveIntegerField(
        "1 pachkada necha dona", default=1, help_text="Optom uchun. 1 bo'lsa mijoz faqat dona bilan oladi",
    )
    optom_narx = models.PositiveIntegerField(
        "Optom narx (1 dona, so'm)", null=True, blank=True,
        help_text="Bo'sh qolsa — Billz'dagi optom narx, u ham bo'lmasa chakana narx",
    )
    keladi_sana = models.DateField(
        "Qachon keladi", null=True, blank=True,
        help_text="Omborda yo'q bo'lsa optom mijozga ko'rsatiladi: «Omborda yo'q, 25-dekabrda keladi»",
    )
    billzdan = models.BooleanField("Billz'dan avtomatik qo'shilgan", default=False, editable=False)
    yaratilgan_vaqti = models.DateTimeField("Yaratilgan vaqti", auto_now_add=True)

    def __str__(self):
        return self.nomi
    class Meta:
        verbose_name = "Mahsulot "
        verbose_name_plural = "Mahsulotlar "
    
class MahsulotRasmi(models.Model):
    mahsulot = models.ForeignKey(
        Mahsulot,
        on_delete=models.CASCADE,
        related_name="rasmlar",
        verbose_name="Mahsulot "
    )

    rasm = models.ImageField("Rasm", upload_to="products/")
    asosiy = models.BooleanField(default=False)
    yuklangan_vaqti = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.mahsulot.nomi} rasmi"
    
    class Meta:
        verbose_name = "Mahsulot rasmi "
        verbose_name_plural = "Mahsulot rasmlari "

class MahsulotXususiyati(models.Model):
    mahsulot = models.ForeignKey(
        Mahsulot,
        on_delete=models.CASCADE,
        related_name="xususiyatlar",
        verbose_name="Mahsulot "
    )
    sarlavha = models.CharField("Sarlavha", max_length=200)

    def __str__(self):
        return f"{self.mahsulot.nomi} - {self.sarlavha}"

    class Meta:
        verbose_name = "Mahsulot xususiyati "
        verbose_name_plural = "Mahsulot xususiyatlari "


class TelegramFoydalanuvchi(models.Model):
    telegram_id = models.BigIntegerField(unique=True)
    telegram_username = models.CharField(max_length=255, null=True, blank=True)
    telefon_raqam = models.CharField(max_length=20)
    yaratilgan_vaqti = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.telegram_id} - {self.telefon_raqam}"

    class Meta:
        verbose_name = "HimoyaBot foydalanuvchisi"
        verbose_name_plural = "HimoyaBot foydalanuvchilari"


class TasdiqlovchiSet(models.Model):
    soni = models.IntegerField("Etiketka soni")
    yaratilgan_vaqti = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Etiketka "
        verbose_name_plural = "Etiketkalar "



class TasdiqlovchiKod(models.Model):
    tasdiqlovchi_set = models.ForeignKey(
        TasdiqlovchiSet,
        on_delete=models.CASCADE,
        related_name="kodlar"
    )

    code = models.CharField(max_length=6)

    ishlatilgan = models.BooleanField(default=False)

    tekshirgan_user = models.ForeignKey(
        TelegramFoydalanuvchi,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    tekshirilgan_vaqti = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.id} - {self.code}"

    class Meta:
        verbose_name = "Etiketka kod "
        verbose_name_plural = "Etiketka kodlari "


class MahsulotVarianti(models.Model):
    """Mahsulotning aniq mashina turi uchun varianti: o'z rasmi, nomi, tavsifi va narxi."""

    mahsulot = models.ForeignKey(
        Mahsulot, on_delete=models.CASCADE, related_name="variantlar", verbose_name="Mahsulot"
    )
    avtomobil = models.ForeignKey(
        Avtomobil, on_delete=models.CASCADE, related_name="variantlar", verbose_name="Mashina turi"
    )
    nomi = models.CharField("Nomi", max_length=200, blank=True, help_text="Bo'sh qolsa — mahsulot nomi")
    tavsifi = models.TextField("Tavsifi", blank=True, help_text="Bo'sh qolsa — mahsulot tavsifi")
    narx = models.PositiveIntegerField("Narxi (so'm)", null=True, blank=True, help_text="Bo'sh qolsa — mahsulot narxi")
    billz_sku = models.CharField("Billz SKU", max_length=100, blank=True, default="",
                                 help_text="Bo'sh qolsa — mahsulotning Billz SKU'si")
    billz_qoldiq = models.IntegerField("Billz qoldig'i", null=True, blank=True, editable=False)

    def __str__(self):
        return f"{self.mahsulot.nomi} — {self.avtomobil.nomi}"

    @property
    def amaldagi_nomi(self):
        return self.nomi or self.mahsulot.nomi

    @property
    def amaldagi_narx(self):
        return self.narx if self.narx is not None else self.mahsulot.narx

    class Meta:
        verbose_name = "Boshqa mashina turi"
        verbose_name_plural = "Boshqa mashina turlari"
        unique_together = ("mahsulot", "avtomobil")


class MahsulotVariantRasmi(models.Model):
    variant = models.ForeignKey(
        MahsulotVarianti, on_delete=models.CASCADE, related_name="rasmlar", verbose_name="Mashina turi"
    )
    rasm = models.ImageField("Rasm", upload_to="products/variants/")
    tartib = models.PositiveIntegerField("Tartib", default=0)

    def __str__(self):
        return f"{self.variant} rasmi"

    class Meta:
        verbose_name = "Mashina turi rasmi"
        verbose_name_plural = "Mashina turi rasmlari"
        ordering = ["tartib", "id"]


class BotMijoz(models.Model):
    """Buyurtma botidan foydalangan mijoz — status xabarlari va rassilka uchun."""

    telegram_id = models.BigIntegerField("Telegram ID", unique=True)
    telegram_username = models.CharField("Username", max_length=255, blank=True, default="")
    ism = models.CharField("Ism", max_length=200, blank=True, default="")
    telefon = models.CharField("Telefon", max_length=20, blank=True, default="")
    faol = models.BooleanField("Faol", default=True, help_text="Botni bloklagan bo'lsa — o'chadi")
    oxirgi_manzil = models.TextField("Oxirgi manzil", blank=True, default="")
    oxirgi_lat = models.FloatField("Oxirgi latitude", null=True, blank=True)
    oxirgi_lon = models.FloatField("Oxirgi longitude", null=True, blank=True)
    yaratilgan_vaqti = models.DateTimeField("Yaratilgan vaqti", auto_now_add=True)

    def __str__(self):
        return f"{self.ism or self.telegram_username or self.telegram_id}"

    class Meta:
        verbose_name = "BuyurtmaBot foydalanuvchisi"
        verbose_name_plural = "BuyurtmaBot foydalanuvchilari"
        ordering = ["-yaratilgan_vaqti"]


class Buyurtma(models.Model):
    """Mijozdan kelgan buyurtma"""

    HOLAT_CHOICES = [
        ("qoralama", "Qoralama (botda rasmiylashtirilmoqda)"),
        ("yangi", "Yangi"),
        ("qabul_qilindi", "Qabul qilindi"),
        ("tolandi", "To'landi"),
        ("yolda", "Yo'lda"),
        ("yetkazildi", "Yetkazildi"),
        ("bekor_qilindi", "Bekor qilindi"),
    ]
    TOLOV_CHOICES = [
        ("kutilmoqda", "Kutilmoqda"),
        ("tolandi", "To'landi"),
        ("bekor_qilindi", "Bekor qilindi"),
    ]

    ism = models.CharField("Ismi", max_length=200, blank=True, default="")
    telefon = models.CharField("Telefon raqami", max_length=20, blank=True, default="")
    izoh = models.TextField("Izoh", blank=True, default="")
    latitude = models.FloatField("Latitude", null=True, blank=True)
    longitude = models.FloatField("Longitude", null=True, blank=True)
    manzil = models.TextField("Manzil", blank=True, default="")
    mahsulotlar = models.JSONField("Mahsulotlar (JSON)", default=list)
    jami_summa = models.PositiveBigIntegerField("Jami summa (so'm)", default=0)
    holat = models.CharField("Holat", max_length=30, choices=HOLAT_CHOICES, default="yangi")
    tolov_holati = models.CharField("To'lov holati", max_length=20, choices=TOLOV_CHOICES, default="kutilmoqda")

    # Telegram orqali rasmiylashtirish
    token = models.CharField("Bot token", max_length=40, unique=True, null=True, blank=True, editable=False)
    telegram_id = models.BigIntegerField("Telegram ID", null=True, blank=True)
    telegram_username = models.CharField("Telegram username", max_length=255, blank=True, default="")
    bot_qadam = models.CharField("Bot qadami", max_length=20, blank=True, default="", editable=False)
    BILLZ_CHOICES = [
        ("", "Yuborilmagan"),
        ("band", "Bron qilingan (qoldiq kamaygan)"),
        ("sotildi", "Sotuv yopilgan"),
        ("bekor", "Bron bekor qilingan (qoldiq qaytgan)"),
        ("qaytarish_kerak", "Billz'da qo'lda qaytarish kerak"),
        ("xato", "Xato"),
    ]
    billz_holat = models.CharField("Billz holati", max_length=20, choices=BILLZ_CHOICES, blank=True, default="")
    billz_order_id = models.CharField("Billz sotuv ID", max_length=64, blank=True, default="")
    billz_order_number = models.CharField("Billz chek raqami", max_length=32, blank=True, default="")
    billz_xato = models.TextField("Billz xabari", blank=True, default="")
    billz_yangilangan = models.DateTimeField("Billz yangilangan", null=True, blank=True)

    yaratilgan_vaqti = models.DateTimeField("Yaratilgan vaqti", auto_now_add=True)

    def __str__(self):
        return f"#{self.id} — {self.ism or self.telegram_username or 'mijoz'} ({self.telefon})"

    class Meta:
        verbose_name = "Buyurtma"
        verbose_name_plural = "Buyurtmalar"
        ordering = ["-yaratilgan_vaqti"]


class PaymeTranzaksiya(models.Model):
    """Payme Merchant API tranzaksiyasi."""

    HOLAT_YARATILDI = 1
    HOLAT_BAJARILDI = 2
    HOLAT_BEKOR = -1
    HOLAT_BEKOR_BAJARILGANDAN_KEYIN = -2

    payme_id = models.CharField(max_length=50, unique=True)
    buyurtma = models.ForeignKey(Buyurtma, on_delete=models.PROTECT, related_name="payme_tranzaksiyalar")
    summa = models.PositiveBigIntegerField("Summa (tiyin)")
    holat = models.IntegerField(default=HOLAT_YARATILDI)
    payme_vaqti = models.BigIntegerField(default=0)
    yaratilgan_vaqti = models.BigIntegerField(default=0)
    bajarilgan_vaqti = models.BigIntegerField(default=0)
    bekor_vaqti = models.BigIntegerField(default=0)
    sabab = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"Payme {self.payme_id} — #{self.buyurtma_id}"

    class Meta:
        verbose_name = "Payme tranzaksiyasi"
        verbose_name_plural = "Payme tranzaksiyalari"


class BillzTovar(models.Model):
    """Billz katalogidagi tovar nusxasi — saytdagi mahsulot yoki mashina turi bilan bog'lash uchun."""

    billz_id = models.CharField("Billz ID", max_length=64, unique=True)
    nomi = models.CharField("Nomi", max_length=500)
    sku = models.CharField("SKU", max_length=200, blank=True, default="")
    barcode = models.CharField("Shtrix-kod", max_length=200, blank=True, default="")
    narx = models.PositiveIntegerField("Chakana narx", default=0)
    optom_narx = models.PositiveIntegerField("Optom narx (Billz)", default=0)
    qoldiq = models.IntegerField("Qoldiq", default=0)
    rasm_url = models.URLField("Rasm", max_length=500, blank=True, default="")
    mahsulot = models.ForeignKey(
        Mahsulot, on_delete=models.SET_NULL, null=True, blank=True, related_name="billz_tovarlar",
        verbose_name="Saytdagi mahsulot",
    )
    avtomobillar = models.ManyToManyField(
        Avtomobil, blank=True, related_name="billz_tovarlar", verbose_name="Mashina turlari",
        help_text="Bu tovar saytdagi mahsulotning qaysi mashina turlari uchun. Bo'sh — butun mahsulot uchun",
    )
    izoh = models.CharField("Bog'lash izohi", max_length=300, blank=True, default="")
    billzda_bor = models.BooleanField("Billz'da bor", default=True)
    yangilangan = models.DateTimeField("Yangilangan", null=True, blank=True)

    def __str__(self):
        return f"{self.nomi} ({self.kalit or '—'})"

    @property
    def kalit(self):
        """Saytdagi billz_sku ga yoziladigan qiymat: shtrix-kod (Billz'da noyob), bo'lmasa SKU.
        (Prod Billz'da bir xil SKU'li turli tovarlar bor, shtrix-kod esa takrorlanmaydi.)"""
        return (self.barcode or self.sku).strip()

    class Meta:
        verbose_name = "Billz tovari"
        verbose_name_plural = "Billz tovarlari (bog'lash)"
        ordering = ["nomi"]
