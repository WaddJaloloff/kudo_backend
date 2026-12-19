"""Admin formalari: mahsulot va mashina turi uchun bir nechta rasmni bitta maydon orqali yuklash."""
from django import forms
from django.utils.html import format_html

from .models import Mahsulot, MahsulotRasmi, MahsulotVarianti, MahsulotVariantRasmi


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class KopRasmMaydoni(forms.ImageField):
    """Bir nechta rasm tanlash mumkin bo'lgan maydon; tozalangach rasmlar ro'yxatini qaytaradi."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"multiple": True, "accept": "image/*"}))
        kwargs.setdefault("required", False)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        fayllar = data if isinstance(data, (list, tuple)) else ([data] if data else [])
        return [super(KopRasmMaydoni, self).clean(f, initial) for f in fayllar if f]


class RasmTanlov(forms.ModelMultipleChoiceField):
    """Mavjud rasmlarni kichik ko'rinishda ko'rsatib, belgilanganlarini o'chirish uchun."""

    widget = forms.CheckboxSelectMultiple

    def label_from_instance(self, obj):
        return format_html(
            '<img src="{}" style="height:90px;width:90px;object-fit:contain;border-radius:8px;'
            'border:1px solid #ddd;background:#fafafa;vertical-align:middle" />',
            obj.rasm.url,
        )


class AsosiyRasmTanlov(forms.ModelChoiceField):
    widget = forms.RadioSelect

    def label_from_instance(self, obj):
        return RasmTanlov.label_from_instance(None, obj)


class MahsulotAdminForm(forms.ModelForm):
    yangi_rasmlar = KopRasmMaydoni(
        label="Rasm yuklash",
        help_text="Bir nechta rasmni birdaniga tanlashingiz mumkin (Ctrl/Shift bilan).",
    )
    asosiy_rasm = AsosiyRasmTanlov(
        queryset=MahsulotRasmi.objects.none(), required=False, empty_label=None,
        label="Muqova rasm", help_text="Katalogda ko'rinadigan asosiy rasm.",
    )
    ochiriladigan_rasmlar = RasmTanlov(
        queryset=MahsulotRasmi.objects.none(), required=False,
        label="O'chiriladigan rasmlar", help_text="Belgilangan rasmlar saqlaganda o'chiriladi.",
    )

    class Meta:
        model = Mahsulot
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        qs = self.instance.rasmlar.all() if self.instance.pk else MahsulotRasmi.objects.none()
        self.fields["asosiy_rasm"].queryset = qs
        self.fields["ochiriladigan_rasmlar"].queryset = qs
        if self.instance.pk:
            self.fields["asosiy_rasm"].initial = qs.filter(asosiy=True).first() or qs.first()
        if "pachka_soni" in self.fields:
            self.fields["pachka_soni"].required = False

    def clean_pachka_soni(self):
        return self.cleaned_data.get("pachka_soni") or 1

    def rasmlarni_saqla(self, mahsulot):
        cd = self.cleaned_data
        ochir = list(cd.get("ochiriladigan_rasmlar") or [])
        for r in ochir:
            r.rasm.delete(save=False)
            r.delete()
        for f in cd.get("yangi_rasmlar") or []:
            MahsulotRasmi.objects.create(mahsulot=mahsulot, rasm=f)

        asosiy = cd.get("asosiy_rasm")
        if asosiy and asosiy not in ochir:
            mahsulot.rasmlar.exclude(pk=asosiy.pk).update(asosiy=False)
            mahsulot.rasmlar.filter(pk=asosiy.pk).update(asosiy=True)
        elif not mahsulot.rasmlar.filter(asosiy=True).exists():
            birinchi = mahsulot.rasmlar.order_by("id").first()
            if birinchi:
                mahsulot.rasmlar.filter(pk=birinchi.pk).update(asosiy=True)


class MahsulotVariantiForm(forms.ModelForm):
    yangi_rasmlar = KopRasmMaydoni(
        label="Rasm yuklash",
        help_text="Shu mashina turi uchun bir nechta rasm tanlashingiz mumkin.",
    )
    ochiriladigan_rasmlar = RasmTanlov(
        queryset=MahsulotVariantRasmi.objects.none(), required=False,
        label="Mavjud rasmlar", help_text="Belgilangan rasmlar saqlaganda o'chiriladi.",
    )

    class Meta:
        model = MahsulotVarianti
        fields = ("avtomobil", "narx", "billz_sku", "nomi", "tavsifi")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["ochiriladigan_rasmlar"].queryset = self.instance.rasmlar.all()

    def has_changed(self):
        # Faqat rasm yuklangan bo'lsa ham forma saqlanishi kerak
        return super().has_changed() or bool(self.files and any(
            self.files.getlist(self.add_prefix("yangi_rasmlar"))))

    def rasmlarni_saqla(self, variant):
        cd = self.cleaned_data
        for r in cd.get("ochiriladigan_rasmlar") or []:
            r.rasm.delete(save=False)
            r.delete()
        oxirgi = variant.rasmlar.count()
        for i, f in enumerate(cd.get("yangi_rasmlar") or []):
            MahsulotVariantRasmi.objects.create(variant=variant, rasm=f, tartib=oxirgi + i)
