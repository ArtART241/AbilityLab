# Starts llama-server with fixed settings (all layers on the GPU, one slot, the model read into memory
# instead of mapped: --load-mode none, O9, as harness/run.py does).
# Usage: .\scripts\start-llama-server.ps1 [-Model <file in models\>] [-Port 8080] [-Context 4096] [-Reasoning off|on]
# -Reasoning on lets the model think before answering; pair it with harness.run --thinking on.
# off is the study's setting (CAVEATS C-31).
param(
    [string]$Model = "gemma-3-4b-it-Q4_K_M.gguf",
    [int]$Port = 8080,
    [int]$Context = 8192,
    [string]$Build = "b11669",
    [ValidateSet("off", "on")][string]$Reasoning = "off"
)

$root = Split-Path $PSScriptRoot -Parent
& "$root\third_party\llama.cpp\$Build\llama-server.exe" `
    --model "$root\models\$Model" `
    --n-gpu-layers 99 `
    --ctx-size $Context `
    --parallel 1 `
    --load-mode none `
    --jinja `
    --reasoning $Reasoning `
    --host 127.0.0.1 `
    --port $Port
