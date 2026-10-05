# Literature review and experiments

Background evidence for the design in `docs/VISUAL_ANALYSIS.md` and
`docs/decisions/0007-hybrid-measured-and-model-analysis.md`. This is not product
truth. Compiled 2026-10-01 (Sprint 1, tasks 1.1 to 1.4). Scripts, raw results,
and subagent reports are in `experiments/`; test images and the guideline text are
in `fixtures/`.

Everything here was checked against primary sources (paper text, repo code, APIs)
unless marked "abstract only" or "secondhand".

## Findings

1. **No mature open-source project does brand-photo compliance.** The nearest are
   small prototypes, one industry write-up, and one research framework.
2. **The published systems use one multimodal model with the rules.** Some also
   compute facts such as colors in code and pass them as text.
3. **Qwen3-VL alone judged 71% of the guideline examples correctly** and is weak
   on numbers, geometry, and edit quality. Its stated confidence is useless.
4. **Code is better than any model for the measurable attributes**, and cheap.
5. **Specialist aesthetic scorers do not fit.** They score beauty, not compliance,
   and are heavy or restrictively licensed.
6. **Several well-known quality tools are non-commercial** and excluded.

## Systems studied

| System | Flow | Used by us |
| --- | --- | --- |
| **M-PACE** (Sprinklr, arXiv 2509.15241) | One structured prompt covers 21 compliance parameters. A cheaper "child" model answers; a stronger "mother" model judges the subjective answers. No code released. | Structured output per attribute; binary or scalar outputs; the robustness-test idea (brighten, blur, noise) |
| **Volkswagen on AWS** (AWS blog) | Brand check: one call with the image and full guidelines returns 1 to 5 scores per dimension. Separately, Florence-2 crops car components and a judge scores them against reference photos. | Confirms the single-call pattern; segmentation was for a different task |
| **DZone detect-then-verify** (opinion article, no code or data) | Call 1 lists design elements as JSON. Call 2 verifies each against its retrieved rule and returns Correct, Warning, or Error with reasoning. Advises sampling pixels in code and passing hex codes as text. | The two-call shape; "measure in code, pass numbers"; observations before verdicts |
| **`n8n-brand-checker`** (0 stars, MIT) | ImageMagick colors and metadata, then GPT-4o scores seven categories, then a weighted sum. Its README promises ΔE and rule-of-thirds checks that the workflow does not implement. | Closest prototype to the "extractors then model" plan |
| **CLIP-IQA** (arXiv 2207.12396) | Score an image against a pair of opposite phrases with CLIP; softmax over the two similarities. | Idea only (deferred). Code is non-commercial |
| **ArtiMuse** (arXiv 2507.14533) | InternVL3-8B fine-tuned to output a 0 to 100 aesthetic score and a critique for each of eight aspects. | Not used. Ideas: named-attribute rubric; one request per attribute; score as token probabilities |

Other repos found were stubs or unrelated: `datagmz/brand-compliance-ai` (checker
returns true for everything), `GozerAI/brandguard` (text only, AGPL),
`astrix-05/BrandSync` (README only).

### Aesthetics papers (full text read)

| Paper | Predicts | Verdict |
| --- | --- | --- |
| ArtiMuse | Score plus eight-aspect critique | Weights tagged Apache-2.0 but repo has no license and its dataset is non-commercial. About 8B parameters. Not used |
| HumanAesExpert (2503.23907) | 12-dimension ratings for photos of people | MIT code and weights, people only, data not released. Not used |
| The Photographer Eye (2509.18582) | Critique text | Repo and weights not found. Not used |
| DeQA-Score (2501.11561) | Technical quality as a score distribution | MIT but about 7B and technical quality only. Not used |
| Q-Align (2312.17090) | One overall score | Non-commercial license. Excluded |

What they say about general models: prompted Qwen2.5-VL-7B reaches a rank
correlation of 0.391 on AVA and 0.256 on ArtiMuse's test set, against 0.827 and
0.614 for the specialist. General models give flattering, narrow-range scores.
No paper tested Qwen3-VL.

### Evidence that models need help with measurable facts

- *Vision language models are blind* (arXiv 2407.06581): four leading models
  averaged 58% on simple geometric tasks.
- *ColorBench* (arXiv 2504.10514): color understanding is weak across 32 models.
- *Words or Vision: do VLMs have blind faith in text?* (arXiv 2503.02199): models
  trust text over the image when they conflict, which is why the measurement block
  is labeled fallible and cross-checked.

Read in abstract only: LlavaGuard, TIFA, Davidsonian Scene Graph, VQAScore,
EmoSet, EmoVIT, ViperGPT.

## Experiments

All use the Capital One photography guideline examples (`fixtures/`) unless noted.
Samples are small; results are directional.

### Qwen3-VL-32B alone, one criterion per call (38 images)

27 of 38 correct (71%). Each image was judged against the guideline's own sentence
for one criterion; the expected answer came from the Do or Don't label, with the
badge painted out.

| Criterion | Correct |
| --- | --- |
| Clutter; simple details; depth of field; brand palette; color hierarchy | 2 of 2 each |
| Lighting; AI retouching | 3 of 4 each |
| Photo versus illustration; focal point; framing; color harmony | 1 of 2 each |
| Perspective | 3 of 6 (all misses were good examples judged as failing) |
| Edit naturalness, details kept, clean masks | 2 of 6 |

Stated confidence was 0.85 to 0.98 on every answer, including wrong ones.

### Probes

- **Boxes:** Qwen returns an accurate box in about 1.4 s.
- **Small anomalies:** a targeted "inspect for manipulation" prompt found an
  extra floating hand the general prompt missed, but also invented anomalies on a
  clean photo.
