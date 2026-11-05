# Starts llama-server with fixed settings (all layers on the GPU, one slot).
# Usage: .\scripts\start-llama-server.ps1 [-Model <file in models\>] [-Port 8080] [-Context 4096]
param(
    [string]$Model = "gemma-3-4b-it-Q4_K_M.gguf",
    [int]$Port = 8080,
    [int]$Context = 8192,
    [string]$Build = "b11669"
)

$root = Split-Path $PSScriptRoot -Parent
& "$root\third_party\llama.cpp\$Build\llama-server.exe" `
    --model "$root\models\$Model" `
    --n-gpu-layers 99 `
    --ctx-size $Context `
    --parallel 1 `
    --jinja `
    --reasoning off `
    --host 127.0.0.1 `
    --port $Port
