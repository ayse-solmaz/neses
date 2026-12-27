"""Başka uygulamaların neses'i kullanması için iki kapı:

- MCP (/mcp): Claude Code, Cursor, Cline gibi agent'lar `seslendir` aracını doğrudan çağırır.
  Streamable HTTP taşımasının sade hali: her POST bir JSON-RPC mesajı, cevap düz JSON.
- OpenAI uyumlu ses (/v1/audio/speech): OpenAI'nin TTS API'sini bilen her araç
  (Open WebUI, SillyTavern, openai kütüphanesi) adresini değiştirerek neses'i kullanır.

İkisi de sunucunun Host/Origin korumasının arkasında; yalnız bu bilgisayardan erişilir.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from . import motorlar

yol = APIRouter()

SURUM = "0.1.0"
PROTOKOLLER = ("2025-06-18", "2025-03-26", "2024-11-05")

ARACLAR = [
    {
        "name": "seslendir",
        "title": "metni seslendir",
        "description": "Türkçe metni bu bilgisayardaki ses modeliyle sese çevirir ve .wav dosyasının yolunu döndürür. "
        "Uzun metinler parçalanarak tek dosyada birleşir.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "metin": {"type": "string", "description": "seslendirilecek metin, en fazla 5000 karakter"},
                "ses": {"type": "string", "description": "ses kimliği (sesler aracından). boşsa en doğal kurulu ses"},
                "hiz": {"type": "number", "description": "konuşma hızı, 0.5 ile 2 arası, 1 normal"},
            },
            "required": ["metin"],
        },
    },
    {
        "name": "sesler",
        "title": "kurulu sesleri listele",
        "description": "Kullanılabilir seslerin kimliklerini ve adlarını döndürür.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def varsayilan_ses() -> str:
    """Ses verilmezse en doğal kurulu ses: önce chatterbox, sonra ilk bulunan."""
    sesler = motorlar.tum_sesler()
    for s in sesler:
        if s["id"] == "chatterbox:hazir":
            return s["id"]
    return sesler[0]["id"] if sesler else ""


def _ses_bul(istenen: str) -> str:
    sesler = motorlar.tum_sesler()
    for s in sesler:
        if istenen in (s["id"], s["ad"]):
            return s["id"]
    return varsayilan_ses()


# ---------- MCP ----------
def _cevap(kimlik, sonuc=None, hata=None) -> dict:
    d = {"jsonrpc": "2.0", "id": kimlik}
    if hata:
        d["error"] = hata
    else:
        d["result"] = sonuc
    return d


async def _isle(mesaj: dict, kok: str) -> dict | None:
    if not isinstance(mesaj, dict) or mesaj.get("jsonrpc") != "2.0":
        return _cevap(None, hata={"code": -32600, "message": "geçersiz istek"})
    yontem, kimlik, p = mesaj.get("method"), mesaj.get("id"), mesaj.get("params") or {}
    if kimlik is None:  # bildirim (notifications/initialized gibi): cevap yok
        return None
    if yontem == "initialize":
        istenen = p.get("protocolVersion")
        return _cevap(kimlik, {
            "protocolVersion": istenen if istenen in PROTOKOLLER else PROTOKOLLER[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "neses", "title": "neses ses stüdyosu", "version": SURUM},
            "instructions": "Türkçe seslendirme için seslendir aracını kullan. Ses dosyası bu bilgisayarda kalır.",
        })
    if yontem == "ping":
        return _cevap(kimlik, {})
    if yontem == "tools/list":
        return _cevap(kimlik, {"tools": ARACLAR})
    if yontem == "tools/call":
        ad, arg = p.get("name"), p.get("arguments") or {}
        if ad == "sesler":
            metin = json.dumps(motorlar.tum_sesler(), ensure_ascii=False)
            return _cevap(kimlik, {"content": [{"type": "text", "text": metin}], "isError": False})
        if ad == "seslendir":
            metin = str(arg.get("metin") or "")[:5001]
            ses = _ses_bul(str(arg.get("ses") or ""))
            sonuc = await asyncio.to_thread(motorlar.seslendir, metin, ses, arg.get("hiz") or 1.0)
            if "hata" in sonuc:
                return _cevap(kimlik, {"content": [{"type": "text", "text": sonuc["hata"]}], "isError": True})
            dosya = motorlar.CIKTI / f"{sonuc['id']}.wav"
            ozet = {"dosya": str(dosya), "url": kok + sonuc["url"].lstrip("/"), "sure_sn": sonuc["sure"], "ses": sonuc["ses"]}
            return _cevap(kimlik, {"content": [{"type": "text", "text": json.dumps(ozet, ensure_ascii=False)}], "isError": False})
        return _cevap(kimlik, hata={"code": -32602, "message": f"böyle bir araç yok: {ad}"})
    return _cevap(kimlik, hata={"code": -32601, "message": f"desteklenmeyen yöntem: {yontem}"})


@yol.post("/mcp")
async def mcp(istek: Request):
    try:
        govde = json.loads(await istek.body())
    except ValueError:
        return JSONResponse(_cevap(None, hata={"code": -32700, "message": "json okunamadı"}), status_code=400)
    kok = str(istek.base_url)
    if isinstance(govde, list):
        cevaplar = [c for c in [await _isle(m, kok) for m in govde[:50]] if c]
        return JSONResponse(cevaplar) if cevaplar else Response(status_code=202)
    cevap = await _isle(govde, kok)
    return JSONResponse(cevap) if cevap else Response(status_code=202)


@yol.get("/mcp")
async def mcp_akis():
    # sunucudan istemciye ayrı bir akış açmıyoruz; şartname bu durumda 405 diyor
    return Response(status_code=405, headers={"Allow": "POST"})


# ---------- OpenAI uyumlu ses ----------
class KonusmaIstegi(BaseModel):
    input: str = Field(max_length=5000)
    voice: str = ""
    model: str = ""
    speed: float = 1.0
    response_format: str = "wav"


@yol.post("/v1/audio/speech")
async def konusma(istek: KonusmaIstegi):
    # yalnız wav üretiyoruz; mp3 istense de wav döner, çoğu oynatıcı ikisini de açar
    ses = _ses_bul(istek.voice)
    if not ses:
        raise HTTPException(400, "hiç ses kurulu değil. neses'te modeller sayfasından bir ses indir.")
    sonuc = await asyncio.to_thread(motorlar.seslendir, istek.input, ses, istek.speed)
    if "hata" in sonuc:
        raise HTTPException(400, sonuc["hata"])
    return FileResponse(motorlar.CIKTI / f"{sonuc['id']}.wav", media_type="audio/wav")


@yol.get("/v1/models")
async def v1_modeller():
    return {"object": "list", "data": [{"id": "neses", "object": "model", "owned_by": "neses"}]}


@yol.get("/api/baglanti")
async def baglanti_bilgisi(istek: Request):
    kok = str(istek.base_url)
    return {"mcp": kok + "mcp", "openai": kok + "v1", "varsayilan_ses": varsayilan_ses()}
