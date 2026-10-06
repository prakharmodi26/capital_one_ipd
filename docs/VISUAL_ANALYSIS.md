# Visual analysis design

This document defines what happens to an image before and around the Qwen
analysis call. `AI_INTEGRATION.md` defines the model contract. The decision to
use this design is recorded in `decisions/0007-hybrid-measured-and-model-analysis.md`.
Evidence behind the choices is in `research/literature-review.md`.

## Principle

Measure in code what code can measure. Ask Qwen to judge what is perceptual.
Check Qwen's judgments against the measurements. Disagreement is uncertainty and
takes the conservative path to `needs_review`.

Reasons:

- Vision-language models are unreliable at numbers such as brightness, dominant
  colors, and geometry, and over-trust text that contradicts the image.
- Code is fast, deterministic, free, and explainable to the user.
- Qwen is needed for meaning: tone, authenticity, clutter, whether the lighting
  looks natural, what the subject is.

## Pipeline

```mermaid
flowchart TD
    U[Upload JPEG or PNG] --> V[Validate decoded image, store original, SHA-256]
    V --> N[Normalize orientation, create inference derivative]
    V --> M[Extract whitelisted metadata from the original]
    N --> A[Measurement pass A: needs no subject box]
    N --> Q1[Qwen call 1: subject grounding]
    Q1 --> B[Measurement pass B: needs the subject box]
    M --> Q2
    A --> Q2
    B --> Q2[Qwen call 2: guideline, image, measurements, metadata, schema]
    Q2 --> P1[Parse and validate schema, up to two repairs]
    P1 --> P2[Sanitize strings]
    P2 --> P3[Cross-check against measurements and grounding]
    P3 --> P4[Decision policy computes verdict]
    P4 --> S[Store result, measurements, provenance]
    S --> UI[Show verdict, characteristic cards, measured numbers, mood]
```

Pass A runs in parallel with call 1 and adds no latency. Everything runs in the
Celery worker. No stage adds a service to the deployment.

### Stage details

1. **Validate and store.** As in `PRODUCT_SPEC.md` (Input processing).
2. **Normalize.** Apply EXIF orientation, create the inference derivative, strip
   metadata from derivatives, convert to sRGB first so stripping a profile does not
   shift colors. Compute aspect ratio after orientation is applied.
3. **Metadata.** Read from the original before stripping. See below.
4. **Subject grounding (Qwen call 1).** Temperature 0, JSON only. Returns the main
   subject's label and box, the number of people and faces, and a photo type
   (lifestyle, portrait, still life, environment, product, texture). Boxes use
   Qwen's 0 to 1000 relative grid and are converted to pixels, clipped to the image.
   If the box is missing, malformed, tiny, or the whole frame, skip the
   box-dependent measurements and record why. Boxes are internal: stored with the run,
   never shown or used as user-facing evidence.
5. **Measurement pack.** Pass A and pass B below. Output is one JSON object with
   a value, unit, and definition per measurement, tagged with the pack version.
6. **Qwen call 2.** See `AI_INTEGRATION.md`.
7. **Post-processing.** Validate, sanitize, cross-check, apply the policy, store.

## Metadata

Read with Pillow from the original file. Only these fields are used, each as a
number or an enumerated value. Every field is optional; a missing field is recorded
as absent and never guessed.

| Field | Source | Present? | Use |
| --- | --- | --- | --- |
| Width, height, mode, format, bit depth | Decoded image | Always | Resolution, shape |
| Aspect ratio, megapixels | Computed | Always | Framing context |
| Orientation | EXIF | Sometimes | Applied before measuring |
| Color space or ICC profile name | EXIF, ICC | Sometimes | sRGB conversion |
| Focal length (35 mm equivalent), f-number, exposure time, ISO, flash | EXIF | Sometimes | Context for wide-angle, depth of field, low light |

Rules:

- Never pass free-text metadata to a model or into the UI as trusted text: descriptions,
  comments, software strings, camera make or model, XMP and IPTC text, ICC
  descriptions, PNG text chunks, filenames. They are a prompt-injection path.
- Never use GPS, serial number, or owner fields.
- The 35 mm-equivalent focal length is a stored field. Do not derive it from other
  fields.
- Do not use DPI; values are arbitrary.
- Pillow's `getexif()` returns capture settings through the Exif sub-directory
  (`get_ifd(0x8769)`), not the top level.
- Re-saving with Pillow's defaults drops EXIF, XMP, the profile, and any content
  credentials. This is intended for derivatives.

## Measurement pack

Libraries are all permissive: Pillow, NumPy, OpenCV (`opencv-contrib-python-headless`,
required for the saliency module), and scikit-image. No library here loads
learned model weights. Thresholds that separate good from bad are not defined here.
They belong in the versioned decision policy and are calibrated during evaluation.

| Library | Measurements | Pass |
| --- | --- | --- |
| Pillow | Dimensions, mode, bit depth, orientation, capture settings, color-space tag | Metadata |
| NumPy | Mean and median luminance; P5 and P95 luminance and their spread (contrast); share of crushed shadows and of blown highlights; colorfulness; left-right and top-bottom weight balance | A |
| OpenCV | Sharpness (variance of the Laplacian); noise estimate; edge density (clutter); dominant colors (k-means); saliency map (spectral residual); border color statistics (is the background plain white); long-line angles (Hough) | A |
| scikit-image | RGB to Lab; ΔE2000 from each dominant color to each brand color; mean chroma and share of high-chroma pixels; color cast (mean a\*, b\*); hue-cluster count | A |
| NumPy, OpenCV (with the subject box) | Subject share of the frame; distance of the subject center from the grid lines; subject touching an image edge; sharpness inside versus outside the box; brightness of subject versus background; dominant color of the subject | B |

