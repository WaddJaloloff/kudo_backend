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
from .forms import MahsulotAdminForm, MahsulotVariantiForm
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


# 🔧 Xususiyat inline (alohida blok — o'zgarmaydi)
class MahsulotXususiyatiInline(admin.TabularInline):
    model = MahsulotXususiyati
    extra = 1
    verbose_name = "xususiyat"
    verbose_name_plural = "Mahsulot xususiyatlari"


# 🚗 Boshqa mashina turi (variant) — har biri o'z nomi, tavsifi, narxi va bir nechta rasmi bilan
class MahsulotVariantiInline(admin.StackedInline):
    model = MahsulotVarianti
    form = MahsulotVariantiForm
    extra = 0
    autocomplete_fields = ("avtomobil",)
    fields = ("avtomobil", "narx", "billz_sku", "nomi", "tavsifi", "yangi_rasmlar", "ochiriladigan_rasmlar")
    # Django tugmasi: «Boshqa <verbose_name> qo'shish» -> «Boshqa mashina turi qo'shish»
    verbose_name = "mashina turi"
    verbose_name_plural = "Boshqa mashina turlari"


# 📦 Mahsulot admin
@admin.register(Mahsulot)
class MahsulotAdmin(admin.ModelAdmin):
    form = MahsulotAdminForm
    list_display = ('id', 'rasm_preview', 'nomi', 'mahsulot_kategoriyasi', 'get_avtomobillar', 'narx', 'yaratilgan_vaqti')
    list_display_links = ('id', 'rasm_preview', 'nomi')
    search_fields = ('nomi', 'tavsifi')
    list_filter = ('mahsulot_kategoriyasi', 'avtomobillar')
    autocomplete_fields = ('avtomobillar',)
    inlines = [MahsulotVariantiInline, MahsulotXususiyatiInline]

    class Media:
        css = {"all": ("core/mahsulot_admin.css",)}

    fieldsets = (
        ("Asosiy mahsulot", {
            'fields': (
                'nomi',
                'mahsulot_kategoriyasi',
                'avtomobillar',
                'narx',
                'billz_sku',
                'tavsifi',
                'yangi_rasmlar',
                'asosiy_rasm',
                'ochiriladigan_rasmlar',
            ),
        }),
    )

    def add_view(self, request, form_url='', extra_context=None):
        extra_context = extra_context or {}
        extra_context['title'] = "Yangi mahsulot"
        return super().add_view(request, form_url, extra_context)

    def get_fieldsets(self, request, obj=None):
        # Yangi mahsulotda hali rasm yo'q — tanlov maydonlarini yashiramiz
        if obj is None:
            return (("Asosiy mahsulot", {'fields': (
                'nomi', 'mahsulot_kategoriyasi', 'avtomobillar', 'narx', 'billz_sku', 'tavsifi', 'yangi_rasmlar')}),)
        return super().get_fieldsets(request, obj)

    def get_queryset(self, request):
        return (super().get_queryset(request)
                .select_related('mahsulot_kategoriyasi')
                .prefetch_related('avtomobillar', 'rasmlar', 'variantlar__avtomobil'))

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.rasmlarni_saqla(form.instance)

    def save_formset(self, request, form, formset, change):
        super().save_formset(request, form, formset, change)
        if formset.model is MahsulotVarianti:
            for f in formset.forms:
                if f.instance.pk and f.cleaned_data and not f.cleaned_data.get('DELETE'):
                    f.rasmlarni_saqla(f.instance)

    def get_avtomobillar(self, obj):
        nomlar = [a.nomi for a in obj.avtomobillar.all()]
        nomlar += [f"{v.avtomobil.nomi}*" for v in obj.variantlar.all()]
        return ", ".join(nomlar) or "—"
    get_avtomobillar.short_description = "Mashina turlari (* — alohida variant)"

    def rasm_preview(self, obj):
        rasmlar = list(obj.rasmlar.all())
        rasm = next((r for r in rasmlar if r.asosiy), rasmlar[0] if rasmlar else None)
        if rasm:
            return format_html('<img src="{}" width="56" height="56" style="object-fit:contain;border-radius:6px;" />',
                               rasm.rasm.url)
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
    list_display = ("id", "ism", "telefon", "telegram_username", "summa", "holat", "tolov_holati", "billz_holat",
                    "yaratilgan_vaqti")
    list_filter = ("holat", "tolov_holati", "billz_holat")
    search_fields = ("ism", "telefon", "manzil", "telegram_username")
    list_editable = ("holat",)
    readonly_fields = ("yaratilgan_vaqti", "mahsulotlar_jadval", "jami_summa", "latitude", "longitude",
                       "manzil", "telegram_id", "telegram_username", "tolov_holati", "billz_holat", "billz_order_number",
                       "billz_order_id", "billz_xato", "billz_yangilangan")
    actions = ["billz_qayta_yubor"]

    @admin.action(description="Billz bilan qayta sinxronlash")
    def billz_qayta_yubor(self, request, queryset):
        from . import billz
        if not billz.yoqilganmi():
            self.message_user(request, "Billz o'chiq (BILLZ_ENABLED / BILLZ_SECRET_TOKEN)", level="warning")
            return
        for b in queryset:
            billz.sinxronla(b.pk)
        self.message_user(request, f"{queryset.count()} ta buyurtma Billz bilan sinxronlandi")
    exclude = ("mahsulotlar",)

    def changelist_view(self, request, extra_context=None):
        # Jadval ustidagi status tugmalari: Barchasi, Yangi, Qabul qilindi, ...
        from django.db.models import Count
        soni = dict(Buyurtma.objects.values_list("holat").annotate(n=Count("id")))
        joriy = request.GET.get("holat__exact", "")

        def query(holat):
            q = request.GET.copy()
            q.pop("holat__exact", None)
            q.pop("p", None)
            if holat:
                q["holat__exact"] = holat
            return q.urlencode()

        tugmalar = [{"nomi": "Barchasi", "soni": sum(v for k, v in soni.items() if k != "qoralama"),
                     "query": query(""), "faol": joriy == ""}]
        for kod, nomi in Buyurtma.HOLAT_CHOICES:
            if kod == "qoralama":
                continue
            tugmalar.append({"nomi": nomi, "soni": soni.get(kod, 0), "query": query(kod), "faol": joriy == kod})
        tugmalar.append({"nomi": "Botda tasdiqlanmagan", "soni": soni.get("qoralama", 0),
                         "query": query("qoralama"), "faol": joriy == "qoralama"})
        extra_context = {**(extra_context or {}), "holat_tugmalari": tugmalar}
        return super().changelist_view(request, extra_context)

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


