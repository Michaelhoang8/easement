"""The study area as a coarse sheet, 480 m to a square, for the page where you draw your own line.

    python -m easement draw        after a fetch; writes build/ground.bin and build/ground.json

One byte per square per layer, one layer after another:
    cost of the engineering, environment and community views (sixteenths), flags, what grows there, height (tens of metres), forest (percent)
"""
from __future__ import annotations

import json

import numpy as np

from . import config as C
from . import route as R
from .surface import SCENARIOS, cost, load

N = 16                                           # 16 x 30 m
LAYERS = ['engineering', 'environment', 'community', 'flags', 'cover', 'height', 'forest']
NOGO, WATER, BESIDE, HOMES, PARK, RESERVE, LAKE = 1, 2, 4, 8, 16, 32, 64
KINDS = [(1, 2, 5, 6), (8, 10, 11, 12), (14,), (15,), (13, 16, 19), (18,), (17,)]      # forest, open, wetland, crops, bare, water, town


def blocks(a: np.ndarray) -> np.ndarray:
    h, w = a.shape[0] // N, a.shape[1] // N
    return a[:h * N, :w * N].reshape(h, N, w, N).swapaxes(1, 2).reshape(h, w, N * N)


def sheet(F) -> dict[str, np.ndarray]:
    out = {}
    blocked = np.zeros(F.grid.shape, dtype=bool)
    for m in F.nogo.values():
        blocked |= m
    for s in SCENARIOS:
        c = blocks(cost(F, s))
        ok = np.isfinite(c)
        mean = np.where(ok, c, 0).sum(-1) / np.maximum(ok.sum(-1), 1)
        out[s.key] = np.clip(np.round(mean * 16), 1, 255)
    share = {k: blocks(m).mean(-1) for k, m in F.nogo.items()}
    flags = np.where(blocks(blocked).mean(-1) >= .5, NOGO, 0)
    flags |= np.where((blocks(F.f['water']) == 1).any(-1), WATER, 0)
    flags |= np.where(blocks(F.near_corridor).mean(-1) >= .25, BESIDE, 0)
    flags |= np.where(blocks(F.f['people']).max(-1) >= 1 - 400 / 900, HOMES, 0)      # a building within 500 m
    for bit, name in ((PARK, 'park or protected area'), (RESERVE, 'First Nations reserve'), (LAKE, 'lake')):
        flags |= np.where(share[name] >= .5, bit, 0)
    out['flags'] = flags
    lc = blocks(F.landcover)
    kinds = np.stack([np.isin(lc, k).mean(-1) for k in KINDS])
    out['cover'] = kinds.argmax(0)
    out['height'] = np.clip(blocks(F.dem).mean(-1) / 10, 0, 255)
    out['forest'] = kinds[0] * 100
    return {k: np.round(out[k]).astype('uint8') for k in LAYERS}


def build() -> dict:
    F = load()
    L = sheet(F)
    h, w = L['flags'].shape
    ends = {k: [int(e.rc[0]) // N, int(e.rc[1]) // N] for k, e in R.endpoints(F).items()}
    C.OUT.mkdir(parents=True, exist_ok=True)
    (C.OUT / 'ground.bin').write_bytes(b''.join(L[k].tobytes() for k in LAYERS))
    meta = {'rows': h, 'cols': w, 'metres': N * C.CELL, 'layers': LAYERS, 'ends': ends}
    (C.OUT / 'ground.json').write_text(json.dumps(meta) + '\n')
    return meta | {'blocked_pct': round(float((L['flags'] & 1).mean()) * 100, 1)}
