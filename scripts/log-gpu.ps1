# Logs the GPU and the RAM next to the game and llama-server, several times a second, until Ctrl+C
# or until -DurationSeconds has passed (FF1).
# Usage: .\scripts\log-gpu.ps1 [-Output <base path>] [-IntervalMs 250] [-DurationSeconds 0]
#                              [-LlamaProcess llama-server] [-GameProcess AbilityLab*]
#
# Writes two files that line up by time with each other and with the game's
# Saved/SpellMeasurements.csv (all stamped in local time):
#   <base>-gpu.csv  memory, load, clock, power and temperature of the card, from nvidia-smi.
#                   memory.used is the whole card: game, model and anything else running.
#   <base>-ram.csv  the system's RAM in use, and per process (llama-server, the game):
#                   working_set   RAM the process holds right now. For llama-server it can include pages
#                                 of the model file, which llama.cpp maps into memory (mmap), even when
#                                 every layer is on the GPU.
#                   peak_working_set  the highest working set since the process started (kept by Windows).
#                   private       memory the process committed for itself; leaves the mapped model file out.
#                   count         how many processes matched; 0 means it isn't running (not "0 MB").
#
# Why not MSI Afterburner or the NVIDIA overlay: they show numbers on screen, but write nothing
# that lines up with a spell. nvidia-smi comes with the driver and reads the same sensors.
# For clean numbers, close everything that isn't needed before a measurement.
param(
    [string]$Output = (Join-Path (Split-Path $PSScriptRoot -Parent) ("runs\usage-" + (Get-Date -Format "yyyyMMdd-HHmmss"))),
    [int]$IntervalMs = 250,
    [int]$DurationSeconds = 0,
    [string]$LlamaProcess = "llama-server",
    [string]$GameProcess = "AbilityLab*"
)

$base = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
New-Item -ItemType Directory -Force (Split-Path $base -Parent) | Out-Null
$gpuFile = "$base-gpu.csv"
$ramFile = "$base-ram.csv"

Add-Type -AssemblyName Microsoft.VisualBasic
$computer = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
$inv = [Globalization.CultureInfo]::InvariantCulture
function Mb([double]$bytes) { ([math]::Round($bytes / 1MB, 1)).ToString($inv) }

function Sample([string]$pattern) {
    $procs = @(Get-Process -Name $pattern -ErrorAction SilentlyContinue)
    $ws = 0.0; $peak = 0.0; $private = 0.0
    foreach ($p in $procs) { $ws += $p.WorkingSet64; $peak += $p.PeakWorkingSet64; $private += $p.PrivateMemorySize64 }
    if ($procs.Count -eq 0) { return ",,,0" }
    return ",{0},{1},{2},{3}" -f (Mb $ws), (Mb $peak), (Mb $private), $procs.Count
}

# nvidia-smi's own -f keeps its lines in a buffer and loses them when it's stopped, so its output
# comes through a pipe, where it arrives line by line, and this script writes it to the file.
$fields = "timestamp,memory.used,memory.total,utilization.gpu,utilization.memory,clocks.sm,power.draw,temperature.gpu"
$psi = New-Object Diagnostics.ProcessStartInfo "nvidia-smi", "--query-gpu=$fields --format=csv,nounits -lms $IntervalMs"
$psi.RedirectStandardOutput = $true
$psi.UseShellExecute = $false
$psi.CreateNoWindow = $true
$gpu = [Diagnostics.Process]::Start($psi)
$gpuLine = $gpu.StandardOutput.ReadLineAsync()

$utf8 = New-Object Text.UTF8Encoding $false
$gpuWriter = New-Object IO.StreamWriter($gpuFile, $false, $utf8)
$gpuWriter.AutoFlush = $true
$writer = New-Object IO.StreamWriter($ramFile, $false, $utf8)
$writer.AutoFlush = $true
$writer.WriteLine("timestamp,ram_used_mb,ram_total_mb," +
    "llama_working_set_mb,llama_peak_working_set_mb,llama_private_mb,llama_count," +
    "game_working_set_mb,game_peak_working_set_mb,game_private_mb,game_count")

$until = if ($DurationSeconds -gt 0) { "for $DurationSeconds s" } else { "until Ctrl+C" }
"Logging every $IntervalMs ms $until to`n  $gpuFile`n  $ramFile"
$clock = [Diagnostics.Stopwatch]::StartNew()
try {
    while ($DurationSeconds -le 0 -or $clock.Elapsed.TotalSeconds -lt $DurationSeconds) {
        $start = $clock.ElapsedMilliseconds
        while ($gpuLine.IsCompleted -and $null -ne $gpuLine.Result) {
            $gpuWriter.WriteLine($gpuLine.Result)
            $gpuLine = $gpu.StandardOutput.ReadLineAsync()
        }
        $total = [double]$computer.TotalPhysicalMemory
        $used = $total - [double]$computer.AvailablePhysicalMemory
        $writer.WriteLine((Get-Date -Format "yyyy-MM-dd HH:mm:ss.fff") + "," + (Mb $used) + "," + (Mb $total) +
            (Sample $LlamaProcess) + (Sample $GameProcess))
        $wait = $IntervalMs - ($clock.ElapsedMilliseconds - $start)
        if ($wait -gt 0) { Start-Sleep -Milliseconds $wait }
    }
}
finally {
    $writer.Close()
    $gpuWriter.Close()
    if (-not $gpu.HasExited) { $gpu.Kill() }
}
