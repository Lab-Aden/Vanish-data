#!/bin/bash
# Builds one state's hills, water and public land packs. All data is US Government public domain.
#   build.sh <pack name> <state abbreviation> <State_Name> <feet between lines> [hills water land]
# Run in an empty folder. Writes <pack>.vhills, <pack>.vwater, <pack>.vland (PMTiles files).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
name=$1; st=$2; state=$3; export FT=$4; shift 4
what=" ${*:-hills water land} "
export INDEX_FT=$((FT * 5)) DEM=1
[ "$st" = AK ] && export DEM=2

curl -sSfL --retry 6 --retry-all-errors -o gu.zip "https://prd-tnm.s3.amazonaws.com/StagedProducts/GovtUnit/Shape/GOVTUNIT_${state}_State_Shape.zip"
unzip -qo gu.zip -d gu
# The state plus about 3 miles, so lines don't stop right at the border.
ogr2ogr -f GPKG -overwrite area.gpkg "$(find gu -name GU_StateOrTerritory.shp)" -nln area -dialect sqlite \
  -sql "select st_simplify(st_buffer(st_simplify(st_union(geometry),0.002),0.05),0.005) g from GU_StateOrTerritory where state_name='${state//_/ }'"
rm -r gu gu.zip

if [[ $what == *" hills "* ]]; then
  mkdir -p cells; : > missing.txt
  python3 - > squares.txt <<'P'
from osgeo import ogr
ogr.UseExceptions()
ds = ogr.Open("area.gpkg"); layer = ds.GetLayer(0)
feature = layer.GetNextFeature()  # GDAL frees the shape with its feature, so hold on to it
g = feature.GetGeometryRef()
w, e, s, n = g.GetEnvelope()
import math
for y in range(math.floor(s), math.ceil(n)):
    for x in range(max(-180, math.floor(w)), min(0, math.ceil(e))):
        b = ogr.CreateGeometryFromWkt(f"POLYGON(({x} {y},{x+1} {y},{x+1} {y+1},{x} {y+1},{x} {y}))")
        if b.Intersects(g): print(x, y)
P
  echo "elevation squares: $(wc -l < squares.txt)"
  TIPPECANOE_MAX_THREADS=1 xargs -P"$(nproc)" -L1 bash "$here/hills_cell.sh" < squares.txt
  echo "squares with no tile (water or outside the US): $(wc -l < missing.txt)"
  tile-join -q -f -pk -o hills.pmtiles cells/*.mbtiles
  mv hills.pmtiles "$name.vhills"; rm -r cells
fi
if [[ $what == *" water "* ]]; then bash "$here/water.sh" "$state"; mv water.pmtiles "$name.vwater"; fi
if [[ $what == *" land "* ]]; then
  python3 "$here/land.py" "$st" land.jl land-labels.jl
  O=(-q -f -P --no-tile-size-limit --no-feature-limit -r1 --simplification=4 --simplify-only-low-zooms -t "$PWD")
  tippecanoe "${O[@]}" -o l1.mbtiles -l land -Z7 -z13 land.jl
  tippecanoe "${O[@]}" -o l2.mbtiles -l names -Z8 -z13 land-labels.jl
  tile-join -q -f -pk -o land.pmtiles l1.mbtiles l2.mbtiles
  mv land.pmtiles "$name.vland"; rm l?.mbtiles land*.jl
fi
ls -l "$name".v*
