"""Study area, sources and the three weighting scenarios. Everything the analysis depends on is here."""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
RAW = DATA / 'raw'
AOI = DATA / 'aoi'          # everything clipped to the study area, on one grid
OUT = ROOT / 'build'

CRS = 'EPSG:3979'           # NAD83(CSRS) / Canada Atlas Lambert: the native grid of both rasters
CELL = 30.0
# Study area: both endpoints plus 22 km on three sides and 45 km to the west (where the first routes ran
# into the edge), snapped to the land cover grid.
BOUNDS = (-1655100.0, 985920.0, -1566450.0, 1143000.0)   # (minx, miny, maxx, maxy) in EPSG:3979

# Endpoints are CanVec transformer stations (Res_MGT, 1:50K), picked by feature id, not typed coordinates.
ENDPOINTS = {
    'south': {'label': 'Transformer station west of Tumbler Ridge', 'lonlat': (-121.133, 55.148)},
    'north': {'label': 'Transformer station at the W.A.C. Bennett Dam', 'lonlat': (-122.197, 56.014)},
}

CANVEC = 'https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/canvec/shp'
CANVEC_FILES = {
    # file: (theme folder, sha256). NRCan last modified these on 24 July 2019.
    'canvec_50K_BC_Res_MGT_shp.zip': ('Res_MGT', 'fdeb5b21f153092b032ff2b4ee44ca1ea37c41b996d92f2300e5f6734feeff63'),
    'canvec_250K_BC_Hydro_shp.zip': ('Hydro', '96cb05c48c526617a0b6abeb18b0565eea5e6a0f500c8ec96999614f448a3540'),
    'canvec_50K_BC_ManMade_shp.zip': ('ManMade', '349689021f01d691931bad2bfb2e97ee81d84a6083da1b8ccd7f965b8ba8fb00'),
    'canvec_50K_BC_Transport_shp.zip': ('Transport', 'd230a69f2e440c6d07907b4df0ea93d71cbfe8083231264b3cd3455bb3ef57f0'),
    'canvec_50K_BC_Toponymy_shp.zip': ('Toponymy', '059bc4a2f22ed5ba7effe12b25d3263331bd8013352a8bacc582469d0b8b9bd1'),  # 20 July 2022
}
LANDCOVER = 'https://datacube-prod-data-public.s3.ca-central-1.amazonaws.com/store/land/landcover/landcover-2020-classification.tif'
DEM = 'https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif'
CPCAD = 'https://maps-cartes.ec.gc.ca/arcgis/rest/services/CWS_SCF/CPCAD/MapServer/0/query'
# Aboriginal Lands of Canada Legislative Boundaries (NRCan). Updated often, so its checksum is recorded, not pinned.
RESERVES = 'https://ftp.maps.canada.ca/pub/nrcan_rncan/vector/geobase_al_ta/shp_eng/AL_TA_BC_SHP_eng.zip'

# 2020 Land Cover of Canada classes (NALCMS legend).
LANDCOVER_CLASSES = {
    1: 'Temperate or sub-polar needleleaf forest', 2: 'Sub-polar taiga needleleaf forest', 5: 'Temperate or sub-polar broadleaf deciduous forest',
    6: 'Mixed forest', 8: 'Temperate or sub-polar shrubland', 10: 'Temperate or sub-polar grassland', 11: 'Sub-polar or polar shrubland-lichen-moss',
    12: 'Sub-polar or polar grassland-lichen-moss', 13: 'Sub-polar or polar barren-lichen-moss', 14: 'Wetland', 15: 'Cropland',
    16: 'Barren land', 17: 'Urban and built-up', 18: 'Water', 19: 'Snow and ice',
}
