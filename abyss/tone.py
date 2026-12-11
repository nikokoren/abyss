"""Display-only tone mapping for dim, unevenly lit cameras on low bit-depth screens.

The published download and QR pages keep the untouched photo. These renditions
only feed the TRMNL device image, which TRMNL still resizes and dithers itself.
Nothing here resizes, crops, denoises or sharpens the frame: each output pixel
is its input pixel through a smoothly varying, location-dependent tone curve.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageOps

# Tuned on Oregon Offshore frames: a bright, hazy centre falling off to a dark
# top edge, with grey animals and red anemones on grey sand. 2-bit screens (OG
# with current firmware, and 1-bit OG as a fallback) get four shades, so they
# need firmer midtone separation than 16-shade 4-bit screens such as TRMNL X.
PROFILES = {
    '4bit': {'flatten': .4, 'max_gain': 1.4, 'clahe_clip': 1.2, 'clahe_tiles': 6, 'black': .5,
             'white': 99.7, 'gamma': 1.0, 'red_accent': .35},
    '2bit': {'flatten': .7, 'max_gain': 1.4, 'clahe_clip': 2.0, 'clahe_tiles': 6, 'black': 4.0,
             'white': 99.5, 'gamma': 1.0, 'red_accent': .5},
}
DEPTHS = tuple(PROFILES)
TONE_REVISION = 3  # Bump when PROFILES or the algorithm change, to republish.
STATS_EDGE = 1024  # Long edge of the statistics copy; output stays full size.


def _luminance(rgb):
    r, g, b = (rgb[..., i] for i in range(3))
    return (.299 * r + .587 * g + .114 * b) / 255


def _stats_copy(gray, edge=STATS_EDGE):
    """Box-averaged copy for estimating illumination and histograms."""
    image = Image.fromarray(gray.astype(np.float32))
    scale = min(1.0, edge / max(image.size))
    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
    return image.resize(size, Image.Resampling.BOX)


def _upsample(small, size):
    return np.asarray(small.resize(size, Image.Resampling.BILINEAR), dtype=np.float32)


def _blur(values, sigma):
    """Separable Gaussian with mirrored edges."""
    radius = max(1, int(3 * sigma))
    kernel = np.exp(-.5 * (np.arange(-radius, radius + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (radius, radius)
        padded = np.pad(values, pad, mode='symmetric')
        values = np.apply_along_axis(np.convolve, axis, padded, kernel, mode='valid')
    return values


def _illumination(gray):
    """Smooth light-falloff field: the camera's lamp, not the scene."""
    # The field is very smooth, so a 128-pixel-wide copy describes it fully.
    small = np.asarray(_stats_copy(gray, 128), dtype=np.float64)
    field = Image.fromarray(_blur(small, max(small.shape) / 10).astype(np.float32))
    return np.maximum(_upsample(field, (gray.shape[1], gray.shape[0])), 1e-3)


