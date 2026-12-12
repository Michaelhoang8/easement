"""Measure a route the way an alignment review would: length, terrain, what it crosses and who lives near it."""
from __future__ import annotations

import geopandas as gpd
import numpy as np
from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import nearest_points

from . import config as C
from .surface import Factors

KP_STEP = 250.0   # metres between profile samples


def chainage(cells: np.ndarray) -> np.ndarray:
    """Distance in metres along the cell path, at each cell (diagonal steps count as √2 cells)."""
    steps = np.hypot(*np.diff(cells, axis=0).T) * C.CELL
    return np.concatenate([[0.0], np.cumsum(steps)])


PAD_M = 300.0     # the substation pads at each end are excluded from terrain and proximity measures


def _crossings(line: LineString, gdf: gpd.GeoDataFrame, kind: str, name_of=None, merge_m: float = 60.0) -> list[dict]:
    out = []
    if gdf is None or len(gdf) == 0:
        return out
    cand = gdf[gdf.intersects(line)]
    for _, f in cand.iterrows():
        hit = line.intersection(f.geometry)
        pts = []
        for g in getattr(hit, 'geoms', [hit]):
            if g.is_empty:
                continue
            pts.append(g if g.geom_type == 'Point' else g.interpolate(0.5, normalized=True))
        for p in pts:
            out.append({'kind': kind, 'kp': line.project(p), 'x': p.x, 'y': p.y, 'name': name_of(f, p) if name_of else ''})
    out.sort(key=lambda d: d['kp'])
    merged = []
    for d in out:   # a stream digitised in pieces, or a line paralleled closely, can be crossed twice in a few metres
        if merged and merged[-1]['kind'] == d['kind'] and d['kp'] - merged[-1]['kp'] < merge_m:
            merged[-1]['repeat'] = merged[-1].get('repeat', 1) + 1
            continue
        merged.append(d)
    return merged


def measure(F: Factors, key: str, cells: np.ndarray, line: LineString, vectors: dict[str, gpd.GeoDataFrame]) -> dict:
    r, c = cells[:, 0], cells[:, 1]
    raw = chainage(cells)
    L = float(line.length)
    kp = raw * (L / raw[-1])          # measure along the smoothed line, not the grid staircase
    step = np.diff(kp, prepend=0.0)
    d0 = np.hypot(*(cells - cells[0]).T) * C.CELL
    d1 = np.hypot(*(cells - cells[-1]).T) * C.CELL
    away = (d0 > PAD_M) & (d1 > PAD_M)
    lc = F.landcover[r, c]
    slope = F.slope_deg[r, c]
    z = F.dem[r, c]

    def km(mask) -> float:
        return round(float(step[mask].sum()) / 1000, 2)

    names = vectors['place_name']
    rivers = names[names['namdesc_en'].isin(['River', 'River Feature'])]

    def stream_name(f, p):
        if len(rivers) == 0:
            return ''
        d = rivers.distance(p)
        i = d.idxmin()
        return rivers.loc[i, 'name_en'] if d[i] < 2500 else ''

    def road_name(f, p):
        n = f.get('rdsegnamen') or ''
        return '' if n in ('unsigned', 'None', None) else n

    crossings = (_crossings(line, vectors['watercourse'], 'watercourse', stream_name, merge_m=60)
                 + _crossings(line, vectors['road'], 'road', road_name, merge_m=150)
                 + _crossings(line, vectors['railway'], 'railway', merge_m=300)
                 + _crossings(line, vectors['power_line'], 'power line', merge_m=500)
                 + _crossings(line, vectors['pipeline'], 'pipeline', merge_m=500))
    crossings.sort(key=lambda d: d['kp'])

    bld = vectors['building_point']
    ends = Point(line.coords[0]).buffer(PAD_M).union(Point(line.coords[-1]).buffer(PAD_M))
    bld = bld[~bld.within(ends)]          # the substations' own buildings
    near = bld[bld.distance(line) <= 500]
    lc_km = {int(k): km(lc == k) for k in np.unique(lc)}

    # Profile every KP_STEP metres.
    sample = np.searchsorted(kp, np.arange(0, L, KP_STEP))
    profile = [[round(float(kp[i]) / 1000, 3), round(float(z[i]), 1)] for i in sample] + [[round(L / 1000, 3), round(float(z[-1]), 1)]]
    climb = float(np.clip(np.diff(z), 0, None).sum())

    return {
        'key': key,
        'length_km': round(L / 1000, 2),
        'straight_km': round(Point(F.grid.xy(*cells[0])).distance(Point(F.grid.xy(*cells[-1]))) / 1000, 2),
        'elevation_min_m': round(float(z.min())), 'elevation_max_m': round(float(z.max())),
        'total_climb_m': round(climb),
        'slope_max_deg': round(float(slope[away].max()), 1),
        'steep_km': km((slope > 15) & away),
        'water_crossings': sum(1 for x in crossings if x['kind'] == 'watercourse'),
        'riparian_km': km(F.f['water'][r, c] > 0),
        'wetland_km': km(lc == 14),
        'forest_km': km(np.isin(lc, [1, 2, 5, 6])),
        'farmland_km': km(lc == 15),
        'conserved_km': km(F.f['conserved'][r, c] > 0),
        'buildings_within_500m': int(len(near)),
        'closest_building_m': round(float(bld.distance(line).min())) if len(bld) else None,
        'shared_corridor_km': km(F.near_corridor[r, c] > 0),
        'shared_corridor_pct': round(100 * float(step[F.near_corridor[r, c] > 0].sum()) / L, 1),
        'new_corridor_km': km(F.near_corridor[r, c] == 0),
        'road_crossings': sum(1 for x in crossings if x['kind'] == 'road'),
        'pipeline_crossings': sum(1 for x in crossings if x['kind'] == 'pipeline'),
        'power_line_crossings': sum(1 for x in crossings if x['kind'] == 'power line'),
        'railway_crossings': sum(1 for x in crossings if x['kind'] == 'railway'),
        'landcover_km': {C.LANDCOVER_CLASSES.get(k, str(k)): v for k, v in sorted(lc_km.items(), key=lambda kv: -kv[1]) if v > 0},
        'profile': profile,
        'crossings': [{**x, 'kp': round(x['kp'] / 1000, 2), 'x': round(x['x']), 'y': round(x['y'])} for x in crossings],
    }


def overlap_km(F: Factors, a: np.ndarray, b: np.ndarray, within_m: float = 150.0) -> float:
    """Length of route a that runs within `within_m` of route b."""
    from scipy import ndimage
    mb = np.zeros(F.grid.shape, dtype=bool)
    mb[b[:, 0], b[:, 1]] = True
    near = ndimage.distance_transform_edt(~mb) * C.CELL <= within_m
    step = np.diff(chainage(a), prepend=0.0)
    return round(float(step[near[a[:, 0], a[:, 1]]].sum()) / 1000, 1)
