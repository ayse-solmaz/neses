"""neses yerel sunucusu: arayüzü verir, sohbeti ajana iletir, sesleri sunar.

Çalıştır:  python -m uvicorn app.sunucu:app --port 8765
"""
from __future__ import annotations

import re

import httpx
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ajan, baglanti, indirici, magaza, motorlar

app = FastAPI(title="neses", docs_url=None, redoc_url=None, openapi_url=None)

YEREL_ADLAR = {"127.0.0.1", "localhost", "[::1]"}


@app.middleware("http")
async def yalniz_yerel(istek: Request, sonraki):
    """Tarayıcıda açık başka bir sitenin bu sunucuyu kullanmasını engeller.

    - Host yerel değilse reddet: DNS rebinding (kötü.com -> 127.0.0.1) ile gelen istekler.
    - Veri değiştiren isteklerde Origin başka bir siteyse reddet: CSRF.
      Origin göndermeyen yerel betikler ve agent'lar (curl, python) çalışmaya devam eder.
    """
    host = istek.headers.get("host", "")
    ad = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    if ad not in YEREL_ADLAR:
        return JSONResponse({"detail": "yalnız bu bilgisayardan erişilebilir"}, status_code=403)
    if istek.method not in ("GET", "HEAD", "OPTIONS"):
        koken = istek.headers.get("origin")
        site = istek.headers.get("sec-fetch-site")
        if (koken and koken != f"http://{host}") or site == "cross-site":
            return JSONResponse({"detail": "başka bir siteden gelen istek reddedildi"}, status_code=403)
    cevap = await sonraki(istek)
    for ad, deger in GUVENLIK_BASLIKLARI.items():
        cevap.headers.setdefault(ad, deger)
    return cevap


# sayfa yalnız kendi dosyalarını çalıştırır; başka sitenin çerçevesine giremez.
# media-src https: mağazadaki örnek sesler hugging face'ten çalınıyor.
GUVENLIK_BASLIKLARI = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; media-src 'self' blob: https:; connect-src 'self'; font-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class SohbetIstegi(BaseModel):
    mesajlar: list[dict] = Field(max_length=200)
    model: str
    ses: str = ""
    hiz: float = 1.0


@app.get("/api/durum")
async def durum():
    kaynak, hata = None, None
    try:
        kaynak = await ajan.kaynak()
        adlar = await ajan.modeller()
        if not adlar:
            hata = f"{kaynak['ad']} açık ama içinde sohbet modeli yok. modeller sayfasından bir model indir."
    except (httpx.HTTPError, KeyError, ValueError):
        adlar = []
        if ajan.ayar_oku().get("tur") == "openai":
            hata = "model sunucuna ulaşılamadı. programın açık olduğuna ve adresin doğru olduğuna bak."
        else:
            hata = "sohbet modeli bulunamadı. ollama'yı ya da lm studio gibi bir programı aç, sonra sayfayı yenile."
    return {
        "modeller": adlar,
        "varsayilan": ajan.varsayilan_model(adlar),
        "kaynak": {"tur": kaynak["tur"], "ad": kaynak["ad"]} if kaynak else None,
        "ollama_hata": hata,
        "motorlar": motorlar.durum(),
        "sesler": motorlar.tum_sesler(),
        "gecmis": motorlar.gecmis(),
    }


@app.post("/api/sohbet")
async def sohbet(istek: SohbetIstegi):
    try:
        return await ajan.calistir(istek.mesajlar, istek.model, istek.ses, istek.hiz)
    except httpx.ConnectError:
        raise HTTPException(503, "sohbet modeli sunucusuna ulaşılamadı. ollama ya da kullandığın program açık mı?")
    except (httpx.HTTPError, RuntimeError) as e:
        raise HTTPException(502, f"model cevap vermedi: {e}")


# ---------- sohbet modelinin kaynağı ----------
class LlmAyari(BaseModel):
    tur: str = Field(pattern="^(otomatik|openai)$")
    adres: str = Field(default="", max_length=300)
    anahtar: str = Field(default="", max_length=500)


@app.get("/api/ayarlar/llm")
async def llm_ayari_oku():
    a = ajan.ayar_oku()
    # anahtar arayüze geri gönderilmez; yalnız kayıtlı olup olmadığı
    return {"tur": a.get("tur", "otomatik"), "adres": a.get("adres", ""), "anahtar_var": bool(a.get("anahtar"))}


