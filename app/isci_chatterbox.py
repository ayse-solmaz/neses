"""Chatterbox motorunun ayrı süreci. Motorun kendi python ortamında çalışır (bkz. eklenti.py).

    python -I isci_chatterbox.py <model klasörü> <sunucunun pid'i>

Protokol: stdin'den bir satır JSON {"metin", "hedef", "kayit"?, "duygu"?}, stdout'a bir satır JSON
{"tamam": true} ya da {"hata": "..."}. Kütüphanelerin yazdıkları stdout'u bozmasın diye stderr'e yönlenir.
"""
import io
import json
import re
import sys
import types
import wave

# -I ile çalıştığımız için PYTHONUTF8 okunmuyor; kanalları elle utf-8 yap, yoksa türkçe harfler bozulur
kanal = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n")
girdi = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")
sys.stdout = sys.stderr

# Çince bölütleyici (spacy_pkuseg) açılışta GitHub'dan doğrulanmamış bir model indiriyor.
# Biz yalnız türkçe kullanıyoruz; açılmaya çalışınca ImportError veren bir yer tutucu koyunca chatterbox onu atlıyor.
def _pkuseg_yok(*_a, **_k):
    raise ImportError("çince bölütleyici kapalı")


_yer_tutucu = types.ModuleType("spacy_pkuseg")
_yer_tutucu.pkuseg = _pkuseg_yok
sys.modules["spacy_pkuseg"] = _yer_tutucu


def yaz(d: dict) -> None:
    kanal.write(json.dumps(d, ensure_ascii=False) + "\n")
    kanal.flush()


def sunucuyu_izle(pid: int) -> None:
    """Sunucu kapanınca ya da çökünce bu süreç de kapansın; arkada GB'larca bellek tutan süreç kalmasın."""
    import os
    import threading
    import time

    def bekle() -> None:
        if sys.platform == "win32":
            import ctypes

            tutamak = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if tutamak:
                ctypes.windll.kernel32.WaitForSingleObject(tutamak, 0xFFFFFFFF)
        else:
            while True:
                try:
                    os.kill(pid, 0)
                except OSError:
                    break
                time.sleep(2)
        os._exit(0)

    threading.Thread(target=bekle, daemon=True).start()


def parcala(metin: str, sinir: int = 260) -> list[str]:
    """Model bir seferde yaklaşık 40 saniye üretebiliyor; uzun metni cümle sınırından böl."""
    cumleler = re.split(r"(?<=[.!?…])\s+", metin.strip())
    parcalar, simdiki = [], ""
    for c in cumleler:
        while len(c) > sinir:  # tek cümle çok uzunsa virgülden ya da boşluktan böl
            kes = max(c.rfind(",", 0, sinir), c.rfind(" ", 0, sinir))
            kes = kes if kes > 0 else sinir
            if simdiki:
                parcalar.append(simdiki)
                simdiki = ""
            parcalar.append(c[: kes + 1].strip())
            c = c[kes + 1 :].strip()
        if simdiki and len(simdiki) + len(c) + 1 > sinir:
            parcalar.append(simdiki)
            simdiki = c
        else:
            simdiki = f"{simdiki} {c}".strip()
    if simdiki:
        parcalar.append(simdiki)
    return [p for p in parcalar if p]


def main() -> None:
    if len(sys.argv) > 2:
        sunucuyu_izle(int(sys.argv[2]))
    try:
        import numpy as np
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS

        cihaz = "cuda" if torch.cuda.is_available() else "cpu"
        model = ChatterboxMultilingualTTS.from_local(sys.argv[1], device=cihaz)
    except Exception as e:  # noqa: BLE001
        yaz({"hata": f"model yüklenemedi: {e}"})
        return
    varsayilan = model.conds  # modelin kendi sesi; klon isteğinden sonra geri dönmek için
    yaz({"hazir": True, "cihaz": cihaz})

    for satir in girdi:
        try:
            istek = json.loads(satir)
            kayit = istek.get("kayit") or None
            duygu = float(istek.get("duygu", 0.5))
            # chatterbox'ta hız ayarı yok; düşük cfg konuşmayı yavaşlatıp sakinleştiriyor
            cfg = 0.3 if float(istek.get("hiz", 1)) < 0.9 else 0.5
            if not kayit:
                model.conds = varsayilan
            sessizlik = np.zeros(int(model.sr * 0.25), dtype=np.float32)
            parcalar = []
            for i, p in enumerate(parcala(istek["metin"])):
                # ses kaydı yalnız ilk parçada hazırlanır, sonrakiler aynı sesi kullanır
                wav = model.generate(p, language_id="tr", audio_prompt_path=kayit if i == 0 else None, exaggeration=duygu, cfg_weight=cfg)
                parcalar += [wav.squeeze(0).cpu().numpy(), sessizlik]
            ses = np.concatenate(parcalar[:-1]) if parcalar else sessizlik
            pcm = (np.clip(ses, -1, 1) * 32767).astype("<i2")
            with wave.open(istek["hedef"], "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(model.sr)
                wf.writeframes(pcm.tobytes())
            yaz({"tamam": True})
        except Exception as e:  # noqa: BLE001
            yaz({"hata": str(e) or e.__class__.__name__})


if __name__ == "__main__":
    main()
