#!/usr/bin/env python3
"""Hayri Darende Kuyumculuk - Ata Lira, Çeyrek Altın, 24 Ayar 1 Gram takibi.

Her çalışmada fiyatları ntfy ile telefona gönderir. Türkiye saatiyle 19:00'dan
sonra (geç kalan otomatik çalışmalarda) bildirim göndermez.

Ayarlar (ortam değişkenleri):
    NTFY_TOPIC     ntfy konu adı (zorunlu)
    FIYAT_SUTUNU   "satis" veya "geri_alis" (varsayılan satis)
"""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from playwright.sync_api import sync_playwright

URL = "https://hayridarendekuyumculuk.com/sistem/borsa.html"
SUTUN = os.getenv("FIYAT_SUTUNU", "satis").lower()
SUTUN_INDEKS = {"satis": 1, "geri_alis": 2}[SUTUN]

TR = str.maketrans("İıÖöÜüŞşĞğÇç", "IIOOUUSSGGCC")


def norm(metin: str) -> str:
    return " ".join(metin.translate(TR).upper().split())


def turk_sayi(metin: str):
    temiz = "".join(c for c in metin if c.isdigit() or c in ".,")
    if not any(c.isdigit() for c in temiz):
        return None
    temiz = temiz.replace(".", "").replace(",", ".")
    try:
        return float(temiz)
    except ValueError:
        return None


def tl(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (s[:-3] if s.endswith(",00") else s) + " TL"


# Satır adı eşleştirme kuralları (adlar normalize edilmiş halde gelir)
def ata_lira(n): return "ATA" in n.split() and "LIRA" in n
def ata_genel(n): return n.startswith("ATA")
def ceyrek(n): return "CEYREK" in n and "YARIM" not in n
def gram24(n): return "24" in n and ("AYAR" in n or "GRAM" in n)
def gram_genel(n): return "GRAM" in n and not any(x in n for x in ("22", "18", "14"))


# Bildirimdeki sıra: 1) Ata Lira 2) Çeyrek Altın 3) 24 Ayar 1 Gram
ISTENEN = [
    ("Ata Lira", [ata_lira, ata_genel]),
    ("Çeyrek Altın", [ceyrek]),
    ("24 Ayar 1 Gram", [gram24, gram_genel]),
]


def satirlari_al():
    with sync_playwright() as p:
        tarayici = p.chromium.launch(headless=True)
        sayfa = tarayici.new_page()
        sayfa.goto(URL, wait_until="networkidle", timeout=60000)
        sayfa.wait_for_function(
            """() => [...document.querySelectorAll('tr')].some(tr => {
                const t = tr.innerText.toLocaleUpperCase('tr-TR');
                return t.includes('ÇEYREK') && !t.includes('YARIM')
                       && /\\d{4,}/.test(t.replace(/[.,\\s]/g, ''));
            })""",
            timeout=45000,
        )
        ham = sayfa.eval_on_selector_all(
            "tr",
            "els => els.map(tr => [...tr.querySelectorAll('th,td')]"
            ".map(c => c.innerText.trim()))",
        )
        tarayici.close()

    satirlar = []
    for h in ham:
        if len(h) > SUTUN_INDEKS and h[0]:
            fiyat = turk_sayi(h[SUTUN_INDEKS])
            if fiyat:
                satirlar.append((h[0], fiyat))
    return satirlar


def bul(satirlar, kurallar):
    for kural in kurallar:
        for ad, fiyat in satirlar:
            if kural(norm(ad)):
                return fiyat
    return None


def bildir(mesaj: str):
    print(mesaj)
    topic = os.getenv("NTFY_TOPIC")
    if not topic:
        print("NTFY_TOPIC tanımlı değil, bildirim gönderilmedi.")
        return
    requests.post(
        f"https://ntfy.sh/{topic}",
        data=mesaj.encode("utf-8"),
        headers={"Title": "Altin Fiyatlari", "Tags": "coin"},
        timeout=15,
    )


def calistir():
    simdi = datetime.now(ZoneInfo("Europe/Istanbul"))
    elle = os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"

    # Geç kalan otomatik çalışmada 19:00 sonrası bildirim yok
    if not elle and simdi.hour >= 19:
        print(f"Saat {simdi:%H:%M}, 19:00 sonrası: kontrol yapılmadı.")
        return

    satirlar = satirlari_al()
    print("Sayfadaki satırlar:", ", ".join(ad for ad, _ in satirlar))

    sonuc = {etiket: bul(satirlar, kurallar) for etiket, kurallar in ISTENEN}
    satir_metni = [
        f"{etiket}: {tl(f) if f else 'bulunamadı'}" for etiket, f in sonuc.items()
    ]
    bildir("\n".join(satir_metni) + f"\n({SUTUN}, {simdi:%H:%M})")

    if all(f is None for f in sonuc.values()):
        sys.exit(1)


if __name__ == "__main__":
    try:
        calistir()
    except Exception as e:
        print("HATA:", e, file=sys.stderr)
        sys.exit(1)
