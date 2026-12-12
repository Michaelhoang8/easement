"""Factor rasters and cost surfaces on the study-area grid.

Every factor is a 0-1 "difficulty" per 30 m cell. A scenario's cost surface is

    cost = (1 + sum(weight_i * factor_i)) * corridor_multiplier,   with no-go cells set to infinity,

so a cell with no difficulty still costs its own length, and following an existing corridor
makes a cell cheaper. The least-cost path then minimises cost times distance (see route.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from scipy import ndimage

from . import config as C

# Land cover difficulty, by class, for each point of view. 2020 Land Cover of Canada (NALCMS legend).
#                         needle taiga broadl mixed shrub grass shrubL grassL barrL wetl crop barren urban water snow
LC_CODES = np.array([1, 2, 5, 6, 8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19])
LC_ENGINEERING = np.array([.45, .45, .40, .45, .25, .05, .30, .20, .30, .90, .15, .35, 1.0, 1.0, 1.0])  # clearing, access, soft ground
LC_ENVIRONMENT = np.array([.70, .70, .65, .70, .40, .30, .55, .45, .40, 1.0, .05, .20, .10, 1.0, .80])   # habitat lost or fragmented
LC_COMMUNITY = np.array([.10, .10, .10, .10, .10, .20, .10, .10, .10, .20, .60, .10, 1.0, .30, .10])     # visible, farmed, lived-in land


@dataclass
class Grid:
    shape: tuple[int, int]
    transform: rasterio.Affine
    crs: str = C.CRS

    @property
    def bounds(self):
        h, w = self.shape
        t = self.transform
        return (t.c, t.f + t.e * h, t.c + t.a * w, t.f)

    def rc(self, x: float, y: float) -> tuple[int, int]:
        col, row = ~self.transform @ (x, y)
        return int(row), int(col)

    def xy(self, row: float, col: float) -> tuple[float, float]:
        return self.transform @ (col + 0.5, row + 0.5)


@dataclass
class Factors:
    grid: Grid
    dem: np.ndarray
    slope_deg: np.ndarray
    landcover: np.ndarray
    f: dict[str, np.ndarray] = field(default_factory=dict)       # 0-1 difficulty layers
    nogo: dict[str, np.ndarray] = field(default_factory=dict)    # boolean exclusion layers
    near_corridor: np.ndarray | None = None                      # 0-1 credit for running beside an existing corridor
    corridor_distance: np.ndarray | None = None                  # metres to the nearest existing corridor


def _lc_lookup(lc: np.ndarray, table: np.ndarray) -> np.ndarray:
    lut = np.zeros(256, dtype=np.float32)
    lut[LC_CODES] = table
    return lut[lc]


def _burn(gdf: gpd.GeoDataFrame, grid: Grid, all_touched: bool = True) -> np.ndarray:
    if gdf is None or len(gdf) == 0:
        return np.zeros(grid.shape, dtype=bool)
    return rasterize(((g, 1) for g in gdf.geometry if g is not None and not g.is_empty), out_shape=grid.shape,
                     transform=grid.transform, fill=0, all_touched=all_touched, dtype='uint8').astype(bool)


def _distance_m(mask: np.ndarray) -> np.ndarray:
    """Distance in metres from every cell to the nearest True cell."""
    if not mask.any():
        return np.full(mask.shape, np.inf, dtype=np.float32)
    return (ndimage.distance_transform_edt(~mask) * C.CELL).astype(np.float32)


def load() -> Factors:
    with rasterio.open(C.AOI / 'dem.tif') as r:
        dem = r.read(1).astype(np.float32)
        grid = Grid(dem.shape, r.transform)
    with rasterio.open(C.AOI / 'landcover.tif') as r:
        lc = r.read(1)
        assert r.transform == grid.transform and lc.shape == grid.shape, 'land cover and DEM grids differ'
    gy, gx = np.gradient(dem, C.CELL)
    slope = np.degrees(np.arctan(np.hypot(gx, gy))).astype(np.float32)
    V = lambda layer: gpd.read_file(C.AOI / 'vectors.gpkg', layer=layer)  # noqa: E731
    F = Factors(grid, dem, slope, lc)

    # Terrain: easy below 5 degrees, hardest at 30; steeper than 35 is not buildable for towers or a pipe trench.
    F.f['slope'] = np.clip((slope - 5) / 25, 0, 1).astype(np.float32)
    F.nogo['slope over 35°'] = slope > 35

    # Land cover, three points of view.
    F.f['landcover_engineering'] = _lc_lookup(lc, LC_ENGINEERING)
    F.f['landcover_environment'] = _lc_lookup(lc, LC_ENVIRONMENT)
    F.f['landcover_community'] = _lc_lookup(lc, LC_COMMUNITY)

    # Water. Rivers and creeks can be crossed, at a price per crossing; lakes are not crossed.
    streams = _burn(V('watercourse'), grid)
    lakes = _burn(V('waterbody'), grid, all_touched=False) | (lc == 18)
    near_stream = _distance_m(streams)
    F.f['water'] = np.where(streams, 1.0, np.clip(1 - near_stream / 150, 0, 1) * 0.4).astype(np.float32)  # riparian buffer
    F.nogo['lake'] = ndimage.binary_erosion(lakes, iterations=2)  # keep the shoreline crossable: rasters overstate small ponds
    F.f['wetland'] = (lc == 14).astype(np.float32)

    # Protected and conserved areas: parks and protected areas are no-go; other conserved areas (OECMs) are costly.
    pa = V('protected')
    F.nogo['park or protected area'] = _burn(pa[pa['PA_OECM_DF'] == 1], grid, all_touched=False)
    F.f['conserved'] = _burn(pa[pa['PA_OECM_DF'] == 2], grid, all_touched=False).astype(np.float32)

    # First Nations reserve land: no-go here. A real project needs the Nation's consent and consultation, which no
    # cost surface can stand in for; treating reserves as no-go is the honest default for a desk study.
    F.nogo['First Nations reserve'] = _burn(V('reserve'), grid, all_touched=True)

    # People. Nothing within 100 m of a building; difficulty falls off to zero at 1 km.
    bld = _burn(V('building_point'), grid) | _burn(V('building_area'), grid) | _burn(V('residential_area'), grid, all_touched=False)
    d_bld = _distance_m(bld)
    F.nogo['within 100 m of a building'] = d_bld < 100
    F.f['people'] = np.clip(1 - (d_bld - 100) / 900, 0, 1).astype(np.float32)

    # Existing linear corridors: power lines, pipelines, highways and railways.
    roads = V('road')
    major = roads[roads['rdcls_en'].isin(['Freeway', 'Expressway / Highway', 'Arterial', 'Collector'])] if 'rdcls_en' in roads else roads
    corridor = _burn(V('power_line'), grid) | _burn(V('pipeline'), grid) | _burn(major, grid) | _burn(V('railway'), grid)
    d_cor = _distance_m(corridor)
    # Paralleling an existing right-of-way: full credit 30-200 m out, fading to none at 300 m. Nothing right on top
    # of the existing line (within 30 m), because a new line or pipe is built beside it, not over it.
    F.near_corridor = np.where(d_cor < 30, 0.0, np.clip((300 - d_cor) / 100, 0, 1)).astype(np.float32)
    F.corridor_distance = d_cor
    return F


@dataclass(frozen=True)
class Scenario:
    key: str
    name: str
    question: str
    weights: dict[str, float]
    corridor_credit: float     # 0..1: how much cheaper a cell right on an existing corridor is


SCENARIOS = [
    Scenario('engineering', 'Engineering', 'What is cheapest and easiest to build and maintain?',
             {'slope': 4.0, 'landcover_engineering': 1.5, 'water': 2.0, 'wetland': 2.5, 'conserved': 1.0, 'people': 1.0}, 0.35),
    Scenario('environment', 'Environment', 'What disturbs the least habitat, water and conserved land?',
             {'slope': 1.0, 'landcover_environment': 3.0, 'water': 4.0, 'wetland': 3.0, 'conserved': 6.0, 'people': 0.5}, 0.60),
    Scenario('community', 'Community', 'What stays furthest from homes, farms and towns?',
             {'slope': 1.0, 'landcover_community': 3.0, 'water': 1.5, 'wetland': 1.0, 'conserved': 1.5, 'people': 8.0}, 0.25),
]


def cost(F: Factors, s: Scenario, weights: dict[str, float] | None = None) -> np.ndarray:
    w = weights or s.weights
    c = np.ones(F.grid.shape, dtype=np.float32)
    for k, v in w.items():
        c += np.float32(v) * F.f[k]
    c *= (1 - np.float32(s.corridor_credit) * F.near_corridor)
    nogo = np.zeros(F.grid.shape, dtype=bool)
    for m in F.nogo.values():
        nogo |= m
    c[nogo] = np.inf
    return c
