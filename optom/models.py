"""Optom (ulgurji) savdo: token orqali kiradigan mijozlar, optom katalog, arizalar.

Oqim (batafsil: docs/OPTOM.md):
  admin mijoz yaratadi (faqat ism) -> 24 belgili token avtomatik -> mijoz botdagi webview'da tokenni
  kiritadi -> jadvaldan miqdor tanlaydi -> ARIZA (yangi) -> admin ko'radi, o'zgartiradi, izoh yozadi ->
  mijozga yuboriladi -> mijoz o'zgarishlarni ko'rib tasdiqlaydi (yoki izoh bilan qaytaradi) ->
  to'lov (Payme / Uzum) -> Billz'da qoldiq kamayadi.
"""
import secrets
import string

from django.db import models
from django.utils import timezone

TOKEN_BELGILARI = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
TOKEN_UZUNLIGI = 24


def yangi_token():
    """24 belgili tushunarsiz, takrorlanmas token (chalkash belgilar — 0/O, 1/l/I — yo'q)."""
    while True:
        t = "".join(secrets.choice(TOKEN_BELGILARI) for _ in range(TOKEN_UZUNLIGI))
        if not OptomMijoz.objects.filter(token=t).exists():
            return t


def som(n):
    return f"{int(n or 0):,}".replace(",", " ") + " so'm"


class OptomMijoz(models.Model):
    """Mijoz — bitta jadvalda ikki xil yozuv bo'ladi va token kiritilganda ular bittaga birlashadi:
      * Token: admin yaratadi (ma'lumotsiz). Mijoz hali kodini kiritmagan.
      * Foydalanuvchi: buyurtma boti yoki optom botidan yozgan Telegram foydalanuvchi (tokensiz).
    Foydalanuvchi tokenni kiritganda uning ma'lumotlari token yozuviga ko'chadi va bitta mijoz bo'ladi.
    Telefon, ism va manzil bot savollariga javobdan va buyurtmalardan avtomatik to'ldiriladi."""

    ism = models.CharField("Nomi / firma", max_length=200, blank=True, default="",
                           help_text="Ixtiyoriy. Bo'sh qolsa — mijoz botda yozgan ism ko'rinadi")
    telefon = models.CharField("Telefon", max_length=20, blank=True, default="")
    izoh = models.TextField("Ichki izoh", blank=True, default="", help_text="Faqat adminlar ko'radi")
    token = models.CharField("Kirish tokeni", max_length=40, unique=True, null=True, blank=True, default=None,
                             editable=False)
    faol = models.BooleanField("Faol (kira oladi)", default=True,
                               help_text="Belgini olib tashlasangiz — mijoz token bilan kira olmaydi, ochiq oynasi ham yopiladi")
    telegram_id = models.BigIntegerField("Telegram ID", null=True, blank=True, editable=False, db_index=True)
    telegram_username = models.CharField("Telegram", max_length=255, blank=True, default="", editable=False)
    oxirgi_kirish = models.DateTimeField("Oxirgi kirish", null=True, blank=True, editable=False)
    # Botda mijozning o'zi javob beradi (kod bog'langach bot so'raydi) va buyurtmalardan
    kontakt_ism = models.CharField("Ismi (botdan)", max_length=200, blank=True, default="")
    manzil = models.CharField("Manzil (botdan)", max_length=500, blank=True, default="")
    oxirgi_lat = models.FloatField("Oxirgi latitude", null=True, blank=True, editable=False)
    oxirgi_lon = models.FloatField("Oxirgi longitude", null=True, blank=True, editable=False)
    bot_qadam = models.CharField("Botdagi savol", max_length=20, blank=True, default="", editable=False)
    buyurtma_botda = models.BooleanField("Buyurtma botida", default=False, editable=False)
    bot_faol = models.BooleanField("Botni bloklamagan", default=True, editable=False)
    yaratilgan_vaqti = models.DateTimeField("Yaratilgan", auto_now_add=True)

    def save(self, *args, **kwargs):
        # Admin yaratgan yozuv — token; bot foydalanuvchisi (telegram_id bilan) tokensiz yaratiladi
        if self._state.adding and not self.token and not self.telegram_id:
            self.token = yangi_token()
        super().save(*args, **kwargs)

    @property
    def nomi(self):
        return self.ism or self.kontakt_ism or self.telegram_username or (
            f"Telegram {self.telegram_id}" if self.telegram_id else f"Token {(self.token or '')[:4]}…")

    @property
    def turi(self):
        if self.token and self.telegram_id:
            return "mijoz"
        return "token" if self.token else "foydalanuvchi"

    def __str__(self):
        return self.nomi

    @classmethod
    def telegramdan(cls, tg_id, username="", ism=""):
        """Telegram foydalanuvchisi yozuvini topadi (tokenlisi ustun) yoki tokensiz yaratadi."""
        m = cls.objects.filter(telegram_id=tg_id).order_by(models.F("token").asc(nulls_last=True), "pk").first()
        if not m:
            m = cls(telegram_id=tg_id, kontakt_ism=(ism or "")[:200])
        if username:
            m.telegram_username = username
        if ism and not m.kontakt_ism:
            m.kontakt_ism = ism[:200]
        m.save()
        return m

    def birlashtir(self):
        """Token Telegram'ga bog'langach: shu Telegram'dagi tokensiz foydalanuvchi yozuvini shunga qo'shadi."""
        if not self.telegram_id:
            return
        maydonlar = ["telefon", "kontakt_ism", "manzil", "oxirgi_lat", "oxirgi_lon", "telegram_username"]
        for f in OptomMijoz.objects.filter(telegram_id=self.telegram_id, token__isnull=True).exclude(pk=self.pk):
            for k in maydonlar:
                if not getattr(self, k) and getattr(f, k):
                    setattr(self, k, getattr(f, k))
            self.buyurtma_botda = self.buyurtma_botda or f.buyurtma_botda
            self.bot_faol = f.bot_faol if f.buyurtma_botda else self.bot_faol
            if f.izoh:
                self.izoh = (self.izoh + "\n" + f.izoh).strip()
            f.xabarlar.update(mijoz=self)
            f.delete()
        self.save()

    class Meta:
        verbose_name = "Optom mijoz"
        verbose_name_plural = "Optom mijozlar"
        ordering = ["-yaratilgan_vaqti"]


