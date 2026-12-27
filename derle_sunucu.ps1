# neses sunucusunu tek bir exe yapar ve Tauri'nin bulacağı yere koyar.
# Tauri, sidecar adının sonunda hedef platformu ister: neses-sunucu-x86_64-pc-windows-msvc.exe
Set-Location $PSScriptRoot

$hedef = "masaustu\src-tauri\binaries"
New-Item -ItemType Directory -Force $hedef | Out-Null

# yerelde proje ortamındaki pyinstaller, GitHub'da PATH'teki
$pyinstaller = if (Test-Path .venv\Scripts\pyinstaller.exe) { ".venv\Scripts\pyinstaller.exe" } else { "pyinstaller" }
& $pyinstaller --noconfirm --onefile --noconsole `
  --name neses-sunucu `
  --distpath build\dist --workpath build\work --specpath build `
  --add-data "$PSScriptRoot\web;web" `
  --add-data "$PSScriptRoot\app\katalog.json;app" `
  --add-data "$PSScriptRoot\app\isci_chatterbox.py;app" `
  --collect-all piper `
  --collect-submodules uvicorn `
  neses_sunucu.py 2>&1 | ForEach-Object { "$_" } | Select-String -Pattern "ERROR|WARNING: (Hidden|lib not)|Building EXE" 
if ($LASTEXITCODE -ne 0) { throw "pyinstaller başarısız: $LASTEXITCODE" }

Copy-Item build\dist\neses-sunucu.exe "$hedef\neses-sunucu-x86_64-pc-windows-msvc.exe" -Force
Write-Host "hazır: $hedef\neses-sunucu-x86_64-pc-windows-msvc.exe"
