# Packages the game for Windows, to run without the editor.
# Usage: .\scripts\package-game.ps1 [-Output <folder>] [-Config Development] [-SkipCook]
#
# Close the editor first. The editor's Platforms > Package Project runs the same command.
#
# -SkipCook reuses the last cook. Enough after changing C++ or the files in Content/SpellData, as long
# as no asset changed and no class that an asset uses changed its properties.
#
# Development, not Shipping: spells are only debug drawing so far, and Shipping has none (CAVEATS C-17).
#
# The result is <Output>\Windows\AbilityLab.exe. It needs llama-server running next to it, see
# start-llama-server.ps1; no other part of this repository has to be there.
param(
    [string]$Output = (Join-Path (Split-Path $PSScriptRoot -Parent) "Packaged"),  # inside the repository, ignored by git
    [string]$Config = "Development",
    [string]$Engine = "C:\Program Files\Epic Games\UE_5.8",  # where the Epic Games Launcher installs UE 5.8 by default
    [switch]$SkipCook
)

$root = Split-Path $PSScriptRoot -Parent
$cook = if ($SkipCook) { "-skipcook" } else { "-cook" }
& "$Engine\Engine\Build\BatchFiles\RunUAT.bat" BuildCookRun `
    "-project=$root\AbilityLab\AbilityLab.uproject" `
    -noP4 -platform=Win64 "-clientconfig=$Config" `
    -build $cook -stage -pak -archive "-archivedirectory=$Output" `
    -unattended -utf8output
