# easement

![Drawing a power line across a printed map of mountains and forest, then seeing the computer's line beside it](docs/media/draw.webp)

**Where should a new power line go?** This works out three answers for a made-up 115 km line in northeastern British Columbia, using real maps of the mountains, rivers, forests, parks, reserves and homes in the way. One answer is the easiest to build, one does the least harm to nature, and one stays furthest from people.

### [Draw your own line](https://michaelhoang8.github.io/easement/draw.html) · [See the full study](https://michaelhoang8.github.io/easement/) · [Open it in QGIS](outputs/easement.qgz)

It scores every 30 metres of ground, finds the cheapest way across for each point of view, then does it 60 more times with the priorities mixed at random to see how sure the answer is.

![Switching between the three routes, following one along its length, and the 60 mixed runs](docs/media/walkthrough.gif)

## What it found

| | Engineering | Environment | Community |
|---|---|---|---|
| The question | cheapest and easiest to build | least habitat, water and conserved land disturbed | furthest from homes, farms and towns |
| Length (straight line: 115 km) | 143.7 km | 148.1 km | **128.9 km** |
| Beside an existing power line, pipeline, highway or railway | 78% | **89%** | 46% |
| New ground opened | 31.5 km | **16.9 km** | 70.0 km |
| Forest cleared | 53.5 km | **35.9 km** | 103.0 km |
| River and creek crossings | 38 | 38 | **33** |
| Buildings within 500 m | 42 | 50 | **0** |
| Steeper than 15° | **8.5 km** | 22.7 km | 8.7 km |

The engineering and environment routes share about 117 km. Both swing west into the Pine Valley and follow the existing pipeline and power-line corridors north to the dam. The community route takes a shorter, more direct line down the middle, west of Chetwynd, between the Moberly Lake reserves and Gwillim Lake Park. It stays away from every building but opens 70 km of new right-of-way through forest.

**How sure is that?** Of 60 random blends of the three priorities, 35 chose the environment-family route, 18 the community route and 7 the engineering variant. The deciding factor is the weight on distance from people. Every blend that gave community less than 28% stayed on a shared corridor, and every blend that gave it more than 56% took the new central line. In between, it depends on how much weight habitat gets.

![The plan view: three routes over terrain, with no-go ground hatched](docs/media/plan.png)

![Elevation profile and crossings along the selected route, by kilometre post](docs/media/profile.png)

![60 blends of priorities, coloured by the route each produced](docs/media/sensitivity.png)

## Draw your own line

On [this page](https://michaelhoang8.github.io/easement/draw.html) you draw the line yourself, with a finger, a mouse or the arrow keys, and it's marked against the computer's best one on the same ground. Pick what matters most and the computer's line moves.

Nobody agrees on the best line. Here's how each one looks to the people who wanted something else:

| The line that's best for | Harder on the ground, say builders | …say people protecting nature | …say people living nearby |
|---|---:|---:|---:|
| Building | | 19% | 7% |
| Nature | 8% | | **40%** |
| People nearby | 5% | 21% | |

The page uses 480 m squares so it can find the best line in your browser in under a tenth of a second. The full study's 30 m lines come out 4 to 19 km longer.

## How it works

1. **Fetch** (`python -m easement fetch`). Downloads the open data and clips it to an 89 × 157 km study area in Canada Atlas Lambert (EPSG:3979):
   - **Terrain:** NRCan's 30 m MRDEM elevation model.
   - **Land cover:** NRCan's 2020 Land Cover of Canada. Both rasters are read as windows straight from cloud-optimized GeoTIFFs, without downloading the national files.
   - **Map features:** CanVec rivers, lakes, power lines, pipelines, roads, railways, buildings and place names. These files are pinned by SHA-256.
   - **Protected and conserved areas:** queried from Environment Canada's CPCAD map service.
   - **First Nations reserves:** from NRCan's Aboriginal Lands boundaries.
2. **Score the ground.** Each factor becomes a 0–1 difficulty for every 30 m cell (15.5 million cells):
   - slope, from none below 5° to hardest at 30°;
   - land cover, scored differently for each point of view;
   - river crossings and a 150 m riparian buffer;
   - wetland;
   - conserved areas;
   - distance to buildings.

   Running 30–200 m beside an existing corridor gets a discount, because new lines are built alongside existing rights-of-way, not on top of them.
3. **No-go ground:** parks and protected areas, First Nations reserves, lakes, slopes over 35°, and anywhere within 100 m of a building.
4. **Route.** For each scenario, cost = 1 + Σ weight × difficulty, scaled by the corridor discount. The least-cost path is found with scikit-image's `MCP_Geometric`, which counts diagonal moves as √2. The **least-cost corridor** is every cell whose best route through it costs within 0.5% of the optimum, worked out from cost accumulated from both ends.
5. **Measure.** Each route is smoothed to remove the grid staircase, then measured:
   - length and elevation profile, total climb, steep sections;
   - land cover crossed, water crossings, conserved land;
   - buildings within 500 m;
   - how much runs beside existing corridors;
   - a crossing schedule by kilometre post, naming rivers and roads from the national geographical names database.
6. **Sensitivity.** 60 more runs, each with a random blend of the three scenarios' weights (Dirichlet(1,1,1)). Each run is labelled by the scenario route it most resembles.
7. **Outputs.**
   - A GeoPackage of routes, corridors, crossings and all inputs.
   - Cost, no-go and sensitivity GeoTIFFs.
   - A results JSON with every measurement.
   - A QGIS project.
   - The web alignment sheet.

The whole run takes about 8 minutes on two CPU cores. CI fetches the data, re-runs everything, checks the result and publishes the site.

![The QGIS project, rendered by QGIS itself](docs/media/qgis-preview.png)

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m easement all          # fetch (about 200 MB of CanVec), run, build the site data
python -m pytest -q tests       # unit tests, plus checks on the real run once it exists
python -m http.server -d site 8000
```

To rebuild the QGIS project (needs QGIS 3.28+ with Python bindings): `QT_QPA_PLATFORM=offscreen python3 tools/qgis_project.py`. The committed project in `outputs/` opens as-is in QGIS and uses relative paths.

## Tests

- **Unit tests** check that routes go around no-go walls, that corridors contain their route, that a cheap band beside an existing line attracts the route, that diagonal steps are measured correctly, and that repeated crossings of one feature are merged.
- **Checks on the real run** fail the build if:
  - any route comes within 1 km of the study-area edge (a sign the box is constraining it);
  - any route enters no-go ground outside the substation pads;
  - any route exceeds the 35° slope limit;
  - the results are incomplete.
- **Draw the line** (7 tests, and a browser that draws at computer and phone size): every bit of a drawn line is counted once, the computer goes round closed ground, and 180 random lines never beat it on the real map. CI makes the sheet again from the original data and compares it with the saved one.

## Honest scope

- **A desk study, not a route.** Real corridor selection involves field surveys, geotechnical work, environmental assessment, landowner and community engagement, and regulatory review. The endpoints are real CanVec transformer stations, but the line itself is hypothetical.
- **First Nations land and rights.** Reserves are treated as no-go here. That is a modelling default, not a substitute for consultation and consent. The study area is in Treaty 8 territory, and Klinse-Za/Twin Sisters Park was set up under a partnership agreement between the West Moberly and Saulteau First Nations and the B.C. and federal governments to protect southern mountain caribou. None of the cost layers stands in for Indigenous knowledge or rights.
- **The weights are judgement calls.** They are mine, set to express each point of view, not calibrated to real project costs. That is why the sensitivity analysis exists: it shows which parts of the answer hold under different judgements and which don't.
- **Data age and scale.** CanVec power lines, pipelines and buildings were mapped at 1:50,000, many decades ago, and miss recent development. Rivers come from the 1:250,000 layer, so small creeks are missing and crossing counts are lower than a field count. Stream names are the nearest named stream within 2.5 km, which is a guide, not a survey.
- **Raster routing.** Routes are found on a 30 m grid and then smoothed. A real alignment has engineered angle points, tower spacing and span limits, none of which is modelled.
- **No cost estimate.** "Relative cost" is the model's own unit, not dollars.

## Credits

- **Data:** Natural Resources Canada (MRDEM-30, 2020 Land Cover of Canada, CanVec, Aboriginal Lands of Canada Legislative Boundaries) and Environment and Climate Change Canada (CPCAD), all under the Open Government Licence – Canada.
- **Software:** GeoPandas, Rasterio, scikit-image, SciPy and QGIS.
- **Fonts:** Barlow, B612 Mono, Syne and Space Grotesk, under the SIL Open Font License.
