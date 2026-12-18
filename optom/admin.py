from django import forms
from django.contrib import admin, messages
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.shortcuts import redirect
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from . import xizmat
from .models import (
    OptomAriza,
    OptomArizaQatori,
    OptomChegirma,
    OptomMahsulot,
    OptomMijoz,
    OptomTolov,
    som,
    yangi_token,
)


def _rasm(url, h=48):
    if not url:
        return "—"
    return format_html('<a href="{0}" target="_blank"><img src="{0}" style="height:{1}px;width:{1}px;'
                       'object-fit:cover;border-radius:6px"></a>', url, h)


# ── Mijozlar ────────────────────────────────────────────────────────
@admin.register(OptomMijoz)
class OptomMijozAdmin(admin.ModelAdmin):
    list_display = ("ism", "telefon", "token_qisqa", "faol", "arizalar_soni", "telegram_username", "oxirgi_kirish")
    list_editable = ("faol",)
    list_filter = ("faol",)
    search_fields = ("ism", "telefon", "telegram_username")
    actions = ["faolsizlantirish", "faollashtirish", "token_yangilash"]

    def get_fields(self, request, obj=None):
        if obj is None:
            return ("ism", "telefon", "izoh")
        return ("ism", "telefon", "izoh", "faol", "token_korinishi", "telegram_username", "oxirgi_kirish")

    def get_readonly_fields(self, request, obj=None):
        return ("token_korinishi", "telegram_username", "oxirgi_kirish") if obj else ()

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_arizalar=Count("arizalar"))

    @admin.display(description="Arizalar", ordering="_arizalar")
    def arizalar_soni(self, obj):
        return obj._arizalar

    @admin.display(description="Token")
    def token_qisqa(self, obj):
        return f"{obj.token[:4]}…{obj.token[-4:]}"

    @admin.display(description="Kirish tokeni")
    def token_korinishi(self, obj):
        bot = xizmat.webapp_url()
        matn = (f"Assalomu alaykum! KUDO optom do'koniga kirish uchun kodingiz:\n{obj.token}\n\n"
                f"Botni oching, «Optom do'kon» tugmasini bosing va shu kodni kiriting.")
        return format_html(
            '<div style="font-family:monospace;font-size:20px;letter-spacing:1px;padding:8px 12px;'
            'background:#f4f4f4;border-radius:8px;display:inline-block;user-select:all">{}</div> '
            '<button type="button" class="btn btn-sm btn-primary ml-2" '
            'onclick="navigator.clipboard.writeText(\'{}\');this.innerText=\'Nusxalandi \'">Nusxalash</button>'
            '<div class="mt-2"><button type="button" class="btn btn-sm btn-outline-secondary" '
            'onclick="navigator.clipboard.writeText(this.dataset.t);this.innerText=\'Nusxalandi \'" '
            'data-t="{}">Mijozga yuboriladigan matnni nusxalash</button></div>'
            '<div class="text-muted small mt-1">Webview manzili: {}</div>',
            obj.token, obj.token, matn, bot)

    def response_add(self, request, obj, post_url_continue=None):
        self.message_user(request, mark_safe(
            f"«{obj.ism}» yaratildi. Token: <b style='font-family:monospace;font-size:16px'>{obj.token}</b> "
            f"— uni mijozga bering."), messages.SUCCESS)
        return HttpResponseRedirect(reverse("admin:optom_optommijoz_change", args=[obj.pk]))

    @admin.action(description="Faolsizlantirish (kira olmaydi)")
    def faolsizlantirish(self, request, queryset):
        n = queryset.update(faol=False)
        self.message_user(request, f"{n} ta mijozning kirishi cheklandi — ochiq oynasi ham darhol yopiladi")

    @admin.action(description="Faollashtirish")
    def faollashtirish(self, request, queryset):
        n = queryset.update(faol=True)
        self.message_user(request, f"{n} ta mijoz yana kira oladi")

    @admin.action(description="Yangi token berish (eskisi ishlamay qoladi, Telegram bog'lanishi ham bekor bo'ladi)")
    def token_yangilash(self, request, queryset):
        for m in queryset:
            m.token = yangi_token()
            m.telegram_id = None
            m.telegram_username = ""
            m.save(update_fields=["token", "telegram_id", "telegram_username"])
        self.message_user(request, f"{queryset.count()} ta mijozga yangi token berildi. Yangi kod birinchi "
                                   f"kiritilgan Telegram akkauntga bog'lanadi.")


