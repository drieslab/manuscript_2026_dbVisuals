#!/usr/bin/env python3
"""Lightness and chroma of the inset centroids as drawn in a saved capture.

Usage: python3 scripts/measure_centroid_pixels.py <browser-verification.json> [screenshot.png]

capture_insitu_browser.cjs records where every centroid of the two insets lands
in the screenshot. This reads the PNG at those positions (a 3x3 device-pixel
block at each dot centre) and reports CIELAB lightness L* and chroma C*ab, so
"the dots read as coloured" is a measurement of the rendered image rather than
of the layer buffer. Contrast is the CIE76 colour difference between the dot
centre and the median of a ring just outside the dot, i.e. against whatever
polygon and transcripts surround it. The buffer fill is reported alongside.
"""
import json
import math
import statistics
import sys
from pathlib import Path

from PIL import Image

NEAR_BLACK_L = 25


def lab(rgb):
    """CIELAB (D65) of an sRGB triple on the 0-255 scale."""
    def linear(c):
        c = c / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(float(c)) for c in rgb)
    xyz = ((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047,
           0.2126 * r + 0.7152 * g + 0.0722 * b,
           (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883)
    f = [t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116 for t in xyz]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


def lightness_chroma(rgb):
    L, a, b = lab(rgb)
    return L, math.hypot(a, b)


def summarise(values, contrast=None):
    lightness = [v[0] for v in values]
    chroma = [v[1] for v in values]
    summary = {'median_L': round(statistics.median(lightness), 1), 'min_L': round(min(lightness), 1),
               'near_black_fraction': round(sum(L < NEAR_BLACK_L for L in lightness) / len(values), 4),
               'median_chroma': round(statistics.median(chroma), 1)}
    if contrast:
        summary['median_delta_e_to_surround'] = round(statistics.median(contrast), 1)
        summary['min_delta_e_to_surround'] = round(min(contrast), 1)
    return summary


def mean_rgb(pixels):
    return [sum(p[k] for p in pixels) / len(pixels) for k in range(3)]


def centroid_pixel_summary(report, png):
    image = Image.open(png).convert('RGB')
    scale = report['device_scale_factor']
    result = []
    for inset in report['centroid_pixels']:
        ring_radius = (inset['radius'] + 1.5) * scale
        drawn, fills, contrast = [], [], []
        for dot in inset['dots']:
            cx, cy = round(dot['x'] * scale), round(dot['y'] * scale)
            centre = mean_rgb([image.getpixel((cx + dx, cy + dy)) for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
            ring = [image.getpixel((round(cx + ring_radius * math.cos(t)), round(cy + ring_radius * math.sin(t))))
                    for t in (2 * math.pi * k / 16 for k in range(16))]
            surround = [statistics.median(p[k] for p in ring) for k in range(3)]
            drawn.append(lightness_chroma(centre))
            contrast.append(math.dist(lab(centre), lab(surround)))
            fills.append(lightness_chroma(dot['fill']))
        result.append({'inset': inset['inset'], 'dots': len(drawn),
                       'drawn': summarise(drawn, contrast), 'buffer_fill': summarise(fills)})
    return result


if __name__ == '__main__':
    report_path = Path(sys.argv[1])
    report = json.loads(report_path.read_text())
    png = Path(sys.argv[2]) if len(sys.argv) > 2 else report_path.parent / report['screenshot']
    print(json.dumps(centroid_pixel_summary(report, png), indent=2))