def _clahe(values, clip, tiles):
    """Contrast-limited adaptive histogram equalization on [0, 1] floats.

    Tile histograms come from the statistics copy; the per-tile curves are then
    bilinearly blended and applied to every full-resolution pixel.
    """
    height, width = values.shape
    small = np.clip(np.asarray(_stats_copy(values), dtype=np.float32), 0, 1)
    sh, sw = small.shape
    ty, tx = min(tiles, sh), min(tiles, sw)
    bins = 256
    luts = np.empty((ty, tx, bins), dtype=np.float32)
    for j, rows in enumerate(np.array_split(np.arange(sh), ty)):
        for i, cols in enumerate(np.array_split(np.arange(sw), tx)):
            tile = small[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
            hist = np.bincount(np.minimum((tile * bins).astype(int), bins - 1).ravel(),
                               minlength=bins).astype(np.float64)
            limit = max(1.0, clip * tile.size / bins)
            excess = np.maximum(hist - limit, 0).sum()
            hist = np.minimum(hist, limit) + excess / bins
            cdf = np.cumsum(hist)
            luts[j, i] = (cdf - cdf[0]) / max(cdf[-1] - cdf[0], 1e-9)
    # Tile centres in full-resolution coordinates, clamped at the borders.
    gy = np.clip((np.arange(height) + .5) / height * ty - .5, 0, ty - 1)
    gx = np.clip((np.arange(width) + .5) / width * tx - .5, 0, tx - 1)
    y0 = np.minimum(gy.astype(int), ty - 1); y1 = np.minimum(y0 + 1, ty - 1); wy = (gy - y0)[:, None]
    x0 = np.minimum(gx.astype(int), tx - 1); x1 = np.minimum(x0 + 1, tx - 1); wx = (gx - x0)[None, :]
    result = np.empty_like(values, dtype=np.float32)
    band = 256  # Rows per pass keeps peak memory modest on 5344 x 4008 frames.
    for start in range(0, height, band):
        stop = min(start + band, height)
        index = np.minimum((np.clip(values[start:stop], 0, 1) * bins).astype(np.int32), bins - 1)
        rows0, rows1, fy = y0[start:stop, None], y1[start:stop, None], wy[start:stop]
        top = luts[rows0, x0[None, :], index] * (1 - wx) + luts[rows0, x1[None, :], index] * wx
        bottom = luts[rows1, x0[None, :], index] * (1 - wx) + luts[rows1, x1[None, :], index] * wx
        result[start:stop] = top * (1 - fy) + bottom * fy
    return result


def tone_map(image, depth, overrides=None):
    """Grayscale e-paper rendition of ``image`` for a ``'2bit'`` or ``'4bit'`` screen."""
    if depth not in PROFILES:
        raise ValueError(f'Unknown display depth: {depth}')
    p = {**PROFILES[depth], **(overrides or {})}
    rgb = np.asarray(image.convert('RGB'), dtype=np.float32)
    gray = _luminance(rgb)
    if p['red_accent']:
        # Red anemones and shrimp share the sand's luminance; darken warm
        # chroma so they separate in grey without shifting neutral tones.
        r, g, b = rgb[..., 0] / 255, rgb[..., 1] / 255, rgb[..., 2] / 255
        redness = np.clip(r - np.maximum(g, b) - .04, 0, None)
        gray = np.clip(gray - p['red_accent'] * redness, 0, 1)
    if p['flatten']:
        light = _illumination(gray)
        # Cap the lift: the dark water holds mostly drifting particles, and
        # boosting it fully turns them into dither speckle.
        gain = np.clip((float(light.mean()) / light) ** p['flatten'], 1 / p['max_gain'], p['max_gain'])
        gray = gray * gain
    if p['clahe_clip']:
        gray = _clahe(np.clip(gray, 0, 1), p['clahe_clip'], p['clahe_tiles'])
    sample = np.asarray(_stats_copy(gray), dtype=np.float32)
    low, high = np.percentile(sample, [p['black'], p['white']])
    gray = np.clip((gray - low) / max(float(high - low), 1e-3), 0, 1)
    if p['gamma'] != 1:
        gray = gray ** p['gamma']
    return Image.fromarray(np.round(gray * 255).astype(np.uint8))


def display_variants(image, settings):
    """Depth-keyed renditions when a source opts in with ``display_tone``.

    16 shade screens (TRMNL X) always get the adaptive curve. 4 shade screens get
    the same image for ``"adaptive"`` sources (stored once), or the firmer
    lamp-falloff profile for sources that set ``true`` (Oregon Offshore).
    """
    if not settings:
        return {}
    overrides = settings if isinstance(settings, dict) else {}
    four = adaptive_tone(image, **overrides.get('4bit', {}))[0].convert('L')
    two = four if settings == 'adaptive' else tone_map(image, '2bit', overrides.get('2bit'))
    return {'4bit': four, '2bit': two}


def adaptive_tone(image, lo=.5, hi=99.5, target=.45, gmin=.9, gmax=1.5):
    """Percentile stretch, then the gamma that moves the median toward ``target``.

    Returns ``(RGB image, gamma)``. Dark scenes are lifted (up to ``gmax``) and
    bright flat scenes darkened slightly (down to ``gmin``). Colour is kept.
    The curve depends only on pixel value, so it is applied as a 256 entry
    lookup table, which stays cheap on 5344 x 4008 frames.
    """
    rgb = image.convert('RGB')
    histogram = np.asarray(rgb.convert('L').histogram(), dtype=np.float64)
    cdf = np.cumsum(histogram) / histogram.sum()
    level = lambda percent: int(np.searchsorted(cdf, percent / 100)) / 255
    low, high = level(lo), level(hi)
    if high - low < .1:  # Near flat frame: skip the stretch rather than amplify noise.
        low, high = 0., 1.
    median = float(np.clip((level(50) - low) / (high - low), .02, .98))
    gamma = float(np.clip(np.log(median) / np.log(target), gmin, gmax))
    ramp = np.clip((np.arange(256) / 255 - low) / (high - low), 0, 1)
    table = np.round(255 * ramp ** (1 / gamma)).astype(np.uint8).tolist()
    return rgb.point(table * 3), gamma


def simulate_16(image, dither=True):
    """Preview of the TRMNL X panel: 16 greys in steps of 17, returned as ``L``."""
    palette = Image.new('P', (1, 1))
    palette.putpalette([v for i in range(16) for v in (i * 17,) * 3] + [0] * 720)
    method = Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE
    indices = np.asarray(image.convert('L').convert('RGB').quantize(palette=palette, dither=method))
    return Image.fromarray((indices * 17).astype(np.uint8))


def level_stats(image):
    """Share of pixels in the 3 darkest and 6 brightest of 16 levels, and levels used."""
    levels = np.asarray(simulate_16(image, dither=False)) // 17
    share = np.bincount(levels.ravel(), minlength=16) / levels.size
    return {'dark_share': round(float(share[:3].sum()), 4), 'bright_share': round(float(share[10:].sum()), 4),
            'levels_used': int((share > .005).sum())}


def tone_comparison(image, size=(1872, 1404), panel=(624, 468)):
    """Side by side 16 level previews: as published, current ``tone_map``, adaptive curve.

    Returns ``(sheet, report)``. Photo only: no source credit band, no TRMNL resize.
    """
    base = ImageOps.fit(image.convert('RGB'), size, Image.Resampling.LANCZOS)
    adaptive, gamma = adaptive_tone(base)
    variants = [('as published', base.convert('L'), {}),
                ('current tone_map 4bit', tone_map(base, '4bit'), {}),
                (f'adaptive gamma {gamma:.2f}', adaptive, {'gamma': round(gamma, 3)})]
    sheet = Image.new('L', (panel[0] * len(variants), panel[1] + 20), 255)
    draw, report = ImageDraw.Draw(sheet), []
    for i, (label, rendition, extra) in enumerate(variants):
        sheet.paste(simulate_16(rendition).resize(panel, Image.Resampling.BOX), (i * panel[0], 20))
        draw.text((i * panel[0] + 6, 5), f'{label} (16 level, dithered)', fill=0)
        report.append({'variant': label, **extra, **level_stats(rendition)})
    return sheet, report
