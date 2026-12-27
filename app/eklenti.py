"""İndirilebilir ses motorları (eklenti).

Chatterbox gibi motorlar torch ister; torch 1-2 GB'tır ve uygulamaya gömülmez. Kullanıcı modeli
indirdiğinde motor da kendi klasörüne kurulur:

    <veri>/motorlar/uv.exe                 paket kurucu (sürümü ve sha256'sı sabit)
    <veri>/motorlar/python/                uv'nin indirdiği python
    <veri>/motorlar/<motor>/ortam/         motorun kendi python ortamı
    <veri>/motorlar/<motor>/kurulu.json    kurulum bitti işareti

Motor ayrı bir süreçte çalışır (isci_<motor>.py). Sunucu ona stdin'den bir satır JSON yollar,
stdout'tan bir satır JSON okur. Böylece torch sunucunun içine hiç girmez.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import httpx

from . import donanim
from .yollar import KOK, VERI

MOTOR_DIR = VERI / "motorlar"
PENCERESIZ = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW: siyah konsol açılmasın

# uv'nin sabit sürümü. Yeni sürüme geçerken sha256'yı GitHub sürüm sayfasındaki .sha256 dosyasından al.
UV_SURUM = "0.14.0"
UV_URL = f"https://github.com/astral-sh/uv/releases/download/{UV_SURUM}/uv-x86_64-pc-windows-msvc.zip"
UV_SHA256 = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"

EKLENTILER: dict[str, dict] = {
    "chatterbox": {
        "python": "3.11",
        # filigran paketi (resemble-perth) pkg_resources istiyor; yeni setuptools'ta o modül yok
        "paketler": ["chatterbox-tts==0.1.7", "setuptools<81"],
        "isci": "isci_chatterbox.py",
        "boyut": 1_600_000_000,  # torch ve diğer paketler, yaklaşık
    },
}


def _dir(motor: str) -> Path:
    return MOTOR_DIR / motor


def _python(motor: str) -> Path:
    ortam = _dir(motor) / "ortam"
    return ortam / "Scripts" / "python.exe" if sys.platform == "win32" else ortam / "bin" / "python"


def kurulu(motor: str) -> bool:
    isaret = _dir(motor) / "kurulu.json"
    if not isaret.exists() or not _python(motor).exists():
        return False
    try:
        return json.loads(isaret.read_text(encoding="utf-8")).get("paketler") == EKLENTILER[motor]["paketler"]
    except (OSError, ValueError):
        return False


# ---------- kurulum ----------
async def _uv_hazirla(g) -> Path:
    uv = MOTOR_DIR / ("uv.exe" if sys.platform == "win32" else "uv")
    surum_dosyasi = MOTOR_DIR / "uv.surum"
    if uv.exists() and surum_dosyasi.exists() and surum_dosyasi.read_text().strip() == UV_SURUM:
        return uv
    if sys.platform != "win32":
        bulunan = shutil.which("uv")
        if bulunan:
            return Path(bulunan)
        raise RuntimeError("bu sistemde motor kurulumu için uv gerekli")
    g.adim = "kurulum aracı iniyor"
    async with httpx.AsyncClient(follow_redirects=True, timeout=httpx.Timeout(60, connect=10)) as c:
        r = await c.get(UV_URL)
        r.raise_for_status()
    veri = r.content
    if hashlib.sha256(veri).hexdigest() != UV_SHA256:
        raise RuntimeError("kurulum aracı bozuk indi, tekrar dene")
    with zipfile.ZipFile(io.BytesIO(veri)) as z:
        # yalnız uv.exe'yi sabit bir yola yaz; arşivdeki yollara güvenme
        ad = next((n for n in z.namelist() if n.replace("\\", "/").rsplit("/", 1)[-1] == "uv.exe"), None)
        if not ad:
            raise RuntimeError("kurulum aracı beklenen dosyayı içermiyor")
        MOTOR_DIR.mkdir(parents=True, exist_ok=True)
        uv.write_bytes(z.read(ad))
    surum_dosyasi.write_text(UV_SURUM)
    return uv


def _calistir(g, komut: list[str], ortam: dict) -> None:
    """Komutu pencere açmadan çalıştırır; çıktının son satırını ilerleme olarak gösterir."""
    gunluk = (_dir(g.motor) / "kurulum.log").open("a", encoding="utf-8", errors="replace")
    try:
        surec = subprocess.Popen(
            komut, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
            env=ortam, text=True, encoding="utf-8", errors="replace", creationflags=PENCERESIZ,
        )
        g.surec = surec
        son = ""
        for satir in surec.stdout:
            gunluk.write(satir)
            if satir.strip():
                son = satir.strip()
        surec.wait()
        if g.durduruldu:
            raise asyncio.CancelledError()
        if surec.returncode != 0:
            raise RuntimeError(f"ses motoru kurulamadı ({son[:160]}). internetini kontrol edip tekrar dene")
    finally:
        g.surec = None
        gunluk.close()


class _Kurulum:
    """Arka plandaki kurulumun durdurulabilmesi için süreci tutar."""

    def __init__(self, motor: str, gorev) -> None:
        self.motor, self.gorev, self.surec, self.durduruldu = motor, gorev, None, False

    @property
    def adim(self) -> str:
        return self.gorev.adim

    @adim.setter
    def adim(self, deger: str) -> None:
        self.gorev.adim = deger


async def kur(gorev, motor: str) -> None:
    """Motorun python ortamını kurar. İkinci kez çağrılırsa hiçbir şey yapmaz."""
    if kurulu(motor):
        return
    bilgi = EKLENTILER[motor]
    gorev.durum, gorev.inen, gorev.toplam = "kuruluyor", 0, 0
    k = _Kurulum(motor, gorev)
    gorev._kurulum = k  # indirici.durdur bununla süreci kapatır
    _dir(motor).mkdir(parents=True, exist_ok=True)
    uv = await _uv_hazirla(k)

    ortam = {
        **os.environ,
        "UV_PYTHON_INSTALL_DIR": str(MOTOR_DIR / "python"),
        "UV_NO_CACHE": "1",          # önbellek GB'larca yer tutmasın
        "UV_PYTHON_PREFERENCE": "only-managed",  # kullanıcının kendi python'una dokunma
        "UV_NO_CONFIG": "1",
        "PYTHONUTF8": "1",
    }
    ortam.pop("VIRTUAL_ENV", None)
    try:
        if not _python(motor).exists():  # güncellemede ortamı silme, yalnız eksikleri kur
            k.adim = "python hazırlanıyor"
            await asyncio.to_thread(_calistir, k, [str(uv), "venv", "--python", bilgi["python"], str(_dir(motor) / "ortam")], ortam)
        k.adim = "ses motoru kuruluyor"
        # nvidia kart varsa cuda'lı torch (auto), yoksa işlemci sürümü. auto intel kartta xpu seçiyor:
        # hem GB'larca büyük hem de motorlar onu kullanmıyor.
        arka = "auto" if (await asyncio.to_thread(donanim.bilgi))["hizli_kart"] else "cpu"
        await asyncio.to_thread(
            _calistir, k,
            [str(uv), "pip", "install", "--python", str(_python(motor)), f"--torch-backend={arka}", *bilgi["paketler"]],
            ortam,
        )
    finally:
        if k.surec and k.surec.poll() is None:
            k.durduruldu = True
            k.surec.kill()
    (_dir(motor) / "kurulu.json").write_text(json.dumps({"paketler": bilgi["paketler"]}), encoding="utf-8")
    gorev.adim = ""


def kaldir(motor: str) -> None:
    kapat(motor)
    shutil.rmtree(_dir(motor), ignore_errors=True)


# ---------- çalışan motor ----------
class Isci:
    """Motorun ayrı süreci. İlk istekte açılır, model bir kez yüklenir, sonra açık kalır."""

    def __init__(self, motor: str) -> None:
        self.motor = motor
        self.surec: subprocess.Popen | None = None
        self.kilit = threading.Lock()

    def _ac(self, model_dir: Path) -> None:
        betik = KOK / "app" / EKLENTILER[self.motor]["isci"]
        gunluk = (_dir(self.motor) / "isci.log").open("w", encoding="utf-8", errors="replace")
        # -I: betiğin klasöründen ya da çalışma klasöründen modül yüklenmesin
        self.surec = subprocess.Popen(
            [str(_python(self.motor)), "-I", "-X", "utf8", str(betik), str(model_dir), str(os.getpid())],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=gunluk,
            text=True, encoding="utf-8", cwd=str(_dir(self.motor)), creationflags=PENCERESIZ,
            env={**os.environ, "PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1"},
        )
        cevap = self._oku()
        if not cevap.get("hazir"):
            self.kapat()
            raise RuntimeError(cevap.get("hata") or "ses motoru açılamadı")

    def _oku(self) -> dict:
        satir = self.surec.stdout.readline() if self.surec and self.surec.stdout else ""
        if not satir:
            self.kapat()
            raise RuntimeError(f"ses motoru kapandı. ayrıntı: {_dir(self.motor) / 'isci.log'}")
        return json.loads(satir)

    def uret(self, model_dir: Path, istek: dict) -> None:
        with self.kilit:
            if self.surec is None or self.surec.poll() is not None:
                self._ac(model_dir)
            self.surec.stdin.write(json.dumps(istek, ensure_ascii=False) + "\n")
            self.surec.stdin.flush()
            cevap = self._oku()
        if "hata" in cevap:
            raise RuntimeError(cevap["hata"])

    def kapat(self) -> None:
        if self.surec and self.surec.poll() is None:
            self.surec.kill()
        self.surec = None


ISCILER: dict[str, Isci] = {}


def isci(motor: str) -> Isci:
    return ISCILER.setdefault(motor, Isci(motor))


def kapat(motor: str) -> None:
    if motor in ISCILER:
        ISCILER[motor].kapat()
