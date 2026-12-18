"""Billz tovari nomidan (ruscha, masalan «КУДО Амортизатор Нексия 3 передний комп») saytdagi
mahsulot va mashina turlarini topish.

Natija: (mahsulot_nomi | None, [avtomobil nomlari], izoh). Faqat aniq moslik qaytariladi —
noaniq holatlar admin'da qo'lda bog'lanadi.
"""
import re

# (shart regex, mahsulot nomi yoki {mashina: mahsulot} lug'ati). Tartib muhim: aniqroq qoida oldinda.
QISMLAR = [
    (r"корзина.*диск.*выжимн", "Karzina nabor v sbore"),
    (r"корзина", "Karzina"),
    (r"диск сцеплен", "Disk Scepleniya"),
    (r"амортизатор.*передн", "Amortizator oldi"),
    (r"амортизатор.*задн", "Amortizator Orqa"),
    (r"пыльник гранат", "Granata pilnik"),
    (r"пыльник рулев", "Rulevoy kalonka pilnik"),
    (r"граната внутр", "Granata ichki"),
    (r"граната наруж", "Granata tashqi"),
    (r"рулевая ка?л?олонка|рулевая калонка", {"Damas": "Damas Rulevoy kalonka"}),
    (r"глушитель гофра", "Gofra glushitel"),
    (r"датчик холостого", "Erkin harakatlanish klapani"),
    (r"бензонасос в сборе", "Benzonasos v sbore"),
    (r"бензонасос", {"Damas": "Benzonasos Damas", "*": "Benzonasos motorchik"}),
    (r"подшипник выжимн", {"Cobalt": "Podshipnik vijimnoy Cobalt", "Lacetti": "Podshipnik vijimnoy Lacetti"}),
    (r"подшипник передн", "Podshipnik oldi"),
    (r"подшипник задн", "Podshipnik orqa"),
    (r"ступица", "Stupitsa v sbore"),
    (r"радиатор печк", "Radiator pechka"),
    (r"радиатор", "Radiator"),
    (r"помпа", "Suv Nasosi"),
    (r"бобина(?!.*муштук)", "Babina"),
    (r"модул", "Modul"),
    (r"трамбл", "Tramblyor"),
    (r"свеча.*3 контакт", "Svecha 3 kontakt"),
    (r"свеча.*iridium", "Svecha Iridium"),
    (r"свечные провода", "Svecha provoda Silicon"),
    (r"опорный диск перфорац", "Oporniy disk Perfomance"),
    (r"опорный диск", "Oporniy disk"),
]

