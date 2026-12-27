"""Dosyaların nerede durduğu. Paketlenmiş uygulamada veri klasörü YEREL_SES_VERI ile verilir
(Tauri bunu kullanıcının uygulama veri klasörüne yönlendirir); geliştirirken proje klasörüdür."""
from __future__ import annotations

import os
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent  # paketlenince pyinstaller'ın açtığı geçici klasör
PAKETLI = getattr(sys, "frozen", False)
if os.environ.get("YEREL_SES_VERI"):
    VERI = Path(os.environ["YEREL_SES_VERI"])
elif PAKETLI:  # paketli ama klasör verilmemiş: kullanıcının uygulama verisi
    VERI = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "neses"
else:
    VERI = KOK
MODELLER = VERI / "modeller"
KLON_DIR = VERI / "sesler" / "klon"
ESKI_PIPER = VERI / "sesler" / "piper"  # elle indirilen piper sesleri
CIKTI = VERI / "ciktilar"

for d in (MODELLER, KLON_DIR, ESKI_PIPER, CIKTI):
    d.mkdir(parents=True, exist_ok=True)
