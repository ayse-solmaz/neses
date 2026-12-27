"""Ses motorları. Her motor aynı üç şeyi yapar: hazır mı, hangi sesler var, sesi üret.

Modeller mağazadan modeller/<model-id>/ altına iner. Yeni bir model eklemek için
Motor sınıfından türet, MOTORLAR listesine koy ve katalog.json'a bir kayıt ekle.
"""
from __future__ import annotations

import importlib.util
import json
import threading
import time
import uuid
import wave
from pathlib import Path

from . import eklenti
from .yollar import CIKTI, ESKI_PIPER, KLON_DIR, KOK, MODELLER  # noqa: F401  (KOK sunucuda kullanılıyor)

KLON_UZANTI = (".wav", ".mp3", ".flac")


def _paket_var(ad: str) -> bool:
    return importlib.util.find_spec(ad) is not None


def _klon_kayitlari() -> list[Path]:
    return sorted(p for p in KLON_DIR.iterdir() if p.suffix.lower() in KLON_UZANTI)


class Motor:
    ad = ""
    etiket = ""
    paket = ""
    model_id = ""  # mağazadaki kaydı

    @property
    def model_dir(self) -> Path:
        return MODELLER / self.model_id

    def model_var(self) -> bool:
        return self.model_dir.exists() and not any(self.model_dir.glob("*.part"))

    def hazir(self) -> tuple[bool, str]:
        if not _paket_var(self.paket):
            return False, "motoru kurulu değil"
        if not self.model_var():
            return False, "modeli modeller sayfasından indir"
        return True, ""

    def sesler(self) -> list[dict]:
        raise NotImplementedError

    def uret(self, metin: str, ses: str, hiz: float, hedef: Path) -> None:
        raise NotImplementedError


class PiperMotor(Motor):
    """Hızlı, işlemcide rahat çalışır. Klon yapmaz."""

    ad, etiket, paket = "piper", "hızlı", "piper"

    def __init__(self) -> None:
        self._yuklu: dict[str, object] = {}
        self._kilit = threading.Lock()

    def _dosyalar(self) -> dict[str, Path]:
        bulunan = {}
        for p in [*ESKI_PIPER.glob("*.onnx"), *MODELLER.glob("*/*.onnx")]:
            if (p.parent / f"{p.name}.json").exists():  # ayar dosyası olmadan piper açılmaz
                bulunan[p.stem] = p
        return bulunan

    def model_var(self) -> bool:
        return bool(self._dosyalar())

    def sesler(self):
        return [
            {"id": f"piper:{ad}", "ad": ad.split("-")[1] if "-" in ad else ad, "motor": self.ad}
            for ad in sorted(self._dosyalar())
        ]

    def uret(self, metin, ses, hiz, hedef):
        from piper import PiperVoice, SynthesisConfig

        with self._kilit:
            if ses not in self._yuklu:
                self._yuklu[ses] = PiperVoice.load(str(self._dosyalar()[ses]))
            voice = self._yuklu[ses]
        with wave.open(str(hedef), "wb") as wf:
            voice.synthesize_wav(metin, wf, syn_config=SynthesisConfig(length_scale=1.0 / hiz))


class XttsMotor(Motor):
    """Kısa bir kayıttan sesi klonlar. İşlemcide yavaştır."""

    ad, etiket, paket, model_id = "xtts", "klon", "TTS", "xtts-v2"

    def __init__(self) -> None:
        self._tts = None
        self._kilit = threading.Lock()

    def hazir(self):
        tamam, neden = super().hazir()
        if tamam and not _klon_kayitlari():
            return False, "klon için kendi sesini ekle"
        return tamam, neden

    def sesler(self):
        return [{"id": f"xtts:{p.stem}", "ad": p.stem, "motor": self.ad} for p in _klon_kayitlari()]

    def uret(self, metin, ses, hiz, hedef):
        kayit = next(p for p in _klon_kayitlari() if p.stem == ses)
        with self._kilit:
            if self._tts is None:
                from TTS.api import TTS

                self._tts = TTS(model_path=str(self.model_dir), config_path=str(self.model_dir / "config.json"))
            self._tts.tts_to_file(text=metin, speaker_wav=str(kayit), language="tr", file_path=str(hedef), speed=hiz)


