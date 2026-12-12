"""Least-cost routes, least-cost corridors and a weight-sensitivity analysis."""
from __future__ import annotations

from dataclasses import dataclass

import geopandas as gpd
import numpy as np
import pyproj
from shapely.geometry import LineString, Point
from skimage.graph import MCP_Geometric

from . import config as C
from .surface import SCENARIOS, Factors, Scenario, cost

CORRIDOR_SLACK = 0.005    # cells whose best route through them costs within 0.5% of the optimum
SENSITIVITY_RUNS = 60
SEED = 20261212


@dataclass
class Endpoint:
    key: str
    label: str
    xy: tuple[float, float]
    rc: tuple[int, int]
    feature_id: str


def endpoints(F: Factors) -> dict[str, Endpoint]:
    """Snap each configured endpoint to the CanVec transformer station it names."""
    st = gpd.read_file(C.AOI / 'vectors.gpkg', layer='station_area')
    tr = pyproj.Transformer.from_crs(4326, C.CRS, always_xy=True)
    out = {}
    for key, e in C.ENDPOINTS.items():
        p = Point(tr.transform(*e['lonlat']))
        i = st.distance(p).idxmin()
        if st.distance(p)[i] > 500:
            raise RuntimeError(f'no transformer station within 500 m of the {key} endpoint')
        c = st.geometry[i].centroid
        out[key] = Endpoint(key, e['label'], (c.x, c.y), F.grid.rc(c.x, c.y), st['feature_id'][i])
    return out


def _open_pads(c: np.ndarray, ends: dict[str, Endpoint], radius_cells: int = 6) -> np.ndarray:
    """A substation's own pad and its immediate surroundings are buildable by definition."""
    c = c.copy()
    for e in ends.values():
        r, k = e.rc
        sl = (slice(max(0, r - radius_cells), r + radius_cells + 1), slice(max(0, k - radius_cells), k + radius_cells + 1))
        block = c[sl]
        block[np.isinf(block)] = 1.0
    return c


@dataclass
class Route:
    key: str
    name: str
    cells: np.ndarray          # (n, 2) row, col from south to north
    total_cost: float
    corridor: np.ndarray       # boolean mask
    line: LineString           # in map coordinates


def solve(c: np.ndarray, a: tuple[int, int], b: tuple[int, int], both: bool = True):
    m = MCP_Geometric(c, fully_connected=True)
    cum_a, _ = m.find_costs([a])
    path = np.array(m.traceback(b))
    if not both:
        return path, float(cum_a[b]), None
    mb = MCP_Geometric(c, fully_connected=True)
    cum_b, _ = mb.find_costs([b])
    return path, float(cum_a[b]), cum_a + cum_b - c   # cost of the best route forced through each cell


SIMPLIFY_M = 45.0   # removes the 30 m grid's staircase without moving the route more than 1.5 cells


def to_line(F: Factors, cells: np.ndarray) -> LineString:
    pts = [F.grid.xy(r, k) for r, k in cells]
    return LineString(pts).simplify(SIMPLIFY_M, preserve_topology=False)


def scenario_routes(F: Factors, ends: dict[str, Endpoint]) -> list[Route]:
    out = []
    for s in SCENARIOS:
        c = _open_pads(cost(F, s), ends)
        path, total, through = solve(c, ends['south'].rc, ends['north'].rc)
        corridor = np.nan_to_num(through, nan=np.inf) <= total * (1 + CORRIDOR_SLACK)
        out.append(Route(s.key, s.name, path, total, corridor, to_line(F, path)))
    return out


def sensitivity(F: Factors, ends: dict[str, Endpoint], runs: int = SENSITIVITY_RUNS,
                reference: list[Route] | None = None) -> tuple[np.ndarray, list[dict]]:
    """Re-route under random blends of the three scenarios' priorities; count how often each cell is used.

    With `reference` routes, each run is also labelled by the scenario route it most resembles (share of its
    length within 150 m of that route), which shows where in the space of priorities the answer changes.
    """
    from scipy import ndimage
    near = {}
    for ref in reference or []:
        m = np.zeros(F.grid.shape, dtype=bool)
        m[ref.cells[:, 0], ref.cells[:, 1]] = True
        near[ref.key] = ndimage.distance_transform_edt(~m) * C.CELL <= 150
    rng = np.random.default_rng(SEED)
    keys = sorted({k for s in SCENARIOS for k in s.weights})
    freq = np.zeros(F.grid.shape, dtype=np.uint16)
    log = []
    for i in range(runs):
        mix = rng.dirichlet([1.0, 1.0, 1.0])
        w = {k: float(sum(m * s.weights.get(k, 0.0) for m, s in zip(mix, SCENARIOS))) for k in keys}
        credit = float(sum(m * s.corridor_credit for m, s in zip(mix, SCENARIOS)))
        blend = Scenario('blend', 'blend', '', w, credit)
        c = _open_pads(cost(F, blend), ends)
        path, total, _ = solve(c, ends['south'].rc, ends['north'].rc, both=False)
        hit = np.zeros(F.grid.shape, dtype=bool)
        hit[path[:, 0], path[:, 1]] = True
        freq += hit
        entry = {'run': i, 'mix': [round(float(x), 3) for x in mix], 'cells': int(len(path)), 'total_cost': round(total),
                 'line': [[round(x), round(y)] for x, y in to_line(F, path).simplify(90).coords]}
        if near:
            share = {k: round(float(n[path[:, 0], path[:, 1]].mean()), 3) for k, n in near.items()}
            entry['resembles'] = max(share, key=share.get)
            entry['share'] = share
        log.append(entry)
    return freq, log
