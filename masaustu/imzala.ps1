# neses dosyalarını imzalar. Tauri her exe için bunu çağırır (tauri.imzali.conf.json).
# Sertifika yoksa hiçbir şey yapmadan çıkar; imzasız derleme yine çalışır.
#
# İki yol, hangisi ayarlıysa:
#  1) Sertifika deposundaki bir sertifika (USB anahtar veya bulut HSM; Certum, SSL.com, Sectigo...):
#       $env:NESES_IMZA_PARMAKIZI = "<sertifikanın sha1 parmak izi>"
#       $env:NESES_IMZA_ZAMAN     = "http://time.certum.pl"   (isteğe bağlı, sağlayıcının zaman damgası)
#  2) Azure Artifact Signing:
#       $env:NESES_IMZA_AZURE_DLIB     = "...\Azure.CodeSigning.Dlib.dll"
#       $env:NESES_IMZA_AZURE_METADATA = "...\metadata.json"
param([Parameter(Mandatory)][string]$Dosya)

if (-not $env:NESES_IMZA_PARMAKIZI -and -not $env:NESES_IMZA_AZURE_DLIB) {
  Write-Host "imza ayarı yok, $Dosya imzasız kaldı"
  exit 0
}

$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" -ErrorAction SilentlyContinue |
  Sort-Object FullName -Descending | Select-Object -First 1
if (-not $signtool) { Write-Error "signtool bulunamadı. Windows SDK'yı kur."; exit 1 }

if ($env:NESES_IMZA_AZURE_DLIB) {
  & $signtool.FullName sign /v /fd SHA256 /tr "http://timestamp.acs.microsoft.com" /td SHA256 `
    /dlib $env:NESES_IMZA_AZURE_DLIB /dmdf $env:NESES_IMZA_AZURE_METADATA $Dosya
} else {
  $zaman = if ($env:NESES_IMZA_ZAMAN) { $env:NESES_IMZA_ZAMAN } else { "http://timestamp.digicert.com" }
  & $signtool.FullName sign /v /fd SHA256 /sha1 $env:NESES_IMZA_PARMAKIZI /tr $zaman /td SHA256 $Dosya
}
exit $LASTEXITCODE
