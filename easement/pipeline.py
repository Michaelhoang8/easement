"""Run the whole analysis: factors, three scenario routes, corridors, sensitivity, metrics, outputs."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import geopandas as gpd
import numpy as np
import pyogrio
import rasterio
from rasterio.features import shapes
from shapely.geometry import Point, shape

from . import config as C
from . import metrics as M
from . import route as R
from .surface import SCENARIOS, load


def _write_tif(path, arr, F, dtype, nodata=None):
    prof = {'driver': 'GTiff', 'height': arr.shape[0], 'width': arr.shape[1], 'count': 1, 'dtype': dtype, 'crs': C.CRS,
            'transform': F.grid.transform, 'compress': 'deflate', 'tiled': True, 'blockxsize': 256, 'blockysize': 256}
    if nodata is not None:
        prof['nodata'] = nodata
    with rasterio.open(path, 'w', **prof) as dst:
        dst.write(arr.astype(dtype), 1)


def _polygons(mask, F) -> list:
    return [shape(g) for g, v in shapes(mask.astype('uint8'), mask=mask, transform=F.grid.transform) if v == 1]


def run(runs: int = R.SENSITIVITY_RUNS) -> dict:
    t0 = time.time()
    C.OUT.mkdir(parents=True, exist_ok=True)
    F = load()
    ends = R.endpoints(F)
    V = {name: gpd.read_file(C.AOI / 'vectors.gpkg', layer=name) for name, _ in pyogrio.list_layers(C.AOI / 'vectors.gpkg')}
    routes = R.scenario_routes(F, ends)
    freq, runlog = R.sensitivity(F, ends, runs, reference=routes)
    share = freq.astype(np.float32) / runs

    results = {'generated': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'crs': C.CRS, 'cell_m': C.CELL,
               'bounds': C.BOUNDS, 'grid': list(F.grid.shape),
               'endpoints': {k: {'label': e.label, 'x': round(e.xy[0]), 'y': round(e.xy[1]), 'canvec_feature_id': e.feature_id}
                             for k, e in ends.items()},
               'no_go': {k: round(float(m.mean()) * 100, 2) for k, m in F.nogo.items()},
               'scenarios': [], 'sensitivity': {'runs': runs, 'method': 'random Dirichlet(1,1,1) blends of the three scenarios'}}
    gpkg = C.OUT / 'easement.gpkg'
    gpkg.unlink(missing_ok=True)
    rows, corridors, cross_rows = [], [], []
    for r in routes:
        m = M.measure(F, r.key, r.cells, r.line, V)
        s = next(x for x in SCENARIOS if x.key == r.key)
        m.update(name=s.name, question=s.question, weights=s.weights, corridor_credit=s.corridor_credit,
                 relative_cost=round(r.total_cost), corridor_km2=round(float(r.corridor.sum()) * C.CELL ** 2 / 1e6, 1),
                 agreement_pct=round(100 * float((share[r.cells[:, 0], r.cells[:, 1]] >= 0.8).mean()), 1))
        m['overlap_km'] = {o.key: M.overlap_km(F, r.cells, o.cells) for o in routes if o.key != r.key}
        results['scenarios'].append(m)
        rows.append({k: v for k, v in m.items() if not isinstance(v, (dict, list))} | {'geometry': r.line})
        corridors += [{'scenario': r.key, 'geometry': g} for g in _polygons(r.corridor, F)]
        cross_rows += [{'scenario': r.key, **{k: v for k, v in x.items() if k not in ('x', 'y')}, 'geometry': Point(x['x'], x['y'])} for x in m['crossings']]
        _write_tif(C.OUT / f'cost_{r.key}.tif', np.where(np.isinf(c := _cost(F, s, ends)), -1, c), F, 'float32', nodata=-1)

    gpd.GeoDataFrame(rows, crs=C.CRS).to_file(gpkg, layer='routes', driver='GPKG')
    gpd.GeoDataFrame(corridors, crs=C.CRS).dissolve('scenario').reset_index().to_file(gpkg, layer='corridors', driver='GPKG')
    gpd.GeoDataFrame(cross_rows, crs=C.CRS).to_file(gpkg, layer='crossings', driver='GPKG')
    gpd.GeoDataFrame([{'key': k, 'label': e.label, 'geometry': Point(e.xy)} for k, e in ends.items()], crs=C.CRS).to_file(gpkg, layer='endpoints', driver='GPKG')
    for name in ('protected', 'reserve', 'power_line', 'pipeline', 'road', 'railway', 'watercourse', 'waterbody', 'place_name'):
        V[name].to_file(gpkg, layer=f'input_{name}', driver='GPKG')
    nogo = np.zeros(F.grid.shape, dtype=bool)
    for mask in F.nogo.values():
        nogo |= mask
    _write_tif(C.OUT / 'sensitivity.tif', np.round(share * 100), F, 'uint8')
    _write_tif(C.OUT / 'no_go.tif', nogo, F, 'uint8')

    # Where the routes agree: the share of runs whose route uses a cell, for cells any run used.
    used = share > 0
    fam = {}
    for e in runlog:
        fam[e.get('resembles')] = fam.get(e.get('resembles'), 0) + 1
    results['sensitivity'].update(families=fam, cells_used=int(used.sum()),
                                  km2_used_by_any_run=round(float(used.sum()) * C.CELL ** 2 / 1e6, 1),
                                  log=runlog)
    results['seconds'] = round(time.time() - t0, 1)
    (C.OUT / 'results.json').write_text(json.dumps(results, indent=1))
    return {'seconds': results['seconds'], 'routes': {m['key']: m['length_km'] for m in results['scenarios']}}


def _cost(F, s, ends):
    from .surface import cost
    return R._open_pads(cost(F, s), ends)
