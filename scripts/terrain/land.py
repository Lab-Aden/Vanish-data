"""Public land from USGS's Protected Areas Database (PAD-US 4.1, public domain).

land.py <state abbreviation> <out polygons.jl> <out labels.jl>

Reads USGS's own map service (overlaps already sorted out). Keeps land the
public owns or may enter; leaves out private easements that aren't open.
"""
import json, re, sys, time, urllib.parse, urllib.request

URL = "https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/PADUS_Management_Areas/FeatureServer/0/query"
MANAGERS = {
    "USFS": "US Forest Service", "NPS": "National Park Service", "BLM": "Bureau of Land Management",
    "FWS": "US Fish & Wildlife Service", "USACE": "Army Corps of Engineers", "TVA": "Tennessee Valley Authority",
    "DOD": "US military", "USBR": "Bureau of Reclamation", "DOE": "US Department of Energy", "NOAA": "NOAA",
    "ARS": "USDA research land", "BIA": "Bureau of Indian Affairs", "TRIB": "Tribal land",
    "SPR": "State parks", "SFW": "State fish & wildlife", "SDNR": "State natural resources", "SLB": "State land board",
    "SDC": "State conservation", "SDOL": "State lands", "CITY": "City", "CNTY": "County", "REG": "Regional agency",
    "RWD": "Regional water district", "NGO": "Conservation group", "PVT": "Private", "JNT": "Shared management",
}
ACCESS = {"OA": "open", "RA": "limited", "XA": "closed"}


def ask(**q):
    q["f"] = q.get("f", "json")
    data = urllib.parse.urlencode(q).encode()
    for i in range(7):
        try:
            r = json.load(urllib.request.urlopen(URL, data=data, timeout=180))
            if "error" in r:
                raise RuntimeError(r["error"])
            return r
        except Exception as e:
            err = e
            time.sleep(5 * (i + 1))
    raise err


def keep(p):
    own, access, cat = p["Own_Type"], p["Pub_Access"], p["Category"]
    if own == "TRIB" or p["Mang_Type"] == "TRIB":
        return True  # shown as closed: ask the tribe first
    if cat == "Proclamation":
        return p["Mang_Name"] == "DOD"  # other proclamation lines take in private land
    if cat == "Easement" or own in ("PVT", "NGO"):
        return access in ("OA", "RA")
    return True


def main():
    st, out, labels = sys.argv[1:4]
    where = f"State_Nm='{st}'"
    ids = sorted(ask(where=where, returnIdsOnly="true")["objectIds"] or [])
    print("areas in the database:", len(ids))
    assert ids, "no public land came back"
    kept = got = empty = 0
    with open(out, "w") as f, open(labels, "w") as lf:
        queue = [ids[i:i + 100] for i in range(0, len(ids), 100)]
        while queue:
            chunk = queue.pop(0)
            r = ask(objectIds=",".join(map(str, chunk)), outSR=4326, f="geojson", geometryPrecision=5,  # (asking it to simplify returns no shapes at all)
                   
                    outFields="Category,Own_Type,Mang_Type,Mang_Name,Loc_Mang,Unit_Nm,Loc_Nm,Pub_Access,GIS_AcreD")
            feats = r["features"]
            if len(feats) < len(chunk):  # the service cuts long answers short
                if len(chunk) == 1:
                    raise RuntimeError(f"area {chunk[0]} is missing")
                half = len(chunk) // 2
                queue[:0] = [chunk[:half], chunk[half:]]
                continue
            got += len(feats)
            for x in feats:
                p = x["properties"]
                if not x["geometry"]:
                    empty += 1
                    continue
                if not keep(p):
                    continue
                tribal = p["Own_Type"] == "TRIB" or p["Mang_Type"] == "TRIB"
                military = p["Mang_Name"] == "DOD"
                access = "closed" if tribal or (military and p["Pub_Access"] != "OA") else ACCESS.get(p["Pub_Access"], "unknown")
                name = next((n.strip() for n in (p["Unit_Nm"], p["Loc_Nm"]) if n and n.strip() and not re.fullmatch(r"(?i)unk.*|n/?a|none|\d+", n.strip())), None)
                who = "Tribal land" if tribal else MANAGERS.get(p["Mang_Name"])
                loc = (p["Loc_Mang"] or "").strip()
                if p["Mang_Type"] in ("STAT", "LOC", "DIST", "NGO", "JNT") and 3 < len(loc) < 60 and not loc.upper().startswith("UNK"):
                    who = loc
                a = {"access": access}
                if name: a["name"] = name
                if who: a["who"] = who
                f.write(json.dumps({"type": "Feature", "properties": a, "geometry": x["geometry"]}) + "\n")
                kept += 1
                if name:
                    c = biggest_centre(x["geometry"])
                    acres = p["GIS_AcreD"] or 0
                    z = 8 if acres > 50000 else 9 if acres > 10000 else 10 if acres > 2000 else 11 if acres > 400 else 12 if acres > 50 else 13
                    lf.write(json.dumps({"type": "Feature", "properties": {"name": name, "access": access},
                                         "tippecanoe": {"minzoom": z}, "geometry": {"type": "Point", "coordinates": c}}) + "\n")
    assert got == len(ids)
    print("areas kept:", kept, "without a shape:", empty)
    assert kept and empty < len(ids) * 0.02


def biggest_centre(g):
    """A point inside the biggest piece (GDAL), for the name."""
    from osgeo import ogr
    ogr.UseExceptions()
    o = ogr.CreateGeometryFromJson(json.dumps(g))
    if o.GetGeometryName() == "MULTIPOLYGON":
        o = max((o.GetGeometryRef(i).Clone() for i in range(o.GetGeometryCount())), key=lambda q: q.GetArea())
    p = o.Buffer(0).PointOnSurface() if not o.IsValid() else o.PointOnSurface()
    if p is None or p.IsEmpty():
        p = o.Centroid()
    return [round(p.GetX(), 5), round(p.GetY(), 5)]


if __name__ == "__main__":
    main()
