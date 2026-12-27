"""Yerel sunucunun korumaları bozulmasın diye küçük testler.

    .venv\\Scripts\\python -m testler.guvenlik_testi
"""
import os
import tempfile

os.environ.setdefault("YEREL_SES_VERI", tempfile.mkdtemp(prefix="neses-test-"))

from fastapi.testclient import TestClient  # noqa: E402

from app import ajan  # noqa: E402
from app.sunucu import app  # noqa: E402

c = TestClient(app, base_url="http://127.0.0.1:47860")
MCP = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


def dene(ad, kosul):
    print(("tamam  " if kosul else "BOZUK  ") + ad)
    return kosul


sonuclar = [
    dene("yabancı Host reddedilir (DNS rebinding)", c.get("/api/magaza/ilerleme", headers={"Host": "kotu.example"}).status_code == 403),
    dene("başka siteden MCP isteği reddedilir", c.post("/mcp", json=MCP, headers={"Origin": "https://kotu.example"}).status_code == 403),
    dene("Origin: null reddedilir", c.post("/mcp", json=MCP, headers={"Origin": "null"}).status_code == 403),
    dene("cross-site ses isteği reddedilir", c.post("/v1/audio/speech", json={"input": "x"}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403),
    dene("Origin'siz yerel agent MCP'yi kullanabilir", c.post("/mcp", json=MCP).status_code == 200),
    dene("5000 karakterden uzun metin reddedilir", c.post("/v1/audio/speech", json={"input": "a" * 5001}).status_code == 422),
    dene("uzak http model adresi reddedilir", c.post("/api/ayarlar/llm", json={"tur": "openai", "adres": "http://10.0.0.5:1234/v1"}).status_code == 400),
    dene("file:// model adresi reddedilir", c.post("/api/ayarlar/llm", json={"tur": "openai", "adres": "file:///C:/Windows"}).status_code == 400),
    dene("anahtar arayüze geri gönderilmez", "anahtar" not in c.get("/api/ayarlar/llm").json()),
    dene("../ ile model silinemez", c.delete("/api/magaza/..%2F..%2Fmotorlar").status_code in (404, 405)),
    dene("arayüzde CSP başlığı var", "frame-ancestors 'none'" in c.get("/").headers.get("content-security-policy", "")),
]
ajan.ayar_yaz({"tur": "otomatik"})
raise SystemExit(0 if all(sonuclar) else 1)
