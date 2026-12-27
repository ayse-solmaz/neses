// neses masaüstü kabuğu.
// 1. sabit portu (47860) dener, doluysa boş bir port bulur, python sunucusunu (sidecar) o portta başlatır
// 2. sunucu açılana kadar "hazırlanıyor" ekranını gösterir, açılınca pencereyi ona yönlendirir
// 3. uygulama kapanınca sunucuyu da kapatır
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::{TcpListener, TcpStream};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_shell::process::CommandChild;
use tauri_plugin_shell::ShellExt;

struct Sunucu(Mutex<Option<CommandChild>>);

// agent'lara verilen mcp adresi her açılışta aynı kalsın diye önce sabit port
const SABIT_PORT: u16 = 47860;

fn bos_port() -> u16 {
    if TcpListener::bind(("127.0.0.1", SABIT_PORT)).is_ok() {
        return SABIT_PORT;
    }
    TcpListener::bind("127.0.0.1:0")
        .and_then(|l| l.local_addr())
        .map(|a| a.port())
        .unwrap_or(8765)
}

fn main() {
    let uygulama = tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .manage(Sunucu(Mutex::new(None)))
        .setup(|app| {
            let port = bos_port();
            let veri = app.path().app_data_dir()?;
            std::fs::create_dir_all(&veri)?;

            let (mut olaylar, cocuk) = app
                .shell()
                .sidecar("neses-sunucu")?
                .args([
                    "--port",
                    &port.to_string(),
                    "--veri",
                    &veri.to_string_lossy(),
                    // sunucu bu süreci izler; uygulama çökse bile arkada kalmaz
                    "--ebeveyn",
                    &std::process::id().to_string(),
                ])
                .spawn()?;
            app.state::<Sunucu>().0.lock().unwrap().replace(cocuk);
            // sunucunun çıktısını boşalt, yoksa boru dolup takılabilir
            tauri::async_runtime::spawn(async move { while olaylar.recv().await.is_some() {} });

            let pencere = WebviewWindowBuilder::new(app, "ana", WebviewUrl::App("index.html".into()))
                .title("neses")
                .inner_size(1200.0, 800.0)
                .min_inner_size(380.0, 600.0)
                .build()?;

            thread::spawn(move || {
                let basla = Instant::now();
                while basla.elapsed() < Duration::from_secs(120) {
                    if TcpStream::connect(("127.0.0.1", port)).is_ok() {
                        if let Ok(adres) = format!("http://127.0.0.1:{port}/").parse() {
                            let _ = pencere.navigate(adres);
                        }
                        return;
                    }
                    thread::sleep(Duration::from_millis(300));
                }
                let _ = pencere.eval("document.body.dataset.durum = 'hata'");
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("neses açılamadı");

    uygulama.run(|app, olay| {
        if let RunEvent::Exit = olay {
            if let Some(cocuk) = app.state::<Sunucu>().0.lock().unwrap().take() {
                let _ = cocuk.kill();
            }
        }
    });
}
