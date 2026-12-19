import secrets

from django.conf import settings
from django.db.models import Count, Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from . import billz_katalog
from .models import Avtomobil, Buyurtma, Mahsulot, MahsulotKategoriya
from .pricing import SavatXatosi, hisobla
from .serializers import (
    AvtomobilSerializer,
    CheckoutSerializer,
    MahsulotKategoriyaSerializer,
    MahsulotSerializer,
)


class AvtomobilViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Avtomobil.objects.all()
    serializer_class = AvtomobilSerializer


class MahsulotKategoriyaViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = MahsulotKategoriya.objects.all()
    serializer_class = MahsulotKategoriyaSerializer


class MahsulotViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = MahsulotSerializer

    def get_queryset(self):
        billz_katalog.kerak_bolsa_fonda()
        qs = (Mahsulot.objects.filter(sotuvda=True, saytda=True)
              .prefetch_related("rasmlar", "xususiyatlar", "avtomobillar",
                                "variantlar__avtomobil", "variantlar__mahsulot", "variantlar__rasmlar")
              .select_related("mahsulot_kategoriyasi"))
        avtomobil = self.request.query_params.get("avtomobil")
        kategoriya = self.request.query_params.get("kategoriya")
        if avtomobil:
            qs = qs.filter(Q(avtomobillar__slug=avtomobil) | Q(variantlar__avtomobil__slug=avtomobil))
        if kategoriya:
            qs = qs.filter(mahsulot_kategoriyasi__slug=kategoriya)
        return qs.distinct()

    @action(detail=True, methods=["get"])
    def tavsiyalar(self, request, pk=None):
        """Tanlangan mashina uchun boshqa mos ehtiyot qismlar (6 tagacha).

        ?mashina=<Avtomobil nomi yoki slug>
        """
        mahsulot = self.get_object()
        mashina = (request.query_params.get("mashina") or "").strip()
        if not mashina:
            return Response([])
        qs = (self.get_queryset()
              .filter(Q(avtomobillar__nomi=mashina) | Q(avtomobillar__slug=mashina)
                      | Q(variantlar__avtomobil__nomi=mashina) | Q(variantlar__avtomobil__slug=mashina))
              .exclude(pk=mahsulot.pk)
              .distinct())
        # Avval boshqa kategoriyalardan (to'ldiruvchi qismlar), keyin shu kategoriyadan
        boshqa = list(qs.exclude(mahsulot_kategoriyasi=mahsulot.mahsulot_kategoriyasi)[:6])
        if len(boshqa) < 6:
            boshqa += list(qs.filter(mahsulot_kategoriyasi=mahsulot.mahsulot_kategoriyasi)[: 6 - len(boshqa)])
        return Response(self.get_serializer(boshqa, many=True).data)


class CheckoutThrottle(AnonRateThrottle):
    rate = "20/hour"


class CheckoutView(APIView):
    """Savatdan qoralama buyurtma yaratadi va Telegram botga havola qaytaradi."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [CheckoutThrottle]

    def post(self, request):
        ser = CheckoutSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            qatorlar, jami = hisobla(ser.validated_data["mahsulotlar"])
        except SavatXatosi as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        token = secrets.token_urlsafe(16)[:22]
        b = Buyurtma.objects.create(
            mahsulotlar=qatorlar, jami_summa=jami, izoh=ser.validated_data["izoh"],
            holat="qoralama", token=token,
        )
        bot = getattr(settings, "ORDER_BOT_USERNAME", "KudoBuyurtmalarBot").lstrip("@")
        return Response(
            {"id": b.id, "token": token, "jami_summa": jami, "bot_url": f"https://t.me/{bot}?start=o_{token}"},
            status=status.HTTP_201_CREATED,
        )


class CheckoutHolatView(APIView):
    """Sayt savatni bo'shatishi uchun: bot orqali tasdiqlanganmi yoki yo'q.

    Faqat holatni qaytaradi — shaxsiy ma'lumot yo'q. Token 22 belgili tasodifiy satr.
    """

    authentication_classes = []
    permission_classes = []

    def get(self, request, token):
        b = Buyurtma.objects.filter(token=token).only("holat").first()
        if not b:
            return Response({"detail": "topilmadi"}, status=status.HTTP_404_NOT_FOUND)
        return Response({"holat": b.holat})
