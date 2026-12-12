"""Turn the analysis outputs into light web layers: PNG relief, hatched no-go, and simplified vectors in map units."""
from __future__ import annotations

import json
import shutil

import geopandas as gpd
import numpy as np
import rasterio
from PIL import Image
from shapely.affinity import affine_transform

from . import config as C
from .surface import load

SCALE = 90.0     # metres per map unit (one unit = 3 x 3 cells)


def _to_units(geom):
    minx, miny, maxx, maxy = C.BOUNDS
    # x' = (x - minx) / S ;  y' = (maxy - y) / S
    return affine_transform(geom, [1 / SCALE, 0, 0, -1 / SCALE, -minx / SCALE, maxy / SCALE])


def _coords(geom, nd=1):
    if geom.geom_type == 'LineString':
        return [[[round(x, nd), round(y, nd)] for x, y in geom.coords]]
    if geom.geom_type == 'MultiLineString':
        return [p for g in geom.geoms for p in _coords(g, nd)]
    if geom.geom_type == 'Polygon':
        return [[[round(x, nd), round(y, nd)] for x, y in geom.exterior.coords]] + [[[round(x, nd), round(y, nd)] for x, y in r.coords] for r in geom.interiors]
    if geom.geom_type == 'MultiPolygon':
        return [p for g in geom.geoms for p in _coords(g, nd)]
    return []


