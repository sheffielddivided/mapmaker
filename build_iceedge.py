"""
Bygger data/iceedge.json: den politiske iskanten i Barentshavet fra budsjettavtalen for 2027
(desember 2026), dvs. linjen der isfrekvensen i april er 0,5 % (andelen aprildager med minst 15 %
iskonsentrasjon i 30-årsperioden 1996–2025), slik Havforskningsinstituttet og Norsk Polarinstitutt
anbefalte i det faglige grunnlaget for forvaltningsplanene (november 2026).

Linjen er 0,5 %-isolinjen for april fra Norsk Polarinstitutts isfrekvensdata
(https://doi.org/10.21334/npolar.2014.a89b2682, CC BY 4.0), avgrenset til Barentshavet på norsk side:
øst for lengdegraden gjennom Sørkapp (16,5° Ø) og vest for delelinjen mot Russland
(østkanten av norsk sektor i bakgrunnskartet). Avtalen er ikke publisert som kartdata, så
avgrensningen er vår egen; selve linjen er Polarinstituttets.

Kjøres for hånd (krever shapely, pyproj og pyshp), etter at datasettet er lastet ned og pakket ut:

    curl -L -o sif.zip "https://api.npolar.no/dataset/a89b2682-e1f8-44b5-ab73-e6ba65f3a7a7/attachment/1f4ecbb8-2f67-4192-85ea-34897bb70166/_blob"
    unzip sif.zip -d sif
    python build_iceedge.py data/basemap.json sif data/iceedge.json
"""
import json
import sys

import shapefile
from pyproj import Transformer
from shapely.geometry import LineString, box, shape
from shapely.ops import linemerge, unary_union

BASEMAP, SRC, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
PERIOD, MONTH, FREQ = '1996-2025', '04', 0.5


def topo_features(topo, name):
    sx, sy = topo['transform']['scale']; tx, ty = topo['transform']['translate']
    arcs = []
    for a in topo['arcs']:
        x = y = 0; pts = []
        for dx, dy in a:
            x += dx; y += dy; pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)
    arc = lambda i: arcs[i] if i >= 0 else arcs[~i][::-1]
    def ring(idx):
        pts = []
        for i in idx:
            p = arc(i); pts += p if not pts else p[1:]
        return pts
    out = []
    for g in topo['objects'][name]['geometries']:
        if g['type'] == 'Polygon': geom = {'type': 'Polygon', 'coordinates': [ring(r) for r in g['arcs']]}
        elif g['type'] == 'MultiPolygon': geom = {'type': 'MultiPolygon', 'coordinates': [[ring(r) for r in p] for p in g['arcs']]}
        else: continue
        out.append((g.get('properties', {}), shape(geom).buffer(0)))
    return out


# Isolinjene er i EASE-Grid 2.0 Nord (Lambert asimutal flatetro, sentrert på Nordpolen).
tr = Transformer.from_crs('EPSG:6931', 'EPSG:4326', always_xy=True)
r = shapefile.Reader(f'{SRC}/seaice_frequency_{PERIOD}_isolines/seaice_frequency_{PERIOD}_isolines_{MONTH}')
lines = []
for sr in r.iterShapeRecords():
    if abs(sr.record[0] - FREQ) > 1e-9: continue
    pts = sr.shape.points; parts = list(sr.shape.parts) + [len(pts)]
    for a, b in zip(parts[:-1], parts[1:]):
        xs, ys = tr.transform(*zip(*pts[a:b]))
        lines.append(LineString(list(zip(xs, ys))))

# Norsk side: norsk sektor i bakgrunnskartet (blokknettet går til 74,5° N og følger delelinjen mot
# Russland), pluss havet nord for den og vest for 37° Ø. Linjen starter ved lengdegraden gjennom Sørkapp:
# lenger vest følger 0,5 %-linjen vestkysten av Svalbard og Framstredet, utenfor Barentshavet.
no = next(g for p, g in topo_features(json.load(open(BASEMAP)), 'sectorAreas') if p.get('cc') == 'no')
norway = unary_union([no, box(10, 74.5, 37, 82)])
east_of_west_limit = box(16.5, 60, 60, 82)
keep = norway.intersection(east_of_west_limit)

clipped = unary_union(lines).intersection(keep)
merged = linemerge(clipped) if clipped.geom_type == 'MultiLineString' else clipped
parts = list(merged.geoms) if hasattr(merged, 'geoms') else [merged]
parts = [p.simplify(0.005) for p in parts if p.length > 0.2]   # dropp små biter ved kanten av utsnittet
coords = [[[round(x, 4), round(y, 4)] for x, y in p.coords] for p in parts]
geom = {'type': 'LineString', 'coordinates': coords[0]} if len(coords) == 1 else {'type': 'MultiLineString', 'coordinates': coords}
fc = {'type': 'FeatureCollection', 'features': [{
    'type': 'Feature',
    'properties': {'name': 'Iskanten (0,5 % isfrekvens i april, 1996–2025)', 'freq': FREQ, 'month': 4, 'period': PERIOD,
                   'source': 'Norsk Polarinstitutt (CC BY 4.0)'},
    'geometry': geom}]}
json.dump(fc, open(OUT, 'w'), ensure_ascii=False, separators=(',', ':'))
print(f'{OUT}: {len(coords)} del(er), {sum(len(c) for c in coords)} punkter')
