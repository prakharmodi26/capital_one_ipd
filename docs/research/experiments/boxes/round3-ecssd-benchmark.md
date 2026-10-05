# Round 3: quantitative main-subject box test on ECSSD (150 images)

## Setup and caveats (read first)
- Dataset: ECSSD (Shi, Yan, Xu, Jia; CUHK), 1000 images, downloaded from the official page (cse.cuhk.edu.hk/leojia/projects/hsaliency/dataset.html). **License: the dataset page states none** (images were "acquired from the internet"; no license file in the zips). I could not verify any license, so treat as research/local-evaluation only; not redistributed, stored only in `data/` here. It is not on Hugging Face (search found no ECSSD; DUTS mirrors exist, e.g. nobg/DUTS is cc-by-nc-4.0, not used).
- Sample: 150 images, `random.Random(0).shuffle` of sorted filenames, first 150 (`prep.py`, `gt.json`). Images are small (mean ~115k px, typically 500x~333).
- Ground truth = bounding box of union of mask pixels > 127. Median GT mask covers 20% of the image (median GT box 38%). Buckets by mask area: <10% = 26 images, 10-40% = 106, >40% = 18. The >40% and <10% buckets are small; treat their numbers as noisy.
- **Proxy warning:** salient object != photographer-intended subject. ECSSD annotators marked the most salient object(s) in each image; a union box around multiple salient items is the target. This favours methods that output "everything salient" boxes (BiRefNet is trained to do exactly that) and penalises a model that picks one reasonable subject among several. Brand photos with people/products may behave differently. No confidence intervals beyond the one paired bootstrap below.
- All methods: ONE box per image, clipped to image. "No box" counts as IoU 0 in the mean/median/success columns (the "returned only" column excludes them).
- Hardware: Apple M2 Max (MPS fp32 unless stated; OWLv2 on CPU 8 threads). Seconds = mean per image after one warm-up call (BiRefNet and RF-DETR exclude first image); Qwen = remote vLLM request latency with 3 concurrent calls, not comparable to local timings. Methods using Qwen's noun need an extra Qwen call (not counted in their time).
- Qwen label: returned the literal string "the main subject" on 150/150 images (it echoes the query), so for "Qwen noun" methods (2b, 3b, 4) I used a second Qwen call (`Name the main subject ... 1-4 word noun phrase`), as in round 1. 0 parse errors, 0 multi-box responses.
- Florence-2: `microsoft/Florence-2-large` (MIT) remote code failed under transformers 5.18 (`Florence2LanguageConfig ... forced_bos_token_id`). It ran in a separate venv `venv3` (python 3.11, transformers 4.49.0, torch 2.14.1, `attn_implementation="eager"`, num_beams=3, first returned box; the model gives no scores). 
- Grounding DINO: `IDEA-Research/grounding-dino-base`, thresholds 0.3/0.25, fallback 0.0/0.0 if empty, top-score box.
- RF-DETR Medium (rfdetr 1.11.1, COCO), run with threshold 0.05 and filtered afterwards. 6a = highest-confidence detection of any class (even <0.3); 6b = largest-area box with score >= 0.3 (16% of images have none, because the subject is not a COCO class).
- **BiRefNet overlap:** the general-use BiRefNet weights list training sets DIS5K-TR, DIS-TEs, DUTS-TR_TE, HRSOD-TR_TE, UHRSD-TR_TE, HRS10K, P3M-10k, humans (BiRefNet README). ECSSD is not listed, so no direct overlap that I could find, but DUTS/HRSOD are the same task and similar distribution, so BiRefNet numbers are likely optimistic (guess on size of effect). Also BiRefNet is trained to produce exactly this label type, so it has home-field advantage on this proxy.
- Licenses: BiRefNet MIT (HF metadata), Florence-2 MIT (HF metadata), Grounding DINO Apache-2.0 / OWLv2 Apache-2.0 / RF-DETR Apache-2.0 (as given in the brief and round 2; not re-verified this round).

