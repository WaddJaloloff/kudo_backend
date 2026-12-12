# KUDO Optom do'kon — hujjat (spec)

Ulgurji (optom) mijozlar uchun alohida do'kon. Mijoz Telegram botdagi webview'ni ochadi, menejer
bergan kodni (token) kiritadi va Google Sheets'ga o'xshash jadvaldan kerakli mahsulotlar sonini yozadi.
Buyurtma darhol sotuv emas — **ariza** bo'lib keladi. Menejer arizani ko'rib chiqadi, o'zgartiradi,
izoh yozadi va mijozga qaytaradi. Mijoz o'zgarishlarni rangli belgilar bilan ko'radi va tasdiqlaydi.
Shundan keyin Payme yoki Uzum orqali to'laydi, Billz'da qoldiq kamayadi.

Foydalanuvchilar asosan keksa yoshdagi do'kon egalari, shuning uchun hamma narsa katta, sodda va bir
ekranda.

---

## 1. Umumiy oqim

```
Admin: mijoz yaratadi (faqat ism) ──► 24 belgili token avtomatik
        │
        ▼  (tokenni mijozga Telegram/telefon orqali beradi)
Mijoz: botda «🛒 Optom do'kon» ──► tokenni kiritadi (1 marta) ──► jadval
        │  soni yozadi, pachka/dona tanlaydi, pastki panelda jami + chegirma
        ▼  «Ariza yuborish»
ARIZA (yangi) ──► admin guruhiga Telegram xabar
        │
Admin: ochadi (holat: ko'rib chiqilmoqda) ── soni/narxni o'zgartiradi, 0 = olib tashlash,
        │                                    yangi mahsulot taklif qiladi, izoh yozadi
        ▼  «Saqlash va mijozga yuborish»
MIJOZDA ──► mijozga botda xabar + «Arizani ochish» tugmasi
        │
Mijoz: o'zgarishlarni ko'radi (sariq/yashil/qizil)
        ├─ «Roziman, tasdiqlayman» ──► TASDIQLANDI ──► Billz: bron (qoldiq kamayadi)
        │                                  │
        │                                  ▼  Payme / Uzum / admin «naqd»
        │                               TO'LANDI ──► admin «Topshirildi» ──► YAKUNLANDI ──► Billz: sotuv yopiladi
        └─ «Rozi emasman» + izoh ──► QAYTARILDI ──► admin to'g'rilab qayta yuboradi
Istalgan paytda (topshirilgunga qadar) bekor qilish ──► BEKOR ──► Billz: bron qaytariladi (plus)
```

### Holatlar

| Kod | Admin ko'radi | Mijoz ko'radi | Kim o'zgartiradi |
|---|---|---|---|
| `yangi` | Yangi ariza | Yuborildi — ko'rib chiqilmoqda | mijoz yaratadi |
| `korilmoqda` | Ko'rib chiqilmoqda | Ko'rib chiqilmoqda | admin ochganda avtomatik |
| `mijozda` | Mijoz tasdig'ini kutmoqda | **Javobingiz kerak!** | admin «yuborish» |
| `qaytarildi` | Mijoz izoh bilan qaytardi | Izohingiz yuborildi | mijoz «rozi emasman» |
| `tasdiqlandi` | Tasdiqlandi — to'lov kutilmoqda | To'lov kutilmoqda | mijoz «roziman» |
| `tolandi` | To'landi | To'landi — tayyorlanmoqda | Payme/Uzum yoki admin «naqd» |
| `yakunlandi` | Yakunlandi (topshirildi) | Topshirildi | admin «Topshirildi» |
| `bekor` | Bekor qilindi | Bekor qilindi | admin yoki mijoz |

Admin qatorlarni faqat `yangi`, `korilmoqda`, `qaytarildi` holatlarida tahrirlay oladi. Mijoz
admin ishlayotgan paytda o'zgarishlarni ko'rmaydi — faqat «yuborish» bosilgandan keyin.

---

## 2. Token

* Admin panel → **Optom savdo → Optom mijozlar → Qo'shish**. Faqat ism (telefon va ichki izoh ixtiyoriy).
* Saqlanganda **24 belgili** tasodifiy token yaratiladi (`secrets`, harf+raqam, chalkash
  `0 O 1 l I` belgilarsiz). Takrorlanmasligi bazada tekshiriladi.