# Mashina oilasi: (regex, [aniqroq nomlar ... umumiy nom]) — mahsulotda bor birinchisi olinadi.
MASHINALAR = [
    (r"(нексия|nexia)\s*(r\s*)?3", ["Nexia 3"]),
    (r"(нексия|nexia)[^/,]*(донс|dohc|dons)[^/,]*1[.,]5", ["Nexia DOHC 1.5", "Nexia DOHC", "Nexia"]),
    (r"(нексия|nexia)[^/,]*(донс|dohc|dons)[^/,]*1[.,]6", ["Nexia DOHC 1.6", "Nexia DOHC", "Nexia"]),
    (r"(нексия|nexia)[^/,]*(1[.,]6)", ["Nexia DOHC 1.6", "Nexia DOHC", "Nexia"]),
    (r"(нексия|nexia)[^/,]*(1[.,]5)", ["Nexia DOHC 1.5", "Nexia DOHC", "Nexia"]),
    (r"(нексия|nexia)[^/,]*(донс|dohc|dons)", ["Nexia DOHC", "Nexia"]),
    (r"(нексия|nexia)[^/,]*(сонс|sohc|sons)[^/,]*(euro|евро)", ["Nexia SOHC EURO", "Nexia SOHC", "Nexia"]),
    (r"(нексия|nexia)[^/,]*(сонс|sohc|sons)", ["Nexia SOHC", "Nexia"]),
    (r"(нексия|nexia)(?!\s*(r\s*)?3)", ["Nexia"]),
    (r"(спарк|спар\b|spark)", ["Spark"]),
    (r"(кобальт|кобалт|cobalt|сobalt)[^/,]*\b(ат|at)\b[^/,]*\blh\b", ["Cobalt AT LH", "Cobalt AT", "Cobalt"]),
    (r"(кобальт|кобалт|cobalt|сobalt)[^/,]*\b(ат|at)\b[^/,]*\brh\b", ["Cobalt AT RH", "Cobalt AT", "Cobalt"]),
    (r"(кобальт|кобалт|cobalt|сobalt)[^/,]*\b(ат|at|ат)\b", ["Cobalt AT", "Cobalt"]),
    (r"(кобальт|кобалт|cobalt|сobalt)[^/,]*\b(мт|mt|мх|mx)\b", ["Cobalt MT", "Cobalt"]),
    (r"(кобальт|кобалт|cobalt|сobalt)", ["Cobalt"]),
    (r"(ласетти|lacetti|optra)[^/,]*1[.,]8[^/,]*\b(ат|at)\b", ["Lasetti 1.8 AT", "Lacetti"]),
    (r"(ласетти|lacetti|optra)[^/,]*1[.,]8", ["Lasetti 1.8 MT", "Lacetti"]),
    (r"(ласетти|lacetti|optra)[^/,]*1[.,]6", ["Lasetti 1.6", "Lacetti"]),
    (r"(ласетти|lacetti|optra)", ["Lacetti"]),
    (r"(матиз|matiz)\s*(бест|best)", ["Matiz BEST", "Matiz"]),
    (r"(матиз|matiz)\s*(евро|euro)", ["Matiz EURO", "Matiz"]),
    (r"(матиз|matiz)(?!\s*(бест|best|евро|euro))", ["Matiz"]),
    (r"(тико|tico)", ["Tico"]),
    (r"(дамас|damas)", ["Damas"]),
    (r"(жентра|gentra)[^/,]*\b(ат|at)\b[^/,]*\blh\b", ["Gentra AT LH", "Gentra"]),
    (r"(жентра|gentra)[^/,]*\b(ат|at)\b[^/,]*\brh\b", ["Gentra AT RH", "Gentra"]),
    (r"(жентра|gentra)", ["Gentra"]),
    (r"(каптива|captiva)[^/,]*3[.,]2", ["Captiva 1 (3.2L)", "Captiva (2-3-4)"]),
    (r"(каптива|captiva)", ["Captiva (2-3-4)", "Captiva 1 (3.2L)"]),
    (r"(малибу|malibu)[\s-]*2", ["Malibu 2"]),
    (r"(малибу|malibu)", ["Malibu 1"]),
    (r"(оникс|onix)", ["Onix"]),
    (r"(трекер|tracker)[\s-]*2", ["Tracker 2"]),
    (r"(монза|monza)", ["Monza"]),
]


def _norm(nomi):
    s = (nomi or "").lower().replace("ё", "е")
    s = re.sub(r"^\s*(kudo|кудо)\s+", "", s)
    s = s.replace("сцепленя", "сцепления").replace("бензанасос", "бензонасос").replace("внутреная", "внутренняя")
    return re.sub(r"\s+", " ", s).strip()


def mashinalar(nomi):
    """Nomda tilga olingan mashina oilalari: [[aniq, ..., umumiy], ...]"""
    s = _norm(nomi)
    natija, band = [], []
    for regex, nomlar in MASHINALAR:
        for m in re.finditer(regex, s):
            if any(a < m.end() and m.start() < b for a, b in band):
                continue  # matnning shu qismi aniqroq qoida bilan olingan
            band.append((m.start(), m.end()))
            natija.append(nomlar)
    return natija


def mosla(nomi, mahsulot_mashinalari):
    """mahsulot_mashinalari: {mahsulot_nomi: set(mashina nomlari)} — saytdagi mahsulotlar.
    Natija: (mahsulot_nomi | None, [mashinalar], izoh)."""
    s = _norm(nomi)
    qoida = next((q for r, q in QISMLAR if re.search(r, s)), None)
    if qoida is None:
        return None, [], "Saytda mos mahsulot turi yo'q"
    oilalar = mashinalar(nomi)
    if not oilalar:
        return None, [], "Nomda mashina turi topilmadi"

    if isinstance(qoida, dict):
        umumiy = [o[-1] for o in oilalar]
        mahsulot = next((qoida[u] for u in umumiy if u in qoida), qoida.get("*"))
        if not mahsulot:
            return None, [], "Saytda mos mahsulot turi yo'q"
    else:
        mahsulot = qoida
    if mahsulot not in mahsulot_mashinalari:
        return None, [], f"Saytda «{mahsulot}» mahsuloti yo'q"

    bor = mahsulot_mashinalari[mahsulot]
    tanlangan, topilmadi = [], []
    for nomlar in oilalar:
        mos = next((n for n in nomlar if n in bor), None)
        (tanlangan if mos else topilmadi).append(mos or nomlar[-1])
    if not tanlangan:
        return None, [], f"«{mahsulot}» da {', '.join(topilmadi)} mashinasi yo'q"
    izoh = f"{', '.join(topilmadi)} mashinasi «{mahsulot}» da yo'q" if topilmadi else ""
    return mahsulot, list(dict.fromkeys(tanlangan)), izoh