# ── Katalog ─────────────────────────────────────────────────────────
@admin.register(OptomMahsulot)
class OptomMahsulotAdmin(admin.ModelAdmin):
    list_display = ("rasm_kichik", "nomi", "narx_dona", "pachka_soni", "pachka_narxi", "billz_qoldiq", "keladi_sana",
                    "faol", "tartib")
    list_display_links = ("rasm_kichik", "nomi")
    list_editable = ("narx_dona", "pachka_soni", "keladi_sana", "faol", "tartib")
    list_filter = ("faol",)
    search_fields = ("nomi", "billz_sku", "mahsulot__nomi")
    autocomplete_fields = ("mahsulot",)
    fields = ("mahsulot", "nomi", "rasm", "rasm_katta", "narx_dona", "pachka_soni", "billz_sku", "billz_qoldiq",
              "keladi_sana", "billz_yangilangan", "faol", "tartib")
    readonly_fields = ("rasm_katta", "billz_qoldiq", "billz_yangilangan")
    change_list_template = "admin/optom/optommahsulot/change_list.html"
    list_per_page = 200

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("mahsulot").prefetch_related("mahsulot__rasmlar")

    @admin.display(description="Rasm")
    def rasm_kichik(self, obj):
        return _rasm(obj.rasm_manzil())

    @admin.display(description="Rasm")
    def rasm_katta(self, obj):
        return _rasm(obj.rasm_manzil(), 160)

    @admin.display(description="1 pachka narxi")
    def pachka_narxi(self, obj):
        return som(obj.pachka_narx)

    def get_urls(self):
        return [path("import/", self.admin_site.admin_view(self.import_view), name="optom_import"),
                path("billz/", self.admin_site.admin_view(self.billz_view), name="optom_billz")] + super().get_urls()

    def billz_view(self, request):
        """Billz'dan narx, qoldiq va rasmni yangilaydi; jadvalda yo'q tovarlarni qo'shadi."""
        from core.billz import BillzXato

        from . import billz_narx

        if request.method != "POST":
            return redirect("admin:optom_optommahsulot_changelist")
        try:
            n = billz_narx.yangila(yangilarini_qosh=True)
        except BillzXato as exc:
            self.message_user(request, f"Billz'dan olib bo'lmadi: {exc}", messages.ERROR)
        else:
            self.message_user(request, f"Billz'da {n['billz_tovar']} ta tovar. Narxi yangilandi: {n['yangilandi']}, "
                                       f"yangi qo'shildi: {n['qoshildi']}. Billz'ga bog'lanmagan: {n['topilmadi']}."
                                       + (f" {n['chakana']} ta tovarda Billz'da optom narx yo'q, chakana narx olindi."
                                          if n["chakana"] else ""))
        return redirect("admin:optom_optommahsulot_changelist")

    def import_view(self, request):
        """Saytdagi hali qo'shilmagan barcha mahsulotlarni optom jadvalga qo'shadi (narx — sayt narxi)."""
        from core.models import Mahsulot

        if request.method != "POST":
            return redirect("admin:optom_optommahsulot_changelist")
        bor = set(OptomMahsulot.objects.exclude(mahsulot=None).values_list("mahsulot_id", flat=True))
        yangi = [OptomMahsulot(mahsulot=m, nomi=m.nomi, narx_dona=m.narx or 0, faol=False)
                 for m in Mahsulot.objects.exclude(pk__in=bor)]
        OptomMahsulot.objects.bulk_create(yangi)
        self.message_user(request, f"{len(yangi)} ta mahsulot qo'shildi (yashirin holda). Optom narx va "
                                   f"pachkadagi sonini to'g'rilab, «Jadvalda ko'rinadi» ni yoqing.")
        return redirect("admin:optom_optommahsulot_changelist")


