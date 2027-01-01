# Installs everything into .venv next to this file. Needs no Python beforehand: uv downloads it.
# Usage: powershell -ExecutionPolicy Bypass -File setup.ps1 [-Cpu] [-NoModels]
param([switch]$Cpu, [switch]$NoModels)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-Step { & $args[0] @($args | Select-Object -Skip 1); if ($LASTEXITCODE) { throw "Failed: $args" } }

$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) {
    Write-Host 'Installing uv (https://docs.astral.sh/uv/)...'
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $uv = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'Git is required: https://git-scm.com/download/win' }
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue) -and -not $Cpu) { Write-Host 'No NVIDIA GPU found: using the CPU (slow).'; $Cpu = $true }
if ($Cpu) { $index = 'https://download.pytorch.org/whl/cpu'; $tag = 'cpu' } else { $index = 'https://download.pytorch.org/whl/cu124'; $tag = 'cu124' }
$py = '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { Invoke-Step $uv venv --python 3.11 .venv }
Invoke-Step $uv pip install --python $py "torch==2.6.0+$tag" "torchaudio==2.6.0+$tag" --index-url $index
Invoke-Step $uv pip install --python $py -e .
if (-not $NoModels) { Invoke-Step $py -m mongol_tts download --engine oron }
Invoke-Step $py -m mongol_tts voices
Write-Host 'Ready. Try:  .venv\Scripts\mongol-tts say "Hello" -o hello.mp3'
