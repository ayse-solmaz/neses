"""Dayanıklı indirici. Bağlantı koparsa kaldığı yerden devam eder (HTTP Range),
bittiğinde dosyayı SHA256 ile doğrular. Hugging Face dosyaları ve Ollama modelleri için.

Her model için bir Gorev tutulur; arayüz ilerlemeyi /api/magaza/ilerleme ile sorar.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

HF = "https://huggingface.co"
DENEME = 30          # kopmadan sonra en fazla kaç kez yeniden bağlanılır
PARCA = 1024 * 256


@dataclass
class Gorev:
    id: str
    durum: str = "bekliyor"   # bekliyor, kuruluyor, iniyor, dogruluyor, bitti, durdu, hata
    inen: int = 0
    toplam: int = 0
    hiz: float = 0.0          # bayt/sn
    hata: str = ""
    adim: str = ""            # kurulumda o an ne yapıldığı
    _gorev: asyncio.Task | None = field(default=None, repr=False)

    def disari(self) -> dict:
        # asdict görevi de kopyalamaya çalışıyor, o yüzden alanları elle topla
        return {k: getattr(self, k) for k in ("id", "durum", "inen", "toplam", "hiz", "hata", "adim")}


GOREVLER: dict[str, Gorev] = {}
_istemci = httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(30, connect=10))


def aktif(model_id: str) -> bool:
    g = GOREVLER.get(model_id)
    return bool(g and g.durum in ("bekliyor", "kuruluyor", "iniyor", "dogruluyor"))


def baslat(model_id: str, isci) -> Gorev:
    if aktif(model_id):
        return GOREVLER[model_id]
    g = Gorev(model_id)
    GOREVLER[model_id] = g
    g._gorev = asyncio.create_task(_calistir(g, isci))
    return g


def durdur(model_id: str) -> None:
    g = GOREVLER.get(model_id)
    if g and g._gorev and not g._gorev.done():
        g._gorev.cancel()
        kurulum = getattr(g, "_kurulum", None)  # motor kuruluyorsa arkadaki süreci de kapat
        if kurulum and kurulum.surec and kurulum.surec.poll() is None:
            kurulum.durduruldu = True
            kurulum.surec.kill()


async def _calistir(g: Gorev, isci) -> None:
    try:
        await isci(g)
        g.durum, g.hiz, g.adim = "bitti", 0.0, ""
    except asyncio.CancelledError:
        g.durum, g.hiz, g.adim = "durdu", 0.0, ""
    except Exception as e:
        g.durum, g.hiz, g.adim, g.hata = "hata", 0.0, "", str(e) or e.__class__.__name__


# ---------- hugging face ----------
_agac_onbellek: dict[str, list[dict]] = {}


async def hf_agac(repo: str, klasor: str = "") -> list[dict]:
    """Deponun (ya da içindeki bir klasörün) dosya listesi: yol, boyut, sha256.
    Büyük depolarda liste sayfalara bölünür; sonraki sayfa Link başlığında gelir."""
    anahtar = f"{repo}/{klasor}"
    if anahtar not in _agac_onbellek:
        dosyalar: list[dict] = []
        url = f"{HF}/api/models/{repo}/tree/main/{klasor}".rstrip("/")
        params = {"recursive": "true"}
        while url:
            r = await _istemci.get(url, params=params)
            r.raise_for_status()
            dosyalar += [
                {"yol": f["path"], "boyut": f.get("size", 0), "sha256": (f.get("lfs") or {}).get("oid", "")}
                for f in r.json() if f.get("type") == "file"
            ]
            url, params = r.links.get("next", {}).get("url"), None
        _agac_onbellek[anahtar] = dosyalar
    return _agac_onbellek[anahtar]


def _sha256(yol: Path) -> str:
    h = hashlib.sha256()
    with yol.open("rb") as f:
        while chunk := f.read(1024 * 1024 * 4):
            h.update(chunk)
    return h.hexdigest()


async def hf_indir(g: Gorev, repo: str, dosyalar: list[dict], hedef_dir: Path, eldekiler: list[Path] = ()) -> None:
    """dosyalar: hf_agac çıktısından seçilenler. Her dosya hedef_dir/<dosya adı> olarak iner.
    eldekiler: aynı dosyanın daha önce elle indirilmiş olabileceği klasörler; boyutu tutarsa taşınır."""
    hedef_dir.mkdir(parents=True, exist_ok=True)
    g.toplam = sum(d["boyut"] for d in dosyalar)
    g.durum = "iniyor"
    tamam = 0
    for d in dosyalar:
        son = hedef_dir / Path(d["yol"]).name
        for klasor in eldekiler:
            eski = klasor / son.name
            if not son.exists() and eski.exists() and eski.stat().st_size == d["boyut"]:
                eski.replace(son)
        if son.exists() and son.stat().st_size == d["boyut"]:
            tamam += d["boyut"]
            g.inen = tamam
            continue
        yarim = son.with_name(son.name + ".part")
        await _dosya_indir(g, f"{HF}/{repo}/resolve/main/{d['yol']}", yarim, d["boyut"], tamam)
        if d["sha256"]:
            g.durum = "dogruluyor"
            if await asyncio.to_thread(_sha256, yarim) != d["sha256"]:
                yarim.unlink(missing_ok=True)
                raise RuntimeError(f"{son.name} bozuk indi, tekrar indir")
            g.durum = "iniyor"
        yarim.replace(son)
        tamam += d["boyut"]
        g.inen = tamam


async def _dosya_indir(g: Gorev, url: str, yarim: Path, boyut: int, onceki: int) -> None:
    for deneme in range(DENEME):
        var = yarim.stat().st_size if yarim.exists() else 0
        if boyut and var >= boyut:
            return
        basliklar = {"Range": f"bytes={var}-"} if var else {}
        try:
            async with _istemci.stream("GET", url, headers=basliklar) as r:
                if r.status_code == 416:  # zaten tamam
                    return
                r.raise_for_status()
                if var and r.status_code == 200:  # sunucu devam etmeyi desteklemiyor, baştan
                    var = 0
                    yarim.unlink(missing_ok=True)
                olcum_t, olcum_b = time.monotonic(), var
                with yarim.open("ab") as f:
                    async for parca in r.aiter_bytes(PARCA):
                        f.write(parca)
                        var += len(parca)
                        g.inen = onceki + var
                        simdi = time.monotonic()
                        if simdi - olcum_t >= 1:
                            g.hiz = (var - olcum_b) / (simdi - olcum_t)
                            olcum_t, olcum_b = simdi, var
            return
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code in (401, 403, 404):
                raise RuntimeError("dosyaya erişilemedi; model kapalı ya da taşınmış olabilir") from e
            g.hiz = 0.0
            await asyncio.sleep(min(2 * (deneme + 1), 20))
    raise RuntimeError("bağlantı çok kez koptu. internetini kontrol edip devam et, kaldığı yerden sürer.")


# ---------- ollama ----------
async def ollama_indir(g: Gorev, ollama_url: str, model: str) -> None:
    """Ollama'nın kendi indiricisi zaten kaldığı yerden devam eder; burada sadece ilerlemeyi topluyoruz."""
    g.durum = "iniyor"
    katmanlar: dict[str, tuple[int, int]] = {}
    olcum_t, olcum_b = time.monotonic(), 0
    async with httpx.AsyncClient(timeout=None) as c:
        async with c.stream("POST", f"{ollama_url}/api/pull", json={"model": model, "stream": True}) as r:
            r.raise_for_status()
            async for satir in r.aiter_lines():
                if not satir:
                    continue
                d = json.loads(satir)
                if d.get("error"):
                    raise RuntimeError(d["error"])
                if d.get("digest") and d.get("total"):
                    katmanlar[d["digest"]] = (d.get("completed", 0), d["total"])
                    g.inen = sum(a for a, _ in katmanlar.values())
                    g.toplam = sum(b for _, b in katmanlar.values())
                    simdi = time.monotonic()
                    if simdi - olcum_t >= 1:
                        g.hiz = max(0.0, (g.inen - olcum_b) / (simdi - olcum_t))
                        olcum_t, olcum_b = simdi, g.inen
                elif d.get("status", "").startswith("verifying"):
                    g.durum = "dogruluyor"
