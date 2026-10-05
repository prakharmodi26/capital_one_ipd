# Qwen3-VL-32B grounding vs OWLv2 for main-subject box (small experiment)

Setup: 16 images (il-std-ph-6..16,20,21,24,25,26), 896 px wide PNGs. Qwen3-VL-32B via Endeavour vLLM, temperature 0, prompt `Locate "the main subject" ...` on 0-1000 grid, first box taken, scaled to pixels. OWLv2 = google/owlv2-base-patch16-ensemble (Apache-2.0, 591 MB fp32 safetensors), transformers 5.18, torch 2.14, run on **CPU of an Apple M2 Max, 8 threads, fp32** (not MPS). Boxes mapped back with target_sizes = padded square max(w,h), then clipped to the image. Highest-score box per query, threshold 0.

Deviation from the brief: Qwen's returned `label` was literally "the main subject" on all 16 images (it echoes the query), so query style (b) "Qwen's label" is identical to (a). I therefore ran a separate Qwen call asking for a 1-4 word noun phrase (e.g. "man with headphones"), and used that as OWLv2 query (b) "noun". Overlays: Qwen red, OWLv2 noun-query blue (RGB 0,128,255), OWLv2 generic-query magenta. Files: overlays/*.png, qwen.json, owl.json, nouns.json, rows.json; scripts qrun.py, nrun.py, orun.py, ana.py.

## Results
| image | Qwen area | IoU Qwen vs OWL generic | IoU Qwen vs OWL noun | Qwen rerun IoU | Qwen s/call | OWL noun query | by-eye better |
|---|---|---|---|---|---|---|---|
| il-std-ph-6 | 0.25 | 0.88 | 0.16 | 1.0000 | 2.3 | man with headphones | Qwen ~ OWL-generic (both include laptop/table); noun = head only |
| il-std-ph-7 | 0.94 | 0.97 | 0.97 | 0.9989 | 1.9 | chef and assistant | tie (all full frame, two people) |
| il-std-ph-8 | 0.44 | 0.98 | 0.63 | 1.0000 | 2.7 | man in turtleneck | Qwen ~ generic; noun misses head |
| il-std-ph-9 | 0.49 | 0.96 | 0.59 | 1.0000 | 2.8 | smiling woman with braids | Qwen ~ generic (loose at left); noun cuts shoulders |
| il-std-ph-10 | 0.46 | 0.98 | 0.58 | 1.0000 | 2.6 | woman in green shirt | Qwen ~ generic; noun cuts head/lower body |
| il-std-ph-11 | 0.21 | 0.93 | 0.06 | 1.0000 | 3.1 | friends at dinner table | Qwen defensible (front woman, scene is a group); noun wrong |
| il-std-ph-12 | 0.60 | 0.98 | 0.10 | 1.0000 | 2.7 | man in beanie | Qwen ~ generic; noun = hat/glasses only |
| il-std-ph-13 | 1.00 | 0.90 | 0.02 | 1.0000 | 3.8 | office workstations | Qwen (whole frame; no subject); noun = tiny far desk |
| il-std-ph-14 | 0.64 | 0.98 | 0.07 | 1.0000 | 2.4 | man with beard | Qwen ~ generic; noun = beard only |
| il-std-ph-15 | 0.43 | 0.98 | 0.58 | 1.0000 | 2.4 | woman in blue blazer | Qwen ~ generic (loose right side); noun misses head |
| il-std-ph-16 | 0.31 | 0.31 | 0.10 | 1.0000 | 2.8 | rock formation in sea | Qwen (rock stack); generic = whole frame; noun = foreground cliff |
| il-std-ph-20 | 0.16 | 0.00 | 0.91 | 1.0000 | 2.4 | cocktail being poured | Qwen ~ noun (glass); generic = shaker reflection, wrong |
| il-std-ph-21 | 0.43 | 0.98 | 0.07 | 1.0000 | 2.7 | fighter in gloves | Qwen ~ generic (loose, includes blur); noun wrong |
| il-std-ph-24 | 0.34 | 0.00 | 0.93 | 1.0000 | 3.3 | father and daughter dancing | Qwen ~ noun; generic = seated woman, wrong |
| il-std-ph-25 | 0.18 | 0.79 | 0.17 | 1.0000 | 2.2 | woman at desk | Qwen; generic similar but low; noun = desk |
| il-std-ph-26 | 0.17 | 0.65 | 0.26 | 1.0000 | 2.2 | couple on swing | Qwen (tightest); generic slightly loose; noun = whole balcony |

