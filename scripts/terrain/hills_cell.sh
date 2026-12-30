#!/bin/bash
# One 1-degree square of elevation lines: USGS elevation tile -> contours -> map tiles.
# hills_cell.sh <west> <south>   (uses $FT, $INDEX_FT, $DEM, area.gpkg; writes cells/<cell>-{index,contour}.mbtiles)
set -euo pipefail
x=$1; y=$2
ns=$(printf 'n%02d' $((y + 1))); [ $((y + 1)) -lt 0 ] && exit 0
cell="${ns}w$(printf '%03d' $((-x)))"
url="https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/$DEM/TIFF/current/$cell/USGS_${DEM}_$cell.tif"
for try in 1 2 3 4 5 6; do
  code=$(curl -sS -m 600 -o "dem_$cell.tif" -w '%{http_code}' "$url") || code=000
  [ "$code" = 200 ] && break
  # No tile exists for open water (and for parts of Canada and Mexico).
  if [ "$code" = 404 ]; then echo "no elevation tile $cell"; echo "$cell" >> missing.txt; rm -f "dem_$cell.tif"; exit 0; fi
  sleep $((try * 10))
done
[ "$code" = 200 ] || { echo "could not download $cell ($code)" >&2; exit 1; }
step=$(python3 -c "print({'1': 1/7200, '2': 1/3600}['$DEM'])")
read -r e n < <(python3 -c "print($x + 1 + $step, $y + 1 + $step)")
# Halving the pixel size with a smooth curve rounds off the staircase look; one extra pixel lets squares meet.
gdalwarp -q -overwrite -r cubicspline -tr "$step" "$step" -te "$x" "$y" "$e" "$n" \
  -cutline area.gpkg -dstnodata -999999 "dem_$cell.tif" "s_$cell.tif"
rm "dem_$cell.tif"
# Heights are in metres, so ask for lines every FT feet in metres and label them in feet.
gdal_contour -q -i "$(python3 -c "print($FT * 0.3048)")" -a m -f FlatGeobuf "s_$cell.tif" "c_$cell.fgb"
rm "s_$cell.tif"
q="cast(round(m/0.3048) as integer)"
o=(-q -f -P --no-tile-size-limit --no-feature-limit -r1 --simplification=4 --simplify-only-low-zooms -t "$PWD")
make() { # layer, min zoom, condition
  ogr2ogr -f GeoJSONSeq -lco COORDINATE_PRECISION=6 "$1_$cell.jl" "c_$cell.fgb" -dialect sqlite \
    -sql "select $q as ft, geometry from contour where $q % $INDEX_FT $3"
  if [ -s "$1_$cell.jl" ]; then tippecanoe "${o[@]}" -o "cells/$cell-$1.mbtiles" -l "$1" -Z"$2" -z13 "$1_$cell.jl"; fi
  rm -f "$1_$cell.jl"
}
make index 9 "= 0"
make contour 12 "<> 0"
rm "c_$cell.fgb"
