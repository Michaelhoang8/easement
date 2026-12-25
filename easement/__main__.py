"""python -m easement {fetch|run|site|draw|all}"""
import argparse
import json

ap = argparse.ArgumentParser(prog='easement')
ap.add_argument('step', choices=['fetch', 'run', 'site', 'draw', 'all'])
ap.add_argument('--runs', type=int, default=None, help='number of sensitivity runs (default 60)')
a = ap.parse_args()
if a.step in ('fetch', 'all'):
    from . import fetch
    m = fetch.run()
    print('fetch:', json.dumps({k: m[k].get('features', m[k].get('shape')) if isinstance(m[k], dict) and k != 'canvec' else '' for k in m if k not in ('retrieved', 'crs', 'bounds')}))
if a.step in ('run', 'all'):
    from . import pipeline
    from .route import SENSITIVITY_RUNS
    print('run:', json.dumps(pipeline.run(a.runs or SENSITIVITY_RUNS)))
if a.step in ('site', 'all'):
    from . import site
    print('site:', json.dumps(site.build()))
    print('outputs:', json.dumps(site.outputs()))
if a.step == 'draw':
    from . import draw
    print('draw:', json.dumps(draw.build()))
