from django.contrib import admin
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import path, reverse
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
    PaymeTranzaksiya,
    BillzTovar,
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


# 📦 Mahsulot admin — yagona «Mahsulotlar» bo'limi: Billz'dagi barcha tovarlar + saytdagi mahsulotlar
# (bitta mahsulotga ulangan bir nechta Billz tovari — masalan har mashina uchun — bitta qator bo'lib ko'rinadi)
MAHSULOT_FILTRLARI = ("saytda", "optomda", "qoldiq", "kat", "mashina")


def _idlar(qiymat):
    return [int(x) for x in (qiymat or "").split(",") if x.strip().isdigit()]


@admin.register(Mahsulot)
class MahsulotAdmin(admin.ModelAdmin):
    form = MahsulotAdminForm
    list_display = ('rasm_preview', 'nomi_va_sku', 'mahsulot_kategoriyasi', 'get_avtomobillar', 'narx_som',
                    'ombor', 'sayt_tugma', 'optom_tugma')
    list_display_links = ('rasm_preview', 'nomi_va_sku')
    search_fields = ('nomi', 'tavsifi', 'billz_sku', 'variantlar__billz_sku', 'billz_tovarlar__nomi',
                     'billz_tovarlar__sku')
    autocomplete_fields = ('avtomobillar',)
    inlines = [MahsulotVariantiInline, MahsulotXususiyatiInline]
    change_list_template = "admin/core/mahsulot/change_list.html"
    list_per_page = 100

    class Media:
        css = {"all": ("core/mahsulot_admin.css",)}

    QAYERDA = ("Qayerda sotiladi", {
        'fields': ('saytda', 'optomda', 'pachka_soni', 'optom_narx', 'keladi_sana'),
    })
    fieldsets = (
        QAYERDA,
        ("Asosiy mahsulot", {
            'fields': (
                'nomi',
                'mahsulot_kategoriyasi',
                'avtomobillar',
                'narx',
                'billz_sku',
                'billz_tovarlar_jadval',
                'tavsifi',
                'yangi_rasmlar',
                'asosiy_rasm',
                'ochiriladigan_rasmlar',
            ),
        }),
    )
    readonly_fields = ('billz_tovarlar_jadval',)

    def add_view(self, request, form_url='', extra_context=None):
        extra_context = extra_context or {}
        extra_context['title'] = "Yangi mahsulot"
        return super().add_view(request, form_url, extra_context)

    def get_fieldsets(self, request, obj=None):
        # Yangi mahsulotda hali rasm yo'q — tanlov maydonlarini yashiramiz
        if obj is None:
            return (self.QAYERDA, ("Asosiy mahsulot", {'fields': (
                'nomi', 'mahsulot_kategoriyasi', 'avtomobillar', 'narx', 'billz_sku', 'tavsifi', 'yangi_rasmlar')}),)
        return super().get_fieldsets(request, obj)

    # ── Ro'yxat: tugmali filtrlar va bir nechtasini tanlash ──
    def changelist_view(self, request, extra_context=None):
        from django.db.models import Count, Q
        # O'z filtrlarimizni Django'ning standart filtrlaridan ajratamiz (aks holda ?e=1 xatosi)
        request.mahsulot_filtr = {k: request.GET.get(k, "") for k in MAHSULOT_FILTRLARI}
        if any(request.mahsulot_filtr.values()):
            get = request.GET.copy()
            for k in MAHSULOT_FILTRLARI:
                get.pop(k, None)
            request.GET = get
            request.META["QUERY_STRING"] = get.urlencode()
        f = request.mahsulot_filtr

        def havola(**ozgar):
            q = {k: v for k, v in f.items() if v}
            for k, v in ozgar.items():
                if v:
                    q[k] = v
                else:
                    q.pop(k, None)
            from urllib.parse import urlencode
            return "?" + urlencode(q)

        hisob = Mahsulot.objects.aggregate(
            jami=Count("id"), saytda=Count("id", filter=Q(saytda=True)), optomda=Count("id", filter=Q(optomda=True)),
        )
        guruhlar = [
            ("Saytda", "saytda", [("", "Barchasi", hisob["jami"]), ("ha", "Saytda", hisob["saytda"]),
                                  ("yoq", "Saytda emas", hisob["jami"] - hisob["saytda"])]),
            ("Optomda", "optomda", [("", "Barchasi", None), ("ha", "Optomda", hisob["optomda"]),
                                    ("yoq", "Optomda emas", hisob["jami"] - hisob["optomda"])]),
            ("Ombor", "qoldiq", [("", "Barchasi", None), ("bor", "Omborda bor", None), ("yoq", "Tugagan", None),
                                 ("boglanmagan", "Billz'ga ulanmagan", None)]),
        ]
        tugma_guruhlari = [{
            "nomi": nomi,
            "tugmalar": [{"nomi": n, "soni": soni, "faol": f[kalit] == qiymat, "url": havola(**{kalit: qiymat})}
                         for qiymat, n, soni in variantlar],
        } for nomi, kalit, variantlar in guruhlar]
        extra_context = {
            **(extra_context or {}),
            "tugma_guruhlari": tugma_guruhlari,
            "tanlovlar": [
                ("kat", "Kategoriya", [(k.pk, k.nomi, k.pk in _idlar(f["kat"]))
                                       for k in MahsulotKategoriya.objects.order_by("nomi")]),
                ("mashina", "Mashina", [(a.pk, a.nomi, a.pk in _idlar(f["mashina"]))
                                        for a in Avtomobil.objects.order_by("nomi")]),
            ],
            "joriy_filtr": {k: v for k, v in f.items() if v},
            "filtr_bor": any(f.values()),
        }
        return super().changelist_view(request, extra_context)

    def get_queryset(self, request):
        from django.db.models import Q
        qs = (super().get_queryset(request)
              .select_related('mahsulot_kategoriyasi')
              .prefetch_related('avtomobillar', 'rasmlar', 'variantlar__avtomobil', 'billz_tovarlar'))
        f = getattr(request, "mahsulot_filtr", None) or {}
        if f.get("saytda") in ("ha", "yoq"):
            qs = qs.filter(saytda=f["saytda"] == "ha")
        if f.get("optomda") in ("ha", "yoq"):
            qs = qs.filter(optomda=f["optomda"] == "ha")
        if f.get("qoldiq") == "bor":
            qs = qs.filter(Q(billz_qoldiq__gt=0) | Q(variantlar__billz_qoldiq__gt=0))
        elif f.get("qoldiq") == "yoq":
            qs = qs.exclude(Q(billz_qoldiq__gt=0) | Q(variantlar__billz_qoldiq__gt=0)).filter(
                Q(billz_qoldiq__isnull=False) | Q(variantlar__billz_qoldiq__isnull=False))
        elif f.get("qoldiq") == "boglanmagan":
            qs = qs.filter(billz_sku="").exclude(variantlar__billz_sku__gt="")
        if _idlar(f.get("kat")):
            qs = qs.filter(mahsulot_kategoriyasi_id__in=_idlar(f["kat"]))
        if _idlar(f.get("mashina")):
            ids = _idlar(f["mashina"])
            qs = qs.filter(Q(avtomobillar__id__in=ids) | Q(variantlar__avtomobil_id__in=ids)
                           | Q(billz_tovarlar__avtomobillar__id__in=ids))
        return qs.distinct()

    # ── Bir bosishda yoqish/o'chirish ──
    def get_urls(self):
        return [path("<int:pk>/belgi/<str:maydon>/", self.admin_site.admin_view(self.belgi_view),
                     name="core_mahsulot_belgi")] + super().get_urls()

    def belgi_view(self, request, pk, maydon):
        from django.http import JsonResponse
        if request.method != "POST" or maydon not in ("saytda", "optomda"):
            return JsonResponse({"xato": "noto'g'ri so'rov"}, status=400)
        m = Mahsulot.objects.filter(pk=pk).first()
        if not m or not self.has_change_permission(request, m):
            return JsonResponse({"xato": "ruxsat yo'q"}, status=403)
        qiymat = not getattr(m, maydon)
        setattr(m, maydon, qiymat)
        m.save(update_fields=[maydon])
        _sotuvga_chiqqanda(m)
        return JsonResponse({"qiymat": qiymat, "html": str(self._tugma(m, maydon))})

    def _tugma(self, m, maydon):
        from django.urls import reverse
        yoqiq = getattr(m, maydon)
        nomi = {"saytda": "kudo.uz", "optomda": "Optom"}[maydon]
        izoh = ""
        if maydon == "saytda" and yoqiq and not m.sotuvda:
            izoh = format_html('<div class="small text-danger">omborda yo\'q — yashirin</div>')
        return format_html(
            '<button type="button" class="btn btn-sm belgi-tugma {}" data-url="{}">{}{}</button>{}',
            "btn-success" if yoqiq else "btn-outline-secondary",
            reverse("admin:core_mahsulot_belgi", args=[m.pk, maydon]),
            mark_safe('<i class="fas fa-check mr-1"></i>') if yoqiq else "", nomi, izoh)

    @admin.display(description="kudo.uz", ordering="saytda")
    def sayt_tugma(self, obj):
        return self._tugma(obj, "saytda")

    @admin.display(description="Optom", ordering="optomda")
    def optom_tugma(self, obj):
        return self._tugma(obj, "optomda")

    @admin.display(description="Mahsulot", ordering="nomi")
    def nomi_va_sku(self, obj):
        tovarlar = list(obj.billz_tovarlar.all())
        qism = f"Billz: {len(tovarlar)} ta tovar" if len(tovarlar) > 1 else (obj.billz_sku or "")
        return format_html('<b>{}</b><br><small class="text-muted">{}</small>', obj.nomi, qism)

    @admin.display(description="Narx", ordering="narx")
    def narx_som(self, obj):
        return som(obj.narx) if obj.narx else "—"

    @admin.display(description="Billz tovarlari")
    def billz_tovarlar_jadval(self, obj):
        from django.urls import reverse
        tovarlar = list(obj.billz_tovarlar.prefetch_related("avtomobillar")) if obj and obj.pk else []
        if not tovarlar:
            return format_html('<span class="text-muted">Billz tovari ulanmagan. </span>'
                               '<a href="{}">Billz tovarini ulash</a>', reverse("admin:core_billztovar_changelist"))
        qatorlar = format_html_join("", "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td>"
                                    "<td><a href='{}'>o'zgartirish</a></td></tr>", (
            (t.nomi, t.kalit, ", ".join(a.nomi for a in t.avtomobillar.all()) or "butun mahsulot",
             som(t.narx) if t.narx else "—", t.qoldiq, reverse("admin:core_billztovar_change", args=[t.pk]))
            for t in tovarlar))
        return format_html('<table class="table table-sm mb-0"><tr><th>Billz nomi</th><th>Shtrix-kod/SKU</th>'
                           '<th>Mashina</th><th>Narx</th><th>Qoldiq</th><th></th></tr>{}</table>', qatorlar)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.rasmlarni_saqla(form.instance)
        from . import billz, billz_katalog
        m = form.instance
        try:
            if billz_katalog.billzda_yarat(m):
                self.message_user(request, f"Billz'da ham yaratildi: SKU KUDO-{m.pk}, shtrix-kod {m.billz_sku}. Saytda ko'rinishi uchun "
                                           "Billz'da tovarga kirim (приход) qiling.", level="warning")
        except billz.BillzXato as exc:
            self.message_user(request, f"Billz'da yaratib bo'lmadi: {exc}", level="error")
        # SKU qo'lda o'zgartirilgan bo'lishi mumkin — qoldiq va ko'rinish qayta hisoblanadi
        if change and "billz_sku" in form.changed_data and not (m.billz_sku or "").strip():
            Mahsulot.objects.filter(pk=m.pk).update(billz_qoldiq=None)
            m.billz_qoldiq = None
        m = Mahsulot.objects.get(pk=m.pk)
        billz_katalog.sotuvda_yangila(m)
        _sotuvga_chiqqanda(m)

    @admin.display(description="Billz qoldig'i")
    def ombor(self, obj):
        qoldiqlar = [obj.billz_qoldiq] if obj.billz_qoldiq is not None else []
        qoldiqlar += [v.billz_qoldiq for v in obj.variantlar.all() if v.billz_qoldiq is not None]
        if not qoldiqlar:
            return "—"
        jami = sum(max(q, 0) for q in qoldiqlar)
        rang = "#16a34a" if jami > 0 else "#dc2626"
        return format_html('<b style="color:{}">{}</b>', rang, jami)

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
        url = rasm.rasm.url if rasm else next((t.rasm_url for t in obj.billz_tovarlar.all() if t.rasm_url), "")
        if url:
            return format_html('<img src="{}" width="56" height="56" style="object-fit:contain;border-radius:6px;" />',
                               url)
        return "—"
    rasm_preview.short_description = "Rasm"


