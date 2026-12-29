<#
.SYNOPSIS
  Compila Atlante per Android: librerie native con cargo-ndk, poi APK con Gradle.

.DESCRIPTION
  NON VERIFICATO fino all'APK su questa macchina (NDK assente): i controlli dei
  prerequisiti e i messaggi sono stati provati, la build completa no.

  Non scarica nulla e non installa nulla. Se manca qualcosa, spiega il comando da eseguire.

.PARAMETER Variante
  debug (predefinita, APK firmato con la chiave di debug, installabile subito) oppure
  release (APK non firmato: serve una signingConfig o apksigner).

.PARAMETER SoloNativo
  Si ferma dopo cargo-ndk (riempie android/app/src/main/jniLibs).

.PARAMETER ControllaSolo
  Verifica i prerequisiti e termina senza compilare.
#>
param(
    [ValidateSet('debug', 'release')][string]$Variante = 'debug',
    [switch]$SoloNativo,
    [switch]$ControllaSolo
)

$ErrorActionPreference = 'Stop'
$Radice = Split-Path -Parent $PSScriptRoot
$DirAndroid = Join-Path $Radice 'android'
$JniLibs = Join-Path $DirAndroid 'app/src/main/jniLibs'
$Errori = New-Object System.Collections.Generic.List[string]

function Segnala([string]$Messaggio) { $Errori.Add($Messaggio) | Out-Null; Write-Host "  [MANCA] $Messaggio" -ForegroundColor Red }
function Ok([string]$Messaggio) { Write-Host "  [ok]    $Messaggio" -ForegroundColor Green }

Write-Host "Atlante - build Android ($Variante)" -ForegroundColor Cyan
Write-Host 'Controllo dei prerequisiti...'

# 1. rustup / cargo -----------------------------------------------------------------
if (-not (Get-Command cargo -ErrorAction SilentlyContinue) -or -not (Get-Command rustup -ErrorAction SilentlyContinue)) {
    Segnala 'Rust non trovato. Installa rustup da https://rustup.rs e riapri il terminale.'
} else {
    Ok 'cargo e rustup presenti'
    # 2. target Rust (nota: per l'ABI x86_64 serve x86_64-linux-android, NON x86_64-unknown-linux-gnu)
    $installati = (& rustup target list --installed) -join "`n"
    foreach ($t in 'aarch64-linux-android', 'x86_64-linux-android') {
        if ($installati -notmatch [regex]::Escape($t)) {
            Segnala "Target Rust '$t' non installato. Esegui: rustup target add $t"
        } else { Ok "target Rust $t" }
    }
}

# 3. cargo-ndk ----------------------------------------------------------------------
$cargoNdk = $false
if (Get-Command cargo -ErrorAction SilentlyContinue) {
    $elenco = (& cargo --list) -join "`n"
    if ($elenco -match '(?m)^\s+ndk\s') { $cargoNdk = $true; Ok 'cargo-ndk presente' }
}
if (-not $cargoNdk) { Segnala 'cargo-ndk non trovato. Esegui: cargo install cargo-ndk' }

# 4. Android SDK --------------------------------------------------------------------
$sdk = $env:ANDROID_HOME
if (-not $sdk) { $sdk = $env:ANDROID_SDK_ROOT }
if (-not $sdk) {
    Segnala 'ANDROID_HOME non impostata. Imposta ad esempio: setx ANDROID_HOME "$env:LOCALAPPDATA\Android\Sdk" (poi riapri il terminale).'
} elseif (-not (Test-Path $sdk)) {
    Segnala "ANDROID_HOME punta a una cartella inesistente: $sdk"
} else {
    Ok "Android SDK: $sdk"
    if (-not (Test-Path (Join-Path $sdk 'platforms/android-35'))) {
        Segnala "Piattaforma Android 35 non installata. Esegui: sdkmanager `"platforms;android-35`" `"build-tools;35.0.0`""
    } else { Ok 'piattaforma android-35' }
}

# 5. NDK ----------------------------------------------------------------------------
$ndk = $env:ANDROID_NDK_HOME
if (-not $ndk -and $sdk -and (Test-Path (Join-Path $sdk 'ndk'))) {
    $ultimo = Get-ChildItem (Join-Path $sdk 'ndk') -Directory | Sort-Object { try { [version]$_.Name } catch { [version]'0.0' } } -Descending | Select-Object -First 1
    if ($ultimo) { $ndk = $ultimo.FullName }
}
if (-not $ndk -or -not (Test-Path $ndk)) {
    Segnala 'Nessun NDK installato. Esegui: sdkmanager "ndk;28.0.12433566" (r28 o successivo: allinea a 16 KB per impostazione predefinita) oppure installalo da Android Studio > SDK Manager > SDK Tools.'
    $ndk = $null
} else {
    Ok "NDK: $ndk"
    $ver = Split-Path -Leaf $ndk
    if ($ver -match '^(\d+)\.' -and [int]$Matches[1] -lt 27) {
        Write-Host "  [avviso] NDK $ver è vecchio: si consiglia r27 o successivo." -ForegroundColor Yellow
    }
}

