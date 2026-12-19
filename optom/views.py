from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core import billz_katalog

from . import tolov, xizmat
from .auth import (BAND, CHEKLANGAN, TELEGRAM_KERAK, TG_MUDDAT, KirishThrottle, MijozKerak, TokenAuth,
                   boshqa_telegram, kirish_qayd, telegram_tekshir)
from .models import OptomAriza, OptomChegirma, OptomMahsulot, OptomMijoz, chegirma_foizi


def _chegirmalar():
    return [{"min_summa": c.min_summa, "foiz": c.foiz} for c in OptomChegirma.objects.all()]


def _mijoz_json(m):
    return {"ism": m.nomi}


class _Mijoz(APIView):
    authentication_classes = [TokenAuth]
    permission_classes = [MijozKerak]

    @property
    def mijoz(self):
        return self.request.user.mijoz

    def ariza(self, pk):
        return (OptomAriza.objects.filter(mijoz=self.mijoz, pk=pk)
                .prefetch_related("qatorlar__mahsulot__mahsulot__rasmlar", "tarix").first())


class KirishView(APIView):
    """POST {token, init_data?} -> mijoz ma'lumoti. Token noto'g'ri bo'lsa 401."""

    authentication_classes = []
    permission_classes = []
    throttle_classes = [KirishThrottle]

    def post(self, request):
        token = str(request.data.get("token") or "").strip()
        mijoz = OptomMijoz.objects.filter(token=token).first() if token else None
        if not mijoz or not mijoz.faol:
            return Response({"detail": CHEKLANGAN if mijoz else "Kod noto'g'ri. Iltimos, tekshirib qayta kiriting."},
                            status=status.HTTP_401_UNAUTHORIZED)
        bot_token = xizmat.optom_bot_token()
        user = telegram_tekshir(str(request.data.get("init_data") or ""), bot_token, max_yosh=TG_MUDDAT)
        if bot_token:
            # Bir kod — bitta Telegram akkaunt. Kod faqat Telegram ichida (bot orqali) kiritiladi.
            if boshqa_telegram(mijoz, user):
                return Response({"detail": BAND, "band": True}, status=status.HTTP_403_FORBIDDEN)
            if not user:
                return Response({"detail": TELEGRAM_KERAK}, status=status.HTTP_403_FORBIDDEN)
        kirish_qayd(mijoz, user)
        return Response({"mijoz": _mijoz_json(mijoz)})


class KatalogView(_Mijoz):
    def get(self, request):
        billz_katalog.kerak_bolsa_fonda()
        qs = OptomMahsulot.objects.filter(faol=True).select_related("mahsulot").prefetch_related("mahsulot__rasmlar")
        return Response({
            "mijoz": _mijoz_json(self.mijoz),
            "chegirmalar": _chegirmalar(),
            "mahsulotlar": [{
                "id": m.id,
                "nomi": m.nomi,
                "rasm": m.rasm_manzil(request),
                "narx_dona": m.narx_dona,
                "pachka_soni": m.pachka_soni,
                "pachka_narx": m.pachka_narx,
                "omborda": m.omborda,
                "keladi_sana": m.keladi_sana.isoformat() if m.keladi_sana and not m.omborda else None,
            } for m in qs],
        })


