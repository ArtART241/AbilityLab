# One-off: run the dev set on each downloaded model, one after the other.
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root

$models = "NVIDIA-Nemotron3-Nano-4B-Q4_K_M.gguf", "gemma-4-E4B_q4_0-it.gguf", "gemma-4-12b-it-qat-q4_0.gguf"
foreach ($model in $models) {
    "=== $model  $(Get-Date -Format HH:mm:ss)"
    $log = Join-Path $env:TEMP "server-$model.log"
    $server = Start-Process -FilePath "$root\third_party\llama.cpp\b11669\llama-server.exe" -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput $log -RedirectStandardError "$log.err" `
        -ArgumentList "--model `"$root\models\$model`" --n-gpu-layers 99 --ctx-size 8192 --parallel 1 --jinja --reasoning off --host 127.0.0.1 --port 8080"

    $deadline = (Get-Date).AddMinutes(6)
    $ready = $false
    do {
        Start-Sleep -Seconds 3
        if ($server.HasExited) { break }
        try { $ready = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:8080/health).StatusCode -eq 200 } catch { $ready = $false }
    } until ($ready -or (Get-Date) -gt $deadline)

    if ($ready) {
        "VRAM with model loaded: " + (& nvidia-smi --query-gpu=memory.used --format=csv,noheader)
        & "$root\.venv\Scripts\python.exe" -m harness.run data/dev/descriptions.jsonl --mode both --reps 3 2>&1 | ForEach-Object { "$_" } | Select-Object -Last 8
    } else {
        "server did not come up"
        Get-Content "$log.err" -Tail 6
    }
    if (-not $server.HasExited) { Stop-Process -Id $server.Id -Force -Confirm:$false }
    Start-Sleep -Seconds 5
}
"=== done $(Get-Date -Format HH:mm:ss)"

