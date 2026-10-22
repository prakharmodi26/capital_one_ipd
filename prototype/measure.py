"""Plain-code pixel measurements, adapted from the validated scout module (scout-pixels-1).

Differences from the scout version: it measures the SAME prepared raster the model receives (EXIF orientation,
ICC to sRGB, alpha on white are done once in imageprep.py), and it flags images too small for the size-dependent
metrics. Values describe pixels, never brand compliance. No thresholds. Not sent to the model unless asked.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image
from skimage.color import rgb2lab

VERSION = "scout-pixels-1-proto"
ANALYSIS_SIDE = 512


def _number(x):
    try:
        n = float(x)
        return round(n, 6) if np.isfinite(n) else None
    except (ValueError, TypeError, ZeroDivisionError):
        return None


def measure_image(rgb: Image.Image, prep_info: dict, *, max_side=ANALYSIS_SIDE, brand_palette=None):
    """Return definitions/units alongside every scalar. brand_palette is optional hex list."""
    im = rgb.copy()
    im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)  # downsample only, never upscale
    small = max(rgb.size) < max_side
    prep = {**prep_info, "analysis_size": list(im.size), "analysis_max_side_px": max_side,
            "resize": "downsample_only_lanczos_no_upscale",
            "size_comparable": not small,
            "size_note": ("image is smaller than the analysis size: sharpness, edge and noise values are not "
                          "comparable with larger images" if small else "analysis size reached")}
    arr = np.asarray(im, dtype=np.float64) / 255
    lab = rgb2lab(arr)
    light, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    gray = (light * 2.55).astype(np.float64)
    hsv = cv2.cvtColor(arr.astype('float32'), cv2.COLOR_RGB2HSV)
    chroma = np.hypot(a, b)
    lap = cv2.Laplacian(gray, cv2.CV_64F, ksize=1)
    gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
    edges = cv2.Canny(np.uint8(np.clip(gray, 0, 255)), 100, 200)
    values = {}

    def add(key, value, unit, definition, limitation):
        values[key] = {'value': _number(value), 'unit': unit,
                       'definition': definition, 'limitation': limitation}

    add('lightness_mean', light.mean(), 'CIELAB L* (0..100)',
        'Arithmetic mean perceptual lightness of the analyzed whole raster, D65 sRGB.',
        'Bright objects/backgrounds raise this; does not identify natural lighting or mood.')
    add('lightness_median', np.median(light), 'CIELAB L* (0..100)',
        'Median perceptual lightness over all analyzed pixels.', 'Not an exposure recommendation.')
    add('near_black_fraction', (light <= 5).mean(), 'fraction (0..1)',
        'Share of analyzed pixels with CIELAB L* <= 5.',
        'Near-black pixels are not proof of crushed camera shadows; black objects count.')
    add('near_white_fraction', (light >= 95).mean(), 'fraction (0..1)',
        'Share of analyzed pixels with CIELAB L* >= 95.',
        'Near-white pixels are not proof of blown highlights; white objects and alpha background count.')
    add('contrast_p95_minus_p05', np.percentile(light, 95)-np.percentile(light, 5), 'L* units',
        '95th minus 5th percentile whole-raster lightness.', 'Scene content and cropping change this; not harsh-light detection.')
    add('contrast_rms_lightness', light.std(), 'L* standard deviation',
        'Standard deviation of whole-raster lightness around its mean.', 'Content dependent; not a quality score.')
    add('sharpness_laplacian_variance', lap.var(), 'squared 8-bit-equivalent L* response',
        'Variance of 3x3-neighborhood discrete Laplacian on L* scaled to 0..255 at the reported analysis size.',
        'Texture, noise and resolution raise it; no universal blur threshold; no semantic subject localization.')
    add('sharpness_tenengrad', (gx*gx+gy*gy).mean(), 'squared Sobel response',
        'Mean squared 3x3 Sobel gradient magnitude on L* scaled to 0..255.',
        'Alternative edge-strength measure; texture/noise/size confounded, not focus confidence.')
    h2,w2 = arr.shape[0]//2*2,arr.shape[1]//2*2
    hh = arr[:h2:2,:w2:2]-arr[1:h2:2,:w2:2]-arr[:h2:2,1:w2:2]+arr[1:h2:2,1:w2:2]
    sigma = np.median(np.abs(hh-np.median(hh,axis=(0,1))),axis=(0,1)).mean() / (2*.67448975) if hh.size else None
    add('noise_haar_mad_rgb', sigma, 'sRGB channel scale (0..1)',
        'Median absolute deviation of 2x2 diagonal Haar differences divided by 2 and Gaussian MAD constant.',
        'Texture, sharpening, compression and resizing bias this; not measured sensor noise.')
    rg = (arr[..., 0]-arr[..., 1])*255
    yb = (.5*(arr[..., 0]+arr[..., 1])-arr[..., 2])*255
    add('colorfulness_rg_yb', np.hypot(rg.std(), yb.std())+.3*np.hypot(rg.mean(), yb.mean()), 'opponent-channel index (8-bit RGB)',
        'Opponent-channel spread plus 0.3 times opponent-channel mean magnitude.', 'Not color harmony, brand fit, or perceived oversaturation.')
    add('saturation_mean', hsv[..., 1].mean(), 'HSV saturation (0..1)',
        'Mean HSV saturation in encoded sRGB.', 'Dark colors can have high saturation; not a brand limit.')
    add('chroma_mean', chroma.mean(), 'CIELAB C*ab units', 'Mean sqrt(a*^2+b*^2) over analyzed pixels.', 'Chroma varies with color and lightness, not a quality score.')
    add('chroma_p95', np.percentile(chroma, 95), 'CIELAB C*ab units', '95th percentile CIELAB chroma.', 'Not a guideline threshold.')
    add('chroma_above_50_fraction', (chroma > 50).mean(), 'fraction (0..1)', 'Share of pixels with CIELAB chroma > 50.', '50 is an experimental descriptive cutoff, not a Capital One requirement.')
    for axis, data in [('a', a), ('b', b)]:
        add(f'color_cast_mean_{axis}', data.mean(), f'CIELAB {axis}* units',
            f'Whole-raster average {axis}* opponent coordinate.', 'Scene color composition dominates; not a white-balance error estimate.')
    neutral = (chroma < 12) & (light > 20) & (light < 95)
    add('near_neutral_pixel_fraction', neutral.mean(), 'fraction (0..1)',
        'Share with chroma < 12 and 20 < L* < 95.', 'Heuristic neutral candidates may be colored surfaces; cannot establish illumination.')
    selected_hue = hsv[..., 0][(hsv[..., 1] > .15) & (hsv[..., 2] > .1)]
    hist = np.histogram(selected_hue, bins=12, range=(0, 360))[0].astype(float)
    hist = hist / max(1, hist.sum())
    add('hue_occupied_bins', (hist >= .03).sum(), 'count of 30-degree hue bins (0..12)',
        'Number of 12 hue bins carrying >= 3% of saturated nonblack pixels.', 'Binning/threshold dependent; no harmony or clash judgment.')
    add('hue_circular_spread', 1-abs(np.mean(np.exp(1j*np.deg2rad(selected_hue)))) if selected_hue.size else 0,
        'circular variance (0..1)', '1 minus length of mean hue unit vector for saturation > .15 and value > .1.',
        'Opposite complementary hues can have high spread; not disharmony.')
    add('edge_density', (edges > 0).mean(), 'fraction (0..1)',
        'Share marked by Canny edges at thresholds 100/200 on analyzed 8-bit-equivalent L*.',
        'Fine detail/text/noise inflate it; blur reduces it; does not count objects or semantic clutter.')
    ncomp, _, stats, _ = cv2.connectedComponentsWithStats((edges > 0).astype('uint8'))
    add('edge_component_count', (stats[1:, cv2.CC_STAT_AREA] >= 8).sum() if ncomp > 1 else 0, 'count',
        'Count of connected Canny-edge components with at least 8 pixels.',
        'Experimental segment proxy only; not semantic segments and highly scale dependent.')
    saliency_ok, sal = cv2.saliency.StaticSaliencySpectralResidual_create().computeSaliency(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR))
    sal = np.clip(sal.astype(float), 0, None) if saliency_ok else np.zeros(light.shape)
    mass = sal.sum()
    if mass > 1e-12:
        yy, xx = np.indices(sal.shape)
        weights = sal / mass
        cx = (weights * xx / max(1, sal.shape[1]-1)).sum()
        cy = (weights * yy / max(1, sal.shape[0]-1)).sum()
        center_distance = np.hypot(cx-.5, cy-.5)/np.sqrt(.5)
        topn = max(1, int(sal.size*.1))
        top_share = np.partition(sal.ravel(), -topn)[-topn:].sum()/mass
    else:
        cx = cy = center_distance = top_share = None
    add('saliency_center_x', cx, 'normalized x (0 left..1 right)', 'Center of mass of spectral-residual saliency.', 'Low-level contrast proxy; not human gaze, subject center, or correct balance.')
    add('saliency_center_y', cy, 'normalized y (0 top..1 bottom)', 'Center of mass of spectral-residual saliency.', 'Not a subject detector.')
    add('saliency_center_distance', center_distance, 'normalized distance (0 center..1 corner)', 'Distance of saliency mass center from frame center.', 'Centered does not mean well composed; symmetric clutter also centers.')
    add('saliency_top10_mass_fraction', top_share, 'fraction (0..1)', 'Share of spectral-residual saliency mass in its highest-valued 10% of pixels.', 'Heuristic focal concentration; texture/background often dominate.')
    lines = cv2.HoughLinesP(edges, 1, np.pi/180, threshold=40,
                            minLineLength=max(10, int(min(light.shape)*.2)), maxLineGap=10)
    angles, lengths = [], []
    if lines is not None:
        for x1,y1,x2,y2 in lines.reshape(-1,4):
            angle = (np.degrees(np.arctan2(y2-y1,x2-x1))+90)%180-90
            if abs(angle) <= 30:
                angles.append(angle); lengths.append(np.hypot(x2-x1,y2-y1))
    tilt = None
    if angles:
        order = np.argsort(angles); w = np.asarray(lengths)[order]
        tilt = np.asarray(angles)[order][np.searchsorted(np.cumsum(w), w.sum()/2)]
    add('near_horizontal_line_tilt', tilt, 'degrees (-30..30; positive downward-right)',
        'Length-weighted median orientation of detected long lines within 30 degrees of horizontal.',
        'Null when no qualifying line; lines may be furniture/text, not the horizon or camera roll.')
    grid = []
    for row in range(4):
        for col in range(4):
            tile = lap[row*lap.shape[0]//4:(row+1)*lap.shape[0]//4,
                       col*lap.shape[1]//4:(col+1)*lap.shape[1]//4]
            grid.append({'row':row,'column':col,'laplacian_variance':_number(tile.var()) if tile.size else None})
    tiny = im.copy(); tiny.thumbnail((128,128))
    quant = tiny.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
    pal = quant.getpalette(); counts = sorted(quant.getcolors(), reverse=True)
    palette = []
    for count, idx in counts:
        rgb = pal[3*idx:3*idx+3]
        entry = {'srgb_hex':'#'+''.join(f'{v:02x}' for v in rgb),'fraction':round(count/(tiny.width*tiny.height),6)}
        if brand_palette:
            from skimage.color import deltaE_ciede2000
            brands = np.array([[int(h.lstrip('#')[i:i+2],16) for i in (0,2,4)] for h in brand_palette])/255
            dl = deltaE_ciede2000(rgb2lab(np.array(rgb, dtype=float)[None,None,:]/255)[0,0],rgb2lab(brands[None,:,:])[0])
            entry['nearest_brand_delta_e_2000'] = _number(dl.min())
        palette.append(entry)
    return {'measurement_pack_version': VERSION, 'preprocessing': prep,
            'measurements':values,
            'local_sharpness':{'definition':'4x4 grid of Laplacian variances; rows top-to-bottom; columns left-to-right. Texture/noise confounded; no subject assignment.', 'tiles':grid},
            'dominant_palette':{'definition':'Six median-cut RGB representatives and pixel shares at <=128px. Quantization bins, not semantic object colors.', 'colors':palette,
                                'brand_distance_status':'computed_from_supplied_palette' if brand_palette else 'not_computed_no_authoritative_palette'}}


MODEL_KEYS = ("lightness_mean", "near_black_fraction", "near_white_fraction", "contrast_p95_minus_p05",
              "sharpness_laplacian_variance", "saturation_mean", "chroma_mean", "colorfulness_rg_yb", "edge_density")


def model_block(result: dict) -> dict:
    """Compact block for the optional 'include measurements' toggle: values with units only."""
    m = result["measurements"]
    return {"analysis_size": result["preprocessing"]["analysis_size"],
            "size_comparable": result["preprocessing"]["size_comparable"],
            **{k: {"value": m[k]["value"], "unit": m[k]["unit"]} for k in MODEL_KEYS}}
