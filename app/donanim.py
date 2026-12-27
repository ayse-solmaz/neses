"""Bilgisayarı tanır: bellek, boş alan, ekran kartı. Mağazadaki "çalışır mı" rozeti buradan çıkar."""
from __future__ import annotations

import ctypes
import functools
import os
import shutil
import subprocess
import sys

from .yollar import MODELLER


def _bellek_gb() -> float:
    if sys.platform == "win32":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        m = MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / 1024**3
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3
    except (ValueError, OSError, AttributeError):
        return 0.0


@functools.cache
def _ekran_kartlari() -> list[str]:
    try:
        if sys.platform == "win32":
            cikti = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
                capture_output=True, text=True, timeout=15, creationflags=0x08000000,
            ).stdout
        elif sys.platform == "darwin":
            return ["apple silicon"] if os.uname().machine == "arm64" else []
        else:
            cikti = subprocess.run(["sh", "-c", "lspci | grep -iE 'vga|3d'"], capture_output=True, text=True, timeout=15).stdout
        return [s.strip() for s in cikti.splitlines() if s.strip()]
    except Exception:
        return []


def bilgi() -> dict:
    kartlar = _ekran_kartlari()
    return {
        "bellek_gb": round(_bellek_gb()),
        "bos_gb": round(shutil.disk_usage(MODELLER).free / 1024**3),
        "ekran_karti": kartlar[0] if kartlar else "",
        # ses modellerinin çoğu hızlı çalışmak için nvidia (cuda) ister
        "hizli_kart": any("nvidia" in k.lower() for k in kartlar),
    }


def rozet(gereksinim: dict, makine: dict, boyut: int) -> dict:
    """Modelin bu bilgisayarda nasıl çalışacağını tek kelimeyle söyler."""
    if boyut and boyut / 1024**3 > makine["bos_gb"]:
        return {"tur": "danger", "yazi": "yer yetmiyor"}
    if makine["bellek_gb"] and makine["bellek_gb"] < gereksinim.get("bellek", 0):
        return {"tur": "danger", "yazi": "bellek yetmeyebilir"}
    if gereksinim.get("kart") and not makine["hizli_kart"]:
        return {"tur": "warn", "yazi": "yavaş çalışır"}
    return {"tur": "ok", "yazi": "rahat çalışır"}