# 6. JDK 17+ ------------------------------------------------------------------------
function Trova-Java {
    $candidati = @()
    if ($env:JAVA_HOME) { $candidati += (Join-Path $env:JAVA_HOME 'bin/java.exe') }
    $cmd = Get-Command java -ErrorAction SilentlyContinue
    if ($cmd) { $candidati += $cmd.Source }
    $candidati += "$env:ProgramFiles\Android\Android Studio\jbr\bin\java.exe"
    return $candidati | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique
}
function Versione-Java([string]$java) {
    $riga = (& cmd /c "`"$java`" -version 2>&1") | Select-Object -First 1
    if ($riga -match '"(\d+)(?:\.(\d+))?') {
        if ($Matches[1] -eq '1') { return [int]$Matches[2] } else { return [int]$Matches[1] }
    }
    return 0
}
$javaOk = $null
$javaVecchi = @()
foreach ($j in (Trova-Java)) {
    $v = Versione-Java $j
    if ($v -ge 17) { $javaOk = $j; break } else { $javaVecchi += "$j (versione $v)" }
}
if ($javaOk) {
    Ok "JDK 17+: $javaOk"
    $env:JAVA_HOME = Split-Path -Parent (Split-Path -Parent $javaOk)
} else {
    $nota = if ($javaVecchi.Count) { ' Trovati solo: ' + ($javaVecchi -join '; ') + '.' } else { '' }
    Segnala "JDK 17 o successivo non trovato.$nota Installa un JDK 17+ (ad esempio quello di Android Studio, cartella 'jbr') e imposta JAVA_HOME."
}

# 7. Gradle -------------------------------------------------------------------------
$gradlew = Join-Path $DirAndroid 'gradlew.bat'
$gradle = $null
if (Test-Path $gradlew) { $gradle = $gradlew; Ok 'gradlew.bat presente' }
elseif (Get-Command gradle -ErrorAction SilentlyContinue) { $gradle = 'gradle'; Ok 'gradle nel PATH' }
else {
    Segnala "Né gradlew.bat né gradle nel PATH. Il wrapper non è incluso nel repository. Con Gradle 8.9+ installato esegui una volta: cd android; gradle wrapper --gradle-version 8.10.2"
}

# 8. Pack dati ---------------------------------------------------------------------
if (-not (Test-Path (Join-Path $Radice 'assets/atlante.pack'))) {
    Segnala 'assets/atlante.pack non trovato: viene incorporato nella libreria. Vedi README.md, sezione "Ricostruire il pack".'
}

if ($Errori.Count -gt 0) {
    Write-Host ''
    Write-Host "Prerequisiti mancanti: $($Errori.Count). Correggi quanto sopra e riesegui." -ForegroundColor Red
    exit 1
}
if ($ControllaSolo) { Write-Host 'Tutti i prerequisiti sono soddisfatti.' -ForegroundColor Green; exit 0 }

# --- Build nativa -------------------------------------------------------------------
$env:ANDROID_NDK_HOME = $ndk
# Pagine da 16 KB: valido per ogni NDK, anche precedenti a r28. Per target, così
# non tocca gli script di build eseguiti sull'host.
$flag16 = '-C link-arg=-Wl,-z,max-page-size=16384'
Set-Item -Path 'Env:CARGO_TARGET_AARCH64_LINUX_ANDROID_RUSTFLAGS' -Value $flag16
Set-Item -Path 'Env:CARGO_TARGET_X86_64_LINUX_ANDROID_RUSTFLAGS' -Value $flag16

$profiloCargo = '--release'  # la parte nativa è sempre ottimizzata
Write-Host ''
Write-Host 'Compilo le librerie native (arm64-v8a, x86_64)...' -ForegroundColor Cyan
Push-Location $Radice
try {
    & cargo ndk -t arm64-v8a -t x86_64 -o $JniLibs build $profiloCargo -p atlante-app --lib
    if ($LASTEXITCODE -ne 0) { throw 'cargo ndk è fallito (vedi sopra).' }
} finally { Pop-Location }

foreach ($abi in 'arm64-v8a', 'x86_64') {
    $so = Join-Path $JniLibs "$abi/libatlante_app.so"
    if (-not (Test-Path $so)) { throw "Libreria attesa non trovata: $so" }
    '{0}: {1:N1} MB' -f $abi, ((Get-Item $so).Length / 1MB) | Write-Host
}
if ($SoloNativo) { Write-Host 'Fatto (solo parte nativa).' -ForegroundColor Green; exit 0 }

# --- APK ------------------------------------------------------------------------------
Write-Host ''
Write-Host "Creo l'APK con Gradle..." -ForegroundColor Cyan
$task = if ($Variante -eq 'release') { 'assembleRelease' } else { 'assembleDebug' }
Push-Location $DirAndroid
try {
    & $gradle $task
    if ($LASTEXITCODE -ne 0) { throw 'Gradle è fallito (vedi sopra).' }
} finally { Pop-Location }

$apk = Get-ChildItem (Join-Path $DirAndroid 'app/build/outputs/apk') -Recurse -Filter '*.apk' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($apk) {
    Write-Host ''
    Write-Host "APK pronto: $($apk.FullName)" -ForegroundColor Green
    Write-Host "Installazione: adb install -r `"$($apk.FullName)`""
    if ($Variante -eq 'release') { Write-Host "Nota: l'APK release non è firmato; firmalo con apksigner prima di installarlo." -ForegroundColor Yellow }
} else {
    throw 'Gradle è terminato senza errori ma nessun APK trovato in android/app/build/outputs/apk.'
}
