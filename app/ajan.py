"""Harness'ın kalbi: Ollama'daki modelle konuşan araç döngüsü.

Model metni okur, seslendirmek gerekince `seslendir` aracını çağırır, sonucu görür
ve kısa bir cevap yazar. Sohbet geçmişi arayüzde tutulur ve her istekte geri gelir,
böylece "daha yavaş oku" gibi düzeltmeler önceki metni bilir.
"""
from __future__ import annotations

import asyncio
import json
import time
from urllib.parse import urlparse

import httpx

from . import motorlar
from .yollar import VERI

OLLAMA = "http://127.0.0.1:11434"
EN_FAZLA_ADIM = 5
TERCIH = ("qwen3.5:4b", "qwen3:8b", "qwen2.5:7b", "llama3.1:8b")

SISTEM = """sen yerel bir ses stüdyosunun asistanısın. kullanıcı videoları için seslendirme yaptırıyor.
kurallar:
- kullanıcı bir metni seslendirmeni isterse `seslendir` aracını çağır. metni kelimesi kelimesine kullan, kendiliğinden değiştirme.
- kullanıcı metin yazdırmak isterse (örneğin "videom için giriş cümlesi yaz") önce kısa bir metin yaz, sonra onu seslendir.
- "daha yavaş", "daha hızlı" gibi isteklerde son seslendirdiğin metni hız değerini değiştirerek yeniden seslendir. yavaş için 0.8, çok yavaş için 0.65, hızlı için 1.2.
- "daha heyecanlı", "daha samimi" gibi isteklerde metnin noktalamasını ve kelimelerini buna göre düzenle (ünlem, kısa cümle, virgülle duraklama), sonra seslendir.
- ses adı söylenmezse seçili sesi kullan.
- araç hata verirse sorunu bir cümleyle söyle, uydurma.
- cevapların kısa ve türkçe olsun. ses dosyasının bağlantısını yazma, arayüz kendisi gösteriyor."""

ARACLAR = [
    {
        "type": "function",
        "function": {
            "name": "seslendir",
            "description": "verilen türkçe metni sese çevirir ve ses dosyası üretir.",
            "parameters": {
                "type": "object",
                "properties": {
                    "metin": {"type": "string", "description": "seslendirilecek metnin tamamı"},
                    "ses": {"type": "string", "description": "ses kimliği, örn. piper:dfki. boşsa seçili ses"},
                    "hiz": {"type": "number", "description": "konuşma hızı, 0.5 ile 2 arası, 1 normal"},
                },
                "required": ["metin"],
            },
        },
    }
]

_istemci = httpx.AsyncClient(timeout=httpx.Timeout(600, connect=5))

# ---------- sohbet modeli nereden gelir ----------
# "otomatik": önce ollama, yoksa bilinen yerel programlar. "openai": kullanıcının verdiği adres.
AYAR = VERI / "ayarlar.json"
BILINEN = (  # openai uyumlu yerel programların varsayılan adresleri
    ("lm studio", "http://127.0.0.1:1234/v1"),
    ("jan", "http://127.0.0.1:1337/v1"),
    ("llama.cpp", "http://127.0.0.1:8080/v1"),
)
YEREL = {"127.0.0.1", "localhost", "[::1]", "::1"}
_bulunan: dict = {"zaman": 0.0, "kaynak": None}


def ayar_oku() -> dict:
    try:
        return json.loads(AYAR.read_text(encoding="utf-8")).get("llm") or {"tur": "otomatik"}
    except (OSError, ValueError):
        return {"tur": "otomatik"}