class OptomMahsulot(models.Model):
    """Optom jadvalidagi bitta qator. Saytdagi mahsulotga bog'lansa — rasm va Billz SKU o'shandan olinadi."""

    mahsulot = models.ForeignKey(
        "core.Mahsulot", on_delete=models.SET_NULL, null=True, blank=True, related_name="optom",
        verbose_name="Saytdagi mahsulot",
    )
    variant = models.ForeignKey(
        "core.MahsulotVarianti", on_delete=models.SET_NULL, null=True, blank=True, related_name="optom",
        verbose_name="Mashina turi",
    )
    nomi = models.CharField("Nomi", max_length=200)
    rasm = models.ImageField("Rasm", upload_to="optom/", blank=True,
                             help_text="Bo'sh qolsa — saytdagi mahsulotning asosiy rasmi")
    narx_dona = models.PositiveIntegerField("Optom narx (1 dona, so'm)")
    pachka_soni = models.PositiveIntegerField("1 pachkada necha dona", default=1)
    billz_sku = models.CharField("Billz SKU", max_length=100, blank=True, default="",
                                 help_text="Bo'sh qolsa — saytdagi mahsulotning Billz SKU'si")
    faol = models.BooleanField("Jadvalda ko'rinadi", default=True)
    tartib = models.PositiveIntegerField("Tartib", default=0)
    rasm_url = models.URLField("Billz rasmi", max_length=500, blank=True, default="")
    billz_qoldiq = models.IntegerField("Billz qoldig'i (dona)", null=True, blank=True)
    billz_yangilangan = models.DateTimeField("Billz'dan yangilangan", null=True, blank=True)
    keladi_sana = models.DateField(
        "Qachon keladi", null=True, blank=True,
        help_text="Omborda yo'q bo'lsa mijozga ko'rsatiladi: «Omborda yo'q, 25-dekabrda keladi»",
    )

    def __str__(self):
        return self.nomi

    @property
    def omborda(self):
        return self.billz_qoldiq is None or self.billz_qoldiq > 0

    @property
    def pachka_narx(self):
        return self.narx_dona * self.pachka_soni

    def rasm_obj(self):
        if self.rasm:
            return self.rasm
        if self.mahsulot_id:
            rasmlar = list(self.mahsulot.rasmlar.all())
            asosiy = next((r for r in rasmlar if r.asosiy), rasmlar[0] if rasmlar else None)
            return asosiy.rasm if asosiy else None
        return None

    def rasm_manzil(self, request=None):
        """Rasm uchun to'liq URL: o'zimizdagi rasm, bo'lmasa saytdagi, bo'lmasa Billz'dagi."""
        f = self.rasm_obj()
        if f:
            return request.build_absolute_uri(f.url) if request else f.url
        return self.rasm_url or None

    def amaldagi_sku(self):
        if self.billz_sku:
            return self.billz_sku.strip()
        return (self.mahsulot.billz_sku or "").strip() if self.mahsulot_id else ""

    class Meta:
        verbose_name = "Optom mahsulot"
        verbose_name_plural = "Optom mahsulotlar (jadval)"
        ordering = ["tartib", "nomi"]


