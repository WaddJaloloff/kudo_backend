"""O'zbekiston telefon raqamini tekshirish va +998XXXXXXXXX ko'rinishiga keltirish.

Odamlar raqamni turlicha yozadi: "+998 (90) 007-71-19", "998900077119", "90 007 71 19",
"900077119", "8 90 007 71 19", "0900077119", "00998900077119" — hammasi bitta formatga keladi.
"""
import re

NAMUNA = "90 123 45 67"


def uz_telefon(matn):
    """(raqam, xato) qaytaradi.

    raqam — "+998XXXXXXXXX" yoki None.
    xato  — None, "xorijiy" (boshqa davlat raqami) yoki "notogri" (raqamga o'xshamaydi).
    """
    matn = (matn or "").strip()
    plus = matn.startswith("+")
    raqamlar = re.sub(r"\D", "", matn)
    if raqamlar.startswith("00"):  # 00998... — xalqaro prefiks
        raqamlar, plus = raqamlar[2:], True

    if len(raqamlar) == 12 and raqamlar.startswith("998"):
        asosiy = raqamlar[3:]
    elif len(raqamlar) == 9:  # 90 123 45 67 ("+90 123 45 67" ham — bu to'liq xorijiy raqam emas)
        asosiy = raqamlar
    elif len(raqamlar) == 10 and raqamlar[0] in "08" and not plus:
        asosiy = raqamlar[1:]  # 0 90 123 45 67 yoki eski uslub: 8 90 123 45 67
    else:
        if raqamlar and not raqamlar.startswith("998") and (plus or len(raqamlar) >= 11):
            return None, "xorijiy"
        return None, "notogri"

    # Operator / hudud kodi 0 yoki 1 bilan boshlanmaydi (90, 91, 33, 71, 20 ...)
    if asosiy[0] in "01":
        return None, "notogri"
    return "+998" + asosiy, None