def _block_mean(a, k=3):
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w].reshape(h // k, k, w // k, k).mean(axis=(1, 3))


def _block_any(a, k=3):
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w].reshape(h // k, k, w // k, k).any(axis=(1, 3))


def relief(F, path):
    """Hillshade over a pale elevation tint, as on a printed plan sheet."""
    z = F.dem
    gy, gx = np.gradient(z, C.CELL)
    slope = np.arctan(np.hypot(gx, gy) * 1.6)              # mild vertical exaggeration so the foothills read
    aspect = np.arctan2(-gx, gy)
    az, alt = np.radians(315), np.radians(42)
    hs = np.sin(alt) * np.cos(slope) + np.cos(alt) * np.sin(slope) * np.cos(az - aspect)
    hs = np.clip(_block_mean(hs), 0, 1)
    zz = _block_mean(z)
    t = np.clip((zz - 450) / 1600, 0, 1)[..., None]
    low, high = np.array([233, 236, 229]), np.array([214, 205, 190])   # valley grey-green to ridge stone
    tint = low * (1 - t) + high * t
    shade = (0.55 + 0.45 * hs)[..., None]
    rgb = np.clip(tint * shade + (1 - shade) * np.array([60, 66, 74]) * 0.25, 0, 255).astype(np.uint8)
    water = _block_mean((F.landcover == 18).astype(float)) > 0.5
    rgb[water] = (182, 205, 222)
    Image.fromarray(rgb).save(path, quality=86, optimize=False)
    return rgb.shape[1], rgb.shape[0]


def hatch(mask, path, color=(120, 48, 40), alpha=150, spacing=6):
    """Diagonal hatching where no-go: the drafting convention for excluded ground."""
    h, w = mask.shape
    yy, xx = np.mgrid[0:h, 0:w]
    lines = ((xx + yy) % spacing) == 0
    a = np.zeros((h, w, 4), dtype=np.uint8)
    on = mask & lines
    a[on] = (*color, alpha)
    Image.fromarray(a, 'RGBA').save(path, optimize=False, compress_level=9)


def build(site_dir=C.ROOT / 'site') -> dict:
    data = site_dir / 'data'
    data.mkdir(parents=True, exist_ok=True)
    F = load()
    res = json.loads((C.OUT / 'results.json').read_text())
    w, h = relief(F, data / 'relief.jpg')
    nogo = np.zeros(F.grid.shape, dtype=bool)
    for key, m in F.nogo.items():
        if key != 'within 100 m of a building':          # too small to see at this scale; buildings are drawn instead
            nogo |= m
    hatch(_block_any(nogo), data / 'nogo.png')

    G = lambda layer, tol=0: gpd.read_file(C.OUT / 'easement.gpkg', layer=layer)  # noqa: E731
    out = {'units': {'metres_per_unit': SCALE, 'width': w, 'height': h, 'bounds': C.BOUNDS, 'crs': C.CRS}}

    def feats(gdf, tol, props=(), nd=1):
        rows = []
        for _, f in gdf.iterrows():
            g = f.geometry.simplify(tol) if tol else f.geometry
            g = _to_units(g)
            if g.is_empty:
                continue
            rows.append({'c': _coords(g, nd), **{p: (None if (v := f.get(p)) is None or (isinstance(v, float) and np.isnan(v)) else v) for p in props}})
        return rows

    out['routes'] = feats(G('routes'), 0, ('key', 'name'), nd=2)
    out['corridors'] = feats(G('corridors'), 60, ('scenario',))
    roads = G('input_road')
    major = roads[roads['rdcls_en'].isin(['Freeway', 'Expressway / Highway', 'Arterial'])]
    out['highways'] = feats(major, 60, ('rdsegnamen',))
    out['roads'] = feats(roads[~roads.index.isin(major.index)], 90)
    out['power_lines'] = feats(G('input_power_line'), 45)
    out['pipelines'] = feats(G('input_pipeline'), 45)
    out['railways'] = feats(G('input_railway'), 60)
    out['streams'] = feats(G('input_watercourse'), 90)
    pa = G('input_protected')
    out['parks'] = feats(pa[pa['PA_OECM_DF'] == 1], 60, ('NAME_E', 'TYPE_E'))
    out['conserved'] = feats(pa[pa['PA_OECM_DF'] == 2], 90, ('NAME_E',))
    out['reserves'] = feats(G('input_reserve'), 30, ('name',))
    places = G('input_place_name')
    keep = places[places['namdesc_en'].isin(['Unincorporated place', 'Other Municipal-District Area-Major Agglom.', 'Indian Reserve',
                                             'Hydraulic Construction', 'Lake'])]
    out['places'] = [{'name': f.name_en, 'kind': f.namdesc_en, 'x': round(p.x, 1), 'y': round(p.y, 1)}
                     for _, f in keep.iterrows() for p in [_to_units(f.geometry)]]
    out['endpoints'] = [{'key': f.key, 'label': f.label, 'x': round(p.x, 2), 'y': round(p.y, 2)}
                        for _, f in G('endpoints').iterrows() for p in [_to_units(f.geometry)]]
    cr = G('crossings')
    out['crossings'] = [{'s': f.scenario, 'kind': f.kind, 'kp': f.kp, 'name': f['name'] or '', 'x': round(p.x, 1), 'y': round(p.y, 1)}
                        for _, f in cr.iterrows() for p in [_to_units(f.geometry)]]
    from shapely.geometry import LineString
    out['runs'] = [{'run': e['run'], 'mix': e['mix'], 'family': e.get('resembles'),
                    'c': _coords(_to_units(LineString(e['line'])), 1)[0]} for e in res['sensitivity']['log']]
    # The route geometry also as metres, for the hover readout (KP along the line).
    out['results'] = {k: v for k, v in res.items() if k != 'sensitivity'}
    out['results']['sensitivity'] = {k: v for k, v in res['sensitivity'].items() if k != 'log'}
    manifest = C.DATA / 'manifest.json'
    if manifest.exists():
        out['sources'] = json.loads(manifest.read_text())
    (data / 'easement.json').write_text(json.dumps(out, separators=(',', ':')))
    shutil.copy(C.OUT / 'easement.gpkg', data / 'easement.gpkg')
    return {'image': [w, h], 'bytes': (data / 'easement.json').stat().st_size}


def outputs(dest=C.ROOT / 'outputs') -> dict:
    """A small, self-contained copy of the results for the repo and for QGIS: no 34 MB cost rasters."""
    dest.mkdir(exist_ok=True)
    for name in ('easement.gpkg', 'sensitivity.tif', 'no_go.tif', 'results.json'):
        shutil.copy(C.OUT / name, dest / name)
    # The web relief as a 3-band GeoTIFF at 90 m, so the QGIS project has a basemap without the 30 m rasters.
    rgb = np.array(Image.open(C.ROOT / 'site' / 'data' / 'relief.jpg'))
    minx, _, _, maxy = C.BOUNDS
    with rasterio.open(dest / 'relief_90m.tif', 'w', driver='GTiff', width=rgb.shape[1], height=rgb.shape[0], count=3, dtype='uint8',
                       crs=C.CRS, transform=rasterio.Affine(SCALE, 0, minx, 0, -SCALE, maxy), compress='deflate', photometric='RGB') as dst:
        for i in range(3):
            dst.write(rgb[..., i], i + 1)
    return {p.name: p.stat().st_size for p in dest.iterdir()}