Brand palette values come from the pinned guideline version, not from code. How the
palette is expressed in the guideline Markdown is part of the evolving grammar.

## Attribute coverage

This maps the photography guideline's single-image attributes to the method that
produces the evidence. "Qwen" is the analysis call. The characteristic definitions
themselves remain an evolving contract (`AI_INTEGRATION.md`).

| Attribute | Measured in code | Qwen judges | Reliability |
| --- | --- | --- | --- |
| Bright, natural light; no dark shadows | Luminance, shadow and highlight shares | Natural versus artificial, soft versus harsh | Good |
| No harsh, forced, or filtered lighting | Cast, contrast, local contrast | Same | Fair: subtle cases missed |
| Crisp detail, acceptable depth of field | Sharpness, subject versus background | Readable, recognizable | Good |
| Clear focal point | Saliency spread, subject share, subject contrast | Names the focal point | Fair |
| Framing on the 2x grid, balanced | Grid offsets, weight balance, edge cropping (pass B) | Overall balance | Fair: Qwen alone misread the grid |
| Uncluttered, bright and airy setting | Edge density | Clutter judgment | Good |
| Simple, thoughtful details | Distinct colors, edge density | Judgment | Good |
| Brand palette, subtle | Dominant colors, ΔE to palette | "Subtle and deliberate" | Good |
| No off-brand or oversaturated color | Chroma statistics | Judgment | Good |
| Color hierarchy, harmony, limited colors | Hue clusters, contrast | Clash, jarring | Fair |
| Photo type | None | Classification (call 1) | Untested |
| Authentic rather than posed; devices sparingly | People count | Posed versus candid | Untested |
| Product isolated on white or shape | Border color statistics | Product and hand present | Untested |
| Texture references the palette | Dominant colors, ΔE | Judgment | Untested |
| No illustration overlaid on photo | None | Judgment | Fair |
| Mood and vibe | None | Descriptive block | Descriptive only |
| No AI-generated imagery; minimal retouching | None | Whole-image judgment; targeted artifact prompt | Weak: false alarms on clean photos. Flag for review, never decide |
| Natural color edits, detail kept, clean masks | None | Judgment | Weak |

Deferred pending evaluation: **perspective** (eye level, no extreme angle, aerial
straight down). Qwen misjudged half of the examples and no permissive method has
been validated. It is not an MVP characteristic.

Out of scope for single-image analysis: campaign-level color rhythm, sourcing and
licensing, the live-event exception, representation of customers, the choice of
photography over illustration, typography space on textures. Never infer
protected traits such as race, gender, or age from faces.

## Mood

The analysis includes a descriptive mood block: three to five descriptors from a
controlled vocabulary, posed versus candid, one sentence, and visual evidence. It
carries a guideline-alignment judgment only when the guideline states a tone; if not,
it says the guideline is silent and still describes the image. Descriptors are not a
compliance signal: models describe nearly every photo as "authentic". The
vocabulary is seeded from the guideline's own words (bright, natural, authentic,
candid, vibrant, cinematic, and its stock keyword list).

## Cross-checks

Run after validation, before the policy. They compare Qwen's output with the
measurements and with call 1. A failed check marks the characteristic uncertain and
routes the run to `needs_review`. It does not trigger a repair attempt.

Examples (thresholds are calibrated during evaluation):

- "Well lit" while the shadow share is high, or "dark" while the mean luminance is high.
- "On palette" while every dominant color is far from every brand color in ΔE.
- "Well framed" while the subject touches the edge or sits far off the grid.
- Evidence describes people while call 1 found none.

## Deferred and excluded

Deferred, to be reconsidered after evaluation:

- A specialist subject-box model as a cross-check for Qwen (Grounding DINO or
  BiRefNet on a separate GPU service). Needs its own decision record.
- Reading content credentials (C2PA) for AI-provenance.
- Perspective estimation (GeoCalib is a permissive candidate).
- CLIP phrase-pair scoring as an independent second opinion for semantic attributes.

Excluded, because the project is open source and these are non-commercial or
copyleft: `pyiqa`, the CLIP-IQA and Q-Align code, Perspective Fields, YOLO-World,
Ultralytics YOLO, TruFor, and Depth Anything V2 Large. ArtiMuse is not used (heavy,
unclear licensing, and it scores beauty rather than compliance).

## Evaluation (development-time)

Not a runtime feature and not part of the MVP database. Used to calibrate thresholds,
decide the deferred items, and test the cross-checks.

- **Guideline fixtures:** the Do and Don't images and rule text from the Capital One
  photography page, in `research/fixtures/photography-guidelines/`.
- **Unsplash Lite Dataset** (`github.com/unsplash/datasets`): 25,000 photos with
  EXIF fields, keywords, collections, and view and download counts. Images are
  downloaded from URLs, not bundled. Free for commercial and non-commercial use under
  its terms; the images cannot be redistributed. It has no brand-compliance labels,
  so it supports metadata checks, measurement sanity checks, perturbation tests
  (brighten, blur, crop, hue-shift), and weak keyword-based labels only.
- **Planned tests:** per-attribute accuracy with double-labeled examples; each image
  with and without the measurement block; one deliberately wrong measurement to see
  whether Qwen follows it; a hand-labeled set of about 100 brand photos for the
  subject box; stability across repeated runs.
