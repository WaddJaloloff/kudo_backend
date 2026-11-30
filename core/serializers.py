from rest_framework import serializers
from .models import (
    Mahsulot,
    MahsulotXususiyati,
    MahsulotRasmi,
    Avtomobil,
    MahsulotKategoriya,
    MahsulotVarianti,
    Buyurtma,
)


def _abs_url(serializer, field_file):
    if not field_file:
        return None
    request = serializer.context.get("request")
    return request.build_absolute_uri(field_file.url) if request else field_file.url


class MahsulotVariantiSerializer(serializers.ModelSerializer):
    avtomobil = serializers.CharField(source="avtomobil.nomi")
    avtomobil_slug = serializers.CharField(source="avtomobil.slug")
    nomi = serializers.CharField(source="amaldagi_nomi")
    tavsifi = serializers.SerializerMethodField()
    narx = serializers.IntegerField(source="amaldagi_narx", allow_null=True)
    rasm = serializers.SerializerMethodField()

    class Meta:
        model = MahsulotVarianti
        fields = ["id", "avtomobil", "avtomobil_slug", "nomi", "tavsifi", "narx", "rasm"]

    def get_tavsifi(self, obj):
        return obj.tavsifi or obj.mahsulot.tavsifi

    def get_rasm(self, obj):
        return _abs_url(self, obj.rasm)


class MahsulotXususiyatiSerializer(serializers.ModelSerializer):
    class Meta:
        model = MahsulotXususiyati
        fields = ["id", "sarlavha"]


class MahsulotRasmiSerializer(serializers.ModelSerializer):
    class Meta:
        model = MahsulotRasmi
        fields = ["id", "rasm", "asosiy"]


class MahsulotSerializer(serializers.ModelSerializer):
    rasmlar = MahsulotRasmiSerializer(many=True, read_only=True)
    xususiyatlar = MahsulotXususiyatiSerializer(many=True, read_only=True)

    # eski avtomobil kategoriyasi
    avtomobillar = serializers.StringRelatedField(many=True)

    # mahsulot kategoriyasi (filter va catalog uchun)
    mahsulot_kategoriyasi = serializers.StringRelatedField()

    asosiy_rasm = serializers.SerializerMethodField()
    kategoriyalar = serializers.SerializerMethodField()  # catalog filter uchun
    variantlar = MahsulotVariantiSerializer(many=True, read_only=True)

    class Meta:
        model = Mahsulot
        fields = [
            "id",
            "nomi",
            "tavsifi",
            "narx",
            "variantlar",
            "mahsulot_kategoriyasi",  # catalog filter
            "avtomobillar",           # modal va kartada eski joyida
            "xususiyatlar",
            "rasmlar",
            "asosiy_rasm",
            "kategoriyalar",
        ]

    def get_asosiy_rasm(self, obj):
        rasm = obj.rasmlar.filter(asosiy=True).first() or obj.rasmlar.first()
        if rasm and rasm.rasm:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(rasm.rasm.url)
            return rasm.rasm.url
        return None

    def get_kategoriyalar(self, obj):
        # catalog filter uchun faqat mahsulot kategoriyasi
        if obj.mahsulot_kategoriyasi:
            return [str(obj.mahsulot_kategoriyasi)]
        return []

class AvtomobilSerializer(serializers.ModelSerializer):
    class Meta:
        model = Avtomobil
        fields = ["id", "nomi", "slug"]


class MahsulotKategoriyaSerializer(serializers.ModelSerializer):
    class Meta:
        model = MahsulotKategoriya
        fields = ["id", "nomi", "slug"]


class SavatQatoriSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    soni = serializers.IntegerField(min_value=1, max_value=1000)
    mashina_turi = serializers.CharField(allow_blank=True, required=False, default="")


class CheckoutSerializer(serializers.Serializer):
    mahsulotlar = SavatQatoriSerializer(many=True)
    izoh = serializers.CharField(allow_blank=True, required=False, default="", max_length=1000)
