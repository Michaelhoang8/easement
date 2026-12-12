import json

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from shapely.geometry import LineString

from easement import config as C
from easement import metrics as M
from easement import route as R
from easement.surface import LC_CODES, LC_COMMUNITY, LC_ENGINEERING, LC_ENVIRONMENT, SCENARIOS, Grid, _lc_lookup

BUILD = C.OUT / 'results.json'


# ── routing on small synthetic grids ────────────────────────────────────

def test_route_goes_around_a_no_go_wall():
    c = np.ones((40, 40), dtype=np.float32)
    c[5:40, 20] = np.inf                       # a wall with a gap at the top
    path, total, through = R.solve(c, (35, 2), (35, 37))
    assert not np.isinf(c[path[:, 0], path[:, 1]]).any()
    assert path[:, 0].min() < 5                # it had to go over the top
    assert np.isfinite(total)


def test_corridor_contains_the_route_and_widens_with_slack():
    c = np.ones((30, 30), dtype=np.float32)
    path, total, through = R.solve(c, (15, 0), (15, 29))
    tight = through <= total * 1.0001
    loose = through <= total * 1.05
    assert tight[path[:, 0], path[:, 1]].all()
    assert loose.sum() > tight.sum()


def test_cheaper_band_beside_a_corridor_attracts_the_route():
    c = np.full((60, 200), 2.0, dtype=np.float32)
    c[30:34, :] = 0.6                          # a band beside an existing line, 8 cells from the straight route
    path, _, _ = R.solve(c, (22, 0), (22, 199), both=False)
    assert np.mean((path[:, 0] >= 30) & (path[:, 0] < 34)) > 0.5


def test_chainage_counts_diagonals():
    cells = np.array([[0, 0], [1, 1], [1, 2]])
    assert M.chainage(cells)[-1] == pytest.approx(C.CELL * (2 ** 0.5 + 1))


# ── measurement ─────────────────────────────────────────────────────────

def test_repeated_crossings_of_one_feature_are_merged():
    line = LineString([(0, 0), (1000, 0)])
    zigzag = gpd.GeoDataFrame(geometry=[LineString([(100, -5), (110, 5), (120, -5), (130, 5)]),
                                        LineString([(800, -50), (800, 50)])])
    xs = M._crossings(line, zigzag, 'pipeline', merge_m=500)
    assert len(xs) == 2 and xs[0]['repeat'] >= 2


def test_land_cover_tables_cover_every_class_and_stay_in_range():
    for table in (LC_ENGINEERING, LC_ENVIRONMENT, LC_COMMUNITY):
        assert len(table) == len(LC_CODES)
        assert ((0 <= table) & (table <= 1)).all()
    lc = np.array([[14, 15], [17, 1]], dtype=np.uint8)
    assert _lc_lookup(lc, LC_ENVIRONMENT)[0, 0] == 1.0          # wetland is the worst for habitat
    assert _lc_lookup(lc, LC_COMMUNITY)[1, 0] == 1.0            # built-up land is the worst for neighbours


def test_scenarios_are_distinct_and_weights_positive():
    keys = [s.key for s in SCENARIOS]
    assert len(set(keys)) == 3
    for s in SCENARIOS:
        assert all(v > 0 for v in s.weights.values()) and 0 <= s.corridor_credit < 1


def test_grid_round_trips_cell_coordinates():
    g = Grid((100, 100), rasterio.Affine(30, 0, 1000, 0, -30, 5000))
    x, y = g.xy(10, 20)
    assert g.rc(x, y) == (10, 20)


# ── the real run (skipped until `python -m easement run` has been run) ─

needs_build = pytest.mark.skipif(not BUILD.exists(), reason='run the analysis first')


@needs_build
def test_routes_stay_clear_of_the_study_area_edge():
    r = json.loads(BUILD.read_text())
    minx, miny, maxx, maxy = r['bounds']
    routes = gpd.read_file(C.OUT / 'easement.gpkg', layer='routes')
    for geom in routes.geometry:
        x0, y0, x1, y1 = geom.bounds
        assert min(x0 - minx, y0 - miny, maxx - x1, maxy - y1) > 1000, 'a route touches the edge: widen BOUNDS'


@needs_build
def test_routes_never_enter_no_go_land_outside_the_substation_pads():
    routes = gpd.read_file(C.OUT / 'easement.gpkg', layer='routes')
    ends = gpd.read_file(C.OUT / 'easement.gpkg', layer='endpoints')
    pads = ends.buffer(M.PAD_M).union_all()
    with rasterio.open(C.OUT / 'no_go.tif') as src:
        nogo = src.read(1).astype(bool)
        for geom in routes.geometry:
            outside = geom.difference(pads)
            for part in getattr(outside, 'geoms', [outside]):
                for d in np.arange(0, part.length, 15):
                    p = part.interpolate(d)
                    row, col = src.index(p.x, p.y)
                    window = nogo[max(0, row - 1):row + 2, max(0, col - 1):col + 2]
                    assert not window.all(), f'route enters no-go land at {p.x:.0f}, {p.y:.0f}'


@needs_build
def test_results_are_complete():
    r = json.loads(BUILD.read_text())
    assert [m['key'] for m in r['scenarios']] == [s.key for s in SCENARIOS]
    for m in r['scenarios']:
        assert m['length_km'] >= m['straight_km'] > 100
        assert m['profile'][0][0] == 0 and len(m['profile']) > 100
        assert m['slope_max_deg'] <= 35.5            # no-go above 35°, outside the pads
    s = r['sensitivity']
    assert sum(s['families'].values()) == s['runs'] == len(s['log'])
