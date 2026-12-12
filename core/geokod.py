"""Koordinatadan o'qiladigan manzil matni (OpenStreetMap Nominatim, o'zbek tilida).

Masalan: "Toshkent, Chilonzor tumani, Chilonzor 9 kvartal, 1-uy".
Xonadon va mo'ljalni xaritadan bilib bo'lmaydi — ularni mijoz o'zi yozib qo'shadi.
"""
import logging

import requests

log = logging.getLogger(__name__)

URL = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "KudoOrderBot/1.0"


def _toza(s):
    return (s or "").strip().replace(" Tumani", " tumani").replace(" Viloyati", " viloyati")


def manzil_matni(address):
    """Nominatim'ning `address` lug'atidan qisqa manzil yasaydi."""
    a = address or {}
    qismlar = []

    def qosh(qiymat):
        q = _toza(qiymat)
        if not q:
            return
        # Takrorlarni tashlaymiz: "Chilonzor" va "Chilonzor tumani" — bittasi yetadi
        if any(q.lower() in mavjud.lower() or mavjud.lower() in q.lower() for mavjud in qismlar):
            return
        qismlar.append(q)

    shahar = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet")
    qosh(shahar or a.get("state"))
    qosh(a.get("city_district") or a.get("district") or a.get("county"))
    qosh(a.get("locality") or a.get("neighbourhood") or a.get("quarter") or a.get("suburb"))
    qosh(a.get("road"))
    if a.get("house_number"):
        qismlar.append(f"{a['house_number'].strip()}-uy")
    nom = a.get("amenity") or a.get("shop") or a.get("building") or a.get("office")
    if nom and nom.lower() not in ("yes", "house", "apartments"):
        qismlar.append(f"{nom.strip()} yonida")
    return ", ".join(qismlar)


def manzil_nomi(lat, lon, timeout=5):
    """Koordinatadan manzil matni; topilmasa yoki xizmat javob bermasa — bo'sh satr."""
    try:
        r = requests.get(URL, params={
            "format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}",
            "zoom": 18, "addressdetails": 1, "accept-language": "uz",
        }, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        r.raise_for_status()
        return manzil_matni(r.json().get("address"))[:300]
    except (requests.RequestException, ValueError) as e:
        log.warning("Manzilni aniqlab bo'lmadi (%s, %s): %s", lat, lon, e)
        return ""