* Mijoz sahifasida token katta shriftda, **«Nusxalash»** va **«Mijozga yuboriladigan matnni nusxalash»** tugmalari bilan.
* Token yo'qolsa yoki boshqaga o'tib qolsa: ro'yxatda belgilab **«Yangi token berish»** — eskisi darhol ishlamay qoladi.
* «Faol» belgisini olib tashlash — mijozni bloklaydi.
* Xavfsizlik: kirish IP bo'yicha soatiga 20 urinish bilan cheklangan; token har so'rovda
  `X-Optom-Token` sarlavhasida yuboriladi; mijoz faqat o'z arizalarini ko'radi.
* Webview Telegram ichida ochilsa, `initData` imzosi bot tokeni bilan tekshiriladi va mijozning
  Telegram ID'si bog'lanadi — xabarlar shu orqali yuboriladi.

---

## 3. Mijoz ekranlari (`/optom`)

**Kirish.** Katta katak, «Nusxalangan kodni qo'yish» tugmasi (bufer), «Kirish». Token brauzerda
saqlanadi — keyingi safar so'ralmaydi.

**Jadval (asosiy ekran)** — yuqoridan pastga:
1. **Navbar** — KUDO logotipi, mijoz ismi, «Arizalarim» (javob kutayotgan arizalar soni sariq nishonda), chiqish.
2. **Chegirma banneri** — 3 pog'ona: `10 mln+ 3%`, `20 mln+ 5%`, `30 mln+ 7%`. Joriy pog'ona
   ajratib ko'rsatiladi va «Yana X so'm qo'shsangiz — 5% chegirma» yoziladi.