## Results (all 150 images)
| method | mean IoU | median | IoU>=0.5 | IoU>=0.75 | no box | mean IoU (returned only) | s/img | where |
|---|---|---|---|---|---|---|---|---|
| 1 Qwen3-VL-32B | 0.849 | 0.927 | 0.91 | 0.83 | 0.00 | 0.849 | 1.220 | remote vLLM GPU (latency, 3 concurrent) |
| 2a Florence-2-L "the main subject" | 0.780 | 0.931 | 0.81 | 0.72 | 0.00 | 0.780 | 0.423 | MPS fp32 |
| 2b Florence-2-L Qwen noun | 0.876 | 0.954 | 0.94 | 0.85 | 0.00 | 0.876 | 0.447 | MPS fp32 |
| 3a GroundingDINO-base "main subject." | 0.874 | 0.949 | 0.93 | 0.84 | 0.00 | 0.874 | 0.371 | MPS fp32 |
| 3b GroundingDINO-base Qwen noun | 0.867 | 0.947 | 0.91 | 0.83 | 0.00 | 0.867 | 0.373 | MPS fp32 |
| 4 OWLv2 Qwen noun | 0.671 | 0.871 | 0.70 | 0.57 | 0.00 | 0.671 | 0.915 | CPU 8thr fp32 |
| 5 BiRefNet all mask>0.5 | 0.926 | 0.984 | 0.97 | 0.91 | 0.00 | 0.926 | 0.551 | MPS fp32 |
| 5 BiRefNet largest CC | 0.908 | 0.982 | 0.94 | 0.86 | 0.00 | 0.908 | 0.551 | MPS fp32 |
| 5 BiRefNet_lite all mask>0.5 | 0.895 | 0.978 | 0.93 | 0.85 | 0.00 | 0.895 | 0.200 | MPS fp32 |
| 5 BiRefNet_lite largest CC | 0.888 | 0.977 | 0.92 | 0.85 | 0.00 | 0.888 | 0.200 | MPS fp32 |
| 6a RF-DETR-M top-score (any, >=0.05) | 0.689 | 0.945 | 0.72 | 0.61 | 0.00 | 0.689 | 0.037 | MPS |
| 6b RF-DETR-M largest (score>=0.3) | 0.673 | 0.930 | 0.72 | 0.59 | 0.16 | 0.802 | 0.037 | MPS |
| 7a whole image | 0.409 | 0.380 | 0.31 | 0.08 | 0.00 | 0.409 | 0.000 | - |
| 7b centered 50% area | 0.522 | 0.536 | 0.61 | 0.09 | 0.00 | 0.522 | 0.000 | - |

## By GT object size
Bucket sizes: {'<10%': 26, '10-40%': 106, '>40%': 18}

Mean IoU (no box = 0) / success@0.5 by GT mask-area bucket

| method | <10% | 10-40% | >40% |
|---|---|---|---|
| 1 Qwen3-VL-32B | 0.829 / 0.92 | 0.842 / 0.91 | 0.922 / 0.94 |
| 2a Florence-2-L "the main subject" | 0.565 / 0.58 | 0.813 / 0.85 | 0.893 / 0.94 |
| 2b Florence-2-L Qwen noun | 0.847 / 0.92 | 0.879 / 0.94 | 0.905 / 0.94 |
| 3a GroundingDINO-base "main subject." | 0.895 / 0.96 | 0.860 / 0.92 | 0.925 / 0.94 |
| 3b GroundingDINO-base Qwen noun | 0.864 / 0.92 | 0.862 / 0.91 | 0.899 / 0.94 |
| 4 OWLv2 Qwen noun | 0.637 / 0.65 | 0.685 / 0.71 | 0.642 / 0.72 |
| 5 BiRefNet all mask>0.5 | 0.873 / 0.88 | 0.930 / 0.98 | 0.982 / 1.00 |
| 5 BiRefNet largest CC | 0.879 / 0.92 | 0.906 / 0.93 | 0.965 / 1.00 |
| 5 BiRefNet_lite all mask>0.5 | 0.809 / 0.85 | 0.901 / 0.93 | 0.981 / 1.00 |
| 5 BiRefNet_lite largest CC | 0.850 / 0.92 | 0.884 / 0.91 | 0.968 / 1.00 |
| 6a RF-DETR-M top-score (any, >=0.05) | 0.744 / 0.77 | 0.669 / 0.71 | 0.733 / 0.72 |
| 6b RF-DETR-M largest (score>=0.3) | 0.687 / 0.73 | 0.658 / 0.71 | 0.746 / 0.78 |
| 7a whole image | 0.144 / 0.00 | 0.420 / 0.27 | 0.726 / 0.94 |
| 7b centered 50% area | 0.252 / 0.04 | 0.571 / 0.69 | 0.624 / 1.00 |

