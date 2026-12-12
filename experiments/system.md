# The test system

*The machine all counted runs ran on (E1–E3 on 11.12.2026, E5 on 12.12.2026), for the method chapter. Recorded from the E5 run's `hardware.txt` (taken at its start, 12.12. 00:13), the GPU logs of both nights, and a check of the settings on 12.12. before the borrowed graphics card went back. Settings are as found, none changed for the study.*

## Hardware

| | |
|---|---|
| GPU | NVIDIA GeForce RTX 3060, 12 GB (12,288 MiB), Ampere, MSI board (subsystem 0x39031462), VBIOS 94.06.2f.00.9f. **Borrowed for the runs**; the development machine's own card is a GTX 1060 6 GB |
| GPU power limit | **144.5 W, set below the card's default of 170 W** (range 100–180 W). Not from a saved MSI Afterburner startup profile; the source is unknown (as the card came). Active in every heavy condition: E5 drew 142–144 W uncapped and at cap 60 while building, the E1–E3 night a median of 142 W, at most 146 W. So all runs had the same limit and are comparable with each other; absolute speeds would be somewhat higher at 170 W. Clock about 1,960 MHz throughout, at most 58 °C in E5 (no thermal throttling) |
| PCIe | x16, generation 3 (the board's limit; the card supports 4). Resizable BAR off (BAR1 256 MiB) |
| CPU | AMD Ryzen 5 3600, 6 cores / 12 threads |
| RAM | 16 GB, 2 × 8 GB DDR4-3200 CL16 |
| Mainboard | ASRock B450M-HDV R4.0, BIOS P10.10 |
| Storage | models on a hard disk (only affects loading time, not measured) |
| Displays | ViewSonic VX2458, 1920×1080 at 144 Hz (the game's screen). A second screen, TERRA 2445W, 1920×1080 at 60 Hz, is connected to the same card but was switched off during E5 (Artem, 12.12.) |

## Software and settings

| | |
|---|---|
| OS | Windows 11 Pro 25H2, build 26200.9974, locale de-DE |
| GPU driver | NVIDIA 621.01 (Windows 32.0.16.2101, 19.10.2026), WDDM 3.2, CUDA 13.5 |
| Hardware-accelerated GPU scheduling | **on** (dxdiag: `Enabled:True`). Relevant: it decides how the game and llama-server share the GPU (E5) |
| CUDA system-memory fallback | driver default (NVIDIA Control Panel, as found, O10) |
| Windows power plan | High performance |
| Windows Game Mode | off (`AutoGameModeEnabled = 0`) |
| Running in the background | NVIDIA App with its overlay, MSI Afterburner and RivaTuner Statistics Server (no saved frame limit, no profile for the game; the uncapped game was limited by the GPU: 96 % load, frame times 12.8–14.8 ms, not a flat limit), Parsec (`parsecd`, started with Windows; nobody connected, its virtual display inactive). Claude Desktop closed (decision of 12.11.; confirmed for E5 by Artem, 12.12.) |
| llama.cpp | llama-server build 11669 (commit 620d2225c), the CUDA 13 build for Windows; `--n-gpu-layers 99 --parallel 1 --jinja --load-mode none --ctx-size 8192 --reasoning off` (`experiments/matrix.json`) |
| Models (E5) | gemma-3-4b-it Q4_K_M, Qwen3.5-9B Q4_K_M, gemma-4-12b-it QAT q4_0; their SHA-256 are in every E1–E3 record (`model_sha256`) |
| Game | AbilityLab, Unreal Engine 5.8, packaged Development build (Shipping has no debug drawing, CAVEATS C-17), borderless 1920×1080, VSync off, frame cap from the command line (O8) |
| Python | 3.11.9 (harness) |

## Memory on the card (E5)

Peak dedicated memory: llama-server 7.5 GB (Gemma 4 12B) + game 3.2 GB of 12 GB. llama-server also holds a fixed amount of shared GPU memory from load to exit (636 / 668 / 908 MB), the same without the game, so none of the models spilled (T5 met by its aim, O22).