@admin.register(OptomChegirma)
class OptomChegirmaAdmin(admin.ModelAdmin):
    list_display = ("min_summa_som", "foiz")

    @admin.display(description="Xarid summasi (dan)", ordering="min_summa")
    def min_summa_som(self, obj):
        return som(obj.min_summa)


# ── Arizalar ────────────────────────────────────────────────────────
class QatorForm(forms.ModelForm):
    class Meta:
        model = OptomArizaQatori
        fields = ("mahsulot", "birlik", "soni", "narx_dona", "admin_izohi")
        widgets = {"admin_izohi": forms.TextInput(attrs={"size": 25, "placeholder": "masalan: o'rniga shuni oling"}),
                   "soni": forms.NumberInput(attrs={"style": "width:80px"}),
                   "narx_dona": forms.NumberInput(attrs={"style": "width:110px"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and "mahsulot" in self.fields:
            # mavjud qatorda mahsulotni almashtirib bo'lmaydi — 0 qo'yib, yangisini qo'shing
            self.fields["mahsulot"].disabled = True


class QatorInline(admin.TabularInline):
    model = OptomArizaQatori
    form = QatorForm
    extra = 0
    can_delete = False
    autocomplete_fields = ("mahsulot",)
    verbose_name = "Mahsulot"
    verbose_name_plural = "Mahsulotlar"
    classes = ("optom-qatorlar",)

    def get_fields(self, request, obj=None):
        return ("rasm", "mahsulot", "mijoz_sorovi", "birlik", "soni", "narx_dona", "summa_som", "belgi",
                "admin_izohi")

    def get_readonly_fields(self, request, obj=None):
        ro = ["rasm", "mijoz_sorovi", "summa_som", "belgi"]
        if obj is None or not obj.tahrirlanadimi:
            ro += ["mahsulot", "birlik", "soni", "narx_dona", "admin_izohi"]
        return ro

    def has_add_permission(self, request, obj=None):
        return bool(obj and obj.tahrirlanadimi)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("mahsulot__mahsulot").prefetch_related(
            "mahsulot__mahsulot__rasmlar")

    @admin.display(description="Rasm")
    def rasm(self, q):
        return _rasm(q.mahsulot.rasm_manzil()) if q.pk else "—"

    @admin.display(description="Mijoz so'ragan")
    def mijoz_sorovi(self, q):
        if not q.pk:
            return "—"
        if q.admin_qoshgan:
            return format_html('<span class="badge badge-success">Siz taklif qildingiz</span>')
        return format_html("{} {}<br><small class='text-muted'>{} / dona</small>", q.asl_soni, q.asl_birlik,
                           som(q.asl_narx_dona))

    @admin.display(description="Summa")
    def summa_som(self, q):
        if not q.pk:
            return "—"
        if q.birlik == "pachka":
            return format_html("<b style='color:#16a34a'>{}</b><br><small class='text-muted'>{} dona</small>",
                               som(q.summa), q.dona_soni)
        return format_html("<b style='color:#16a34a'>{}</b>", som(q.summa))

    @admin.display(description="O'zgarish")
    def belgi(self, q):
        return {
            "yangi": format_html('<span class="badge badge-success">yangi</span>'),
            "ozgardi": format_html('<span class="badge badge-warning">o\'zgardi</span>'),
            "olib_tashlandi": format_html('<span class="badge badge-danger">olib tashlandi</span>'),
        }.get(q.ozgarish if q.pk else "", "")


HOLAT_RANG = {
    "yangi": "danger", "korilmoqda": "warning", "mijozda": "info", "qaytarildi": "danger",
    "tasdiqlandi": "primary", "tolandi": "success", "yakunlandi": "secondary", "bekor": "dark",
}


@admin.register(OptomAriza)
class OptomArizaAdmin(admin.ModelAdmin):
    inlines = [QatorInline]
    list_display = ("id", "mijoz", "holat_belgi", "jami_som", "chegirma_foiz", "tolov_usuli", "billz_holat",
                    "yaratilgan_vaqti")
    list_display_links = ("id", "mijoz")
    list_filter = ("holat", "tolov_usuli", "billz_holat", "mijoz")
    search_fields = ("id", "mijoz__ism", "mijoz__telefon")
    change_list_template = "admin/optom/optomariza/change_list.html"
    change_form_template = "admin/optom/optomariza/change_form.html"
    jazzmin_section_order = ("Ariza", "Mahsulotlar", "To'lov va Billz")
    fieldsets = (
        ("Ariza", {"fields": ("mijoz_izohi", "admin_izohi", "hisob", "tarix_jadval")}),
        ("To'lov va Billz", {"classes": ("collapse",), "fields": (
            "tolov_usuli", "tolangan_vaqti", "billz_holat", "billz_order_number", "billz_xato")}),
    )
    readonly_fields = ("mijoz", "holat_belgi", "mijoz_izohi", "hisob", "tarix_jadval", "tolov_usuli",
                       "tolangan_vaqti", "billz_holat", "billz_order_number", "billz_xato")
    actions = ["billz_qayta"]

    def has_add_permission(self, request):
        return False  # arizani faqat mijoz yaratadi

    def has_delete_permission(self, request, obj=None):
        return False  # o'chirish o'rniga «bekor qilish» (tarix va Billz saqlanadi)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if "admin_izohi" in form.base_fields:
            form.base_fields["admin_izohi"].help_text = ""
            form.base_fields["admin_izohi"].widget.attrs.update(rows=3)
        return form

    def get_readonly_fields(self, request, obj=None):
        ro = list(self.readonly_fields)
        if obj and not obj.tahrirlanadimi:
            ro.append("admin_izohi")
        return ro

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("mijoz")

    @admin.display(description="Holat", ordering="holat")
    def holat_belgi(self, a):
        return format_html('<span class="badge badge-{}" style="font-size:13px">{}</span>',
                           HOLAT_RANG.get(a.holat, "secondary"), a.get_holat_display())

    @admin.display(description="To'lanadi", ordering="jami")
    def jami_som(self, a):
        return format_html('<b style="color:#16a34a">{}</b>', som(a.jami))

    @admin.display(description="Hisob")
    def hisob(self, a):
        qator = [("Summa", format_html('<span style="color:#1d4ed8;font-weight:600">{}</span>', som(a.summa)))]
        if a.chegirma_foiz:
            qator.append((f"Chegirma {a.chegirma_foiz}%",
                          format_html('<span style="color:#ea580c;font-weight:600">− {}</span>', som(a.chegirma_summa))))
        qator.append(("To'lanadi", format_html('<b style="color:#16a34a;font-size:16px">{}</b>', som(a.jami))))
        if a.asl_jami and a.asl_jami != a.jami:
            qator.append(("Mijoz so'ragan edi",
                          format_html('<span style="color:#6b7280;text-decoration:line-through">{}</span>', som(a.asl_jami))))
        return format_html("<table>{}</table>", format_html_join(
            "", "<tr><td style='padding-right:16px'>{}</td><td>{}</td></tr>", qator))

    @admin.display(description="Tarix")
    def tarix_jadval(self, a):
        kim = {"mijoz": "Mijoz", "admin": "KUDO", "tizim": "Tizim"}
        return format_html_join(mark_safe("<br>"), "<small class='text-muted'>{}</small> <b>{}</b>: {}", (
            (t.vaqt.strftime("%d.%m %H:%M"), kim.get(t.kim, t.kim), t.matn) for t in a.tarix.all())) or "—"

    def change_view(self, request, object_id, form_url="", extra_context=None):
        a = self.get_object(request, object_id)
        if a and request.method == "GET":
            xizmat.korib_chiqilmoqda(a)
        tugmalar = []
        if a:
            if a.tahrirlanadimi:
                tugmalar.append(("_yuborish", "Mijozga yuborish", "success"))
                tugmalar.append(("_continue", "Faqat saqlash", "outline-secondary"))
            if a.holat == OptomAriza.TASDIQLANDI:
                tugmalar.append(("_naqd", "To'landi (naqd / boshqa usul)", "primary"))
            if a.holat == OptomAriza.TOLANDI:
                tugmalar.append(("_yakunlash", "Topshirildi — yakunlash", "primary"))
            if a.holat not in (OptomAriza.YAKUNLANDI, OptomAriza.BEKOR):
                tugmalar.append(("_bekor", "Arizani bekor qilish", "danger"))
        extra_context = {**(extra_context or {}), "optom_tugmalar": tugmalar, "ariza": a,
                         "ariza_jami": som(a.jami) if a else "",
                         "ariza_chegirma": som(a.chegirma_summa) if a else ""}
        return super().change_view(request, object_id, form_url, extra_context)

    def save_formset(self, request, form, formset, change):
        qatorlar = formset.save(commit=False)
        for q in qatorlar:
            if q.pk is None and q.narx_dona is None:
                q.narx_dona = q.mahsulot.narx_dona
            q.save()
        formset.save_m2m()

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        form.instance.qayta_hisobla()

    def response_change(self, request, obj):
        amallar = {
            "_yuborish": (xizmat.mijozga_yuborish, "Ariza mijozga yuborildi — u tasdiqlashi kerak"),
            "_naqd": (lambda a: xizmat.tolandi(a, "naqd"), "To'landi deb belgilandi"),
            "_yakunlash": (xizmat.yakunlash, "Ariza yakunlandi"),
            "_bekor": (lambda a: xizmat.admin_bekor(a, request.POST.get("bekor_sababi", "")), "Ariza bekor qilindi"),
        }
        for kalit, (fn, xabar) in amallar.items():
            if kalit in request.POST:
                try:
                    fn(obj)
                    self.message_user(request, xabar, messages.SUCCESS)
                except xizmat.HolatXatosi as e:
                    self.message_user(request, str(e), messages.ERROR)
                return HttpResponseRedirect(request.path)
        return super().response_change(request, obj)

    def changelist_view(self, request, extra_context=None):
        soni = dict(OptomAriza.objects.values_list("holat").annotate(n=Count("id")))
        joriy = request.GET.get("holat__exact", "")

        def query(holat):
            q = request.GET.copy()
            q.pop("holat__exact", None)
            q.pop("p", None)
            if holat:
                q["holat__exact"] = holat
            return q.urlencode()

        tugmalar = [{"nomi": "Barchasi", "soni": sum(soni.values()), "query": query(""), "faol": joriy == ""}]
        for kod, nomi in OptomAriza.HOLATLAR:
            tugmalar.append({"nomi": nomi, "soni": soni.get(kod, 0), "query": query(kod), "faol": joriy == kod})
        return super().changelist_view(request, {**(extra_context or {}), "holat_tugmalari": tugmalar})

    @admin.action(description="Billz bilan qayta sinxronlash")
    def billz_qayta(self, request, queryset):
        from core import billz
        if not billz.yoqilganmi():
            self.message_user(request, "Billz o'chiq (BILLZ_ENABLED / BILLZ_SECRET_TOKEN)", level="warning")
            return
        for a in queryset:
            xizmat.billz_sinxronla(a.pk)
        self.message_user(request, f"{queryset.count()} ta ariza Billz bilan sinxronlandi")


@admin.register(OptomTolov)
class OptomTolovAdmin(admin.ModelAdmin):
    list_display = ("tizim", "tashqi_id", "ariza", "summa", "holat")
    list_filter = ("tizim", "holat")
    readonly_fields = [f.name for f in OptomTolov._meta.fields]

    def has_add_permission(self, request):
        return False