class OptomChegirma(models.Model):
    min_summa = models.PositiveBigIntegerField("Xarid summasi (dan, so'm)", unique=True)
    foiz = models.PositiveSmallIntegerField("Chegirma, %")

    def __str__(self):
        return f"{som(self.min_summa)} dan — {self.foiz}%"

    class Meta:
        verbose_name = "Chegirma pog'onasi"
        verbose_name_plural = "Chegirma pog'onalari"
        ordering = ["min_summa"]


def chegirma_foizi(summa):
    """Summaga mos eng katta pog'ona foizi (0 — chegirma yo'q)."""
    p = OptomChegirma.objects.filter(min_summa__lte=summa).order_by("-min_summa").first()
    return p.foiz if p else 0


class OptomAriza(models.Model):
    YANGI = "yangi"
    KORILMOQDA = "korilmoqda"
    MIJOZDA = "mijozda"
    QAYTARILDI = "qaytarildi"
    TASDIQLANDI = "tasdiqlandi"
    TOLANDI = "tolandi"
    YAKUNLANDI = "yakunlandi"
    BEKOR = "bekor"
    HOLATLAR = [
        (YANGI, "Yangi ariza"),
        (KORILMOQDA, "Ko'rib chiqilmoqda"),
        (MIJOZDA, "Mijoz tasdig'ini kutmoqda"),
        (QAYTARILDI, "Mijoz izoh bilan qaytardi"),
        (TASDIQLANDI, "Tasdiqlandi — to'lov kutilmoqda"),
        (TOLANDI, "To'landi"),
        (YAKUNLANDI, "Yakunlandi (topshirildi)"),
        (BEKOR, "Bekor qilindi"),
    ]
    # Admin qatorlarni faqat shu holatlarda o'zgartira oladi
    TAHRIR_HOLATLARI = (YANGI, KORILMOQDA, QAYTARILDI)
    TOLOV_USULLARI = [("", "—"), ("payme", "Payme"), ("uzum", "Uzum"), ("naqd", "Naqd / boshqa")]
    BILLZ_CHOICES = [
        ("", "Yuborilmagan"),
        ("band", "Bron qilingan (qoldiq kamaygan)"),
        ("sotildi", "Sotuv yopilgan"),
        ("bekor", "Bron bekor qilingan (qoldiq qaytgan)"),
        ("qaytarish_kerak", "Billz'da qo'lda qaytarish kerak"),
        ("xato", "Xato"),
    ]

    mijoz = models.ForeignKey(OptomMijoz, on_delete=models.PROTECT, related_name="arizalar", verbose_name="Mijoz")
    holat = models.CharField("Holat", max_length=20, choices=HOLATLAR, default=YANGI)
    mijoz_izohi = models.TextField("Mijoz izohi", blank=True, default="")
    admin_izohi = models.TextField("Mijozga izoh / taklif", blank=True, default="")
    summa = models.PositiveBigIntegerField("Summa (chegirmasiz)", default=0)
    chegirma_foiz = models.PositiveSmallIntegerField("Chegirma, %", default=0)
    chegirma_summa = models.PositiveBigIntegerField("Chegirma summasi", default=0)
    jami = models.PositiveBigIntegerField("To'lanadi", default=0)
    asl_jami = models.PositiveBigIntegerField("Mijoz so'ragan jami", default=0, editable=False)
    tolov_usuli = models.CharField("To'lov usuli", max_length=10, choices=TOLOV_USULLARI, blank=True, default="")
    tolangan_vaqti = models.DateTimeField("To'langan", null=True, blank=True)
    yuborilgan_vaqti = models.DateTimeField("Mijozga yuborilgan", null=True, blank=True)
    tasdiqlangan_vaqti = models.DateTimeField("Mijoz tasdiqlagan", null=True, blank=True)

    billz_holat = models.CharField("Billz holati", max_length=20, choices=BILLZ_CHOICES, blank=True, default="")
    billz_order_id = models.CharField("Billz sotuv ID", max_length=64, blank=True, default="")
    billz_order_number = models.CharField("Billz chek raqami", max_length=32, blank=True, default="")
    billz_xato = models.TextField("Billz xabari", blank=True, default="")
    billz_yangilangan = models.DateTimeField("Billz yangilangan", null=True, blank=True)

    yaratilgan_vaqti = models.DateTimeField("Yaratilgan", auto_now_add=True)
    yangilangan_vaqti = models.DateTimeField("Yangilangan", auto_now=True)

    def __str__(self):
        return f"Ariza #{self.id} — {self.mijoz}"

    @property
    def tahrirlanadimi(self):
        return self.holat in self.TAHRIR_HOLATLARI

    def qayta_hisobla(self, saqla=True):
        summa = sum(q.summa for q in self.qatorlar.all())
        self.summa = summa
        self.chegirma_foiz = chegirma_foizi(summa)
        self.chegirma_summa = summa * self.chegirma_foiz // 100
        self.jami = summa - self.chegirma_summa
        if saqla:
            OptomAriza.objects.filter(pk=self.pk).update(
                summa=self.summa, chegirma_foiz=self.chegirma_foiz,
                chegirma_summa=self.chegirma_summa, jami=self.jami,
            )

    def ozgarishlar_bormi(self):
        return any(q.ozgarish for q in self.qatorlar.all())

    # ── Billz (core.billz umumiy funksiyalari uchun) ──
    @property
    def billz_izoh(self):
        return f"Kudo OPTOM ariza #{self.id} — {self.mijoz.nomi}"

    def billz_qatorlar(self):
        return [{"nomi": q.nomi, "soni": q.dona_soni, "sku": q.mahsulot.amaldagi_sku() if q.mahsulot_id else ""}
                for q in self.qatorlar.select_related("mahsulot__mahsulot") if q.dona_soni > 0]

    class Meta:
        verbose_name = "Optom ariza"
        verbose_name_plural = "Optom arizalar"
        ordering = ["-yaratilgan_vaqti"]