Best per bucket (by mean IoU), excluding trivial baselines: <10%: 3a GroundingDINO-base "main subject." (0.895), 5 BiRefNet largest CC (0.879), 5 BiRefNet all mask>0.5 (0.873); 10-40%: 5 BiRefNet all mask>0.5 (0.930), 5 BiRefNet largest CC (0.906), 5 BiRefNet_lite all mask>0.5 (0.901); >40%: 5 BiRefNet all mask>0.5 (0.982), 5 BiRefNet_lite all mask>0.5 (0.981), 5 BiRefNet_lite largest CC (0.968)

Agreement Qwen vs each method (box-vs-box IoU; agree = IoU>=0.5, only where both returned a box)

| method | agree rate | mean box-box IoU | Qwen wrong (IoU<0.5 vs GT) but method right (>=0.5) | method wrong, Qwen right |
|---|---|---|---|---|
| 2a Florence-2-L "the main subject" | 0.81 | 0.790 | 6 | 21 |
| 2b Florence-2-L Qwen noun | 0.94 | 0.885 | 6 | 2 |
| 3a GroundingDINO-base "main subject." | 0.96 | 0.901 | 4 | 1 |
| 3b GroundingDINO-base Qwen noun | 0.93 | 0.877 | 4 | 4 |
| 4 OWLv2 Qwen noun | 0.68 | 0.664 | 7 | 39 |
| 5 BiRefNet all mask>0.5 | 0.90 | 0.830 | 13 | 5 |
| 5 BiRefNet largest CC | 0.93 | 0.848 | 9 | 5 |
| 5 BiRefNet_lite all mask>0.5 | 0.87 | 0.812 | 11 | 9 |
| 5 BiRefNet_lite largest CC | 0.89 | 0.820 | 9 | 8 |
| 6a RF-DETR-M top-score (any, >=0.05) | 0.72 | 0.687 | 3 | 32 |
| 6b RF-DETR-M largest (score>=0.3) | 0.88 | 0.830 | 3 | 32 |

Best non-BiRefNet specialist by mean IoU: 2b Florence-2-L Qwen noun
Best BiRefNet variant: 5 BiRefNet all mask>0.5
Cross-check with 2b Florence-2-L Qwen noun: agree on 141/150; Qwen mean IoU on agreed 0.881 vs on disagreed 0.345; 2b Florence-2-L Qwen noun on agreed 0.891, on disagreed 0.652; Qwen on disagreed: 0.345; oracle(max of the two per image) mean IoU 0.897
Cross-check with 5 BiRefNet all mask>0.5: agree on 135/150; Qwen mean IoU on agreed 0.886 vs on disagreed 0.521; 5 BiRefNet all mask>0.5 on agreed 0.947, on disagreed 0.739; Qwen on disagreed: 0.521; oracle(max of the two per image) mean IoU 0.958

Qwen label == 'the main subject' echo: 150/150; Qwen multi-box responses: 0; Qwen errors: 0
Median GT box covers fraction of image area: 0.38; mask cover median 0.20

