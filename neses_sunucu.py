"""neses sunucusunun giriş noktası. Tauri bunu "sidecar" olarak başlatır:

    neses-sunucu.exe --port 51234 --veri "C:/Users/.../AppData/Roaming/neses"

Geliştirirken:  python neses_sunucu.py --port 8765
"""
import argparse
import multiprocessing
import os
import sys


def ebeveyni_izle(pid: int) -> None:
    """Uygulama (Tauri) kapanınca ya da çökünce sunucu da kapansın; arkada süreç kalmasın."""
    import threading
    import time

    def bekle() -> None:
        if sys.platform == "win32":
            import ctypes

            SYNCHRONIZE, SONSUZ = 0x00100000, 0xFFFFFFFF
            tutamak = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if tutamak:
                ctypes.windll.kernel32.WaitForSingleObject(tutamak, SONSUZ)
        else:
            while True:
                try:
                    os.kill(pid, 0)
                except OSError:
                    break
                time.sleep(2)
        os._exit(0)

    threading.Thread(target=bekle, daemon=True).start()


def main() -> None:
    multiprocessing.freeze_support()  # pyinstaller ile paketlenince gerekli
    # pencere açmadan çalışan exe'de çıktı akışı yok; uvicorn'un günlüğü çökmesin
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    p = argparse.ArgumentParser(prog="neses-sunucu")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--veri", help="modellerin ve seslerin duracağı klasör")
    p.add_argument("--ebeveyn", type=int, help="bu süreç kapanınca sunucu da kapanır")
    args = p.parse_args()
    if args.ebeveyn:
        ebeveyni_izle(args.ebeveyn)
    if args.veri:
        os.environ["YEREL_SES_VERI"] = args.veri  # yollar.py bunu okur, o yüzden importtan önce

    import uvicorn

    from app.sunucu import app

    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
