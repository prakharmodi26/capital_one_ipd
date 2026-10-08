# Unsplash Lite Dataset (local setup)

We use the Unsplash Lite Dataset as a source of real-world test photos for experimenting with the image analysis pipeline. The dataset is not part of the application, and it is never committed to this repository.

## What it contains

The dataset is metadata only, as tab-separated files. It does **not** contain image files. Each photo has a `photo_image_url` that the image is downloaded from, and that URL accepts resizing parameters (for example `?w=1600&fm=jpg&q=85`).

| File | Contents |
| --- | --- |
| `photos.tsv000` | One row per photo (about 25,000): image URL, size, aspect ratio, EXIF camera settings, location, AI description |
| `keywords.tsv000` | Tags per photo, with AI confidence scores and whether a human added the tag |
| `colors.tsv000` | Major colors per photo: hex code, CSS color name, coverage, and score |
| `collections.tsv000` | Collections and topics each photo belongs to |
| `conversions.tsv000` | Search keywords that led to downloads (large, not currently used) |

All files join on `photo_id`. Full field descriptions are in `DOCS.md` inside the dataset.

## Setup

1. Download the Lite dataset from the official repository: <https://github.com/unsplash/datasets> (direct link: <https://unsplash.com/data/lite/latest>). Downloading it means agreeing to the dataset terms in `TERMS.md`.
2. From the repo root, unzip it into `data/unsplash`:

   PowerShell:

```powershell
   New-Item -ItemType Directory -Force data\unsplash
   Expand-Archive "$HOME\Downloads\unsplash-research-dataset-lite-latest.zip" -DestinationPath data\unsplash
```

   macOS or Linux:

```bash
   mkdir -p data/unsplash
   unzip ~/Downloads/unsplash-research-dataset-lite-latest.zip -d data/unsplash
```

3. Check that `data/unsplash` contains `DOCS.md`, `README.md`, `TERMS.md`, and the five `.tsv000` files.
4. Run `git status` and confirm nothing under `data/` appears. The `data/` folder is listed in `.gitignore`.

## Usage rules

The Lite dataset allows commercial use, including storing the images and using them internally. Its terms also prohibit publishing, redistributing, or disclosing the data without Unsplash's written permission, and publishing comparisons between this dataset and other datasets. For this project, that means:

- Never commit dataset files or downloaded images to Git. Commit only scripts.
- Don't include dataset images or data in anything shared outside the team without checking first.

Read `TERMS.md` in the dataset for the full terms.