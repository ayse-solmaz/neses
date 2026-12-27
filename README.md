# neses

Bilgisayarında çalışan ses stüdyosu. Metni yazarsın ya da ne istediğini anlatırsın; yerel bir dil modeli (Ollama) metni hazırlar, yerel bir ses modeli seslendirir. Modeller uygulamanın içindeki mağazadan bir kez iner, sonra internetsiz çalışır.

## Parçalar

| Klasör | Ne |
|---|---|
| `app/ajan.py` | Harness: Ollama ile araç döngüsü (`seslendir` aracı) |
| `app/motorlar.py` | Ses motorları: Piper (gömülü), Chatterbox (eklenti) |
| `app/eklenti.py`, `app/isci_chatterbox.py` | İndirilebilir motorlar: kendi python ortamına kurulur, ayrı süreçte çalışır |
| `app/baglanti.py` | MCP sunucusu ve OpenAI uyumlu `/v1/audio/speech` |
| `app/magaza.py`, `app/katalog.json` | Model mağazası ve seçilmiş model listesi |
| `app/indirici.py` | Kaldığı yerden devam eden, SHA256 doğrulayan indirici |
| `app/donanim.py` | Bellek, boş alan, ekran kartı; "çalışır mı" rozeti |
| `app/sunucu.py` | FastAPI sunucusu |
| `web/` | Arayüz (giriş, stüdyo, mağaza) |
| `neses_sunucu.py` | Sunucunun giriş noktası (Tauri sidecar olarak da) |
| `masaustu/` | Tauri masaüstü kabuğu |

## Geliştirirken

```powershell
.venv\Scripts\python neses_sunucu.py --port 8765
```

Tarayıcıda http://localhost:8765 aç.

## Kurulum dosyası (.exe) üretmek

```powershell
.\derle_sunucu.ps1
```

```powershell
cd masaustu; npx tauri build
```

Kurulum dosyası: `masaustu\src-tauri\target\release\bundle\nsis\`.

### İmzalı kurulum dosyası

İmzasız dosya indirilince Windows SmartScreen "tanınmayan uygulama" uyarısı gösterir. Bir kod imzalama sertifikan olduğunda:

```powershell
$env:NESES_IMZA_PARMAKIZI = "<sertifikanın sha1 parmak izi>"   # ya da NESES_IMZA_AZURE_DLIB ve NESES_IMZA_AZURE_METADATA
cd masaustu; npx tauri build --config src-tauri/tauri.imzali.conf.json
```

Tauri her exe'yi (sunucu dahil) `masaustu\imzala.ps1` ile imzalar. Ayrıntı betiğin başında.

Yayınlanan sürümler GitHub Actions'ta derlenir ve SignPath ile imzalanır: `v0.1.0` gibi bir etiket itmek yeter ([.github/workflows/derle.yml](.github/workflows/derle.yml), [imza politikası](CODE_SIGNING_POLICY.md)).

## Testler

```powershell
.venv\Scripts\python -m testler.guvenlik_testi
```

Gerekenler: Python ortamı (`.venv`, `pip install -r requirements.txt pyinstaller`), Rust, Node, Visual Studio C++ derleme araçları.

## Sohbet modeli

Varsayılan olarak önce Ollama'ya, yoksa LM Studio (1234), Jan (1337) ve llama.cpp (8080) adreslerine bakar. Uygulamada "sohbet modeli → değiştir" ile OpenAI uyumlu herhangi bir adres girilebilir; bu bilgisayarın dışındaki adresler için https zorunludur. Anahtar `ayarlar.json` içinde, uygulamanın veri klasöründe durur ve arayüze geri gönderilmez.

## Başka agent'lardan kullanmak

Masaüstü uygulaması önce 47860 portunu dener.

```powershell
claude mcp add --transport http neses http://127.0.0.1:47860/mcp
```

MCP araçları: `seslendir` (metin, ses, hiz → wav dosyasının yolu), `sesler`.

OpenAI uyumlu ses: `POST http://127.0.0.1:47860/v1/audio/speech` `{"input": "...", "voice": "chatterbox:hazir"}` → wav.

## API

- `POST /api/seslendir` `{"metin": "...", "ses": "piper:tr_TR-dfki-medium", "hiz": 1.0}` → ses dosyası bilgisi
- `POST /api/sohbet` `{"mesajlar": [...], "model": "qwen3.5:4b", "ses": "...", "hiz": 1.0}` → harness cevabı ve sesler
- `GET /api/magaza`, `POST /api/magaza/{id}/indir`, `GET /api/magaza/ilerleme`

## Lisanslar

Kod [MIT](LICENSE) lisanslı. Poppins yazı tipi SIL Open Font License ile gelir ([web/fontlar/OFL.txt](web/fontlar/OFL.txt)). Modellerin lisansı ayrı: Piper Türkçe sesi (CC BY-NC-SA) ve XTTS (CPML) ticari kullanıma kapalı; mağazada "kişisel kullanım" etiketi taşırlar. Chatterbox (MIT) ve Freya (Apache-2.0) açık.
