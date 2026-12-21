#!/usr/bin/env python3
"""Trace a connect-the-dots drawing (black lines + black dots at the corners, on white) into a graph.

Finds the dots, then tests every pair of nearby dots for a straight black line between them.
Writes JSON: { "w", "h", "nodes": [[x, y], ...], "edges": [[i, j], ...] } and an overlay PNG to check by eye.

usage: trace-dots.py in.png out.json [--merge PX] [--min-comp N] [--overlay out.png]
"""
import argparse
import json

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--merge', type=float, default=10, help='merge dots closer than this (px)')
ap.add_argument('--min-comp', type=int, default=2, help='drop pieces with fewer edges than this')
ap.add_argument('--dot', type=float, default=0, help='dot threshold on the distance transform (0 = auto)')
ap.add_argument('--cov', type=float, default=0.97, help='share of the segment that must be ink')
ap.add_argument('--overlay')
a = ap.parse_args()

g = np.asarray(Image.open(a.src).convert('L')).astype(float)
ink = g < 128
H, W = ink.shape
dt = nd.distance_transform_edt(ink)

# Line half-width: the typical ridge height of the distance transform
ridge = dt[(dt == nd.maximum_filter(dt, 3)) & ink]
half = float(np.median(ridge))
thr = a.dot or max(half * 1.45, half + 1.4)

# Dots: blobs that are clearly thicker than the line
lab, n = nd.label(dt >= thr)
pts = []
for i, sl in enumerate(nd.find_objects(lab), 1):
    m = lab[sl] == i
    w = dt[sl] * m
    yy, xx = np.nonzero(m)
    cy = (yy * w[yy, xx]).sum() / w[yy, xx].sum() + sl[0].start
    cx = (xx * w[yy, xx]).sum() / w[yy, xx].sum() + sl[1].start
    pts.append([cx, cy, float(w.max())])

# Merge dots that sit close together (keeps the bigger one's spot, averaged)
pts.sort(key=lambda p: -p[2])
nodes = []
for x, y, r in pts:
    for nd_ in nodes:
        if (nd_[0] - x) ** 2 + (nd_[1] - y) ** 2 < a.merge ** 2:
            break
    else:
        nodes.append([x, y, r])
P = np.array([[x, y] for x, y, _ in nodes])

# Ink, thickened a little, so a slightly off line still counts
inkish = nd.binary_dilation(ink, iterations=max(1, int(round(half * 0.6))))


def covered(p, q):
    d = np.hypot(*(q - p))
    k = max(8, int(d / 1.5))
    t = np.linspace(0, 1, k)[1:-1]
    xs = np.clip((p[0] + (q[0] - p[0]) * t).round().astype(int), 0, W - 1)
    ys = np.clip((p[1] + (q[1] - p[1]) * t).round().astype(int), 0, H - 1)
    return inkish[ys, xs].mean()


edges = []
N = len(P)
for i in range(N):
    for j in range(i + 1, N):
        p, q = P[i], P[j]
        d = np.hypot(*(q - p))
        if d < 4 or covered(p, q) < a.cov:
            continue
        # No other dot lying on the segment (then it is two edges, not one)
        v = (q - p) / d
        rel = P - p
        along = rel @ v
        off = np.abs(rel @ np.array([-v[1], v[0]]))
        mid = (along > 3) & (along < d - 3) & (off < max(4, half * 1.6))
        mid[[i, j]] = False
        if mid.any():
            continue
        edges.append([i, j])

# Drop little pieces (and dots with no line at all)
par = list(range(N))
def find(x):
    while par[x] != x:
        par[x] = par[par[x]]
        x = par[x]
    return x
for i, j in edges:
    par[find(i)] = find(j)
cnt = {}
for i, j in edges:
    cnt[find(i)] = cnt.get(find(i), 0) + 1
keep_e = [e for e in edges if cnt[find(e[0])] >= a.min_comp]
used = sorted({k for e in keep_e for k in e})
idx = {k: n for n, k in enumerate(used)}
out = {
    'w': W, 'h': H,
    'nodes': [[round(P[k][0], 1), round(P[k][1], 1)] for k in used],
    'edges': [[idx[i], idx[j]] for i, j in keep_e],
}
json.dump(out, open(a.out, 'w'))
deg = np.bincount(np.array(out['edges']).ravel(), minlength=len(used))
print(f"{a.src}: half={half:.1f} thr={thr:.1f} dots={N} -> nodes={len(used)} edges={len(keep_e)} odd={(deg % 2).sum()}")

if a.overlay:
    im = Image.open(a.src).convert('RGB')
    im = Image.blend(im, Image.new('RGB', im.size, 'white'), 0.65)
    d = ImageDraw.Draw(im)
    for i, j in out['edges']:
        d.line([tuple(out['nodes'][i]), tuple(out['nodes'][j])], fill=(226, 104, 10), width=3)
    for x, y in out['nodes']:
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(29, 43, 216))
    im.save(a.overlay)