8 worst Qwen: 0303 (IoU 0.00, mask 0.18, noun 'shopfront for rent', RF-DETR-largest 0.00, BiRefNet 0.95), 0816 (IoU 0.03, mask 0.26, noun 'camera display shelf', RF-DETR-largest 0.00, BiRefNet 0.97), 0720 (IoU 0.27, mask 0.20, noun 'monarch butterflies', RF-DETR-largest 0.00, BiRefNet 0.53), 0785 (IoU 0.28, mask 0.30, noun 'personal care items', RF-DETR-largest 0.34, BiRefNet 0.52), 0270 (IoU 0.30, mask 0.06, noun 'bee on purple flower', RF-DETR-largest 0.45, BiRefNet 0.98), 0153 (IoU 0.30, mask 0.05, noun 'yellow flower on rock', RF-DETR-largest 0.66, BiRefNet 0.98), 0539 (IoU 0.40, mask 0.14, noun 'boy playing soccer', RF-DETR-largest 0.41, BiRefNet 1.00), 0466 (IoU 0.41, mask 0.42, noun 'three children walking', RF-DETR-largest 0.40, BiRefNet 1.00)
Paired bootstrap (5000 resamples, per-image IoU difference vs Qwen, mean [95% CI]): GroundingDINO "main subject." +0.024 [0.004, 0.046]; Florence-2 Qwen-noun +0.027 [0.005, 0.050]; BiRefNet all-mask +0.077 [0.041, 0.113]. So BiRefNet is clearly better than Qwen on this proxy; GDINO and Florence-2 are only slightly better (CI barely excludes 0).

## Worst 8 Qwen failures (overlays/worst_*.png, montage `overlays/montage.png`; green = GT, red = Qwen; all 8 viewed)
Order in montage, top row then bottom row: 0153, 0270, 0303, 0466 / 0539, 0720, 0785, 0816.
- 0153 (IoU 0.30): Qwen boxed only the yellow flower head; GT includes the stem and leaves (whole plant). Under-extent of a part vs whole.
- 0270 (0.30): Qwen boxed the whole pink flower; GT is the bee only. Wrong level of granularity (reasonable alternative reading).
- 0303 (0.00): Qwen picked a small person's face at the bottom-right corner; GT is the large "TO LET" shop banner. Genuine miss (chose a person over a salient sign; the sign is arguably the subject).
- 0466 (0.41): three children walking; Qwen boxed only the middle child, GT all three. Multi-subject group, Qwen picked one.
- 0539 (0.40): two soccer players; Qwen picked the one kicking the ball, GT both. Same pattern.
- 0720 (0.27): two monarch butterflies; Qwen boxed one (and its box is shifted left); GT covers both. Same pattern plus loose placement.
- 0785 (0.28): litter scene (comb, bottle, glove, rock); Qwen boxed just the bottle; GT a cluster. Ambiguous scene with no single subject.
- 0816 (0.03): shelf with Japanese price signs and boxed products; Qwen boxed the lower products; GT is the upper sign area. Genuine disagreement on what is the subject in a cluttered scene.
Summary: 4/8 are "several co-salient objects, Qwen picked one", 2/8 granularity (part vs whole, whole vs part), 2/8 genuine mislocalisation in clutter. Most are defensible readings of "the main subject" rather than model errors, which is exactly what the proxy cannot separate. BiRefNet gets 6 of these 8 at IoU >= 0.95 only because it is trained to union co-salient objects.

## Which method wins where (measured, mean IoU)
- Overall: BiRefNet all-mask 0.926 > BiRefNet largest-CC 0.908 > BiRefNet_lite 0.895 > Florence-2 (Qwen noun) 0.876 ~ GroundingDINO "main subject." 0.874 > GDINO (Qwen noun) 0.867 > Qwen 0.849.
- <10% (n=26): GroundingDINO "main subject." 0.895 > BiRefNet largest-CC 0.879 > BiRefNet all 0.873 ~ Florence (noun) 0.847 ~ Qwen 0.829. Differences among the top 5 are small relative to n=26.
- 10-40% (n=106): BiRefNet all 0.930, then BiRefNet largest 0.906; Florence (noun) 0.879, GDINO 0.860, Qwen 0.842.
- >40% (n=18): BiRefNet all 0.982; GDINO 0.925 ~ Qwen 0.922 ~ Florence 0.905. The whole-image baseline gets 0.726 here, so large subjects are easy for everything.
- Florence-2 with the generic phrase "the main subject" collapses on small objects (0.565, <10%): it needs a real noun. OWLv2 (0.67) and RF-DETR (0.67-0.69) are poor: Likely causes (guesses, not inspected): RF-DETR only knows COCO classes (it returned no >=0.3 box on 16% of images) and OWLv2 with a noun query tends to box a part of the subject.

