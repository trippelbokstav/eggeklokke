#!/usr/bin/env python3
"""Trace a black line drawing on white into a graph of straight segments, following the strokes themselves.

Unlike trace-dots.py it does not need dots at the corners: it thins the ink to a one-pixel skeleton,
walks it between junctions and ends, and simplifies each stroke to straight segments (Douglas-Peucker).
Writes JSON { "w", "h", "nodes": [[x, y], ...], "edges": [[i, j], ...] } and an overlay PNG to check by eye.

usage: trace-lines.py in.png out.json [--eps PX] [--merge PX] [--min-len PX] [--overlay out.png]
"""
import argparse
import json

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd
from skimage.morphology import skeletonize

ap = argparse.ArgumentParser()
ap.add_argument('src')
ap.add_argument('out')
ap.add_argument('--eps', type=float, default=6, help='how far a straight segment may stray from the stroke (px)')
ap.add_argument('--merge', type=float, default=12, help='merge corners closer than this (px)')
ap.add_argument('--min-len', type=float, default=14, help='drop loose strokes shorter than this (px)')
ap.add_argument('--overlay')
a = ap.parse_args()

g = np.asarray(Image.open(a.src).convert('L'))
ink = g < 140
ink = nd.binary_closing(ink, iterations=1)
sk = skeletonize(ink)
H, W = sk.shape

# Neighbours on the skeleton (8-connected)
OFF = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
pix = set(zip(*np.nonzero(sk)))


def nbrs(p):
    y, x = p
    return [(y + dy, x + dx) for dy, dx in OFF if (y + dy, x + dx) in pix]


deg = {p: len(nbrs(p)) for p in pix}
# Key points: ends (1 neighbour) and junctions (3 or more); junction pixels that touch are one junction
keyp = {p for p, d in deg.items() if d != 2}

# Walk every stroke from a key point to the next key point
seen_edges = set()
strokes = []
for k in keyp:
    for n in nbrs(k):
        if (k, n) in seen_edges:
            continue
        path = [k, n]
        seen_edges.add((k, n)); seen_edges.add((n, k))
        prev, cur = k, n
        while cur not in keyp:
            nx = [q for q in nbrs(cur) if q != prev and (cur, q) not in seen_edges]
            if not nx:
                break
            nxt = nx[0]
            seen_edges.add((cur, nxt)); seen_edges.add((nxt, cur))
            prev, cur = cur, nxt
            path.append(cur)
        strokes.append(path)
# Loops with no key point at all (a closed ring)
left = pix - {p for s in strokes for p in s}
while left:
    start = next(iter(left))
    path, prev, cur = [start], None, start
    while True:
        nx = [q for q in nbrs(cur) if q != prev and q in left and q not in path]
        if not nx:
            break
        prev, cur = cur, nx[0]
        path.append(cur)
    path.append(start)
    left -= set(path)
    strokes.append(path)


def rdp(pts, eps):
    pts = np.asarray(pts, float)
    if len(pts) < 3:
        return pts
    a_, b_ = pts[0], pts[-1]
    d = b_ - a_
    L = np.hypot(*d)
    if L < 1e-9:
        dist = np.hypot(*(pts - a_).T)
    else:
        dist = np.abs(d[0] * (pts[:, 1] - a_[1]) - d[1] * (pts[:, 0] - a_[0])) / L
    i = int(np.argmax(dist))
    if dist[i] > eps:
        return np.vstack([rdp(pts[:i + 1], eps)[:-1], rdp(pts[i:], eps)])
    return np.vstack([a_, b_])


nodes = []


def node(x, y):
    for i, (nx_, ny_) in enumerate(nodes):
        if (nx_ - x) ** 2 + (ny_ - y) ** 2 < a.merge ** 2:
            return i
    nodes.append([x, y])
    return len(nodes) - 1


edges = set()
for s in strokes:
    xy = [(x, y) for y, x in s]
    length = sum(np.hypot(xy[i + 1][0] - xy[i][0], xy[i + 1][1] - xy[i][1]) for i in range(len(xy) - 1))
    ends = [deg.get(s[0], 2), deg.get(s[-1], 2)]
    if length < a.min_len and 1 in ends:
        continue  # a little spur, not a line
    simp = rdp(xy, a.eps)
    ids = [node(float(x), float(y)) for x, y in simp]
    for i, j in zip(ids, ids[1:]):
        if i != j:
            edges.add((min(i, j), max(i, j)))

used = sorted({k for e in edges for k in e})
idx = {k: n for n, k in enumerate(used)}
out = {
    'w': W, 'h': H,
    'nodes': [[round(nodes[k][0], 1), round(nodes[k][1], 1)] for k in used],
    'edges': [[idx[i], idx[j]] for i, j in sorted(edges)],
}
json.dump(out, open(a.out, 'w'))
dg = np.bincount(np.array(out['edges']).ravel(), minlength=len(used))
print(f"{a.src}: nodes={len(used)} edges={len(out['edges'])} odd={(dg % 2).sum()}")

if a.overlay:
    im = Image.open(a.src).convert('RGB')
    im = Image.blend(im, Image.new('RGB', im.size, 'white'), 0.65)
    d = ImageDraw.Draw(im)
    for i, j in out['edges']:
        d.line([tuple(out['nodes'][i]), tuple(out['nodes'][j])], fill=(226, 104, 10), width=3)
    for x, y in out['nodes']:
        d.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(29, 43, 216))
    im.save(a.overlay)
