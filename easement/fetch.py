"""Download the open data and clip it to the study area. Writes data/aoi/ and data/manifest.json."""
from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import geopandas as gpd
import numpy as np
import pyproj
import rasterio
from rasterio.windows import from_bounds
from shapely.geometry import box

from . import config as C

def _gdal_env() -> rasterio.Env:
    # GDAL's HTTP client needs to be told about a custom CA bundle when one is in use (a TLS-inspecting proxy).
    opts = {'GDAL_DISABLE_READDIR_ON_OPEN': 'EMPTY_DIR', 'GDAL_HTTP_MAX_RETRY': '4', 'GDAL_HTTP_RETRY_DELAY': '2'}
    bundle = os.environ.get('SSL_CERT_FILE') or os.environ.get('CURL_CA_BUNDLE')
    if bundle:
        opts['GDAL_CURL_CA_BUNDLE'] = bundle
    return rasterio.Env(**opts)

LAYERS = {
    # output name: (zip, path inside zip, kind)
    'watercourse': ('canvec_250K_BC_Hydro_shp.zip', 'canvec_250K_BC_Hydro/watercourse_1.shp'),
    'waterbody': ('canvec_250K_BC_Hydro_shp.zip', 'canvec_250K_BC_Hydro/waterbody_2.shp'),
    'power_line': ('canvec_50K_BC_Res_MGT_shp.zip', 'canvec_50K_BC_Res_MGT/power_line_1.shp'),
    'pipeline': ('canvec_50K_BC_Res_MGT_shp.zip', 'canvec_50K_BC_Res_MGT/pipeline_1.shp'),
    'station_point': ('canvec_50K_BC_Res_MGT_shp.zip', 'canvec_50K_BC_Res_MGT/transformer_station_0.shp'),
    'station_area': ('canvec_50K_BC_Res_MGT_shp.zip', 'canvec_50K_BC_Res_MGT/transformer_station_2.shp'),
    'well': ('canvec_50K_BC_Res_MGT_shp.zip', 'canvec_50K_BC_Res_MGT/petroleum_well_0.shp'),
    'road': ('canvec_50K_BC_Transport_shp.zip', 'canvec_50K_BC_Transport/road_segment_1.shp'),
    'railway': ('canvec_50K_BC_Transport_shp.zip', 'canvec_50K_BC_Transport/track_segment_1.shp'),
    'building_point': ('canvec_50K_BC_ManMade_shp.zip', 'canvec_50K_BC_ManMade/building_0.shp'),
    'building_area': ('canvec_50K_BC_ManMade_shp.zip', 'canvec_50K_BC_ManMade/building_2.shp'),
    'residential_area': ('canvec_50K_BC_ManMade_shp.zip', 'canvec_50K_BC_ManMade/residential_area_2.shp'),
    'place_name': ('canvec_50K_BC_Toponymy_shp.zip', 'canvec_50K_BC_Toponymy/bdg_named_feature_0.shp'),
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + '.part')
    with urllib.request.urlopen(url, timeout=600) as r, open(tmp, 'wb') as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.rename(dest)


def canvec() -> dict:
    out = {}
    for name, (theme, sha) in C.CANVEC_FILES.items():
        dest = C.RAW / name
        if not dest.exists() or _sha256(dest) != sha:
            _download(f'{C.CANVEC}/{theme}/{name}', dest)
        got = _sha256(dest)
        if got != sha:
            raise RuntimeError(f'{name}: sha256 {got} does not match the pinned {sha}')
        out[name] = {'url': f'{C.CANVEC}/{theme}/{name}', 'sha256': sha}
    aoi = box(*C.BOUNDS)
    ll = gpd.GeoSeries([aoi], crs=C.CRS).to_crs(4617).total_bounds
    pad = 0.05
    for layer, (zf, inner) in LAYERS.items():
        g = gpd.read_file(f'zip://{C.RAW / zf}!{inner}', bbox=(ll[0] - pad, ll[1] - pad, ll[2] + pad, ll[3] + pad))
        g = g.to_crs(C.CRS)
        g = g[g.intersects(aoi)].copy()
        if g.geom_type.isin(['LineString', 'MultiLineString', 'Polygon', 'MultiPolygon']).any():
            g['geometry'] = g.geometry.intersection(aoi)
        g = g[~g.is_empty]
        g.to_file(C.AOI / 'vectors.gpkg', layer=layer, driver='GPKG')
        out.setdefault('layers', {})[layer] = len(g)
    return out