@app.post("/api/ayarlar/llm")
async def llm_ayari_yaz(istek: LlmAyari):
    if istek.tur == "otomatik":
        ajan.ayar_yaz({"tur": "otomatik"})
        return {"tamam": True}
    try:
        adres = ajan.adres_dogrula(istek.adres)
    except ValueError as e:
        raise HTTPException(400, str(e))
    anahtar = istek.anahtar.strip()
    eski = ajan.ayar_oku()
    if not anahtar and eski.get("adres") == adres:
        anahtar = eski.get("anahtar", "")  # anahtar alanı boş bırakıldıysa eskisi kalsın
    deneme = {"tur": "openai", "ad": "kendi sunucun", "adres": adres, "anahtar": anahtar}
    try:
        adlar = await ajan._openai_modeller(deneme)
    except httpx.HTTPStatusError as e:
        if e.response.status_code in (401, 403):
            raise HTTPException(400, "sunucu anahtarı kabul etmedi. anahtarı kontrol et")
        raise HTTPException(400, "bu adreste model listesi yok. adresin /v1 ile bittiğine bak")
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(400, "bu adrese ulaşılamadı. program açık mı, adres doğru mu?")
    ajan.ayar_yaz({"tur": "openai", "adres": adres, "anahtar": anahtar})
    return {"tamam": True, "modeller": adlar}


class SeslendirIstegi(BaseModel):
    metin: str = Field(max_length=5000)
    ses: str
    hiz: float = 1.0


@app.post("/api/seslendir")
async def seslendir(istek: SeslendirIstegi):
    """Sohbetsiz, doğrudan seslendirme. Başka agent'lar ve betikler için."""
    import asyncio

    sonuc = await asyncio.to_thread(motorlar.seslendir, istek.metin, istek.ses, istek.hiz)
    if "hata" in sonuc:
        raise HTTPException(400, sonuc["hata"])
    return sonuc


@app.post("/api/klon")
async def klon(ad: str = Form(...), dosya: UploadFile = File(...)):
    temiz = re.sub(r"[^a-z0-9çğıöşü_-]", "", ad.strip().lower().replace(" ", "-"))[:32]
    uzanti = "." + (dosya.filename or "").rsplit(".", 1)[-1].lower()
    if not temiz:
        raise HTTPException(400, "sese bir ad ver")
    if uzanti not in motorlar.KLON_UZANTI:
        raise HTTPException(400, "kayıt wav, mp3 ya da flac olmalı")
    veri = await dosya.read()
    if len(veri) > 20 * 1024 * 1024:
        raise HTTPException(400, "kayıt 20 mb'tan küçük olmalı")
    (motorlar.KLON_DIR / f"{temiz}{uzanti}").write_bytes(veri)
    return {"id": f"chatterbox:{temiz}", "sesler": motorlar.tum_sesler(), "motorlar": motorlar.durum()}


# ---------- model mağazası ----------
class OzelIstek(BaseModel):
    adres: str = Field(max_length=200)


@app.get("/api/magaza")
async def magaza_liste():
    return await magaza.liste()


@app.get("/api/magaza/ilerleme")
async def magaza_ilerleme():
    return magaza.ilerleme()


@app.post("/api/magaza/ozel")
async def magaza_ozel(istek: OzelIstek):
    try:
        return await magaza.ozel_ekle(istek.adres)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except httpx.HTTPError:
        raise HTTPException(503, "hugging face'e ulaşılamadı. internetini kontrol et.")


@app.post("/api/magaza/{model_id}/indir")
async def magaza_indir(model_id: str):
    try:
        return await magaza.indir(model_id)
    except KeyError:
        raise HTTPException(404, "böyle bir model yok")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except httpx.HTTPError:
        raise HTTPException(503, "hugging face'e ulaşılamadı. internetini kontrol et.")


@app.post("/api/magaza/{model_id}/durdur")
async def magaza_durdur(model_id: str):
    indirici.durdur(model_id)
    return {"tamam": True}


@app.delete("/api/magaza/{model_id}")
async def magaza_sil(model_id: str):
    try:
        await magaza.sil(model_id)
    except KeyError:
        raise HTTPException(404, "böyle bir model yok")
    except httpx.HTTPError:
        raise HTTPException(503, "ollama modeli silemedi. ollama açık mı?")
    return {"tamam": True}


app.include_router(baglanti.yol)
app.mount("/ciktilar", StaticFiles(directory=motorlar.CIKTI), name="ciktilar")
app.mount("/", StaticFiles(directory=motorlar.KOK / "web", html=True), name="web")
