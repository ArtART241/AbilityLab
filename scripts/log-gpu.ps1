# Logs the GPU's memory, load, clock and power to a CSV file, several times a second, until Ctrl+C (FF1).
# Usage: .\scripts\log-gpu.ps1 [-Output <file>] [-IntervalMs 250]
#
# Run it next to the game and llama-server. Each row is stamped in local time, like the rows of
# the game's Saved/SpellMeasurements.csv, so the two line up by time: a spell's row says when its
# build ended and how long it took.
#
# Why not MSI Afterburner or the NVIDIA overlay: they show numbers on screen, but write nothing
# that lines up with a spell. nvidia-smi comes with the driver and reads the same sensors.
# memory.used is the whole card: game, model and anything else running.
param(
    [string]$Output = (Join-Path (Split-Path $PSScriptRoot -Parent) ("runs\gpu-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".csv")),
    [int]$IntervalMs = 250
)

$fields = "timestamp,memory.used,memory.total,utilization.gpu,utilization.memory,clocks.sm,power.draw,temperature.gpu"
New-Item -ItemType Directory -Force (Split-Path $Output -Parent) | Out-Null
"Logging every $IntervalMs ms to $Output; stop with Ctrl+C."
& nvidia-smi "--query-gpu=$fields" --format=csv,nounits -lms $IntervalMs -f $Output
