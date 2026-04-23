# ================================================================
#  SecureChat — сборка релиза (desktop EXE + исходники + docs)
#  Использование: powershell -ExecutionPolicy Bypass -File scripts\make_release.ps1
# ================================================================
param(
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
Set-Location -Path (Join-Path $PSScriptRoot "..")

if (-not $Version) {
    $Version = (Get-Content "VERSION").Trim()
}

Write-Host "[release] Версия: $Version" -ForegroundColor Green

$releaseDir = Join-Path (Get-Location) "release\v$Version"
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null

Write-Host "[release] Сборка Desktop EXE..." -ForegroundColor Cyan
Push-Location desktop
try {
    cmd /c build_exe.bat
    if (-not (Test-Path "dist\SecureChat.exe")) {
        throw "Сборка EXE не удалась"
    }
    Copy-Item "dist\SecureChat.exe" -Destination (Join-Path $releaseDir "SecureChat-$Version.exe") -Force
} finally {
    Pop-Location
}

Write-Host "[release] Копирование документации..." -ForegroundColor Cyan
Copy-Item "README.md", "README_КЛИЕНТУ.md", "LICENSE", "CHANGELOG.md", "VERSION" `
    -Destination $releaseDir -Force
Copy-Item "docs" -Destination (Join-Path $releaseDir "docs") -Recurse -Force
Copy-Item ".env.example" -Destination $releaseDir -Force

Write-Host "[release] ZIP-архив..." -ForegroundColor Cyan
$zipPath = Join-Path (Get-Location) "release\SecureChat-$Version.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path "$releaseDir\*" -DestinationPath $zipPath -CompressionLevel Optimal

Write-Host "[release] Готово:" -ForegroundColor Green
Write-Host "  $releaseDir"
Write-Host "  $zipPath"