- **Numbers (8 images):** brightness estimates off by 19 on a 0 to 255 scale
  (correlation 0.85); dark-pixel share and top-color hex were poor.
- **Log probabilities** are returned by the endpoint.
- **Mood (10 photos):** valid JSON and in-vocabulary every time; descriptor
  overlap across samples 0.59 to 1.00. "Authentic" appeared on 8 of 10 photos,
  including 3 of 5 Don't examples, so descriptors describe rather than
  discriminate.

### Qwen3-VL on ArtiMuse-10K's public test split (1,002 images)

Paper's exact scoring prompt; images downsized to 1,024 px; one run.

| Model and prompt | SRCC | PLCC |
| --- | --- | --- |
| Qwen2.5-VL-7B (paper) | 0.256 | 0.179 |
| Qwen3-VL-32B, paper's prompt | 0.286 | 0.254 |
| Qwen3-VL-32B, five rating words, probability-weighted | 0.347 | 0.290 |
| ArtiMuse (paper) | 0.614 | 0.627 |

Qwen's scores are squeezed (mean 75, standard deviation 8.7; 344 answers were
exactly 78). A raw Qwen aesthetic number is not a usable signal.

### Subject box: Qwen versus specialists

**Brand photos, 16 images, by eye, no ground truth:** Qwen was best or tied on all
16. COCO detectors (RF-DETR, D-FINE) matched it on single-person portraits and
failed where the subject is not a COCO class. BiRefNet over-included context.
OWLv2 needed a noun and often boxed part of a person.

**ECSSD, 150 images, salient-object boxes as a proxy for the subject** (BiRefNet
was trained on similar data, so its score is optimistic):

| Method | Mean IoU | IoU ≥ 0.5 | Seconds per image |
| --- | --- | --- | --- |
| BiRefNet (MIT) | 0.926 | 0.97 | 0.55 |
| Florence-2-L with Qwen's noun (MIT) | 0.876 | 0.94 | 0.45 |
| Grounding DINO, "main subject." (Apache-2.0) | 0.874 | 0.93 | 0.37 |
| Qwen3-VL-32B | 0.849 | 0.91 | 1.2 (remote) |
| RF-DETR-M (Apache-2.0) | 0.689 | 0.72 | 0.04 |
| OWLv2 | 0.671 | 0.70 | 0.92 |

When Qwen and BiRefNet disagreed, Qwen's mean IoU was 0.52; when they agreed, 0.89.
The two tests conflict, so the choice of primary box is open (decision: Qwen for the
MVP, specialist cross-check deferred; resolve with about 100 hand-labeled brand
photos).

### CLIP phrase pairs with custom keywords (permissive LAION CLIP B/32)

One opposite-phrase pair per criterion, written from the guideline wording, scored
on the 38 images. Mean pairwise "Do scores higher than Don't" accuracy 0.80 across
15 criteria (chance 0.50), mostly one image pair each. It worked on semantic
attributes (clutter, saturation, illustration overlay) and failed on framing,
color hierarchy, lighting (0.50), and perspective (0.56). A generic
"Good photo / Bad photo" pair scored 0.47. The CLIP-IQA paper itself reports high
sensitivity to wording and weakness on photography terms.

### Metadata (21 real files)

Dimensions, mode, and format are always available. EXIF capture settings, ICC
profiles, XMP, and content credentials are optional: only 5 of 21 files had the
35 mm-equivalent focal length, and several phone files had no profile. Details and
pitfalls are in `docs/VISUAL_ANALYSIS.md`; the raw report is
`experiments/metadata-and-license-check.md`.

## Licensing (project is open source: permissive only)

| Status | Items |
| --- | --- |
| Used | Pillow, NumPy, OpenCV, scikit-image (permissive) |
| Permissive, deferred | Grounding DINO, BiRefNet, Florence-2, RF-DETR Medium, D-FINE, OWLv2, GeoCalib (CC-BY weights), LAION CLIP, DeQA-Score, SAM 2 |
| Excluded: non-commercial | `pyiqa` (PolyForm Noncommercial), CLIP-IQA and Q-Align code (S-Lab), Perspective Fields (Adobe research), TruFor, Depth Anything V2 Large, ArtiMuse-10K dataset |
| Excluded: copyleft | YOLO-World (GPL-3.0), Ultralytics YOLO (AGPL-3.0) |
| Unclear | ArtiMuse weights (Apache tag, repo unlicensed), SAM 3, InsightFace models, Q-Align on Hugging Face (tagged MIT, conflicts with repo) |

## Datasets

- **Capital One photography guideline examples:** 59 images with Do and Don't
  labels and the rule text, with the badges painted out for testing
  (`fixtures/photography-guidelines/`). The portal passcode is not stored here.
- **Unsplash Lite Dataset** (`github.com/unsplash/datasets`, version 1.4.0):
  25,000 photos, keywords, collections, view and download counts, and EXIF fields.
  Images are fetched by URL. Free for commercial and non-commercial use under its
  terms; images cannot be redistributed; no brand labels. Planned for evaluation.
- Used only for local experiments, not redistributed: ArtiMuse-10K test split
  (non-commercial) and ECSSD.

## Corrections to the team's first spreadsheet

- M-PACE checks 21 parameters, not "15+". Its open-source models (LLaVA 1.5, BLIP-2)
  were excluded from consideration without reported results, so this is weak
  evidence about Qwen3-VL.
- The DZone "53% color accuracy" is an anecdotal aside with no data.
- The Hall thesis data source and the HumanAesExpert venue were wrong in the first
  draft of the sheet.

## Limits

- Small samples: 38 and 16 brand-photo images; one run per test.
- Ground truth is the guideline illustrations, some of which are arguable.
- Thresholds, perspective, and the primary subject-box method are unresolved and
  belong to evaluation.
- Nothing was validated against human raters.