class OptomArizaQatori(models.Model):
    PACHKA, DONA = "pachka", "dona"
    BIRLIKLAR = [(PACHKA, "pachka"), (DONA, "dona")]

    ariza = models.ForeignKey(OptomAriza, on_delete=models.CASCADE, related_name="qatorlar")
    mahsulot = models.ForeignKey(OptomMahsulot, on_delete=models.PROTECT, verbose_name="Mahsulot")
    nomi = models.CharField("Nomi", max_length=200, blank=True, default="")
    birlik = models.CharField("Birlik", max_length=10, choices=BIRLIKLAR, default=PACHKA)
    soni = models.PositiveIntegerField("Soni", default=1, help_text="0 — olib tashlash")
    narx_dona = models.PositiveIntegerField("Narx (1 dona)", null=True, blank=True,
                                            help_text="Bo'sh qolsa — joriy optom narx")
    pachka_soni = models.PositiveIntegerField("Pachkada", default=1, editable=False)
    admin_izohi = models.CharField("Izoh (mijozga)", max_length=300, blank=True, default="")
    # Mijoz yuborgan asl qiymatlar — o'zgarishlarni ko'rsatish uchun. Admin qo'shgan qatorda bo'sh.
    asl_birlik = models.CharField(max_length=10, blank=True, default="", editable=False)
    asl_soni = models.PositiveIntegerField(null=True, blank=True, editable=False)
    asl_narx_dona = models.PositiveIntegerField(null=True, blank=True, editable=False)

    def save(self, *args, **kwargs):
        m = self.mahsulot
        if not self.nomi:
            self.nomi = m.nomi
        if self.narx_dona is None:
            self.narx_dona = m.narx_dona
        if not self.pk:
            self.pachka_soni = m.pachka_soni
        super().save(*args, **kwargs)

    @property
    def dona_soni(self):
        return self.soni * (self.pachka_soni if self.birlik == self.PACHKA else 1)

    @property
    def summa(self):
        return self.dona_soni * (self.narx_dona or 0)

    @property
    def admin_qoshgan(self):
        return self.asl_soni is None

    @property
    def ozgarish(self):
        """'' | 'yangi' (admin taklif qildi) | 'olib_tashlandi' | 'ozgardi'."""
        if self.admin_qoshgan:
            return "yangi" if self.soni else ""
        if self.soni == 0:
            return "olib_tashlandi"
        if (self.soni, self.birlik, self.narx_dona) != (self.asl_soni, self.asl_birlik, self.asl_narx_dona):
            return "ozgardi"
        return ""

    def __str__(self):
        return f"{self.nomi} — {self.soni} {self.birlik}"

    class Meta:
        verbose_name = "Ariza qatori"
        verbose_name_plural = "Ariza qatorlari"
        ordering = ["id"]


