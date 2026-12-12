"""Build outputs/easement.qgz with QGIS's own API, and render a preview from it.

Needs QGIS 3.28+ with Python bindings (on Ubuntu: apt install python3-qgis qgis-providers), run with the
Python QGIS was built for, e.g.:  QT_QPA_PLATFORM=offscreen python3.12 tools/qgis_project.py
"""
import sys
from pathlib import Path

from qgis.core import (QgsApplication, QgsCategorizedSymbolRenderer, QgsColorRampShader, QgsCoordinateReferenceSystem,
                       QgsFillSymbol, QgsLayerTreeGroup, QgsLineSymbol, QgsMapRendererParallelJob, QgsMapSettings,
                       QgsMarkerSymbol, QgsPalLayerSettings, QgsProject, QgsRasterLayer, QgsRasterShader, QgsRendererCategory,
                       QgsRectangle, QgsSingleBandPseudoColorRenderer, QgsSingleSymbolRenderer, QgsTextBufferSettings,
                       QgsTextFormat, QgsVectorLayer, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'outputs'
GPKG = OUT / 'easement.gpkg'
COLORS = {'engineering': '#C2410C', 'environment': '#047857', 'community': '#7C3AED'}
NAMES = {'engineering': 'Engineering', 'environment': 'Environment', 'community': 'Community'}

qgs = QgsApplication([], False)
qgs.initQgis()
project = QgsProject.instance()
project.setCrs(QgsCoordinateReferenceSystem('EPSG:3979'))
project.setTitle('easement: Tumbler Ridge to W.A.C. Bennett Dam corridor study')
project.setFileName(str(OUT / 'easement.qgz'))
root = project.layerTreeRoot()


def vec(layer, name, subset=None):
    uri = f'{GPKG}|layername={layer}' + (f'|subset={subset}' if subset else '')
    lyr = QgsVectorLayer(uri, name, 'ogr')
    if not lyr.isValid():
        sys.exit(f'invalid layer {layer}')
    return lyr


def line(color, width, dash=None, alpha=1.0):
    props = {'line_color': color, 'line_width': str(width), 'line_width_unit': 'MM', 'capstyle': 'round', 'joinstyle': 'round'}
    if dash:
        props.update(use_custom_dash='1', customdash=dash, customdash_unit='MM')
    s = QgsLineSymbol.createSimple(props)
    s.setOpacity(alpha)
    return s


def fill(color, outline, alpha=0.15, outline_width=0.4, dash=False):
    s = QgsFillSymbol.createSimple({'color': color, 'outline_color': outline, 'outline_width': str(outline_width),
                                    'outline_style': 'dash' if dash else 'solid'})
    s.symbolLayer(0).setFillColor(QColor(color).lighter(100))
    c = QColor(color)
    c.setAlphaF(alpha)
    s.symbolLayer(0).setFillColor(c)
    return s


def labels(lyr, expr, size=9, color='#1F2328', italic=False, bold=False):
    st = QgsPalLayerSettings()
    st.fieldName = expr
    st.isExpression = True
    fmt = QgsTextFormat()
    f = QFont('Sans')
    f.setItalic(italic)
    f.setBold(bold)
    fmt.setFont(f)
    fmt.setSize(size)
    fmt.setColor(QColor(color))
    buf = QgsTextBufferSettings()
    buf.setEnabled(True)
    buf.setSize(1.0)
    buf.setColor(QColor('#FAFAF7'))
    fmt.setBuffer(buf)
    st.setFormat(fmt)
    lyr.setLabeling(QgsVectorLayerSimpleLabeling(st))
    lyr.setLabelsEnabled(True)


def add(group: QgsLayerTreeGroup, lyr, visible=True):
    project.addMapLayer(lyr, False)
    node = group.addLayer(lyr)
    node.setItemVisibilityChecked(visible)
    return lyr


g_res, g_con, g_inf, g_base = (root.addGroup(n) for n in ('Results', 'Constraints', 'Existing infrastructure', 'Base'))

# Results
r = vec('routes', 'Routes (three scenarios)')
r.setRenderer(QgsCategorizedSymbolRenderer('key', [QgsRendererCategory(k, line(c, 0.9), NAMES[k]) for k, c in COLORS.items()]))
labels(r, "name || ' route, ' || format_number(length_km, 1) || ' km'", size=9, bold=True)
add(g_res, r)
cr = vec('crossings', 'Crossings (by KP)')
sym = {'watercourse': ('triangle', '#3E7FB4'), 'road': ('square', '#1F2328'), 'railway': ('square', '#1F2328'),
       'pipeline': ('diamond', '#6B4F8A'), 'power line': ('diamond', '#1F2328')}
cr.setRenderer(QgsCategorizedSymbolRenderer('kind', [QgsRendererCategory(k, QgsMarkerSymbol.createSimple({'name': s, 'color': c, 'size': '1.8', 'outline_color': '#FAFAF7'}), k)
                                                     for k, (s, c) in sym.items()]))
add(g_res, cr, visible=False)
co = vec('corridors', 'Least-cost corridors (within 0.5% of best)')
co.setRenderer(QgsCategorizedSymbolRenderer('scenario', [QgsRendererCategory(k, fill(c, c, 0.18, 0.0), NAMES[k]) for k, c in COLORS.items()]))
add(g_res, co)
sens = QgsRasterLayer(str(OUT / 'sensitivity.tif'), 'Sensitivity: % of 60 blended runs using each cell')
shader = QgsRasterShader()
ramp = QgsColorRampShader(0, 100)
ramp.setColorRampType(QgsColorRampShader.Interpolated)
ramp.setColorRampItemList([QgsColorRampShader.ColorRampItem(0, QColor(0, 0, 0, 0), '0'),
                           QgsColorRampShader.ColorRampItem(1, QColor('#BFD3E6'), '1%'),
                           QgsColorRampShader.ColorRampItem(50, QColor('#4A7FB0'), '50%'),
                           QgsColorRampShader.ColorRampItem(100, QColor('#0B2E59'), '100%')])
shader.setRasterShaderFunction(ramp)
sens.setRenderer(QgsSingleBandPseudoColorRenderer(sens.dataProvider(), 1, shader))
add(g_res, sens, visible=False)
ends = vec('endpoints', 'Substations (route ends)')
ends.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({'name': 'square', 'color': '#FAFAF7', 'outline_color': '#1F2328', 'outline_width': '0.5', 'size': '3.2'})))
labels(ends, 'label', size=9, bold=True)
add(g_res, ends)