## Qwen vs specialists
- Best non-BiRefNet specialist by mean IoU: Florence-2 with Qwen noun (0.876). Qwen vs it: agree (box IoU >= 0.5) on 141/150 (94%), mean box-box IoU 0.885. Qwen vs GDINO "main subject." (the only fully independent-of-Qwen strong one): agree 96%, mean box-box IoU 0.901.
- Qwen vs BiRefNet all-mask: agree 90%, mean box-box IoU 0.830; BiRefNet right while Qwen wrong in 13 images, opposite in 5.
- Cross-check (agreement as a flag): where Qwen and Florence disagree (9 images) Qwen's mean IoU is 0.345 (vs 0.881 on agreed); where Qwen and BiRefNet disagree (15 images) Qwen's mean IoU is 0.521 (vs 0.886 on agreed). So disagreement is a usable "send to review/fallback" signal. Oracle best-of-two per image: Qwen+Florence 0.897, Qwen+BiRefNet 0.958 (upper bound, not achievable without ground truth).

## Recommendation (judgement based on the above; guesses marked)
- Qwen-only is already decent (mean IoU 0.85, 91% at >=0.5, 83% at >=0.75) and has zero extra infrastructure, but every specialist that can ground a phrase equals or slightly beats it, and BiRefNet beats it by ~0.08 IoU (CI 0.04-0.11) on this proxy.
- A specialist-only service is viable: BiRefNet (MIT) takes 0.55 s/image (0.2 s lite) on an M2 Max GPU and would be faster on a server GPU (guess). It was the best here, but with caveats above (training overlap, home-field label type, and it returns "everything salient", so it cannot be steered toward a specific product/person with a prompt). Grounding DINO "main subject." (0.37 s on MPS, Apache) is a cheaper-to-integrate, promptable alternative that was statistically only slightly better than Qwen.
- Recommended: **specialist with Qwen cross-check.** Run BiRefNet (or Grounding DINO) as the primary box service, call Qwen for the same image, and accept when IoU >= 0.5 (90-96% of cases here); route disagreements to the lower-confidence/human review path or take the specialist box. The agreement signal separated good from bad Qwen boxes strongly in this test. Qwen is anyway needed for the rest of the pipeline's judgements, so the incremental cost is a GPU service for one model. If infrastructure must be avoided, Qwen-only is acceptable for the MVP provided disagreements are not auto-decided (guess: the cost of occasional wrong boxes depends on how the box is used downstream, which this test does not measure).
- Caveat on transfer: ECSSD is mostly single-object, clean images; brand photos with several people/products and intentional composition may differ. Next step would be to hand-label ~100 of your own images with the intended subject and repeat (not done).

## Not tested
SAM 3 (license unclear), SAM/SAM 2 (Apache but need prompts, not run), YOLO family (GPL/AGPL), D-FINE (run in round 2 only), Florence-2 with other tasks (`<OD>`, `<REGION_PROPOSAL>`), other BiRefNet variants (HR, dynamic), U2-Net/IS-Net, DUTS/HKU-IS datasets, Qwen with other prompts or `max-area union` of multiple boxes, and Qwen quantisation/smaller models.

## Files
Scripts: prep.py, qrun.py, bi3.py, rf3.py, gd3.py, owl3.py, fl3.py, ana.py. Raw: gt.json, qwen.json, bi_*.json, rf.json, gd.json, owl.json, fl.json, ious.json, tables.md. Overlays: overlays/. Dataset in data/ (not for redistribution).