def raster_window(url: str, name: str, resampling=None) -> dict:
    with _gdal_env(), rasterio.open('/vsicurl/' + url) as src:
        if src.crs.to_string() != C.CRS and src.crs.to_epsg() != 3979:
            raise RuntimeError(f'{name}: expected EPSG:3979, got {src.crs}')
        win = from_bounds(*C.BOUNDS, transform=src.transform).round_offsets().round_lengths()
        data = src.read(1, window=win, boundless=True, fill_value=src.nodata or 0)
        prof = src.profile.copy()
        prof.update(driver='GTiff', width=data.shape[1], height=data.shape[0], transform=src.window_transform(win),
                    compress='deflate', tiled=True, blockxsize=256, blockysize=256, predictor=2 if data.dtype.kind == 'f' else 1)
        for k in ('photometric',):
            prof.pop(k, None)
        dest = C.AOI / f'{name}.tif'
        with rasterio.open(dest, 'w', **prof) as dst:
            dst.write(data, 1)
            if src.colormap and name == 'landcover':
                try:
                    dst.write_colormap(1, src.colormap(1))
                except ValueError:
                    pass
    return {'url': url, 'shape': list(data.shape), 'sha256': hashlib.sha256(data.tobytes()).hexdigest()}


def _polygonal(geom):
    """Repair a polygon and keep only its areal parts (the service can return slivers and stray lines)."""
    import shapely
    from shapely.geometry import MultiPolygon
    if geom is None or geom.is_empty:
        return MultiPolygon()
    fixed = shapely.make_valid(geom, method='structure', keep_collapsed=False)
    parts = [p for p in getattr(fixed, 'geoms', [fixed]) if p.geom_type in ('Polygon', 'MultiPolygon')]
    polys = [q for p in parts for q in getattr(p, 'geoms', [p])]
    return MultiPolygon(polys) if polys else MultiPolygon()


def cpcad() -> dict:
    """Protected and conserved areas intersecting the study area, from ECCC's map service."""
    feats, offset = [], 0
    while True:
        q = {'where': '1=1', 'geometry': ','.join(str(v) for v in C.BOUNDS), 'geometryType': 'esriGeometryEnvelope',
             'inSR': '3979', 'spatialRel': 'esriSpatialRelIntersects', 'outSR': '3979', 'outFields': '*',
             'maxAllowableOffset': '15', 'geometryPrecision': '1', 'resultOffset': str(offset), 'f': 'geojson'}
        with urllib.request.urlopen(C.CPCAD + '?' + urllib.parse.urlencode(q), timeout=600) as r:
            page = json.loads(r.read())
        feats += page.get('features', [])
        if not page.get('exceededTransferLimit') and not page.get('properties', {}).get('exceededTransferLimit'):
            break
        offset = len(feats)
    g = gpd.GeoDataFrame.from_features(feats, crs=C.CRS)
    g['geometry'] = [_polygonal(x).intersection(box(*C.BOUNDS)) for x in g.geometry]
    g = g[~g.is_empty]
    keep = [c for c in ('NAME_E', 'TYPE_E', 'PA_OECM_DF', 'IUCN_CAT', 'OWNER_E', 'O_AREA_HA', 'ZONE_ID') if c in g.columns]
    g = g[keep + ['geometry']]
    g.to_file(C.AOI / 'vectors.gpkg', layer='protected', driver='GPKG')
    return {'url': C.CPCAD, 'features': len(g), 'names': sorted(g['NAME_E'].unique().tolist())}


def reserves() -> dict:
    dest = C.RAW / 'AL_TA_BC_SHP_eng.zip'
    if not dest.exists():
        _download(C.RESERVES, dest)
    g = gpd.read_file(f'zip://{dest}!AL_TA_BC_2_191_eng.shp').to_crs(C.CRS)
    g = g[g.intersects(box(*C.BOUNDS))].copy()
    g['geometry'] = [_polygonal(x).intersection(box(*C.BOUNDS)) for x in g.geometry]
    g = g[~g.is_empty][['NAME1', 'ALTYPE', 'ALCODE', 'REVDATE', 'geometry']].rename(columns={'NAME1': 'name', 'ALTYPE': 'type'})
    g.to_file(C.AOI / 'vectors.gpkg', layer='reserve', driver='GPKG')
    return {'url': C.RESERVES, 'sha256': _sha256(dest), 'features': len(g), 'names': sorted(g['name'].tolist())}


def run(skip_dem: bool = False) -> dict:
    C.AOI.mkdir(parents=True, exist_ok=True)
    manifest = {'retrieved': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'crs': C.CRS, 'bounds': C.BOUNDS}
    manifest['canvec'] = canvec() if not os.environ.get('EASEMENT_SKIP_CANVEC') else 'skipped'
    manifest['landcover'] = raster_window(C.LANDCOVER, 'landcover') if not os.environ.get('EASEMENT_SKIP_LC') else 'skipped'
    if not skip_dem:
        manifest['dem'] = raster_window(C.DEM, 'dem')
    manifest['cpcad'] = cpcad()
    manifest['reserves'] = reserves()
    (C.DATA / 'manifest.json').write_text(json.dumps(manifest, indent=1))
    return manifest
