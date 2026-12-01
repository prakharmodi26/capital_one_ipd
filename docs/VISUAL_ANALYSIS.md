# Visual analysis design

This document defines what happens to an image before and around the model
analysis calls. `AI_INTEGRATION.md` defines the model contract.

**Status (Sprint 3).** The shared image-prep step, the stored model copy, the
thumbnail and the whitelisted metadata are built with the analysis worker. The
**measurement pack is deferred**: it is built last, after a separate go-ahead
(`decisions/0015-verdict-human-review-and-measurements-deferred.md`). Until then
the run's measurement fields are empty. Everything below about measurements
describes the design that will be built then. The decision to
use this design is recorded in `decisions/0007-hybrid-measured-and-model-analysis.md`.
Evidence behind the choices is in `research/literature-review.md`.

## Principle

Describe pixels in code and keep that description. Ask Qwen to judge what is
perceptual, and to do it from the image alone. Do not feed code-computed numbers
into the judgment call until a test shows they help.

Reasons:

- Vision-language models are unreliable at numbers such as brightness, dominant
  colors, and geometry, and over-trust text that contradicts the image.
- In the experiments the measurements were accurate but did not improve the
  model's answers, and a deliberately false value changed the model's
  explanation of a photo without changing its decision or raising any
  uncertainty (`research/answer-card-research.md`).
- Code is fast, deterministic, free, and explainable to the user.
- Qwen is needed for meaning: tone, authenticity, clutter, whether the lighting
  looks natural, what the subject is.

This refines `decisions/0007-hybrid-measured-and-model-analysis.md`:
`decisions/0009-guideline-answer-card.md` and
`decisions/0010-scored-criteria-without-overall-verdict.md` replace its two
Qwen calls and its measurement-to-model hand-off. Using measurements as a
cross-check is an open question.

## Pipeline

```mermaid
flowchart TD
    U[Upload JPEG or PNG] --> V[Validate decoded image, store original, SHA-256]
    V --> TH[Display thumbnail, about 320 px]
    V --> P[Prepare: orientation, sRGB, alpha on white]
    V --> M[Read whitelisted metadata from the original]
    P --> D[Model copy: capped longest side JPEG, no metadata, stored once]
    P -.->|deferred| A[Measurement pack on the same prepared pixels]
    D --> C[One call per rule: justification, then level]
    D --> S[Picture-kind check, when a rule names a kind of photo]
    X[User context and instructions] --> C
    C --> P1[Check every reply: stop reason, schema, every rule once]
    S --> P1
    P1 --> P2[Sanitize strings]
    P2 --> ST[Store result and provenance]
    A -.-> ST
    M --> ST
    ST --> UI[Show each rule's level and justification, grouped by level]
```

All of a photo's calls run in parallel (ADR 0019). A reply that fails the checks
fails the run at once; there is no repair (ADR 0011). The measurement pack, when
it is built, runs beside them. Everything runs in the Celery worker. No stage adds
a service to the deployment.

### Stage details

1. **Validate and store.** As in `PRODUCT_SPEC.md` (Input processing).
2. **Prepare.** Apply EXIF orientation, convert any embedded color profile to
   sRGB, composite transparency on white, and keep that one prepared raster as
   the source for both the model derivative and the measurements. Two separate
   pipelines produced sideways images and different pixels in an earlier design.
   Compute aspect ratio after orientation is applied. This one step is shared by
   the analysis worker and the admin guideline test, so both see the same pixels
   (ADR 0011).
3. **Model derivative.** Downsample to a capped longest side (default 1024 px, a
   setting; never upscale), encode as JPEG (quality is a setting), and strip all
   metadata. The copy is stored once per image, keyed by the prep version, and
   reused on retries. A display thumbnail of about 320 px is made at upload and
   served by `GET /submissions/{id}/thumbnail`.
4. **Metadata.** Read from the original before stripping. See below. Missing
   metadata is normal and is never a negative signal: the portal's own example
   images carry none.
5. **Measurement pack (deferred).** Computed on the prepared raster downsampled to at most
   512 px. Output is one JSON object with a value, unit, definition and
   limitation per measurement, tagged with the pack version. Images smaller than
   the analysis size are flagged because sharpness, edge and noise values then
   differ in scale from larger images. Values are stored with the run and are not
   sent to the model.
6. **Model calls.** See `AI_INTEGRATION.md` (rule calls and the picture-kind check).
7. **Post-processing.** Check every reply, sanitize, store.

A subject-grounding call and measurements that need a subject box are not part of
this pipeline (see Deferred and excluded).

## Metadata

Read with Pillow from the original file. Only these fields are used, each as a
number or an enumerated value. Every field is optional; a missing field is recorded
as absent and never guessed.

In the current build the metadata is stored on the run and shown in the result's
`file_facts`. It is not sent to the model, which keeps the prompts as benchmarked.
Whether to send it is revisited together with the pixel measurements.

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

