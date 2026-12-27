"""Model mağazası: katalogdaki ve kullanıcının eklediği modeller, kurulu mu, indirme, silme."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import shutil
from pathlib import Path

import httpx

from . import ajan, donanim, eklenti, indirici
from .yollar import ESKI_PIPER, KOK, MODELLER, VERI

KATALOG = json.loads((KOK / "app" / "katalog.json").read_text(encoding="utf-8"))
OZEL = VERI / "ozel-modeller.json"

# uygulamanın içinde gelen motorların python paketi; diğerleri eklenti olarak iner (eklenti.py)
MOTOR_PAKET = {"piper": "piper", "freya": "freyatts", "xtts": "TTS"}


def katalog() -> list[dict]:
    ozel = json.loads(OZEL.read_text(encoding="utf-8")) if OZEL.exists() else []
    return KATALOG + ozel


def bul(model_id: str) -> dict:
    for m in katalog():
        if m["id"] == model_id:
            return m
    raise KeyError(model_id)


def model_dir(model_id: str) -> Path:
    return MODELLER / model_id


def motor_hazir(motor: str | None) -> bool:
    if motor in eklenti.EKLENTILER:
        return eklenti.kurulu(motor)
    paket = MOTOR_PAKET.get(motor or "")
    return bool(paket and importlib.util.find_spec(paket))


async def _secili_dosyalar(m: dict) -> list[dict]:
    if not m.get("dosyalar"):
        return await indirici.hf_agac(m["hf"])
    # yalnız gereken klasörleri oku; koca depoyu taramaya gerek yok
    istenen = set(m["dosyalar"])
    sonuc = []
    for klasor in sorted({str(Path(y).parent).replace("\\", "/").strip(".") for y in istenen}):
        sonuc += [d for d in await indirici.hf_agac(m["hf"], klasor) if d["yol"] in istenen]
    return sonuc


def _hf_kurulu(m: dict, dosyalar: list[dict]) -> bool:
    if not dosyalar:
        return False
    hedef = model_dir(m["id"])
    if all((hedef / Path(d["yol"]).name).exists() for d in dosyalar):
        return True
    # elle indirilen eski piper sesleri de sayılır
    return m.get("motor") == "piper" and all((ESKI_PIPER / Path(d["yol"]).name).exists() for d in dosyalar)


async def liste() -> dict:
    makine = await asyncio.to_thread(donanim.bilgi)
    try:
        ollama_modelleri = await ajan.ollama_modelleri()
        ollama_var = True
    except httpx.HTTPError:
        ollama_modelleri, ollama_var = [], False

    sonuc = []
    for m in katalog():
        # motoru ne gömülü ne de indirilebilir olan katalog kayıtlarını gösterme; çalışmayacak bir şey sunmayalım
        motor = m.get("motor")
        if m.get("hf") and not m.get("ozel") and motor not in eklenti.EKLENTILER and not motor_hazir(motor):
            continue
        kayit = {k: v for k, v in m.items() if k not in ("dosyalar",)}
        if m.get("hf"):
            try:
                dosyalar = await _secili_dosyalar(m)
                kayit["boyut"] = sum(d["boyut"] for d in dosyalar)
                if motor in eklenti.EKLENTILER and not eklenti._python(motor).exists():
                    kayit["boyut"] += eklenti.EKLENTILER[motor]["boyut"]  # motorun kendisi de inecek
                # eklenti motorlu modelde dosyalar inmiş olsa da motor kurulmadan "kurulu" sayılmaz
                kayit["kurulu"] = _hf_kurulu(m, dosyalar) and (motor not in eklenti.EKLENTILER or eklenti.kurulu(motor))
            except httpx.HTTPError:
                kayit["boyut"], kayit["kurulu"] = 0, model_dir(m["id"]).exists()
                kayit["cevrimdisi"] = True
            if m.get("ornek"):
                kayit["ornek_url"] = f"{indirici.HF}/{m['hf']}/resolve/main/{m['ornek']}"
            kayit["motor_hazir"] = motor_hazir(m.get("motor"))
        else:
            kayit["kurulu"] = m["ollama"] in ollama_modelleri or f"{m['ollama']}:latest" in ollama_modelleri
            kayit["motor_hazir"] = ollama_var
        kayit["rozet"] = donanim.rozet(m.get("gereksinim", {}), makine, 0 if kayit["kurulu"] else kayit.get("boyut", 0))
        gorev = indirici.GOREVLER.get(m["id"])
        kayit["gorev"] = gorev.disari() if gorev else None
        sonuc.append(kayit)
    return {"makine": makine, "ollama_var": ollama_var, "modeller": sonuc}


def ilerleme() -> dict:
    return {k: g.disari() for k, g in indirici.GOREVLER.items()}


async def indir(model_id: str) -> dict:
    m = bul(model_id)
    if m.get("ollama"):
        isci = lambda g: indirici.ollama_indir(g, ajan.OLLAMA, m["ollama"])  # noqa: E731
    else:
        dosyalar = await _secili_dosyalar(m)
        if not dosyalar:
            raise ValueError("bu depoda indirilecek dosya bulunamadı")
        eldekiler = [ESKI_PIPER] if m.get("motor") == "piper" else []

        async def isci(g):
            if m.get("motor") in eklenti.EKLENTILER:
                await eklenti.kur(g, m["motor"])  # önce motor, sonra model dosyaları
            await indirici.hf_indir(g, m["hf"], dosyalar, model_dir(model_id), eldekiler)
    return indirici.baslat(model_id, isci).disari()


async def sil(model_id: str) -> None:
    m = bul(model_id)
    indirici.durdur(model_id)
    indirici.GOREVLER.pop(model_id, None)
    if m.get("ollama"):
        async with httpx.AsyncClient(base_url=ajan.OLLAMA, timeout=30) as c:
            r = await c.request("DELETE", "/api/delete", json={"model": m["ollama"]})
            r.raise_for_status()
        return
    if m.get("motor") in eklenti.EKLENTILER:
        eklenti.kaldir(m["motor"])  # motor yalnız bu model için kurulmuştu, yerini de aç
    shutil.rmtree(model_dir(model_id), ignore_errors=True)


async def ozel_ekle(adres: str) -> dict:
    """"kullanici/depo" ya da tam hugging face bağlantısı alır, mağazaya ekler."""
    adres = adres.strip()
    # tam adres (alt sayfası da olabilir: .../tree/main) ya da kısa "kullanici/model"
    eslesme = re.search(r"huggingface\.co/([\w.-]+/[\w.-]+)", adres) or re.fullmatch(r"([\w.-]+/[\w.-]+)/?", adres)
    if not eslesme:
        raise ValueError("bu bir hugging face model adresine benzemiyor. adres https://huggingface.co/ ile başlamalı")
    repo = eslesme.group(1)
    try:
        agac = await indirici.hf_agac(repo)
    except httpx.HTTPStatusError:
        raise ValueError("bu model bulunamadı ya da indirmek için hugging face hesabı istiyor")
    model_id = "ozel-" + re.sub(r"[^a-z0-9]+", "-", repo.lower()).strip("-")
    # piper sesi gibi görünen depolarda motoru tahmin et
    motor = "piper" if any(d["yol"].endswith(".onnx") for d in agac) else None
    yeni = {
        "id": model_id, "tur": "ses", "ad": repo.split("/")[1].lower(), "aciklama": f"hugging face: {repo}",
        "motor": motor, "hf": repo, "dosyalar": [], "lisans": "deponun lisansına bak", "ticari": False,
        "klon": False, "ozel": True, "gereksinim": {},
    }
    ozel = [m for m in (json.loads(OZEL.read_text(encoding="utf-8")) if OZEL.exists() else []) if m["id"] != model_id]
    OZEL.write_text(json.dumps(ozel + [yeni], ensure_ascii=False, indent=2), encoding="utf-8")
    return yeni
