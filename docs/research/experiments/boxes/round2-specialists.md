# Round 2: specialist models vs saved Qwen3-VL-32B boxes (16 images)

CAVEAT: 16 images, one rater (me), no ground truth, "main subject" is partly subjective. IoU is measured against the saved Qwen box, which is itself not ground truth; high IoU means agreement, not correctness.

Env: new venv `../venv2` (py3.14, torch 2.14.1, transformers 5.18, rfdetr 1.11.1; extra: opencv-headless, timm, einops, kornia). Apple M2 Max. Scripts: rf.py, bi.py, df.py, ana2.py. Raw: rf.json, bi_*.json, df_*.json, rows2.json, mask_*.png. Overlays (Qwen red, RF-DETR green = person union, BiRefNet blue = all-foreground box, D-FINE yellow = person union): overlays/*.png. All 16 viewed.

## Models, license, size, speed (measured)
| model | license (verified) | weights on disk | s/image |
|---|---|---|---|
| RF-DETR Medium (rfdetr 1.11.1, 576 px, COCO) | package Apache-2.0 (PyPI metadata, GitHub API); README states Apache for Nano-Large/Medium tier, PML only for XL/2XL (`rfdetr_plus`). I did not see a per-checkpoint license file. | 405 MB (.pth, from roboflow CDN, md5 verified) | MPS 0.038 mean; CPU ~0.09 (4 imgs); first call 3 s |
| BiRefNet (standard, 1024 px) | HF card + GitHub API: MIT | 444 MB safetensors | MPS 0.54; CPU 6.8 (8 threads); needed `.float()` (weights stored fp16) |
| BiRefNet_lite (1024 px) | HF card: MIT | 178 MB | MPS 0.19 (CPU not run) |
| D-FINE medium COCO (ustc-community/dfine-medium-coco) | HF card: Apache-2.0 (original GitHub repo also Apache-2.0) | 79 MB | CPU 0.33; MPS 0.03 (async-timing uncertainty, treat as unverified) |
Timings exclude load (RF-DETR first download+load was ~5 min, network). Model-load: BiRefNet 1.7 s warm cache.
All four ran on Apple silicon without trouble (BiRefNet needed the fp32 cast; BiRefNet uses `trust_remote_code`, i.e. executes code downloaded from the HF repo; pin a revision if adopted).

## Per-image (IoU vs Qwen). RF-DETR/D-FINE use person boxes with score>=0.5; u=union, l=largest, c=most central. BiRefNet at mask>0.5: all = box of all fg pixels, lg = largest connected component.
| image | Qwen area | RF u/l/c | DF u/l/c | BiRefNet all/lg | Lite all | BiRefNet mask cov | persons RF/DF |
|---|---|---|---|---|---|---|---|
| 6 | .25 | .95/.95/.95 | .98/.98/.98 | .80/.80 | .96 | .19 | 1/1 |
| 7 | .94 | .98/.98/.98 | .98/.64/.64 | .98/.98 | .98 | .76 | 2/2 |
| 8 | .44 | .99 | .99 | .99/.99 | .99 | .28 | 1/1 |
| 9 | .49 | .98 | .98 | .99/.99 | .99 | .33 | 1/1 |
| 10 | .46 | .98 | .94 | .85/.85 | .98 | .30 | 1/1 |
| 11 | .21 | .26/.94/.00 | .26/.86/.00 | .26/.75 | .26 | .36 | 6/7 |
| 12 | .60 | .99 | .99 | 1.00/1.00 | 1.00 | .37 | 1/1 |
| 13 | 1.00 | none (no person) | none | .01/.01 | .38 | .004 | 0/0 |
| 14 | .64 | .98 | .99 | .99/.99 | .99 | .41 | 1/1 |
| 15 | .43 | .98 | .98 | .99/.99 | .99 | .22 | 1/1 |
| 16 | .31 | none (nothing >=0.3) | none (bird 0.31, IoU 0) | .66/.70 | .70 | .17 | 0/0 |
| 20 | .16 | no person; "wine glass" 0.50 has IoU .93 | wine glass .76, IoU .92 | .24/.24 | .27 | .15 | 0/0 |
| 21 | .43 | .98 | .96 | .33/.33 | .40 | .09 | 1/1 |
| 24 | .34 | .61/.99/.99 | .61/.98/.98 | .60/.97 | .60 | .17 | 3/3 |
| 25 | .18 | .95 | .95 | .60/.94 | .88 | .08 | 1/1 |
| 26 | .17 | .66/.50/.88 | .65/.50/.89 | .28/.28 | .28 | .15 | 2/2 |

Means (images where defined): RF-DETR vs Qwen: union .87 (n=13), largest .94, central .90. D-FINE: union .87, largest .90. BiRefNet all-fg .66 (n=16), largest component .74; Lite all-fg .73. Persons present on 13/16 for COCO detectors; the 3 without (13, 16, 20) have no person box at all.

## By-eye, per image (my judgment; which box best matches the intended subject)
- 6, 8, 9, 12, 14, 15: Qwen, RF-DETR, D-FINE all tight and equivalent. BiRefNet equal on 8, 9, 12, 14, 15; on 6 it includes the laptop/table (looser). 
- 7 (two people, whole frame): all methods say ~whole frame; tie.
- 10: Qwen/RF-DETR tight; D-FINE slightly wide right; BiRefNet too wide on left (non-subject background; mask appears to include chair/background; I did not inspect the mask itself). Lite was fine here.
- 11 (group at table): RF/DF union = whole frame (wrong for a "main subject"); RF/DF *largest* person = front woman = Qwen (IoU .94); BiRefNet = all people (wide) / largest component left group. "Main subject" is ambiguous here.
- 13 (office, no subject): COCO detectors return only objects (keyboard, chair, tv); BiRefNet standard finds only a tiny lamp (cov 0.4%), Lite gives the foreground desk strip. Qwen's whole-frame is the most honest. All specialists give nothing useful.
- 16 (landscape, rock stack): no COCO class (D-FINE spurious "bird"). BiRefNet roughly includes the rock stack plus foreground cliff; Qwen tighter on the stack. Qwen best, BiRefNet OK.
- 20 (cocktail): RF/DF "wine glass" box matches Qwen (glass only, IoU .92-.93, partly luck of COCO class). BiRefNet includes the pour, shaker and strawberry bowl, much looser. Qwen/D-FINE best.
- 21 (fighter, out-of-focus body, sharp fist): Qwen/RF/DF = person box; BiRefNet = the sharp fist only (IoU .33). Which is "intended" is arguable; for a framing/sharpness check BiRefNet's answer is arguably the in-focus region, a person box is the person. Noted, not resolved.
- 24 (father+daughter dancing, bystander on couch): RF/DF largest/central person box matches Qwen (.99, father spans the pair); union wrongly includes the seated woman. BiRefNet all also includes her; its largest component = the pair (.97).
- 25 (woman at desk): RF/DF person tight (.95); BiRefNet includes clutter below, too loose; Lite better (.88).
- 26 (couple on swing): Qwen tightest. RF/DF union is looser (includes the rope arm, IoU .65), largest = one person only (.50), BiRefNet takes the whole open view/ropes (.28), wrong.

## Failures by situation (observed)
- COCO detectors (RF-DETR, D-FINE): no usable output when no COCO class is the subject (16 landscape; 13 office; 20 only works because a glass is a COCO "wine glass"); multiple people forces a rule choice: union is wrong when bystanders exist (11, 24), largest/central is better on 11, 24 but halves a couple (26). Output has many irrelevant classes at 0.3 so a "pick the subject" rule is required (size/centrality heuristic is mine).
- BiRefNet: no notion of "main"; segments everything salient, so it includes laptop (6), clutter (25), shaker/bowl (20), rope/view (26), bystander (24), or just the in-focus hand (21); standard variant nearly empty on 13. Fine on single clean portraits. Lite was not worse overall (mean .73 vs .66 all-fg).
- Qwen (from round 1): loose margins, one person in group, whole frame when no subject.

## Recommendation
Hypothesis supported only by this 16-image look: no specialist beat Qwen on the hard cases; the specialists matched it only on the easy single-person portraits (8 of 16 images), where RF-DETR/D-FINE gave tighter, equally good boxes at ~0.04-0.3 s locally.
- Qwen only: simplest, best/tied-best on all 16, no new weights, ~2.7 s/call (remote, round 1).
- Specialist only: not recommended. COCO detectors cannot handle 13/16/20-type images and need extra subject-choice rules; BiRefNet over-includes context and is not tight on 6, 10, 20, 21, 24, 25, 26.
- Qwen + specialist cross-check (RF-DETR or D-FINE person box; IoU vs Qwen): cheap (79-405 MB, sub-second CPU) and would flag disagreements (11, 24, 26 here had IoU .26/.61/.66 for union, but largest-person fixes those), but where they disagree in this set Qwen was right more often than not (my judgment), and the specialist adds torch/weights to the worker plus a pick-rule. Reasonable only if tighter-than-Qwen person boxes matter for sharpness metrics; then use the RF-DETR/D-FINE largest-person box to tighten when IoU>=~0.8 with Qwen (a guess/threshold, not tested). D-FINE (79 MB, Apache-2.0 verified) is the lighter option; RF-DETR's per-checkpoint license is documented only in README/package, so D-FINE is safer legally.
- BiRefNet: not recommended as the box source here (MIT, 178-444 MB, 0.2-0.5 s MPS but 6.8 s CPU; remote code). Its mask could still be useful later as a foreground mask for sharpness, which I did not evaluate.
Net: Qwen only for the box; add D-FINE/RF-DETR person cross-check later if profiling shows Qwen boxes too loose. A hand-labelled set (30-50 images) is needed to confirm.
