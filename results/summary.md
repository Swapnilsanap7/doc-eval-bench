<!-- Generated programmatically by `bench report` (run_mode=offline-sim) -->
| Pipeline | Model | Line-Item F1 | Schema Valid | Math Pass | p95 Latency | Cost / 1k Docs |
|---|---|---:|---:|---:|---:|---:|
| `native_vlm` | `gemini-2.5-pro` | 100.0% | 100.0% | 92.5% | 5.02s | $7.73 |
| `docling_flash` | `gemini-2.5-flash` | 99.7% | 100.0% | 95.0% | 1.55s | $0.25 |
| `open_vlm` | `Qwen/Qwen2.5-VL-72B-Instruct` | 97.4% | 97.5% | 77.5% | 2.62s | $1.79 |
| `pymupdf_mini` | `gpt-4o-mini` | 69.5% | 92.5% | 67.5% | 1.09s | $0.17 |