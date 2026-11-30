from django.contrib import admin
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from django.http import HttpResponse
from openpyxl import Workbook
from .models import (
    Avtomobil,
    MahsulotKategoriya,
    Mahsulot,
    MahsulotRasmi,
    MahsulotXususiyati,
    TasdiqlovchiSet,
    TasdiqlovchiKod,
    TelegramFoydalanuvchi,
    Buyurtma,
    MahsulotVarianti,
    BotMijoz,
    PaymeTranzaksiya,
)
from .pricing import som
import random


# 🚗 Avtomobil admin (oldingi Kategoriya)
@admin.register(Avtomobil)
class AvtomobilAdmin(admin.ModelAdmin):
    list_display = ('id', 'nomi', 'slug')
    prepopulated_fields = {'slug': ('nomi',)}
    search_fields = ('nomi',)


# 🧩 Mahsulot kategoriyasi admin
@admin.register(MahsulotKategoriya)
class MahsulotKategoriyaAdmin(admin.ModelAdmin):
    list_display = ('id', 'nomi', 'slug')
    prepopulated_fields = {'slug': ('nomi',)}
    search_fields = ('nomi',)


# 🔧 Xususiyat inline
class MahsulotXususiyatiInline(admin.TabularInline):
    model = MahsulotXususiyati
    extra = 1


# 🖼 Rasm inline
class MahsulotRasmiInline(admin.TabularInline):
    model = MahsulotRasmi
    extra = 1


# 🚗 Mashina turi varianti inline
class MahsulotVariantiInline(admin.StackedInline):
    model = MahsulotVarianti
    extra = 0
    fields = (("avtomobil", "narx"), "nomi", "tavsifi", ("rasm", "rasm_preview"))
    readonly_fields = ("rasm_preview",)
    autocomplete_fields = ("avtomobil",)
    verbose_name = "Mashina turi varianti (rasm, nom, tavsif, narx)"

    def rasm_preview(self, obj):
        if obj and obj.rasm:
            return format_html('<img src="{}" width="90" style="border-radius:6px;" />', obj.rasm.url)
        return "—"
    rasm_preview.short_description = "Ko'rinishi"


# 📦 Mahsulot admin
@admin.register(Mahsulot)
class MahsulotAdmin(admin.ModelAdmin):
    def add_view(self, request, form_url='', extra_context=None):
        extra_context = extra_context or {}
        extra_context['title'] = "Yangi mahsulot"
        return super().add_view(request, form_url, extra_context)
    
    list_display = (
        'id',
        'nomi',
        'mahsulot_kategoriyasi',
        'get_avtomobillar',
        'narx',
        'yaratilgan_vaqti',
        'rasm_preview'
    )

    search_fields = ('nomi', 'tavsifi')
    list_filter = ('mahsulot_kategoriyasi', 'avtomobillar')

    inlines = [
        MahsulotRasmiInline,
        MahsulotVariantiInline,
        MahsulotXususiyatiInline
    ]

    fieldsets = (
        ("Asosiy ma'lumotlar", {
            'fields': (
                'nomi',
                'mahsulot_kategoriyasi',
                'avtomobillar',
                'narx',
                'tavsifi'
            )
        }),
    )

    def get_avtomobillar(self, obj):
        return ", ".join(a.nomi for a in obj.avtomobillar.all())
    get_avtomobillar.short_description = "Avtomobillar"

    def rasm_preview(self, obj):
        rasm = obj.rasmlar.filter(asosiy=True).first() or obj.rasmlar.first()
        if rasm:
            return format_html(
                '<img src="{}" width="70" style="border-radius:6px;" />',
                rasm.rasm.url
            )
        return "—"
    rasm_preview.short_description = "Rasm"


# 🏷 Etiketka set
@admin.register(TasdiqlovchiSet)
class TasdiqlovchiSetAdmin(admin.ModelAdmin):
    list_display = ("id", "soni", "yaratilgan_vaqti")
    actions = ["export_selected_to_excel"]

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            for _ in range(obj.soni):
                TasdiqlovchiKod.objects.create(
                    tasdiqlovchi_set=obj,
                    code=str(random.randint(100000, 999999))
                )

    def export_selected_to_excel(self, request, queryset):
        wb = Workbook()
        ws = wb.active
        ws.append(["ID", "CODE"])

        for s in queryset:
            for kod in s.kodlar.all():
                ws.append([kod.id, kod.code])

        response = HttpResponse(
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response['Content-Disposition'] = 'attachment; filename="kodlar.xlsx"'
        wb.save(response)
        return response

    export_selected_to_excel.short_description = "Excel yuklab olish"


# 👤 Telegram foydalanuvchi
@admin.register(TelegramFoydalanuvchi)
class TelegramFoydalanuvchiAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "telegram_id",
        "telegram_username",
        "telefon_raqam",
        "yaratilgan_vaqti"
    )

# 🛒 Buyurtmalar
@admin.register(Buyurtma)
class BuyurtmaAdmin(admin.ModelAdmin):
    list_display = ("id", "ism", "telefon", "telegram_username", "summa", "holat", "tolov_holati", "yaratilgan_vaqti")
    list_filter = ("holat", "tolov_holati")
    search_fields = ("ism", "telefon", "manzil", "telegram_username")
    list_editable = ("holat",)
    readonly_fields = ("yaratilgan_vaqti", "mahsulotlar_jadval", "jami_summa", "latitude", "longitude",
                       "manzil", "telegram_id", "telegram_username", "tolov_holati", "billz_yuborildi")
    exclude = ("mahsulotlar",)

    def get_queryset(self, request):
        # Botda tugallanmagan qoralamalar alohida filtrda ko'rinadi
        qs = super().get_queryset(request)
        if request.GET.get("holat__exact") == "qoralama":
            return qs
        return qs.exclude(holat="qoralama")

    def summa(self, obj):
        return som(obj.jami_summa) if obj.jami_summa else "—"
    summa.short_description = "Summa"

    def mahsulotlar_jadval(self, obj):
        rows = "".join(
            format_html("<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>",
                        q.get("nomi"), q.get("mashina_turi") or "—", q.get("soni"),
                        som(q.get("summa")) if q.get("summa") else "—")
            for q in obj.mahsulotlar or []
        )
        return format_html(
            '<table><tr><th>Mahsulot</th><th>Mashina</th><th>Soni</th><th>Summa</th></tr>{}</table>',
            mark_safe(rows),
        )
    mahsulotlar_jadval.short_description = "Mahsulotlar"


@admin.register(BotMijoz)
class BotMijozAdmin(admin.ModelAdmin):
    list_display = ("id", "ism", "telefon", "telegram_username", "telegram_id", "faol", "yaratilgan_vaqti")
    search_fields = ("ism", "telefon", "telegram_username")
    list_filter = ("faol",)


@admin.register(PaymeTranzaksiya)
class PaymeTranzaksiyaAdmin(admin.ModelAdmin):
    list_display = ("payme_id", "buyurtma", "summa", "holat")
    readonly_fields = [f.name for f in PaymeTranzaksiya._meta.fields]
