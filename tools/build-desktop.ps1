<#
.SYNOPSIS
  Compila Atlante per Windows (release) e prepara in dist-open/:
  windows-<arch>/                              eseguibile, pack e licenze
  atlante-<versione>-windows-<arch>.zip        la stessa cartella, da estrarre
  atlante-<versione>-windows-<arch>-setup.exe  installer (solo x86_64, serve Inno Setup 6)
  e una somma .sha256 per ciascun pacchetto.
.PARAMETER Eseguibile
  Usa questo atlante.exe gia' pronto (per esempio firmato) invece di compilarlo.
#>
param([string]$Target = '', [string]$Eseguibile = '')

$ErrorActionPreference = 'Stop'
$Radice = Split-Path -Parent $PSScriptRoot
if ($Eseguibile) { $Eseguibile = (Resolve-Path $Eseguibile).Path }
Set-Location $Radice

if (-not $Eseguibile -and -not (Get-Command cargo -ErrorAction SilentlyContinue)) { Write-Host 'Errore: cargo non trovato. Installa Rust da https://rustup.rs' -ForegroundColor Red; exit 1 }
if (-not (Test-Path 'assets/atlante.pack')) { Write-Host 'Errore: assets/atlante.pack mancante (vedi README.md, "Ricostruire il pack").' -ForegroundColor Red; exit 1 }

$arch = if ($Target) { ($Target -split '-')[0] } else { $env:PROCESSOR_ARCHITECTURE.ToLower().Replace('amd64', 'x86_64') }
if ($Eseguibile) { $bin = $Eseguibile }
elseif ($Target) { & cargo build --release -p atlante-app --bin atlante --target $Target; $bin = "target/$Target/release/atlante.exe" }
else { & cargo build --release -p atlante-app --bin atlante; $bin = 'target/release/atlante.exe' }
if (-not $Eseguibile -and $LASTEXITCODE -ne 0) { Write-Host 'Errore: cargo build non riuscito.' -ForegroundColor Red; exit 1 }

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

$versione = (Select-String -Path 'crates/atlante-app/Cargo.toml' -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
$nome = "atlante-$versione-windows-$arch"
$dist = (Resolve-Path 'dist-open').Path
function Write-Sum($file) {
    $somma = (Get-FileHash (Join-Path $dist $file) -Algorithm SHA256).Hash.ToLower()
    [IO.File]::WriteAllText((Join-Path $dist "$file.sha256"), "$somma  $file`n")
    Write-Host "Pronto: dist-open/$file" -ForegroundColor Green
}

# ZipFile di .NET Framework scrive i nomi con '\': le voci si creano una per una.
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$zip = Join-Path $dist "$nome.zip"
if (Test-Path $zip) { Remove-Item $zip }
$z = [IO.Compression.ZipFile]::Open($zip, 'Create')
try {
    $base = (Resolve-Path $out).Path
    Get-ChildItem $out -Recurse -File | ForEach-Object {
        $voce = "$nome/" + $_.FullName.Substring($base.Length + 1).Replace('\', '/')
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $_.FullName, $voce, 'Optimal')
    }
} finally { $z.Dispose() }
Write-Sum "$nome.zip"

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($arch -ne 'x86_64') { Write-Host 'Installer saltato: previsto solo per x86_64.' }
elseif (-not $iscc) { Write-Host 'Installer saltato: Inno Setup 6 non trovato (https://jrsoftware.org/isdl.php).' -ForegroundColor Yellow }
else {
    & $iscc /Qp "/DVersione=$versione" "/DOrigine=$((Resolve-Path $out).Path)" "/DUscita=$dist" 'packaging/windows/atlante.iss'
    if ($LASTEXITCODE -ne 0) { Write-Host 'Errore: creazione dell''installer non riuscita.' -ForegroundColor Red; exit 1 }
    Write-Sum "$nome-setup.exe"
}