Aggregates (measured):
- Mean IoU Qwen vs OWLv2 "the main subject": 0.77 (>=0.88 on 11/16; 0.00 on 20 and 24, 0.31 on 16, 0.65 on 26).
- Mean IoU Qwen vs OWLv2 noun query: 0.39 (>=0.9 on only 3/16: 7, 20, 24).
- Qwen repeatability at temperature 0 (two runs/image): 15/16 byte-identical boxes, all 16 IoU >= 0.9999. N=2 runs only, so this is weak evidence of determinism.
- Latency: Qwen mean 2.65 s/call (2.2-3.8 s; network + image upload, 3 concurrent calls, so includes queueing). OWLv2 mean 0.93 s per query on M2 Max CPU (0.88-1.03 s), after one warm-up; model load not counted. OWLv2 timing includes preprocessing and post-processing. Different hardware/conditions, not a controlled speed comparison.

## By-eye judgment
Caveat: this is my own visual judgment on 16 images (all 16 overlays viewed), with no ground-truth annotation and no second rater. "Main subject" is partly subjective (e.g. 7, 11, 13, 21).
- Qwen box was acceptable or best on all 16 by eye. Boxes are sometimes loose (9, 15, 21: include extra background; 6: includes laptop and table) but never wrong-object.
- OWLv2 with generic "the main subject": nearly identical to Qwen on 8 images (7,8,9,10,12,14,15,21; IoU 0.93-0.98 incl. 11's 0.93, within ~5 px, which surprised me; the code path is independent, so I take it as real agreement on single-person portraits). Fails on 16 (whole frame), 20 (picked a reflection on the shaker, IoU 0.0), 24 (picked the seated bystander instead of the dancing pair, IoU 0.0), and gives low-ish quality on 13 (nearly whole frame) and 25.
- OWLv2 with Qwen-derived noun phrase: good on 20 and 24 (tight, IoU 0.91/0.93 with Qwen), but on person images it tends to latch onto a part: head/hat/glasses (6, 12), beard (14), torso without head (8, 9, 10, 15), wrong region on 11, 13, 21, 25, 26. Top scores were not a reliable signal (e.g. 24 noun score 0.13 yet correct; 13 score 0.48 yet wrong).
- OWLv2 scores for generic query were low (0.03-0.26), so a confidence threshold would not cleanly separate its good and bad cases (observation on 16 images).

## Where each fails
- Qwen: loose margins on some portraits; whole-frame answer when there is no subject (13) or multiple people (7); picks one person in group (11). Single sample per image, so I cannot say how it behaves on other prompts or images.
- OWLv2: abstract queries ("main subject") are out-of-distribution for it; noun queries return the best-scoring part-level box (face, beard, hat) rather than the whole subject; it cannot itself decide what the main subject is, so it depends on a VLM-supplied noun anyway.

## Practical points
- Extra weights: OWLv2 base is 591 MB (fp32); needs torch + transformers in the worker (already needed? guess: transformers/torch likely not otherwise in the stack). Qwen needs no extra weights, already called for analysis; one extra short call (could be merged into the existing analysis prompt; guess).
- Latency: ~1 s/query CPU for OWLv2 here (measured); Qwen ~2.7 s as a separate call (measured), but adds ~0 if the box is requested in the same call as other fields (guess, not measured).
- Determinism: Qwen boxes repeated exactly at temp 0 in 15/16 (n=2). OWLv2 is a deterministic forward pass (guess from architecture; I did not rerun it).
- License: OWLv2 checkpoint Apache-2.0 (per the model card); Qwen3-VL is served by the provided endpoint.
- Subject choice: only the VLM knows which subject is "main"; OWLv2 needs that decision made upstream.

## Recommendation
Use Qwen boxes as the primary source (they were the best or tied-best box on all 16 by eye, repeatable, no new weights). Do not use OWLv2 with a generic "main subject" query (fails on 16, 20, 24). Optional: use OWLv2 with a Qwen-supplied noun only as a cross-check or tightener; low Qwen-vs-OWL IoU would flag an image for review, but note that on my set disagreement was usually OWLv2 being wrong (part-level boxes), so the check would be noisy; I would defer it unless Qwen boxes are shown to be too loose for sharpness measurement. Evidence base is 16 images, one rater, no ground truth; a small hand-labelled set (e.g. 30-50 images) would be needed to make this firm.