class ChatterboxMotor(Motor):
    """Doğal, duygulu türkçe; kayıt verilirse o sesle konuşur. Kendi ortamında ayrı süreçte çalışır
    (bkz. eklenti.py), torch sunucuya girmez."""

    ad, etiket, model_id = "chatterbox", "doğal", "chatterbox-mtl"

    def hazir(self):
        if not eklenti.kurulu(self.ad):
            return False, "ses motoru kurulu değil. modeller sayfasından chatterbox'ı indir"
        if not self.model_var():
            return False, "modeli modeller sayfasından indir"
        return True, ""

    def sesler(self):
        sesler = [{"id": "chatterbox:hazir", "ad": "chatterbox", "motor": self.ad}]
        return sesler + [{"id": f"chatterbox:{p.stem}", "ad": p.stem, "motor": self.ad} for p in _klon_kayitlari()]

    def uret(self, metin, ses, hiz, hedef):
        kayit = next((p for p in _klon_kayitlari() if p.stem == ses), None)
        eklenti.isci(self.ad).uret(self.model_dir, {
            "metin": metin, "hedef": str(hedef), "kayit": str(kayit) if kayit else "", "hiz": hiz,
        })


class FreyaMotor(Motor):
    """Doğal türkçe, tek ses. freyatts paketi ister."""

    ad, etiket, paket, model_id = "freya", "doğal", "freyatts", "freya-small"

    def __init__(self) -> None:
        self._tts = None
        self._kilit = threading.Lock()

    def sesler(self):
        return [{"id": "freya:freya", "ad": "freya", "motor": self.ad}]

    def uret(self, metin, ses, hiz, hedef):
        import torch
        from freyatts import FreyaTTS

        with self._kilit:
            if self._tts is None:
                cihaz = "cuda" if torch.cuda.is_available() else "cpu"
                self._tts = FreyaTTS.from_pretrained(str(self.model_dir), device=cihaz)
            wav = self._tts.synthesize(metin)
        self._tts.save_wav(wav, str(hedef))


MOTORLAR: dict[str, Motor] = {m.ad: m for m in (PiperMotor(), FreyaMotor(), ChatterboxMotor(), XttsMotor())}


def durum() -> list[dict]:
    sonuc = []
    for m in MOTORLAR.values():
        tamam, neden = m.hazir()
        sonuc.append({"ad": m.ad, "etiket": m.etiket, "hazir": tamam, "neden": neden})
    return sonuc


def tum_sesler() -> list[dict]:
    sesler = []
    for m in MOTORLAR.values():
        if m.hazir()[0]:
            sesler += m.sesler()
    return sesler


def seslendir(metin: str, ses_id: str, hiz: float = 1.0) -> dict:
    """Aracın kendisi: metni sese çevirir, dosyayı ve kaydını ciktilar/ altına yazar."""
    metin = (metin or "").strip()
    if not metin:
        return {"hata": "seslendirilecek metin boş"}
    if len(metin) > 5000:  # model aracı da çağırabildiği için burada da sınır var
        return {"hata": "metin çok uzun. 5000 karakterden kısa parçalara böl."}
    try:
        hiz = max(0.5, min(2.0, float(hiz or 1.0)))
    except (TypeError, ValueError):
        hiz = 1.0
    motor_ad, _, ses = (ses_id or "").partition(":")
    motor = MOTORLAR.get(motor_ad)
    if motor is None or not ses:
        return {"hata": f"böyle bir ses yok: {ses_id}"}
    tamam, neden = motor.hazir()
    if not tamam:
        return {"hata": f"{motor.ad} hazır değil: {neden}"}

    kimlik = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    hedef = CIKTI / f"{kimlik}.wav"
    bas = time.perf_counter()
    try:
        motor.uret(metin, ses, hiz, hedef)
    except Exception as e:  # modelin hatasını LLM'e ve arayüze ilet
        hedef.unlink(missing_ok=True)
        return {"hata": f"ses üretilemedi: {e}"}

    with wave.open(str(hedef), "rb") as wf:
        sure = wf.getnframes() / float(wf.getframerate())
    kayit = {
        "id": kimlik, "url": f"/ciktilar/{kimlik}.wav", "metin": metin, "ses": ses_id, "hiz": hiz,
        "sure": round(sure, 2), "uretim": round(time.perf_counter() - bas, 2), "zaman": time.strftime("%Y-%m-%d %H:%M"),
    }
    (CIKTI / f"{kimlik}.json").write_text(json.dumps(kayit, ensure_ascii=False), encoding="utf-8")
    return kayit


def gecmis(adet: int = 5) -> list[dict]:
    dosyalar = sorted(CIKTI.glob("*.json"), reverse=True)[:adet]
    return [json.loads(p.read_text(encoding="utf-8")) for p in dosyalar]