def _sotuvga_chiqqanda(m):
    """Saytga chiqarilganda Billz rasmi yuklanadi; optom jadvali shu mahsulot bo'yicha yangilanadi."""
    from . import billz_katalog
    if m.saytda and not m.rasmlar.exists():
        url = next((t.rasm_url for t in m.billz_tovarlar.all() if t.rasm_url), "")
        billz_katalog.billz_rasmini_yukla(m, url)
    from optom import katalog
    katalog.sinxronla(Mahsulot.objects.prefetch_related("variantlar__avtomobil", "avtomobillar").get(pk=m.pk))


# 🔗 Billz tovarlari — saytdagi mahsulotlar bilan bog'lash
class BoglanganFilter(admin.SimpleListFilter):
    title = "Bog'langanmi"
    parameter_name = "boglangan"

    def lookups(self, request, model_admin):
        return (("ha", "Bog'langan"), ("yoq", "Bog'lanmagan"))

    def queryset(self, request, queryset):
        if self.value() == "ha":
            return queryset.filter(mahsulot__isnull=False)
        if self.value() == "yoq":
            return queryset.filter(mahsulot__isnull=True)
        return queryset


@admin.register(BillzTovar)
class BillzTovarAdmin(admin.ModelAdmin):
    list_display = ("rasm", "nomi", "sku", "barcode", "narx_som", "qoldiq_rangli", "mahsulot", "mashinalar", "izoh")
    list_display_links = ("nomi",)
    list_editable = ("mahsulot",)
    list_filter = (BoglanganFilter, "billzda_bor")
    search_fields = ("nomi", "sku", "barcode", "mahsulot__nomi")
    autocomplete_fields = ("mahsulot", "avtomobillar")
    fields = ("nomi", "sku", "barcode", "narx", "qoldiq", "rasm_katta", "mahsulot", "avtomobillar", "izoh",
              "billzda_bor", "yangilangan")
    readonly_fields = ("nomi", "sku", "barcode", "narx", "qoldiq", "rasm_katta", "izoh", "billzda_bor", "yangilangan")
    actions = ["saytga_qosh"]
    change_list_template = "admin/core/billztovar/change_list.html"
    list_per_page = 100

    def has_add_permission(self, request):
        return False  # tovarlar faqat Billz'dan keladi

    def get_model_perms(self, request):
        return {}  # menyuda yo'q: hammasi «Mahsulotlar»da, bog'lash mahsulot sahifasidan ochiladi

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("mahsulot").prefetch_related("avtomobillar")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "mahsulot" in form.changed_data and not obj.mahsulot_id:
            obj.avtomobillar.clear()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        from . import billz_katalog
        if {"mahsulot", "avtomobillar"} & set(form.changed_data):
            billz_katalog.bogla(form.instance)

    @admin.display(description="Mashina turlari")
    def mashinalar(self, obj):
        return ", ".join(a.nomi for a in obj.avtomobillar.all()) or ("butun mahsulot" if obj.mahsulot_id else "—")

    @admin.display(description="Rasm")
    def rasm(self, obj):
        if not obj.rasm_url:
            return "—"
        return format_html('<img src="{}" width="44" height="44" style="object-fit:contain;border-radius:6px">',
                           obj.rasm_url)

    @admin.display(description="Rasm")
    def rasm_katta(self, obj):
        return format_html('<img src="{}" width="160">', obj.rasm_url) if obj.rasm_url else "—"

    @admin.display(description="Narx", ordering="narx")
    def narx_som(self, obj):
        return som(obj.narx) if obj.narx else "—"

    @admin.display(description="Qoldiq", ordering="qoldiq")
    def qoldiq_rangli(self, obj):
        rang = "#16a34a" if obj.qoldiq > 0 else "#dc2626"
        return format_html('<b style="color:{}">{}</b>', rang, obj.qoldiq)

    @admin.action(description="Tanlanganlarni saytga yangi mahsulot sifatida qo'shish")
    def saytga_qosh(self, request, queryset):
        from . import billz_katalog
        n = 0
        for t in queryset.filter(mahsulot__isnull=True):
            billz_katalog.mahsulot_yarat(t)
            n += 1
        self.message_user(request, f"{n} ta mahsulot saytga qo'shildi (mashina turi va kategoriyasini kiriting)")

    def get_urls(self):
        return [path("yangila/", self.admin_site.admin_view(self.yangila_view), name="core_billz_yangila")] \
            + super().get_urls()

    def yangila_view(self, request):
        from . import billz, billz_katalog
        if request.method == "POST":
            try:
                n = billz_katalog.yangila()
                self.message_user(
                    request,
                    f"Billz'dan {n['jami']} ta tovar olindi: {n['yangi']} ta yangi, {n['boglandi']} ta avtomatik "
                    f"bog'landi, {n['boglanmagan']} ta bog'lanmagan. Qoldig'i tugagani uchun saytda yashirin: "
                    f"{n['yashirildi']} ta mahsulot.")
            except billz.BillzXato as exc:
                self.message_user(request, f"Billz xatosi: {exc}", level="error")
        return redirect("admin:core_billztovar_changelist")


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


