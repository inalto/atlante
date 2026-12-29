<#
.SYNOPSIS
  Compila Atlante per Windows (release) e prepara dist-open/windows-<arch>/ con eseguibile, pack e licenze.
#>
param([string]$Target = '')

$ErrorActionPreference = 'Stop'
$Radice = Split-Path -Parent $PSScriptRoot
Set-Location $Radice

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { Write-Host 'Errore: cargo non trovato. Installa Rust da https://rustup.rs' -ForegroundColor Red; exit 1 }
if (-not (Test-Path 'assets/atlante.pack')) { Write-Host 'Errore: assets/atlante.pack mancante (vedi README.md, "Ricostruire il pack").' -ForegroundColor Red; exit 1 }

$arch = if ($Target) { ($Target -split '-')[0] } else { $env:PROCESSOR_ARCHITECTURE.ToLower().Replace('amd64', 'x86_64') }
if ($Target) { & cargo build --release -p atlante-app --bin atlante --target $Target; $bin = "target/$Target/release/atlante.exe" }
else { & cargo build --release -p atlante-app --bin atlante; $bin = 'target/release/atlante.exe' }
if ($LASTEXITCODE -ne 0) { Write-Host 'Errore: cargo build non riuscito.' -ForegroundColor Red; exit 1 }

$out = Join-Path 'dist-open' "windows-$arch"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory -Force (Join-Path $out 'licenze') | Out-Null

Copy-Item $bin (Join-Path $out 'atlante.exe')
Copy-Item 'assets/atlante.pack' (Join-Path $out 'atlante.pack')     # ha la precedenza sul pack incorporato
Copy-Item 'LICENSE-DATA.md', 'README.md' $out
Copy-Item 'assets/fonts/*-OFL.txt' (Join-Path $out 'licenze')
Copy-Item 'data/curated/credits.json' (Join-Path $out 'licenze/credits.json')
if (Test-Path 'LICENSE') { Copy-Item 'LICENSE' $out }

Write-Host "Pronto: $out" -ForegroundColor Green
Get-ChildItem $out -Recurse -File | ForEach-Object { '{0,10:N1} MB  {1}' -f ($_.Length / 1MB), $_.FullName.Substring((Resolve-Path $out).Path.Length + 1) }