**Deferred (ADR 0015).** Built last, after a separate go-ahead; `numpy`,
`opencv-contrib-python-headless` and `scikit-image` are accepted at that time,
not before. Until then the API returns null for the run's `measurements` and
`measurement_pack_version`. The measurements are computed on the same prepared
image the model sees, stored with the run, returned for optional display, and
never sent to the model.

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
| NumPy, OpenCV (with the subject box; deferred) | Subject share of the frame; distance of the subject center from the grid lines; subject touching an image edge; sharpness inside versus outside the box; brightness of subject versus background; dominant color of the subject | B |

Brand palette values come from the pinned guideline version, not from code. How the
palette is expressed in the guideline Markdown is part of the evolving grammar.

## Attribute coverage

This maps the photography guideline's single-image attributes to the method that
produces the evidence. "Qwen" is the card call. The criteria themselves come from
the guideline's answer card (`AI_INTEGRATION.md`). The reliability column was written
before the experiments and is a hypothesis: the experiments did not confirm it, and
several measured shortcuts failed on the portal's own examples (edge density is not
clutter, centered saliency is not good framing, hue count is not harmony, global
sharpness is not depth of field). Treat it as untested
(`research/answer-card-research.md`).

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
| Authentic rather than posed; devices sparingly | People count | Posed versus candid | Untested |
| Product isolated on white or shape | Border color statistics | Product and hand present | Untested |
| Texture references the palette | Dominant colors, ΔE | Judgment | Untested |
| No illustration overlaid on photo | None | Judgment | Fair |
| Mood and vibe | None | Descriptive block | Descriptive only |
| No AI-generated imagery; minimal retouching | None | Whole-image judgment; targeted artifact prompt | Weak: false alarms on clean photos. Flag for review, never decide |
| Natural color edits, detail kept, clean masks | None | Judgment | Weak |

**Perspective** (eye level, no extreme angle, aerial straight down): no permissive
measurement method has been validated, and Qwen misjudged about half of the
examples in an early check. A guideline may still contain perspective criteria;
they are answered by the model alone and their reliability is untested.

Out of scope for single-image analysis: campaign-level color rhythm, sourcing and
licensing, the live-event exception, representation of customers, the choice of
photography over illustration, typography space on textures. Never infer
protected traits such as race, gender, or age from faces.

## Mood and photo summary

Mood words from the card's mood axes were removed from analyses with rule levels
(ADR 0019); results saved before then still hold them. The photo summary was
removed with them and then came back, unchanged and display only:

- **Photo summary**, shown with every result: a content description, the vibe
  and mood in a few sentences, a sentiment label with a short analysis, and
  three to five mood words. It is written by its own call, sent with the rule
  calls, and describes every image independently of the rules; it never changes
  a rule's level. A serious or neutral expression can align with a brand.
- **Mood words** (removed), from the card's mood axes: for each pair of words the guideline
  uses for its feel (authentic versus artificial, bright versus dark), the model
  answers present, absent or cannot tell. The words come from the guideline's own
  vocabulary and exclude identity, family, status and provenance words.

Free mood descriptors repeat well between runs but barely differ between photos
that follow a rule and photos that break it, because models describe nearly every
photo as "authentic" and "calm". No human mood labels exist yet, so mood is
descriptive only (`research/answer-card-research.md`).

## Cross-checks (open)

A cross-check would compare Qwen's answers with the stored measurements and flag
disagreement for a person. It is not part of the first version: the measurements
that were tested did not improve answers, and rules such as "well lit while the
shadow share is high" need thresholds that only labeled data can set. If adopted
it runs after validation, never triggers a retry, and uses thresholds
calibrated during evaluation. Candidate checks:

- "Well lit" while the shadow share is high, or "dark" while the mean luminance is high.
- "On palette" while every dominant color is far from every brand color in ΔE
  (needs palette values the portal does not give).
- "Well framed" while the subject touches the edge or sits far off the grid.

## Deferred and excluded

Deferred, to be reconsidered after evaluation:

- A subject-grounding step: either a Qwen call that returns the main subject box,
  or a specialist model (Grounding DINO or BiRefNet on a separate GPU service,
  which needs its own decision record). The Qwen call was cheap (about 3 seconds)
  and its boxes looked right, but boxes and region statistics added at most one
  example of agreement and did not fix false approvals. The cheapest next test
  passes the boxes as text for the depth-of-field and focal-point criteria.
- Measurements that need a subject box (pass B).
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
- **Done so far:** each image with and without the measurement block, and one
  deliberately wrong measurement (`research/answer-card-research.md`).
- **Planned tests:** per-criterion accuracy against human labels of upload-like
  photos, with a second rater (sizes and open questions in the research note);
  stability across repeated runs; a hand-labeled set of about 100 brand photos if a
  subject-box step is revisited.
