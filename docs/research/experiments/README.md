# Experiments

Development-time scripts and results behind `../literature-review.md`. They are not
part of the application. Run them from a scratch virtual environment. The Qwen
scripts read endpoint credentials from the developer's local pi configuration
(`~/.pi/agent/models.json`); no credential is stored here.

| File | What it does |
| --- | --- |
| `qwen_client.py` | Minimal client for the provided Qwen3-VL endpoint |
| `testset.py`, `run_qwen.py`, `qwen-zero-shot-results.json` | 38-image per-criterion test and its results |
| `probe_grounding_artifacts_numbers.py` | Box, anomaly-prompt, and numeric-estimate probes |
| `probe_vibe_descriptors.py`, `vibe-results.json` | Mood descriptor format and stability |
| `artimuse_test_benchmark_qwen3vl.py`, `artimuse-test-qwen3vl-results.jsonl` | Qwen3-VL on ArtiMuse-10K's test split |
| `probe_clip_antonym_prompts.py`, `cliptestset.py`, `clip-antonym-results.json` | CLIP phrase-pair test |
| `inspect_metadata.py`, `metadata-and-license-check.md` | Metadata parsing on real files; license check of perspective and manipulation models |
| `boxes/` | Subject-box comparisons: Qwen versus OWLv2, RF-DETR, BiRefNet, D-FINE, and the 150-image ECSSD benchmark |

The scripts and reports record what was run. They refer to the original scratch
directories and file locations, so adjust paths before rerunning.