# 📊 Bosh sahifa (dashboard) statistikasi
_asl_index = admin.site.index


def _kudo_index(request, extra_context=None):
    from .dashboard import statistika
    extra_context = {**(extra_context or {}), "stat": statistika()}
    return _asl_index(request, extra_context)


admin.site.index = _kudo_index
admin.site.index_template = "admin/kudo_index.html"


# 🗂 Chap menyuni bo'limlarga ajratish (bitta "Core" o'rniga)
ADMIN_BOLIMLARI = [
    ("savdo", "Savdo", ["Buyurtma", "BotMijoz", "PaymeTranzaksiya"]),
    ("katalog", "Katalog", ["Mahsulot", "MahsulotKategoriya", "Avtomobil"]),
    ("himoya", "Himoya (etiketkalar)", ["TasdiqlovchiSet", "TelegramFoydalanuvchi"]),
]
_asl_get_app_list = admin.site.get_app_list


def _bolimli_app_list(request, app_label=None):
    apps = _asl_get_app_list(request, app_label)
    if app_label:
        return apps
    natija = []
    for app in apps:
        if app["app_label"] != "core":
            natija.append(app)
            continue
        modellar = {m["object_name"]: m for m in app["models"]}
        for label, nomi, nomlar in ADMIN_BOLIMLARI:
            bolim = [modellar.pop(n) for n in nomlar if n in modellar]
            if bolim:
                natija.append({**app, "name": nomi, "app_label": label, "models": bolim})
        if modellar:
            natija.append({**app, "name": "Boshqa", "models": list(modellar.values())})
    return natija


admin.site.get_app_list = _bolimli_app_list