@admin.register(PaymeTranzaksiya)
class PaymeTranzaksiyaAdmin(admin.ModelAdmin):
    """Menyuda alohida ko'rinmaydi — «To'lovlar» (optom to'lovlar bilan bitta ro'yxat)."""
    list_display = ("payme_id", "buyurtma", "summa", "holat")
    readonly_fields = [f.name for f in PaymeTranzaksiya._meta.fields]

    def get_model_perms(self, request):
        return {}

    def changelist_view(self, request, extra_context=None):
        return HttpResponseRedirect(reverse("admin:optom_optomtolov_changelist") + "?manba=sayt")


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
    ("savdo", "Savdo", ["Buyurtma", "PaymeTranzaksiya"]),
    ("katalog", "Katalog", ["Mahsulot", "BillzTovar", "MahsulotKategoriya", "Avtomobil"]),
    ("himoya", "Himoya (etiketkalar)", ["TasdiqlovchiSet", "TelegramFoydalanuvchi"]),
]
_asl_get_app_list = admin.site.get_app_list


def _bolimli_app_list(request, app_label=None):
    apps = _asl_get_app_list(request, app_label)
    if app_label:
        return apps
    natija = []
    # To'lovlar (sayt Payme + optom) — «Savdo» bo'limida bitta joyda
    tolovlar = None
    for app in apps:
        if app["app_label"] == "optom":
            for mdl in app["models"]:
                if mdl["object_name"] == "OptomTolov":
                    tolovlar = {**mdl, "name": "To'lovlar"}
            app["models"] = [mdl for mdl in app["models"] if mdl["object_name"] != "OptomTolov"]
    for app in apps:
        if app["app_label"] != "core":
            natija.append(app)
            continue
        modellar = {m["object_name"]: m for m in app["models"]}
        for label, nomi, nomlar in ADMIN_BOLIMLARI:
            bolim = [modellar.pop(n) for n in nomlar if n in modellar]
            if label == "savdo" and tolovlar:
                bolim.append(tolovlar)
            if bolim:
                natija.append({**app, "name": nomi, "app_label": label, "models": bolim})
        if modellar:
            natija.append({**app, "name": "Boshqa", "models": list(modellar.values())})
    return natija


admin.site.get_app_list = _bolimli_app_list

# «Guruhlar» ishlatilmaydi — menyudan olib tashlanadi
from django.contrib.auth.models import Group  # noqa: E402

try:
    admin.site.unregister(Group)
except admin.sites.NotRegistered:
    pass