def ariza_json(request, a, toliq=True):
    d = {
        "id": a.id,
        "holat": a.holat,
        "holat_nomi": a.get_holat_display(),
        "summa": a.summa,
        "chegirma_foiz": a.chegirma_foiz,
        "chegirma_summa": a.chegirma_summa,
        "jami": a.jami,
        "asl_jami": a.asl_jami,
        "yaratilgan": a.yaratilgan_vaqti.isoformat(),
        "yangilangan": a.yangilangan_vaqti.isoformat(),
        "tolov_usuli": a.tolov_usuli,
    }
    if not toliq:
        return d
    qatorlar = list(a.qatorlar.all())
    d.update({
        "admin_izohi": a.admin_izohi,
        "mijoz_izohi": a.mijoz_izohi,
        # Mijoz faqat admin yuborgandan keyin o'zgarishlarni ko'radi
        "ozgarishlar_korinadi": a.holat not in (OptomAriza.YANGI, OptomAriza.KORILMOQDA, OptomAriza.QAYTARILDI),
        "qatorlar": [{
            "id": q.id,
            "mahsulot_id": q.mahsulot_id,
            "nomi": q.nomi,
            "rasm": q.mahsulot.rasm_manzil(request),
            "birlik": q.birlik,
            "soni": q.soni,
            "pachka_soni": q.pachka_soni,
            "narx_dona": q.narx_dona,
            "summa": q.summa,
            "izoh": q.admin_izohi,
            "ozgarish": q.ozgarish,
            "asl_birlik": q.asl_birlik,
            "asl_soni": q.asl_soni,
            "asl_narx_dona": q.asl_narx_dona,
        } for q in qatorlar],
        "tarix": [{"kim": t.kim, "matn": t.matn, "vaqt": t.vaqt.isoformat()} for t in a.tarix.all()],
        "tolov": tolov.havolalar(a) if a.holat == OptomAriza.TASDIQLANDI else None,
    })
    if not d["ozgarishlar_korinadi"]:
        # Admin hali ishlayotgan bo'lsa — mijoz o'zi yuborgan holatni ko'radi
        asl = []
        for q in d["qatorlar"]:
            if q["asl_soni"] is None:
                continue
            dona = q["asl_soni"] * (q["pachka_soni"] if q["asl_birlik"] == "pachka" else 1)
            asl.append({**q, "soni": q["asl_soni"], "birlik": q["asl_birlik"], "narx_dona": q["asl_narx_dona"],
                        "summa": dona * (q["asl_narx_dona"] or 0), "izoh": "", "ozgarish": ""})
        summa = sum(q["summa"] for q in asl)
        foiz = chegirma_foizi(summa)
        d.update(qatorlar=asl, summa=summa, chegirma_foiz=foiz, chegirma_summa=summa * foiz // 100,
                 jami=summa - summa * foiz // 100)
    return d


class QatorSer(serializers.Serializer):
    mahsulot_id = serializers.IntegerField()
    birlik = serializers.ChoiceField(choices=["pachka", "dona"], default="pachka")
    soni = serializers.IntegerField(min_value=0, max_value=100000)


class ArizaYaratSer(serializers.Serializer):
    qatorlar = QatorSer(many=True)
    izoh = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")


class ArizalarView(_Mijoz):
    def get(self, request):
        qs = OptomAriza.objects.filter(mijoz=self.mijoz)[:100]
        return Response([ariza_json(request, a, toliq=False) for a in qs])

    def post(self, request):
        ser = ArizaYaratSer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            a = xizmat.ariza_yarat(self.mijoz, ser.validated_data["qatorlar"], ser.validated_data["izoh"])
        except xizmat.HolatXatosi as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ariza_json(request, self.ariza(a.pk)), status=status.HTTP_201_CREATED)


class TaklifOlibTashlashView(_Mijoz):
    def post(self, request, pk, qator_id):
        a = self.ariza(pk)
        if not a:
            return Response({"detail": "Topilmadi"}, status=status.HTTP_404_NOT_FOUND)
        try:
            xizmat.taklifni_olib_tashlash(a, qator_id)
        except xizmat.HolatXatosi as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ariza_json(request, self.ariza(pk)))


class ArizaView(_Mijoz):
    AMALLAR = {
        "tasdiqlash": lambda a, izoh: xizmat.tasdiqlash(a, izoh),
        "qaytarish": lambda a, izoh: xizmat.qaytarish(a, izoh),
        "bekor": lambda a, izoh: xizmat.mijoz_bekor(a),
    }

    def get(self, request, pk):
        a = self.ariza(pk)
        if not a:
            return Response({"detail": "Topilmadi"}, status=status.HTTP_404_NOT_FOUND)
        return Response(ariza_json(request, a))

    def post(self, request, pk, amal):
        a = self.ariza(pk)
        fn = self.AMALLAR.get(amal)
        if not a or not fn:
            return Response({"detail": "Topilmadi"}, status=status.HTTP_404_NOT_FOUND)
        try:
            fn(a, str(request.data.get("izoh") or "")[:2000])
        except xizmat.HolatXatosi as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(ariza_json(request, self.ariza(pk)))
