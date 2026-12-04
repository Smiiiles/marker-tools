# marker-tools installer for Windows 10/11 x64 with an NVIDIA GPU (driver 580+). Run in a normal (not admin) PowerShell:
#   irm https://github.com/Smiiiles/marker-tools/releases/latest/download/install.ps1 | iex
# Installs Python 3.12, pipx, marker-pdf 2.0.0 + surya-ocr 0.22.1, chandra-ocr, CUDA 13.0 PyTorch, llama.cpp b12084 (CUDA 13),
# Tesseract, pandoc, LibreOffice, MarkItDown and git, clones the repo to ~\.local\src\marker-tools and runs marker repair. Safe to rerun.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$repo = "Smiiiles/marker-tools"
$llamaTag = "b12084"
$src = "$HOME\.local\src\marker-tools"
$cfg = "$env:APPDATA\marker"
$llama = "$env:LOCALAPPDATA\marker\llama"

function Say($m) { Write-Host ">> $m" }
function Install-Pkg($id, $have) {
    if ($have -and (& $have)) { Say "$id already installed"; return }
    winget.exe install -e --id $id --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Null
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189 -and $LASTEXITCODE -ne -1978335212) { throw "winget install $id failed ($LASTEXITCODE)" }
}
function Refresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }
function Run { & $args[0] $args[1..($args.Count - 1)]; if ($LASTEXITCODE -ne 0) { throw "failed: $args" } }

if ($env:PROCESSOR_ARCHITECTURE -ne "AMD64") { throw "only Windows x64 is supported" }
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget is missing: install App Installer from the Microsoft Store" }
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) { Write-Warning "no NVIDIA GPU found. This setup uses CUDA; without it Marker runs on the CPU and llama-server will not start. Use --server mode instead (see README)." }

Say "installing Python 3.12, git, Tesseract, pandoc and LibreOffice"
Install-Pkg Python.Python.3.12 { try { py -3.12 -c "0" 2>$null; $LASTEXITCODE -eq 0 } catch { $false } }
Install-Pkg Git.Git { Get-Command git -ErrorAction SilentlyContinue }
Install-Pkg UB-Mannheim.TesseractOCR { (Get-Command tesseract -ErrorAction SilentlyContinue) -or (Test-Path "$env:ProgramFiles\Tesseract-OCR\tesseract.exe") }
Install-Pkg JohnMacFarlane.Pandoc { Get-Command pandoc -ErrorAction SilentlyContinue }
Install-Pkg TheDocumentFoundation.LibreOffice { (Get-Command soffice -ErrorAction SilentlyContinue) -or (Test-Path "$env:ProgramFiles\LibreOffice\program\soffice.exe") }
Refresh-Path

py -3.12 -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('pipx') is None)"
if ($LASTEXITCODE -ne 0) { Run py -3.12 -m pip install --quiet --disable-pip-version-check --force-reinstall pipx }
Run py -3.12 -m pipx ensurepath
$venvs = (py -3.12 -m pipx environment --value PIPX_LOCAL_VENVS).Trim()
$vpy = "$venvs\marker-pdf\Scripts\python.exe"

if (Test-Path $vpy) {
    Say "marker-pdf already installed, keeping it (marker check compares versions)"
} else {
    Say "installing marker-pdf 2.0.0 (several GB, takes a while)"
    Run py -3.12 -m pipx install marker-pdf==2.0.0
    Run py -3.12 -m pipx runpip marker-pdf install surya-ocr==0.22.1
    Say "installing CUDA 13.0 PyTorch"
    Run py -3.12 -m pipx runpip marker-pdf install --force-reinstall --no-deps torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
    Run py -3.12 -m pipx runpip marker-pdf install --force-reinstall --no-deps torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu130
    Run py -3.12 -m pipx runpip marker-pdf check
}

if ((Get-Command markitdown -ErrorAction SilentlyContinue) -or (Test-Path "$HOME\.local\bin\markitdown.exe")) {
    Say "markitdown already installed"
} else {
    Say "installing markitdown (docx, xlsx, epub ... for mdconv)"
    Run py -3.12 -m pipx install "markitdown[all]"
}

if ((Get-Command chandra -ErrorAction SilentlyContinue) -or (Test-Path "$HOME\.local\bin\chandra.exe")) {
    Say "chandra-ocr already installed"
} else {
    Say "installing chandra-ocr (handwriting OCR; its model downloads on first use)"
    Run py -3.12 -m pipx install chandra-ocr
}

$cur = $null
if (Test-Path "$cfg\env") { $cur = ((Get-Content "$cfg\env") -match "^(export )?LLAMA_CPP_BINARY=" | Select-Object -Last 1) -replace "^(export )?LLAMA_CPP_BINARY=", "" }
if ($cur) { $cur = [Environment]::ExpandEnvironmentVariables($cur) }
if ($cur -and (Test-Path $cur)) {
    Say "llama-server already set up: $cur"
} elseif (Test-Path "$llama\llama-server.exe") {
    Say "llama-server already there: $llama"
} else {
    Say "downloading llama.cpp $llamaTag (CUDA 13)"
    New-Item -ItemType Directory -Force $llama | Out-Null
    foreach ($n in "llama-$llamaTag-bin-win-cuda-13.4-x64.zip", "cudart-llama-bin-win-cuda-13.4-x64.zip") {
        Invoke-WebRequest "https://github.com/ggml-org/llama.cpp/releases/download/$llamaTag/$n" -OutFile "$env:TEMP\$n"
        Expand-Archive -Force "$env:TEMP\$n" $llama
        Remove-Item "$env:TEMP\$n"
    }
}

New-Item -ItemType Directory -Force "$cfg\skip" | Out-Null
if (-not (Test-Path "$cfg\env") -or -not (Select-String -Quiet "^(export )?LLAMA_CPP_BINARY=" "$cfg\env")) {
    Add-Content -Encoding ascii "$cfg\env" 'LLAMA_CPP_BINARY=%LOCALAPPDATA%\marker\llama\llama-server.exe'
}

if (Test-Path "$src\.git") {
    Say "updating $src"
    Run git -C $src pull --ff-only
} else {
    Say "cloning to $src"
    Run git clone "https://github.com/$repo" $src
}

Say "running marker repair"
& $vpy "$src\marker_win.py" repair
if ($LASTEXITCODE -ne 0) { Say "marker check reported problems, see the FAIL lines above" }
Say "done. Open a new PowerShell window, then: marker FILE.pdf"
Say "auto-convert in Claude: quit the Claude app, then run: marker setup-claude"
