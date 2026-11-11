# Qwen3.5-9B, and what thinking does

*11.11.2026. A fifth model, and the first runs with thinking on. **Development data, not a measurement.** Same design as the v0.3.1 check run (`docs/dsl-v0.3.1-draft.md`): constrained, 3 seeds, the dev set (12) and the 23 depth-2 and Elden Ring spells, through `harness.run`. Logs: `runs/20261111-171807-*`, `-171945-*` (thinking off), `-172353-*-thinking`, `-173042-*-thinking` (thinking on).*

## The model

`Qwen3.5-9B-Q4_K_M.gguf` from [unsloth/Qwen3.5-9B-GGUF](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF), revision `3885219b`, SHA-256 `03b74727…b7e8`, 5.68 GB. Qwen publishes no GGUF of its own for it. About 6.4 GB of VRAM with the model loaded, against 7.5 GB for Gemma 4 12B. It runs on llama.cpp b11669 without changes. Thinking is off by default for the small Qwen3.5 models, and with `--reasoning off` it stayed off: 0 characters of thinking in 105 calls.

## Results

105 programs per column; the four other models are this morning's v0.3.1 run.

| | Gemma 3 4B | Nemotron 3 Nano 4B | Gemma 4 E4B | Gemma 4 12B | Qwen3.5-9B | Qwen3.5-9B, thinking |
|---|---|---|---|---|---|---|
| Valid | 104 | 104 | 105 | 105 | 104 | **96** |
| Cut off at the token limit | 0 | 0 | 0 | 0 | 0 | **8** |
| Triggers with their own filter | 14 of 30 | 14 of 28 | 19 of 35 | 19 of 30 | **31 of 48** | 19 of 35 |
| `dev_daggers` built as intended | 0 of 3 | 0 of 3 | 3 of 3 | 3 of 3 | 3 of 3 | 2 of 3 |
| Median s | 1.8 | 1.8 | 2.0 | 4.0 | 2.8 | **12.5** |
| Longest s | 3.6 | 5.9 | 5.1 | 9.9 | 19.2 | **84.0** |
| Mean characters of thinking | 0 | 0 | 0 | 0 | 0 | 3136 |

**Qwen3.5-9B without thinking** is among the best here: valid as often as the others, the most triggers that say what they react to, and the orbiting daggers as intended, at 2.8 s median. That's faster than Gemma 4 12B, with less VRAM. Repeatability (identity without presentation): 36 % on the dev set, 33 % on the depth-2 set, about the same as the others.

**With thinking, it got worse and much slower:**
- **8 of the 69 depth-2 and Elden Ring spells never got an answer.** The model was still thinking when the 4096-token limit ended the call, after about 13,000–15,000 characters of going back and forth ("Wait, `kind` in motion. `return`. Yes. Wait…"). On the simpler dev set, all 36 finished.
- **Median 12.5 s per spell, up to 84 s,** at about 49 tokens per second without the game running. Next to the game, at 5–10 tokens per second (CAVEATS C-32), that would be one to several minutes per spell.
- **No visible gain** in the counts above. Whether the spells are closer to the descriptions isn't measured: that needs the reference programs.

## How thinking works with the grammar

The first try failed completely: with thinking on, the chat template opens a `<think>` block before the answer, and our grammar applies from the first token. The model wrote the spell inside its thinking, and the answer stayed empty (3 of 3, L0). Two other ways didn't fit:
- **llama.cpp's own grammar from the schema** handles thinking, but it puts required keys first and allows whitespace, so it would undo v0.3.1's key order (item 2) and the compact output.
- **A lazy grammar** that starts at `</think>` made the model close its thinking at once (`<think></think>`), so it didn't think at all.

What works: the grammar first allows free text up to `</think>`, then the spell exactly as before (`grammar_gen.with_thinking`). The model thinks normally, llama.cpp separates the thinking from the answer, and the answer is under the same grammar as without thinking. **The closing tag is the model's:** `</think>` for Qwen, Nemotron and DeepSeek-style templates (`--thinking-end`). Gemma 4 uses a different format and hasn't been tried.

## What this means

- **For FF3:** Qwen3.5-9B is a good candidate. Gemma 4 12B and Qwen3.5-9B are close in size and differ in family, so they complement each other.
- **Thinking is a factor of its own, if it goes in at all.** The study design holds prompting fixed with no chain of thought (spec §2). With thinking, the token limit and time become the limiting factor: 8 of 69 cut-offs at 4096 tokens, and the context of 8192 leaves no room to raise the limit much. For the game, thinking as it behaves here is too slow.
- **Not tried:** thinking on other models, a budget for thinking (`--reasoning-budget`), free decoding with thinking beyond the 3 probe calls.