# Constraints
pa = vec('input_protected', 'Parks and protected areas (no-go)', '"PA_OECM_DF" = 1')
pa.setRenderer(QgsSingleSymbolRenderer(fill('#2F7D4A', '#2F7D4A', 0.10, 0.4, dash=True)))
labels(pa, 'title(lower("NAME_E"))', size=7.5, color='#2F6B42')
add(g_con, pa)
oe = vec('input_protected', 'Other conserved areas (costly)', '"PA_OECM_DF" = 2')
oe.setRenderer(QgsSingleSymbolRenderer(fill('#B59A2E', '#B59A2E', 0.06, 0.2)))
add(g_con, oe, visible=False)
rs = vec('input_reserve', 'First Nations reserves (no-go)')
rs.setRenderer(QgsSingleSymbolRenderer(fill('#9A6B1B', '#9A6B1B', 0.18, 0.5)))
labels(rs, 'name', size=7.5, color='#7A5414')
add(g_con, rs)
ng = QgsRasterLayer(str(OUT / 'no_go.tif'), 'All no-go ground')
sh = QgsRasterShader()
rp = QgsColorRampShader(0, 1)
rp.setColorRampType(QgsColorRampShader.Discrete)
rp.setColorRampItemList([QgsColorRampShader.ColorRampItem(0, QColor(0, 0, 0, 0), 'allowed'),
                         QgsColorRampShader.ColorRampItem(1, QColor(120, 48, 40, 90), 'no-go')])
sh.setRasterShaderFunction(rp)
ng.setRenderer(QgsSingleBandPseudoColorRenderer(ng.dataProvider(), 1, sh))
add(g_con, ng, visible=False)

# Existing infrastructure and base
pl = vec('input_power_line', 'Power lines (CanVec)')
pl.setRenderer(QgsSingleSymbolRenderer(line('#1F2328', 0.35, '3;1;0.5;1')))
add(g_inf, pl)
pp = vec('input_pipeline', 'Pipelines (CanVec)')
pp.setRenderer(QgsSingleSymbolRenderer(line('#6B4F8A', 0.35, '2;1')))
add(g_inf, pp)
rd = vec('input_road', 'Roads (CanVec)')
rd.setRenderer(QgsSingleSymbolRenderer(line('#5B6068', 0.18, alpha=0.8)))
add(g_inf, rd)
rw = vec('input_railway', 'Railways (CanVec)')
rw.setRenderer(QgsSingleSymbolRenderer(line('#3B3F45', 0.3, '0.4;1')))
add(g_inf, rw)
pn = vec('input_place_name', 'Place names', "\"namdesc_en\" IN ('Unincorporated place','Other Municipal-District Area-Major Agglom.','Hydraulic Construction')")
pn.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple({'name': 'circle', 'color': '#1F2328', 'size': '1.0', 'outline_style': 'no'})))
labels(pn, 'name_en', size=8)
add(g_base, pn)
wc = vec('input_watercourse', 'Rivers and creeks (CanVec 1:250K)')
wc.setRenderer(QgsSingleSymbolRenderer(line('#3E7FB4', 0.2, alpha=0.8)))
add(g_base, wc)
wb = vec('input_waterbody', 'Lakes (CanVec 1:250K)')
wb.setRenderer(QgsSingleSymbolRenderer(fill('#9EC1DA', '#3E7FB4', 0.8, 0.15)))
add(g_base, wb)
rel = QgsRasterLayer(str(OUT / 'relief_90m.tif'), 'Relief (MRDEM-30 hillshade, 90 m)')
add(g_base, rel)

ext = r.extent()
ext.grow(9000)
project.viewSettings().setDefaultViewExtent(__import__('qgis.core', fromlist=['QgsReferencedRectangle']).QgsReferencedRectangle(ext, project.crs()))
project.writeEntryBool('Paths', '/Absolute', False)
if not project.write():
    sys.exit('could not write the project')

# Preview, rendered by QGIS from the saved project's layers.
ms = QgsMapSettings()
ms.setLayers([l for l in (r, ends, co, pa, rs, pl, pp, rd, pn, wc, wb, rel)])
ms.setDestinationCrs(project.crs())
ms.setBackgroundColor(QColor('#FAFAF7'))
w = 1100
ms.setOutputSize(QSize(w, int(w * ext.height() / ext.width())))
ms.setExtent(ext)
job = QgsMapRendererParallelJob(ms)
job.start()
job.waitForFinished()
img = job.renderedImage()
dest = ROOT / 'docs' / 'media' / 'qgis-preview.png'
dest.parent.mkdir(parents=True, exist_ok=True)
img.save(str(dest), 'png')
print('wrote', OUT / 'easement.qgz', 'and', dest, img.width(), 'x', img.height(), '| layers:', len(project.mapLayers()))
qgs.exitQgis()
