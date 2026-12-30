#!/bin/bash
# Streams, lakes and springs from the USGS National Hydrography Dataset. water.sh <State_Name>
set -euo pipefail
curl -sSfL --retry 6 --retry-all-errors -o nhd.zip \
  "https://prd-tnm.s3.amazonaws.com/StagedProducts/Hydrography/NHD/State/GPKG/NHD_H_$1_State_GPKG.zip"
unzip -qo nhd.zip '*.gpkg' -d nhd; rm nhd.zip
G=$(find nhd -name '*.gpkg' | head -1)
# States name the shape column differently ("SHAPE", "Shape", "geom").
S=$(ogrinfo -so "$G" NHDFlowline | sed -n 's/^Geometry Column = //p')
[ -n "$S" ] || { echo "no shape column in $G" >&2; exit 1; }
# Does it run all year (46006), part of the year (46003) or only after rain (46007)?
K="case fcode when 46006 then 'year' when 46003 then 'season' when 46007 then 'rain' else case ftype when 336 then 'canal' else 'stream' end end"
C=(-clipsrc area.gpkg -lco COORDINATE_PRECISION=6 -t_srs EPSG:4326 -dim XY -dialect sqlite)
ogr2ogr -f GeoJSONSeq "${C[@]}" named.jl "$G" -sql "select $K as kind, gnis_name as name, $S from NHDFlowline where gnis_name is not null and ftype in (460,336,558,334)" & a=$!
ogr2ogr -f GeoJSONSeq "${C[@]}" small.jl "$G" -sql "select $K as kind, $S from NHDFlowline where gnis_name is null and ftype in (460,336,334)" & b=$!
ogr2ogr -f GeoJSONSeq "${C[@]}" points.jl "$G" -sql "select case ftype when 458 then 'spring' when 487 then 'waterfall' else 'well' end as kind, gnis_name as name, $S from NHDPoint where ftype in (458,487,488)" & c=$!
ogr2ogr -f GeoJSONSeq "${C[@]}" lakes.jl "$G" -sql "select case when ftype=466 then 'swamp' when fcode=39001 then 'season' else 'lake' end as kind, gnis_name as name, $S from NHDWaterbody where ftype in (390,436,466)" & d=$!
for p in $a $b $c $d; do wait $p; done
rm -r nhd
O=(-q -f -P --no-tile-size-limit --no-feature-limit -r1 --simplification=4 --simplify-only-low-zooms -t "$PWD")
tippecanoe "${O[@]}" -o w1.mbtiles -l streams -Z8 -z13 --coalesce --reorder named.jl
parts=(w1.mbtiles)
i=2
for l in "streams 12 small" "lakes 9 lakes" "points 8 points"; do
  read -r layer z f <<< "$l"
  echo "$f: $(wc -l < $f.jl)"
  if [ -s "$f.jl" ]; then tippecanoe "${O[@]}" -o "w$i.mbtiles" -l "$layer" -Z"$z" -z13 "$f.jl"; parts+=("w$i.mbtiles"); fi
  i=$((i + 1))
done
rm ./*.jl
tile-join -q -f -pk -o water.pmtiles "${parts[@]}"
rm w?.mbtiles