class OptomTarix(models.Model):
    """Ariza bo'yicha kim nima qildi — admin ham, mijoz ham ko'radi."""

    ariza = models.ForeignKey(OptomAriza, on_delete=models.CASCADE, related_name="tarix")
    kim = models.CharField(max_length=20, choices=[("mijoz", "Mijoz"), ("admin", "KUDO"), ("tizim", "Tizim")])
    matn = models.TextField()
    vaqt = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["vaqt", "id"]
        verbose_name = "Tarix"
        verbose_name_plural = "Tarix"


class OptomTolov(models.Model):
    """Payme / Uzum tranzaksiyasi (optom arizalar uchun)."""

    TIZIM = [("payme", "Payme"), ("uzum", "Uzum")]
    YARATILDI, BAJARILDI, BEKOR, BEKOR_BAJARILGANDAN_KEYIN = 1, 2, -1, -2

    tizim = models.CharField(max_length=10, choices=TIZIM)
    tashqi_id = models.CharField("Tranzaksiya ID", max_length=64)
    ariza = models.ForeignKey(OptomAriza, on_delete=models.PROTECT, related_name="tolovlar")
    summa = models.PositiveBigIntegerField("Summa (tiyin)")
    holat = models.IntegerField(default=YARATILDI)
    tashqi_vaqt = models.BigIntegerField(default=0)
    yaratilgan_vaqti = models.BigIntegerField(default=0)
    bajarilgan_vaqti = models.BigIntegerField(default=0)
    bekor_vaqti = models.BigIntegerField(default=0)
    sabab = models.IntegerField(null=True, blank=True)

    def __str__(self):
        return f"{self.get_tizim_display()} {self.tashqi_id} — ariza #{self.ariza_id}"

    class Meta:
        verbose_name = "Optom to'lov"
        verbose_name_plural = "Optom to'lovlar"
        unique_together = ("tizim", "tashqi_id")


class OptomXabar(models.Model):
    """Mijoz botga yozgan xabarlar (va bot savollariga javoblari) — admin mijoz sahifasida ko'radi."""

    mijoz = models.ForeignKey(OptomMijoz, on_delete=models.CASCADE, related_name="xabarlar")
    matn = models.TextField("Xabar")
    vaqt = models.DateTimeField("Vaqt", auto_now_add=True)

    class Meta:
        verbose_name = "Mijoz xabari"
        verbose_name_plural = "Mijoz xabarlari"
        ordering = ["-vaqt"]

    def __str__(self):
        return self.matn[:50]