def ayar_yaz(llm: dict) -> None:
    eski = {}
    try:
        eski = json.loads(AYAR.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    eski["llm"] = llm
    AYAR.write_text(json.dumps(eski, ensure_ascii=False, indent=2), encoding="utf-8")
    _bulunan["zaman"] = 0.0


def adres_dogrula(adres: str) -> str:
    """Adres http(s) olmalı. Bu bilgisayarın dışındaki adreslere yalnız https: mesajlar ve anahtar ağda açık gitmesin."""
    u = urlparse(adres.strip().rstrip("/"))
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("adres http:// ya da https:// ile başlamalı")
    if u.scheme == "http" and u.hostname not in YEREL:
        raise ValueError("bu bilgisayarın dışındaki sunucular için https adresi gerekli")
    return u.geturl()


def _baslik(kaynak: dict) -> dict:
    return {"Authorization": f"Bearer {kaynak['anahtar']}"} if kaynak.get("anahtar") else {}


async def _openai_modeller(kaynak: dict) -> list[str]:
    r = await _istemci.get(f"{kaynak['adres']}/models", headers=_baslik(kaynak), timeout=5)
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", []) if "embed" not in m.get("id", "")]


async def ollama_modelleri() -> list[str]:
    r = await _istemci.get(f"{OLLAMA}/api/tags", timeout=5)
    r.raise_for_status()
    adlar = [m["name"] for m in r.json().get("models", [])]
    # gömme modelleri sohbet edemez
    return [a for a in adlar if "embed" not in a and not a.startswith("bge")]


async def kaynak() -> dict:
    """Şu an kullanılacak sohbet kaynağı: {"tur", "ad", "adres", "anahtar"?}. Bulunamazsa httpx hatası."""
    ayar = ayar_oku()
    if ayar.get("tur") == "openai":
        return {"tur": "openai", "ad": "kendi sunucun", "adres": ayar["adres"], "anahtar": ayar.get("anahtar", "")}
    if _bulunan["kaynak"] and time.monotonic() - _bulunan["zaman"] < 30:
        return _bulunan["kaynak"]
    bulunan = None
    try:
        await ollama_modelleri()
        bulunan = {"tur": "ollama", "ad": "ollama", "adres": OLLAMA}
    except httpx.HTTPError:
        for ad, adres in BILINEN:
            try:
                await _istemci.get(f"{adres}/models", timeout=1.5)
                bulunan = {"tur": "openai", "ad": ad, "adres": adres}
                break
            except httpx.HTTPError:
                continue
    if not bulunan:
        raise httpx.ConnectError("sohbet modeli sunucusu bulunamadı")
    _bulunan.update(zaman=time.monotonic(), kaynak=bulunan)
    return bulunan


async def modeller() -> list[str]:
    k = await kaynak()
    return await (ollama_modelleri() if k["tur"] == "ollama" else _openai_modeller(k))


def varsayilan_model(adlar: list[str]) -> str | None:
    for t in TERCIH:
        if t in adlar:
            return t
    return adlar[0] if adlar else None


def _openai_mesajlari(mesajlar: list[dict]) -> list[dict]:
    """İç biçim (ollama'nınki) -> openai: araç çağrılarına kimlik ver, argümanları metne çevir."""
    sonuc, bekleyen, sayac = [], [], 0
    for m in mesajlar:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            cagrilar = []
            for c in m["tool_calls"]:
                sayac += 1
                kimlik = c.get("id") or f"cagri_{sayac}"
                fn = c.get("function", {})
                arg = fn.get("arguments", {})
                cagrilar.append({"id": kimlik, "type": "function", "function": {
                    "name": fn.get("name", ""), "arguments": arg if isinstance(arg, str) else json.dumps(arg, ensure_ascii=False)}})
                bekleyen.append(kimlik)
            sonuc.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": cagrilar})
        elif m.get("role") == "tool":
            sonuc.append({"role": "tool", "tool_call_id": bekleyen.pop(0) if bekleyen else f"cagri_{sayac}", "content": m.get("content", "")})
        else:
            sonuc.append({"role": m.get("role", "user"), "content": m.get("content", "")})
    return sonuc


async def _sohbet(model: str, mesajlar: list[dict]) -> dict:
    k = await kaynak()
    if k["tur"] == "openai":
        govde = {"model": model, "messages": _openai_mesajlari(mesajlar), "tools": ARACLAR, "temperature": 0.4}
        r = await _istemci.post(f"{k['adres']}/chat/completions", json=govde, headers=_baslik(k))
        if r.status_code in (401, 403):
            raise RuntimeError("model sunucusu anahtarı kabul etmedi")
        r.raise_for_status()
        mesaj = r.json()["choices"][0]["message"]
        for c in mesaj.get("tool_calls") or []:
            fn = c.get("function", {})
            try:
                fn["arguments"] = json.loads(fn.get("arguments") or "{}")
            except (TypeError, ValueError):
                fn["arguments"] = {}
        return {"content": mesaj.get("content") or "", "tool_calls": mesaj.get("tool_calls") or []}

    govde = {
        "model": model,
        "messages": mesajlar,
        "tools": ARACLAR,
        "stream": False,
        "think": False,
        "options": {"temperature": 0.4},
    }
    r = await _istemci.post(f"{OLLAMA}/api/chat", json=govde)
    if r.status_code == 400 and "think" in r.text:
        govde.pop("think")
        r = await _istemci.post(f"{OLLAMA}/api/chat", json=govde)
    if r.status_code == 400 and "tools" in r.text:
        raise RuntimeError(f"{model} araç kullanamıyor, başka bir model seç")
    r.raise_for_status()
    return r.json()["message"]


async def calistir(gecmis: list[dict], model: str, secili_ses: str, hiz: float) -> dict:
    sesler = motorlar.tum_sesler()
    ses_listesi = ", ".join(s["id"] for s in sesler) or "hiç ses yok"
    sistem = f"{SISTEM}\n\nkullanılabilir sesler: {ses_listesi}\nseçili ses: {secili_ses or 'yok'}\nseçili hız: {hiz}"
    mesajlar = [{"role": "system", "content": sistem}, *gecmis]
    baslangic = len(mesajlar)
    uretilen: list[dict] = []

    for _ in range(EN_FAZLA_ADIM):
        cevap = await _sohbet(model, mesajlar)
        mesaj = {"role": "assistant", "content": cevap.get("content", "")}
        if cevap.get("tool_calls"):
            mesaj["tool_calls"] = cevap["tool_calls"]
        mesajlar.append(mesaj)
        if not cevap.get("tool_calls"):
            break
        for cagri in cevap["tool_calls"]:
            fn = cagri.get("function", {})
            arg = fn.get("arguments") or {}
            if isinstance(arg, str):
                try:
                    arg = json.loads(arg)
                except json.JSONDecodeError:
                    arg = {}
            if fn.get("name") != "seslendir":
                sonuc = {"hata": f"böyle bir araç yok: {fn.get('name')}"}
            else:
                sonuc = await asyncio.to_thread(
                    motorlar.seslendir,
                    arg.get("metin", ""),
                    arg.get("ses") or secili_ses,
                    arg.get("hiz") or hiz,
                )
                if "hata" not in sonuc:
                    uretilen.append(sonuc)
            ozet = {k: sonuc[k] for k in ("hata", "metin", "ses", "hiz", "sure") if k in sonuc}
            mesajlar.append({"role": "tool", "tool_name": "seslendir", "content": json.dumps(ozet, ensure_ascii=False)})

    return {"yeni": mesajlar[baslangic:], "sesler": uretilen}