3. **Qidiruv** — yopishqoq (sticky), nom bo'yicha.
4. **Jadval** — ustunlar: **Rasm** (bosilsa to'liq ekranda kattalashadi) · **Mahsulot** (nomi,
   tahrirlanmaydi; narx pachka yoki dona uchun; tanlangan bo'lsa qator summasi) · **Birlik**
   (`pachka` / `dona` tugmalari; pachkada 1 dona bo'lsa faqat dona) · **Soni** (katta raqamli katak).
   Tanlangan qatorlar yashil.
5. **Pastki panel (bottom sheet)** — doim ko'rinadi: Jami, Chegirma %, **To'lanadi**,
   «Ariza yuborish». Tepasini bossangiz tanlanganlar ro'yxati (o'chirish tugmasi bilan) va izoh katagi
   ochiladi. Yuborishdan oldin «Ha, yuborish / Yo'q» tasdig'i.
   Tanlov brauzerda saqlanadi (webview yopilsa ham yo'qolmaydi).

**Arizalarim.** Har bir ariza — raqam, sana, holat (rangli), summa. Javob kerak bo'lganlari sariq ramkada.

**Ariza.** Yuqorida holat va oddiy tilda «nima qilish kerak». Menejer izohi ko'k blokda.
O'zgarishlar:
* 🟨 **sariq** — soni/birligi/narxi o'zgardi, eskisi chizilgan, yangisi qalin;
* 🟩 **yashil** — «YANGI TAKLIF», menejer qo'shgan;
* 🟥 **qizil** — «OLIB TASHLANDI», chizilgan;
* har qatorda menejerning izohi (💬).
Pastda hisob («Siz so'ragan edingiz» chizilgan holda) va katta tugmalar: **«Roziman, tasdiqlayman»**
yoki **«Rozi emasman, o'zgartirish so'rayman»** (izoh majburiy). Tasdiqlangandan keyin **Payme** va
**Uzum** tugmalari. Pastda «Tarix».

---

## 4. Admin panel (Optom savdo bo'limi)

* **Optom arizalar** — holat tugmalari (Yangi, Ko'rib chiqilmoqda, ...) bilan ro'yxat. Arizani ochganda:
  * tepada sariq blokda «nima qilish kerak» ko'rsatmasi;
  * mijoz izohi, **mijozga izoh** katagi, hisob, tarix;
  * **Mahsulotlar** jadvali: rasm, mahsulot, «Mijoz so'ragan», birlik, soni, narx (1 dona), summa,
    o'zgarish belgisi, izoh (mijozga). Soni = 0 → olib tashlash. «Yana qo'shish» → yangi taklif
    (narx bo'sh qolsa — joriy optom narx). Mavjud qatorda mahsulotni almashtirib bo'lmaydi.
  * o'ng tomonda tugmalar: **📤 Saqlash va mijozga yuborish**, **💵 To'landi (naqd)**,
    **📦 Topshirildi — yakunlash**, **❌ Bekor qilish** (sabab mijozga boradi). Holatga qarab chiqadi.
  * ariza o'chirilmaydi — faqat bekor qilinadi (tarix va Billz saqlanadi).
* **Optom mijozlar** — yaratish, token, faol/bloklash, arizalar soni, oxirgi kirish.
* **Optom mahsulotlar (jadval)** — mijoz ko'radigan jadval. Ro'yxatning o'zida narx, pachkadagi son,
  ko'rinish va tartibni tahrirlash. **«Saytdagi mahsulotlarni jadvalga qo'shish»** tugmasi saytdagi
  hamma mahsulotni (rasm, Billz SKU bilan bog'langan holda) *yashirin* qo'shadi — narxni to'g'rilab yoqasiz.
  Rasm/SKU bo'sh bo'lsa saytdagi mahsulotniki olinadi.
* **Chegirma pog'onalari** — 10/20/30 mln → 3/5/7% (o'zgartirsa bo'ladi; mijoz banneri avtomatik yangilanadi).
* **Optom to'lovlar** — Payme/Uzum tranzaksiyalari (faqat ko'rish).

Telegram xabarlari: yangi ariza, mijoz tasdiqladi/qaytardi/bekor qildi, to'lov keldi — admin
guruhiga (`OPTOM_ADMIN_CHAT_ID`, bo'sh bo'lsa `TELEGRAM_CHAT_ID`). Mijozga — ariza yuborildi,
to'lov qabul qilindi, topshirildi, bekor qilindi (optom bot orqali, «Arizani ochish» tugmasi bilan).

---

## 5. Narx va chegirma qoidasi

* Narx har doim bazadan olinadi (mijoz yuborgan narxga ishonilmaydi).
* Qator summasi = `soni × (pachka bo'lsa pachkadagi dona soni, aks holda 1) × 1 dona narxi`.
* Chegirma — **chegirmasiz jami** summaga qarab eng katta mos pog'ona: `jami ≥ 10 000 000 → 3%`,
  `≥ 20 000 000 → 5%`, `≥ 30 000 000 → 7%`. To'lanadi = jami − chegirma (so'mgacha pastga yaxlitlanadi).
* Admin o'zgartirsa summa va chegirma qayta hisoblanadi. Admin qatorda maxsus narx qo'yishi mumkin.

---

## 6. To'lov

Faqat `tasdiqlandi` holatidagi arizaga, summasi aynan `jami × 100` tiyin bo'lsa qabul qilinadi.
Kalitlar `.env` da bo'lmaguncha tugma ko'rinmaydi (mijozga «menejer bog'lanadi» yoziladi).

**Payme** (Merchant API, alohida kassa tavsiya etiladi — chakana kassada hisob maydoni `order_id`):
* endpoint: `https://<domen>/api/optom/payme/`, hisob maydoni: `ariza_id`
* `.env`: `OPTOM_PAYME_MERCHANT_ID`, `OPTOM_PAYME_KEY`, `OPTOM_PAYME_TEST=True|False`
* barcha metodlar: CheckPerform/Create/Perform/Cancel/Check/GetStatement. Bekor (to'langandan keyin)
  → ariza `tasdiqlandi` ga qaytadi.

**Uzum Bank** (Merchant API webhook, Basic auth):
* webhooklar: `https://<domen>/api/optom/uzum/check`, `/create`, `/confirm`, `/reverse`, `/status`
* parametr: `ariza_id`; `.env`: `OPTOM_UZUM_SERVICE_ID`, `OPTOM_UZUM_LOGIN`, `OPTOM_UZUM_PASSWORD`
* to'lov havolasi shabloni (Uzum beradi): `OPTOM_UZUM_TOLOV_URL=...{ariza_id}...{tiyin}...`.
  Havola bo'lmasa, mijozga «Uzum Bank ilovasida KUDO xizmatini toping, ariza raqami: N» deb yoziladi.
* xato kodlari Uzum spetsifikatsiyasi bo'yicha (10001 ruxsat yo'q, 10007 topilmadi, 10011 summa,
  10014 tranzaksiya yo'q, 10016 allaqachon tasdiqlangan, ...), HTTP 400.

> ⚠️ Uzum'ning rasmiy hujjati (developer.uzumbank.uz) shartnomadan keyin beriladi — maydon nomlari
> kelishilgach bir marta tekshirish kerak.

---

## 7. Billz (ombor plus/minus)

Mavjud `core/billz.py` integratsiyasi ishlatiladi (chakana buyurtmalar bilan bir xil):

| Holat | Billz'da |
|---|---|
| `tasdiqlandi` | sotuv-qoralama yaratiladi va **bron** qilinadi → qoldiq **kamayadi** (minus) |
| `bekor` (bron bo'lsa) | bron bekor, qoralama o'chiriladi → qoldiq **qaytadi** (plus) |
| `yakunlandi` | bron yopilib, haqiqiy sotuv qilinadi (`BILLZ_SOTUVNI_YOPISH=True`) |
| `bekor` (sotuv yopilgan bo'lsa) | «Billz'da qo'lda qaytarish kerak» — API'da возврат yo'q |

Billz'ga **dona** soni yuboriladi (pachka × pachkadagi dona). SKU: optom mahsulotdagi `Billz SKU`,
bo'sh bo'lsa saytdagi mahsulotniki. Billz xatosi arizani to'xtatmaydi — «To'lov va Billz» blokida
ko'rinadi, ro'yxatdan «Billz bilan qayta sinxronlash» amali bor.

---

## 8. API (frontend uchun)

Hammasi `/api/optom/`, `X-Optom-Token: <token>` sarlavhasi bilan (kirishdan tashqari).

| Metod | Yo'l | Tavsif |
|---|---|---|
| POST | `kirish/` | `{token, init_data?}` → `{mijoz:{ism}}`, noto'g'ri bo'lsa 401 |
| GET | `katalog/` | `{mijoz, chegirmalar[], mahsulotlar[{id,nomi,rasm,narx_dona,pachka_soni,pachka_narx}]}` |
| GET | `arizalar/` | mijoz arizalari (qisqa) |
| POST | `arizalar/` | `{qatorlar:[{mahsulot_id,birlik,soni}], izoh}` → yangi ariza |
| GET | `arizalar/<id>/` | to'liq ariza: qatorlar (`ozgarish`, `asl_*`), tarix, `tolov` havolalari |
| POST | `arizalar/<id>/tasdiqlash/` | mijoz roziman |
| POST | `arizalar/<id>/qaytarish/` | `{izoh}` — rozi emasman |
| POST | `arizalar/<id>/bekor/` | mijoz bekor qiladi |
| POST | `payme/` | Payme Merchant API |
| POST | `uzum/<check\|create\|confirm\|reverse\|status>` | Uzum webhook |

---

## 9. Bot

`bot/optom_bot.py` — alohida bot (BotFather'da yangi bot ochish kerak). `/start` → qisqa
ko'rsatma va «🛒 Optom do'kon» tugmasi; menyu tugmasi ham webview'ni ochadi.
systemd: `deploy/kudo_optom_bot.service`. `.env`: `OPTOM_BOT_TOKEN`, `OPTOM_WEBAPP_URL`
(bo'sh bo'lsa `SITE_URL/optom`).

## 10. O'rnatish

```
pip install -r requirements.txt
python manage.py migrate          # optom jadvallari + 3 ta chegirma pog'onasi
# .env ga OPTOM_* qiymatlarini qo'shing (.env.example ga qarang)
systemctl enable --now kudo_optom_bot
```
Frontend: `/optom` marshruti (`src/optom/`). Nginx'da `/optom` SPA sifatida `index.html` ga yo'naltirilishi kerak (boshqa sahifalar kabi).

## 11. Kerakli ma'lumotlar (hali yo'q)

1. Optom bot tokeni (BotFather) — yoki chakana bot ishlatilsinmi.
2. Payme: optom uchun kassa `merchant_id` va kalit.
3. Uzum Bank: `serviceId`, login/parol, to'lov havolasi formati.
4. Arizalar tushadigan Telegram guruh (chakana guruh bilan bir xilmi).
5. Optom narxlar va pachkadagi sonlar (jadvalga import qilingach admin to'ldiradi).
