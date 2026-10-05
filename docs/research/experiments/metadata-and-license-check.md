# Results: metadata parsing (Part A) and specialist-model licence check (Part B)

Date of checks: 2026-10-01. Everything below was run or fetched in this session. Scripts: `inspect_meta.py` (per-file A/B/C table), `experiments.py` (rotation, resave tests), raw outputs `out_all.txt`, `exp_out.txt`. Samples in `samples/`.

# PART A: metadata, by experiment

## Setup
- venv Python 3.14 on macOS arm64. `pip install pillow exifread c2pa-python numpy` all succeeded, `c2pa-python` 0.38.0 installs as a prebuilt arm64 wheel and works (`c2pa.Reader(path)`). Versions: Pillow 12.3.0, ExifRead 3.5.1, numpy 2.5.3. I also added `defusedxml` (needed by Pillow's `getxmp()`, otherwise it warns "XMP data cannot be read without defusedxml").
- Samples (21 files):
  - ianare/exif-samples (14 files, many cameras/phones, orientation, XMP). **Licence caveat:** GitHub's licence API returns 404 (no LICENSE file). The README says "User-contributed images will be released under Attribution-ShareAlike 4.0 (CC-BY-SA)". Fine for local testing; do NOT bundle into an MIT/Apache repo as test fixtures without checking each file. Many images in that repo are 100 px wide (GIMP-resized) which matters below.
  - contentauth/c2pa-python (Apache-2.0) fixtures: `A.jpg`, `C.jpg`, `C_with_CAWG_data.jpg`, `cloud.jpg` (signed with C2PA test certs).
  - Two clean PNGs from the portal scratch dir (no metadata at all).
  - One real-world AI-edited file with IPTC `DigitalSourceType` + C2PA (see below).

## Answer to "is it in the file or do we compute it?"
Three buckets, all verified:
- **(A) Already in the file, only if the producer wrote it.** Camera/phone JPEGs have it; PNGs from a screenshot/export/generator, and anything re-saved by Pillow/ImageMagick defaults, have none. Every EXIF field must be treated as optional.
- **(B) Always available, by decoding.** Width, height, mode, format, bit depth (from mode; for PNG also from the IHDR header: bytes 24/25 gave `8, 2` = 8-bit truecolour).
- **(C) Computed by us.** Aspect ratio, megapixels, grayscale check, sRGB decision, 35 mm-equivalent focal length (only sometimes).

## Presence/absence per file (from `inspect_meta.py`; "no" = tag absent; values shown where short)
| file | WxH | mode | Orientation | FocalLength | FocalLengthIn35 | FNumber | ExposureTime | ISOSpeed | Flash | Make | Model | Software | DateTime | ColorSpace | ICC | dpi | XMP | DigitalSourceType | C2PA |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 32-lens_data.jpeg | 200x133 | RGB | 1 | 105.0 | 157 | 5.6 | 0.002 | 200 | 0 | yes | NIKON D300 | GIMP 2.8.10 | yes | 1 | no | (300, 300) | yes | no | no |
| BlueSquare.jpg | 360x216 | RGB | 1 | no | no | no | no | no | no | no | no | yes | yes | 1 | yes | (72, 72) | yes | no | no |
| Canon_40D.jpg | 100x68 | RGB | 1 | 135.0 | no | 7.1 | 0.00625 | 100 | 9 | Canon | Canon EOS 40D | GIMP 2.4.5 | yes | 1 | yes | (72, 72) | no | no | no |
| Canon_40D_photoshop_import.jpg | 100x77 | RGB | 1 | no | no | no | no | no | no | no | no | GIMP 2.4.5 | yes | 1 | yes | (300, 300) | no | no | no |
| DSCN0010.jpg | 640x480 | RGB | 1 | 24.0 | 112 | 5.9 | yes | 64 | 16 | NIKON | COOLPIX P6000 | yes | yes | 1 | no | (300.0, 300.0) | yes | no | no |
| HMD_Nokia_8.3_5G.jpg | 4608x1976 | RGB | 1 | 2.75 | no | 2.2 | 0.000541 | 100 | 0 | HMD Global | Nokia 8.3 5G | yes | no | no | no | (72, 72) | no | no | no |
| Nikon_D70.jpg | 100x66 | RGB | 1 | 100.0 | 150 | 9.0 | 0.005 | 200 | 0 | yes | NIKON D70 | GIMP 2.4.5 | yes | 1 | yes | (240, 240) | yes | no | no |
| Panasonic_DMC-FZ30.jpg | 100x75 | RGB | 1 | 14.1 | 82 | 3.2 | yes | 100 | 9 | Panasonic | DMC-FZ30 | GIMP 2.4.5 | yes | 1 | no | (72, 72) | no | no | no |
| Pentax_K10D.jpg | 100x72 | RGB | 1 | 90.0 | no | 11.0 | yes | 200 | 16 | yes | yes | GIMP 2.4.5 | yes | 1 | yes | (350, 350) | yes | no | no |
| Sony_HDR-HC3.jpg | 100x64 | RGB | 1 | 5.1 | no | 4.0 | yes | no | 9 | SONY | HDR-HC3 | no | yes | 1 | no | (72, 72) | no | no | no |
| c2pa_A.jpg | 1024x683 | RGB | no | 49.0 | no | 5.6 | yes | 800 | 9 | Canon | yes | yes | yes | 1 | yes | (240.0, 240.0) | yes | no | no |
| c2pa_C.jpg | 2048x1365 | RGB | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | yes |
| c2pa_cawg.jpg | 2048x1365 | RGB | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | yes |
| c2pa_cloud.jpg | 375x375 | RGB | 1 | no | no | no | no | no | no | no | no | yes | yes | 1 | yes | (150.0, 150.0) | yes | no | yes |
| clean_ph2.png | 1860x1102 | RGB | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no |
| clean_ph7.png | 896x683 | RGB | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no | no |
| iphone_hdr_YES.jpg | 3264x2448 | RGB | 1 | 4.15 | 57 | 2.2 | 0.025 | 32 | 16 | Apple | iPhone 6 | 8.3 | yes | 1 | no | (72.0, 72.0) | no | no | no |
| jolla.jpg | 3264x2448 | RGB | 1 | 4.0 | no | 2.4 | 0.04 | 320 | 0 | Jolla | Jolla | no | yes | no | no | (72, 72) | yes | no | no |
| landscape_6.jpg | 450x600 | RGB | 6 | no | no | no | no | no | no | no | no | no | no | no | yes | (72, 72) | no | no | no |
| no_exif.jpg | 322x466 | RGB | 1 | no | no | no | no | no | no | no | no | yes | yes | 1 | yes | (300, 300) | yes | no | no |
| portrait_8.jpg | 600x450 | RGB | 8 | no | no | no | no | no | no | no | no | no | no | no | yes | (72, 72) | no | no | no |
| thirdparty_googleAI_special-education.jpg | 1024x1024 | RGB | 1 | no | no | no | no | no | no | no | no | Picasa | no | 1 | no | (72, 72) | yes | yes | yes |

(The table's "yes" in a text column means a non-empty string; "Flash" and "ISO" show raw EXIF values. Run `inspect_meta.py <file>` for the full A/B/C listing; full output for all files in `out_all.txt`.)

Observations from the table:
- **FocalLengthIn35mmFilm** (the useful, sensor-independent number) is present in only 5 of 21 files: `32-lens_data` (Nikon D300, 105 mm -> 157), `DSCN0010` (Nikon P6000, 24 -> 112), `Nikon_D70` (100 -> 150), `Panasonic_DMC-FZ30` (14.1 -> 82), `iphone_hdr_YES` (iPhone 6, 4.15 -> 57). It is absent from Canon 40D, Pentax K10D, Sony HDR-HC3, Nokia 8.3 5G, Jolla even though `FocalLength` is there, and from every PNG.
- **Real phone/camera files with no ICC profile are the norm**: iPhone 6, Nokia 8.3, Jolla, Nikon P6000 have no ICC; they carry only EXIF `ColorSpace=1` (sRGB), or nothing (Nokia, Jolla: no ColorSpace either). So "no profile" must default to sRGB by convention; that is a policy, not a fact in the file.
- **Non-sRGB profile exists in the wild**: `landscape_6/portrait_8` carry "Generic RGB Profile" (Apple). Converting that to sRGB with `ImageCms.profileToProfile` changed pixels by mean 12.4 / max 26 (of 255), i.e. visibly. So ICC handling matters for colour checks.
- **DPI is noise**: values 72/240/300/350 appear arbitrarily, PNGs have none. Do not use it for any check.
- **Software** is filled by editors (GIMP, Photoshop, Picasa); it is a weak "was edited" hint, easily removed or faked.
- **EXIF can lie / be stale**: `no_exif.jpg` (name suggests none) actually has Orientation, DateTime, ICC and an XMP packet.
- **XMP DigitalSourceType** present in only 1 file (the AI-edited one); C2PA present in 5 (4 fixtures + that file).

## Pillow `getexif()` and the Exif sub-IFD: verified
On `Nikon_D70.jpg`: top-level `getexif()` tag ids = `0x10f Make, 0x110 Model, 0x112 Orientation, 0x11a/0x11b X/YRes, 0x128 ResUnit, 0x131 Software, 0x132 DateTime, 0x8769 (pointer)`. `FocalLength` (0x920A): **not** in top-level (False), **is** in `getexif().get_ifd(0x8769)` (True). The legacy private `im._getexif()` flattens and does have it. GPS tags need `get_ifd(0x8825)` (worked on DSCN0010). So: FNumber, ExposureTime, ISO, Flash, FocalLength, FocalLengthIn35mmFilm, ColorSpace, ExifImageWidth are all in the Exif sub-IFD; Make, Model, Orientation, Software, DateTime, X/YResolution are in IFD0. Do not assume; look in both.

## 35 mm-equivalent focal length when only FocalLength is present
- Formula: `f35 = f_actual x 36 / sensor_width_mm` (equivalently the crop factor). **It needs the physical sensor width** (or crop factor).
- Where the sensor size could come from, in order of reliability: (1) EXIF `FocalLengthIn35mmFilm` (read directly); (2) EXIF `FocalPlaneXResolution` + `FocalPlaneResolutionUnit` + original pixel width: `sensor_w = px_width / res x unit_mm`; (3) a Make+Model lookup table (not in the file; we would have to curate it, and phones have several cameras per Model, EXIF does not say which lens, though FocalLength helps disambiguate).
- Tested path (2): it **failed on resized files**. `Canon_40D.jpg` (resized to 100 px by GIMP) has FocalPlaneXRes still describing the original 3888-px sensor read-out but `ExifImageWidth` rewritten to 100, so sensor_w = 0.57 mm: nonsense, my plausibility check rejected it. `c2pa_A.jpg` (Canon Rebel, 1024 px) gave sensor_w = 5.51 mm and "320 mm" which passes a loose sanity check but is almost certainly wrong (an APS-C Canon is ~22 mm wide): I did not verify the true value. Conclusion: path (2) is unreliable after any resize/edit; use it only with a tight plausibility window and ideally only when the file is unedited.
- Phones that wrote no tag (Nokia 8.3: 2.75 mm, Jolla: 4.0 mm) were **not computable** from the file alone. Generally: not possible without a sensor database; with one, good for mainstream cameras only. Recommendation: treat 35 mm focal length as "present or unknown", do not synthesise it.

## Does `ImageOps.exif_transpose` change dimensions? Observed
Using the 8 `landscape_N.jpg` files (all stored as 600x450 or 450x600):
- Orientation 1-4: size unchanged (600x450). Orientations 5-8: raw size (450, 600), after `exif_transpose` (600, 450). So yes, it swaps width/height for orientations 5-8 (the 90-degree cases), and then the returned image has the Orientation tag removed. For Orientation 1 it returns an unmodified copy (tag still 1).
- Therefore: record raw `im.size` AND post-transpose size; compute aspect ratio/megapixels (and any resolution check) after `exif_transpose`, otherwise portrait phone photos are misread as landscape.

## Does re-saving drop EXIF by default? Observed
Yes, and ICC too: for Nikon_D70, iPhone, landscape_6, a plain `im.save(buf, 'JPEG')` gave `exif tags=0, icc=False, xmp=False`; passing `exif=` / `icc_profile=` explicitly restored them (9/11/5 tags; ICC kept where it existed). A PNG save of a JPEG also produced 0 EXIF tags. **Caveat:** dropping ICC silently re-labels a Generic-RGB image as sRGB (colour shift of mean 12/255 as measured). Safe derivative recipe: `exif_transpose` -> convert to sRGB with `ImageCms` if the source profile is not sRGB -> save without EXIF (optionally embed an sRGB profile). Also: Pillow re-save **destroys the C2PA manifest** (`ManifestNotFound: no JUMBF data found` on a re-saved `A.jpg`), so read C2PA from the original bytes, never the derivative.

## Real AI-generated sample with IPTC DigitalSourceType: found, with caveats
- c2pa-python / c2pa-rs fixtures: `C.jpg` carries a C2PA action `c2pa.created` with `digitalSourceType ...algorithmicMedia`, but that is a test image, not really AI-generated. No genuine AI sample in those repos.
- GitHub code search for `trainedAlgorithmicMedia` found a public repo file `Drgblack/zaza-draft-website-v0-3g:public/videos/special-education.jpg` (no licence on repo; **I used it locally only, do not redistribute or commit it**). The committed bytes were text-corrupted (UTF-8 BOM and mangled bytes); I repaired it (strip BOM, decode UTF-8, re-encode cp1252/latin-1) enough for Pillow to decode (1024x1024). Parsed results: XMP `Iptc4xmpExt:DigitalSourceType = http://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia`, `photoshop:Credit = "Edited with Google AI"`, C2PA claim generator "Google C2PA Core Generator Library", issuer "Google LLC", 3 manifests, actions include `c2pa.edited` (description "Added imperceptible SynthID watermark", digitalSourceType `trainedAlgorithmicMedia`). C2PA validation reported **Invalid**, almost certainly because of the byte corruption/my repair, so the validity result is NOT evidence about Google's signatures.
- Take-away: Google-generated/edited images do carry both IPTC XMP DigitalSourceType and C2PA. Both are trivially strippable (any re-save or screenshot), so "absent" proves nothing; "present" is a strong positive signal.

## Security: which fields are free text vs numeric/enumerated
| Free-text strings (treat as untrusted, never put in a prompt unescaped; could carry injection text) | Numeric / enumerated / structured |
|---|---|
| EXIF: Make, Model, Software, ImageDescription, UserComment, Artist, Copyright, XPComment/XPTitle/XPAuthor/XPKeywords, MakerNote (binary blob, may contain strings), LensModel, DocumentName, GPS ProcessingMethod/AreaInformation | EXIF: Orientation (1-8), FocalLength, FocalLengthIn35mmFilm, FNumber, ExposureTime, ISO, Flash (bit field), ColorSpace (1/65535), X/YResolution, ResolutionUnit |
| EXIF DateTime* (formatted string, but fixed format: validate with strict parser; reject otherwise) | GPS lat/long/altitude (rationals; also privacy-sensitive: strip) |
| ICC profile description / copyright (text inside profile) | Decoded width, height, mode, format, bit depth |
| XMP: CreatorTool, dc:title, dc:description, dc:creator, dc:rights, photoshop:Credit, keywords, history, and any custom namespace | XMP DigitalSourceType: a URI, but **match against the fixed IPTC vocabulary allow-list**, ignore unknown values |
| IPTC-IIM: caption, headline, keywords, byline | C2PA: signature validity (bool), action names/ digitalSourceType (match to allow-list) |
| C2PA: claim_generator, title, issuer, signer common name, assertion labels/descriptions (e.g. "Added imperceptible SynthID watermark"), ingredient titles | |
| File name, PNG tEXt/iTXt/zTXt chunks (arbitrary key/values) | |

Policy: the verdict logic should consume only the right-hand column (after validation); the left column is for display in the UI (escaped) or audit, and must not be concatenated into an LLM prompt. Real files in my samples had free-text in Software, Make/Model, XMP description/title (BlueSquare: "Blue Square Test File..."), and C2PA description strings, so these are not hypothetical.

## Implementation notes
- Libraries used successfully: Pillow (EXIF, ICC, XMP via `getxmp()`, decoded properties), ImageCms (profile description, conversion), c2pa-python (manifest JSON, validation state, actions), ExifRead (installed, not needed beyond Pillow in tests). Pillow reads all the EXIF tags listed; ExifRead is only needed for MakerNote-level extras (not tested here).
- Note: Pillow reports a 16-bit grayscale PNG as mode `I;16`, but I did not test 16-bit RGB PNG (Pillow's behaviour there is not verified by me), so read PNG IHDR/`tifffile`-style headers if bit depth matters.


# PART B: licence and feasibility of specialist models

Method: `gh api repos/...`, LICENSE files and README text, HF `api/models/<id>`. I did NOT run any of these models, so accuracy and speed claims are from READMEs only. "Last commit" = latest commit date from the API (today 2026-10-01).

## B1. Single-image camera / perspective estimation

| Model | Outputs | Code licence | Weights licence | Size / hardware | Last commit | Stars | Permissive and usable for open source? |
|---|---|---|---|---|---|---|---|
| **cvg/GeoCalib** (ECCV 2024) | gravity direction (-> pitch and roll), focal length / vertical FoV, optional distortion k1/k2, uncertainties; pinhole, simple_radial, radial, simple_divisional camera models; can take priors | Apache-2.0 (GitHub API confirmed) | **CC-BY-4.0** (README "License" section; trained on OpenPano, built from Laval Indoor HDR etc. with the authors' permission) | Release v1.0 tarballs ~116 MB each (pinhole, distorted); PyTorch + kornia, MSCAN-B backbone; has CPU fallback in code (`cuda if available else cpu`) | 2026-06-28 | 928 | **Yes** (attribution needed). Small caveat: the MSCAN-B ImageNet init weights used only for training come from a Tsinghua cloud link, licence not stated. Inference uses their released weights. |
| **alexvbogdan/DeepCalib** | focal length + radial distortion (xi) from a single image; no pitch/roll/gravity | **No licence file** (GitHub: none) | Google Drive link, no licence | Inception-v3; Keras 2.1 / TensorFlow 1.4 (obsolete stack) | 2025-08-19 | 403 | **No** (no licence = all rights reserved; also outdated stack and no gravity) |
| **jinlinyi/PerspectiveFields** (CVPR 2023) | per-pixel up-vector and latitude field; derives roll, pitch, FoV | Adobe Research License: noncommercial only, **no redistribution** (read `LICENSE`) | same | n/a | 2024-11-02 | 317 | **No** |
| **microsoft/MoGe (MoGe-2)** | metric point map, depth, normals, **camera FoV / intrinsics**; no gravity directly (pitch could be derived from a fitted ground plane, my inference, untested) | MIT (+ Apache-2.0 for the bundled DINOv2); GitHub shows NOASSERTION only because of the mixed licence file | HF `Ruicheng/moge-2-vitl`, `-vitb-normal`, `-vits-normal`: card says **MIT** | ViT-L/B/S (vitl is a few hundred M params; I did not measure) | 2026-09-09 | 2993 | **Yes** for FoV; indirect for pitch/roll. Training data licensing not checked. |
| **zhou13/neurvps** | vanishing points (calibrated, needs known focal length) | MIT | HF `yichaozhou/neurvps` (licence not checked) | n/a | 2025-08-08 | 201 | **Unclear** (code yes; weights licence unchecked); not a direct pitch/roll estimator |
| **vislearn/ngdsac_horizon** | horizon line only (-> roll, with intrinsics -> pitch) | BSD-3-Clause | trained on HLW dataset, weights licence not stated | small CNN | 2022-09-06 | 41 | **Unclear** (code yes; weights/dataset licence not stated; old) |
| **cvg/VP-Estimation-with-Prior-Gravity** | solvers for vanishing points given a gravity prior (geometry, no learning) | MIT | n/a | CPU | 2024-11-06 | 112 | Yes, but needs gravity as input (GeoCalib supplies it) |
| apple/ml-depth-pro (found, FYI) | metric depth + focal length | GitHub NOASSERTION (Apple ASCL) | Apple sample-code licence (research-oriented, not verified in detail) | | 2026-09-11 | 5734 | **Unclear/likely no**; not pursued |

Recommendation: **GeoCalib is the only candidate that cleanly outputs camera pitch, roll and FoV with permissive code and weights.** MoGe-2 (MIT) is a complementary cross-check for FoV. GeoCalib is trained mostly on indoor and outdoor panoramic crops; reliability on stylised or heavily cropped brand photography is untested by me.

## B2. Image manipulation / splicing / retouching localization

Important framing: all of these are trained for splicing, copy-move, removal/inpainting (some also AI-generated edits). None is designed for "was this beauty-retouched / colour-graded / filtered", which is a global edit. Expect them to be weak on that.

| Model | Outputs | Code licence | Weights licence | Size / hardware | Last commit | Stars | Permissive and usable? |
|---|---|---|---|---|---|---|---|
| **grip-unina/TruFor** (CVPR 2023) | anomaly localization map, confidence map, global integrity score | `LICENSE.txt`: "informational and nonprofit purposes only; any use for industrial or profit-oriented activities is expressly prohibited" (GitHub API: none detected; bundled CMX component is MIT) | same non-commercial terms; weights zip (`TruFor_weights.zip`) is 260,878,690 bytes (HEAD request) | PyTorch, Docker, GPU or CPU (`-gpu -1`) | 2025-05-29 | 281 | **No** |
| **dong03/MVSS-Net** (ICCV 2021, TPAMI 2022) | pixel mask + image-level score | **None** (no LICENSE file) | Google Drive / Baidu, no licence | ResNet-50 FCN | 2023-03-13 | 334 | **No** (unlicensed) |
| **mjkwon2021/CAT-Net** (v2, IJCV) | tamper localization map, handles double-JPEG compression traces | No LICENSE file for the project (GitHub: NOASSERTION; the only `LICENSE` file is HRNet's MIT). README "License" section updated **2026-08-05**: weights and tampCOCO/compRAISE datasets relaxed to **CC-BY-4.0**, code to **Apache-2.0** | CC-BY-4.0 per README (Google Drive) | HRNet-W48 two-stream, GPU recommended (config `GPU=(0,)`) | 2026-08-05 | 317 | **Yes, with verification**: the grant exists only as a README statement 8 weeks old and the repo has no LICENSE file; ask the author to add one or archive the statement. Dataset image copyrights (COCO/RAISE) remain the user's responsibility per the README. |
| **proteus1991/PSCC-Net** (TCSVT 2022) | multi-scale localization masks + detection score | MIT (LICENSE file) | `.pth` files are committed in the repo (HRNet 8.3 MB, NLCDetection 2.9 MB, Detection head 3.7 MB; ~15 MB total) so covered by the repo's MIT in practice, not separately stated | small, HRNet-based; GPU or CPU | 2023-04-20 | 147 | **Yes, likely** (MIT; trained on synthetic data from MS COCO, USCISI-CMFD, RFR-Net inpainting; dataset licences not audited). Old (2023). |
| **ISICV/ManTraNet** (CVPR 2019) | manipulation trace map | README: "academic or non-commercial purposes only", commercial licence via USC Stevens | same | TF/Keras, 5 `.h5` weight files ~15 MB each | 2020-04-28 | 300 | **No**. Community PyTorch ports exist (e.g. SunnyHaze/ManTraNet-Pytorch is Apache-2.0 per GitHub) but they re-implement the same weights, so the USC restriction on the original weights likely carries over: unclear, treat as no. |
| **SunnyHaze/IML-ViT** (2023) | localization mask | MIT | checkpoints on Google Drive, no licence stated; the model is fine-tuned from **MAE ViT-B**, and `facebookresearch/mae` is **CC-BY-NC 4.0** | ViT-B, 1024x1024 input, GPU | 2025-06-29 | 310 | **Unclear, probably no** (NC-licensed init weights; derivative status of fine-tuned weights untested legally) |
| **scu-zjz/Mesorch** (AAAI 2025) | localization mask, multi-scale/ frequency | MIT | download link in README; training uses **SegFormer mit-b3** ImageNet init, HF `nvidia/mit-b3` has license `other` (NVIDIA Source Code License, non-commercial) | GPU | 2026-09-04 | 107 | **Unclear** |
| **scu-zjz/SparseViT** (AAAI 2025) | localization mask, ViT with sparse attention | repo marked CC-BY-4.0 on GitHub | checkpoints on Google Drive; Uniformer pretrained weights | GPU | 2026-09-04 | 111 | **Unclear** (CC-BY-4.0 on code is unusual; no explicit weights licence) |
| scu-zjz/IMDLBenCo, ForensicHub | benchmarking frameworks that wrap many of the above | CC-BY-4.0 (GitHub) | per-model | | 2026-09-04 | 319 / 229 | Framework only: each wrapped model keeps its own licence |
| **zhipeixu/FakeShield** | VLM-based detection + explanation + mask (LLaVA + SAM) | Apache-2.0 | HF `zhipeixu/fakeshield-v1-22b` card: apache-2.0; but ~44 GB of storage, and it builds on LLaVA / SAM / Llama-2 style components whose licences apply | very heavy (22B, multi-GPU) | 2026-02-21 | 627 | **Unclear**, and too heavy for our use |
| KahimWong/ADCD-Net | localization, robust to compression/ rescaling | MIT | not checked | | 2026-08-28 | 31 | **Unclear** (not examined in detail) |

HF search (`forgery`, `tamper`, `manipulation localization`) returned only small, no-licence or unvetted personal models; I found no HF-hosted, permissively licensed, well-known localization model. `benjaik/trufor-ph2` is TruFor and carries licence `other`.

Recommendation: the realistic permissive options are **CAT-Net (verify the new licence)** and **PSCC-Net (MIT, old, small)**; every other well-known model (TruFor, MVSS-Net, ManTraNet) is a no. None has been run by me; run a small trial on our own images (including genuinely retouched brand photos) before relying on them. For the project's weak spots, global edits and retouching will probably not be detectable by these.

## Caveats
- Licence reading is not legal advice; weights licences were taken from README/model-card text. Training-data licences were not audited for any model.
- Star counts and dates are from the GitHub API on 2026-10-01.
