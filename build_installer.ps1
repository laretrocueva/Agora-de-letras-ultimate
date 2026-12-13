# Automatiza la compilación completa (PyInstaller + Inno Setup) para publicar en GitHub Releases
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
Write-Host "1/3 Generando icono y compilando AgoraDeLetrasUltimate.exe..." -ForegroundColor Cyan
& $py build_exe.py --exe

Write-Host "2/3 Generando arte del instalador..." -ForegroundColor Cyan
& $py installer\make_wizard_art.py

$isccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    throw "No se encontró ISCC.exe (Inno Setup 6). Instálalo con: winget install JRSoftware.InnoSetup"
}

Write-Host "3/3 Compilando instalador Windows Setup.exe..." -ForegroundColor Cyan
& $iscc "installer\AgoraDeLetrasUltimate.iss"

Write-Host "`n¡Listo! Instalador generado en: releases\" -ForegroundColor Green
Get-ChildItem "releases\*.exe" | Select-Object Name, @{N="SizeMB";E={[math]::Round($_.Length/1MB, 1)}}
