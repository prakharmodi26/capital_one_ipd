"""Shared settings for the flawed-copy experiment (Experiment A).

Each flaw targets specific elements. "targets" should drop when the flaw is
added; "unchanged" should stay roughly the same. The first target is the
primary one used for the hit rate. "keywords" are words we expect to see in
Qwen's reasons if it noticed the flaw.

Strength values (per severity):
  blur              Gaussian blur radius in pixels, for a 1024-pixel-wide image
  noise             standard deviation of added grain (0-255 scale)
  underexposed      brightness multiplier (below 1 darkens)
  overexposed       brightness multiplier (above 1 brightens and clips highlights)
  washed_out_color  saturation multiplier (0 = grayscale)
  bad_crop          mild: fraction cut from the left side
                    strong: keep only this fraction of width and height, from the top-left corner
"""

FLAWS = {
    "blur": {
        "targets": ["sharpness"],
        "unchanged": ["color", "composition", "subject"],
        "keywords": ["blur", "blurry", "soft", "out of focus", "unfocused", "fuzzy"],
        "strength": {"mild": 1.0, "strong": 6.0},
    },
    "noise": {
        "targets": ["sharpness"],
        "unchanged": ["color", "composition", "subject"],
        "keywords": ["noise", "noisy", "grain", "grainy", "speckle"],
        "strength": {"mild": 6, "strong": 35},
    },
    "underexposed": {
        "targets": ["contrast_brightness", "quality_of_light"],
        "unchanged": ["composition", "subject"],
        "keywords": ["dark", "underexposed", "dim", "murky", "shadow"],
        "strength": {"mild": 0.8, "strong": 0.3},
    },
    "overexposed": {
        "targets": ["contrast_brightness"],
        "unchanged": ["composition", "subject"],
        "keywords": ["overexposed", "bright", "blown", "washed", "clipped", "harsh"],
        "strength": {"mild": 1.2, "strong": 2.2},
    },
    "washed_out_color": {
        "targets": ["color"],
        "unchanged": ["sharpness", "composition"],
        "keywords": ["muted", "dull", "desaturated", "washed", "faded", "gray", "grey", "lacks"],
        "strength": {"mild": 0.75, "strong": 0.15},
    },
    "bad_crop": {
        "targets": ["composition", "subject"],
        "unchanged": ["sharpness", "color"],
        "keywords": ["crop", "cropped", "cut off", "framing", "framed", "edge", "partial"],
        "strength": {"mild": 0.2, "strong": 0.5},
    },
}

SEVERITIES = ["mild", "strong"]

# Controls: the original rescored (to measure run-to-run noise), and the
# original saved again with no visible change (scores should not move).
CONTROLS = ["original", "resaved"]