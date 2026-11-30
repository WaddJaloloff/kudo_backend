"""Savatdagi mahsulotlardan buyurtma qatorlarini narxlari bilan hisoblash.

Narx va nom har doim bazadan olinadi — mijoz yuborgan qiymatlarga ishonilmaydi.
"""
from .models import Mahsulot, MahsulotVarianti


class SavatXatosi(ValueError):
    pass


def mashina_turlari(mahsulot):
    """Mahsulotning barcha mashina turlari: avval asosiy mahsulotniki, keyin alohida variantlar."""
    nomlar = [a.nomi for a in mahsulot.avtomobillar.all()]
    for v in mahsulot.variantlar.all():
        if v.avtomobil.nomi not in nomlar:
            nomlar.append(v.avtomobil.nomi)
    return nomlar


def hisobla(items):
    """items: [{"id": int, "soni": int, "mashina_turi": str}] -> (qatorlar, jami_summa)."""
    if not items:
        raise SavatXatosi("Savat bo'sh")

    ids = [int(i["id"]) for i in items]
    mahsulotlar = {
        m.id: m for m in Mahsulot.objects.filter(id__in=ids).prefetch_related("avtomobillar", "variantlar__avtomobil")
    }
    variantlar = {
        (v.mahsulot_id, v.avtomobil.nomi): v
        for v in MahsulotVarianti.objects.filter(mahsulot_id__in=ids).select_related("avtomobil", "mahsulot")
    }

    qatorlar, jami = [], 0
    for item in items:
        m = mahsulotlar.get(int(item["id"]))
        if m is None:
            raise SavatXatosi(f"Mahsulot topilmadi: {item['id']}")
        soni = int(item.get("soni") or 0)
        if soni < 1 or soni > 1000:
            raise SavatXatosi(f"Noto'g'ri miqdor: {m.nomi}")

        mashina = (item.get("mashina_turi") or "").strip()
        avtolar = mashina_turlari(m)
        if avtolar and mashina not in avtolar:
            raise SavatXatosi(f"Mashina turini tanlang: {m.nomi}")

        v = variantlar.get((m.id, mashina)) if mashina else None
        nomi = v.amaldagi_nomi if v else m.nomi
        narx = v.amaldagi_narx if v else m.narx
        summa = (narx or 0) * soni
        jami += summa
        qatorlar.append({
            "id": m.id,
            "variant_id": v.id if v else None,
            "nomi": nomi,
            "mashina_turi": mashina,
            "soni": soni,
            "narx": narx,
            "summa": summa,
        })
    return qatorlar, jami


def narxi_toliqmi(qatorlar):
    return all(q.get("narx") for q in qatorlar)


def som(n):
    return f"{int(n or 0):,}".replace(",", " ") + " so'm"
