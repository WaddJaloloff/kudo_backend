"""Savatdagi mahsulotlardan buyurtma qatorlarini narxlari bilan hisoblash.

Narx va nom har doim bazadan olinadi — mijoz yuborgan qiymatlarga ishonilmaydi.
"""
from .models import Mahsulot, MahsulotVarianti


class SavatXatosi(ValueError):
    pass


def _mavjud(qoldiq):
    return qoldiq is None or qoldiq > 0


def _variant_qoldigi(v, mahsulot):
    return v.billz_qoldiq if (v.billz_sku or "").strip() else mahsulot.billz_qoldiq


def mashina_turlari(mahsulot, faqat_mavjud=True):
    """Mahsulotning mashina turlari: avval asosiy mahsulotniki, keyin alohida variantlar.
    faqat_mavjud=True — Billz'da qoldig'i tugaganlari chiqarib tashlanadi."""
    variantlar = {v.avtomobil.nomi: v for v in mahsulot.variantlar.all()}
    nomlar = []
    for a in mahsulot.avtomobillar.all():
        v = variantlar.get(a.nomi)
        qoldiq = _variant_qoldigi(v, mahsulot) if v else mahsulot.billz_qoldiq
        if not faqat_mavjud or _mavjud(qoldiq):
            nomlar.append(a.nomi)
    for nomi, v in variantlar.items():
        if nomi not in nomlar and (not faqat_mavjud or _mavjud(_variant_qoldigi(v, mahsulot))):
            nomlar.append(nomi)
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
        if m is None or not m.saytda:
            raise SavatXatosi(f"Mahsulot topilmadi: {item['id']}")
        soni = int(item.get("soni") or 0)
        if soni < 1 or soni > 1000:
            raise SavatXatosi(f"Noto'g'ri miqdor: {m.nomi}")

        mashina = (item.get("mashina_turi") or "").strip()
        hammasi = mashina_turlari(m, faqat_mavjud=False)
        avtolar = mashina_turlari(m)
        if hammasi and mashina in hammasi and mashina not in avtolar:
            raise SavatXatosi(f"«{m.nomi}» ({mashina}) omborda tugagan")
        if hammasi and mashina not in hammasi:
            raise SavatXatosi(f"Mashina turini tanlang: {m.nomi}")

        v = variantlar.get((m.id, mashina)) if mashina else None
        qoldiq = _variant_qoldigi(v, m) if v else m.billz_qoldiq
        if not hammasi and not _mavjud(qoldiq):
            raise SavatXatosi(f"«{m.nomi}» omborda tugagan")
        if qoldiq is not None and soni > qoldiq:
            raise SavatXatosi(f"«{m.nomi}»: omborda faqat {qoldiq} dona qoldi")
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
