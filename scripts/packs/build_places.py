"""
Builds the offline address & place search file (<name>.vplaces, a SQLite database).

  streets  : one row per street in each city (name, city, state, postcode, a point)
  addr     : house numbers on each street with their position (from Overture addresses)
  places   : named places from OpenStreetMap (towns, stores, parks, hospitals...)
  search   : full-text index over streets and places (FTS5)

Street words are normalised the same way the phone normalises what you type
(street -> st, north -> n ...), so "123 North Main Street" finds "123 N MAIN ST".

Usage: python3 build_places.py OUT.vplaces addresses.parquet places.geojsonseq NAME
"""
import json, re, sqlite3, sys

import duckdb

ABBR = {
    "street": "st", "avenue": "ave", "av": "ave", "road": "rd", "drive": "dr", "lane": "ln", "boulevard": "blvd",
    "highway": "hwy", "court": "ct", "place": "pl", "circle": "cir", "parkway": "pkwy", "terrace": "ter",
    "trail": "trl", "square": "sq", "pike": "pike", "cove": "cv", "point": "pt", "crossing": "xing",
    "north": "n", "south": "s", "east": "e", "west": "w", "northeast": "ne", "northwest": "nw",
    "southeast": "se", "southwest": "sw", "saint": "st", "mount": "mt", "fort": "ft", "county": "co",
    "route": "rte", "expressway": "expy", "freeway": "fwy", "extension": "ext", "heights": "hts",
}


def norm(s):
    words = re.findall(r"[a-z0-9]+", (s or "").lower())
    return " ".join(ABBR.get(w, w) for w in words)


def title(s):
    return " ".join(w if any(c.isdigit() for c in w) else w.capitalize() for w in (s or "").split())


def main(out, addresses, places, name):
    db = sqlite3.connect(out)
    db.executescript("""
      PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;
      CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
      CREATE TABLE streets(id INTEGER PRIMARY KEY, name TEXT, city TEXT, state TEXT, postcode TEXT, lon REAL, lat REAL);
      CREATE TABLE addr(street INTEGER, num TEXT, n INTEGER, unit TEXT, lon REAL, lat REAL);
      CREATE TABLE places(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, lon REAL, lat REAL);
      CREATE VIRTUAL TABLE search USING fts5(words, ref UNINDEXED, tokenize='unicode61');
    """)

    con = duckdb.connect()
    rows = con.execute(f"""
      SELECT street, coalesce(address_levels[2].value, postal_city, '') AS city,
             coalesce(address_levels[1].value, '') AS state, coalesce(postcode, '') AS postcode,
             number, unit, lon, lat
      FROM read_parquet('{addresses}')
      WHERE street IS NOT NULL AND number IS NOT NULL
      ORDER BY state, city, street
    """).fetchall()

    streets = {}
    addr_rows = []
    for street, city, state, postcode, number, unit, lon, lat in rows:
        key = (norm(street), norm(city), state)
        sid = streets.get(key)
        if sid is None:
            sid = len(streets) + 1
            streets[key] = sid
            db.execute("INSERT INTO streets VALUES (?,?,?,?,?,?,?)", (sid, title(street), title(city), state, postcode, lon, lat))
            db.execute("INSERT INTO search VALUES (?,?)", (f"{key[0]} {key[1]} {state.lower()} {postcode}", f"s{sid}"))
        m = re.match(r"\d+", number)
        addr_rows.append((sid, number, int(m.group()) if m else None, unit, round(lon, 6), round(lat, 6)))
        if len(addr_rows) >= 200000:
            db.executemany("INSERT INTO addr VALUES (?,?,?,?,?,?)", addr_rows)
            addr_rows.clear()
    db.executemany("INSERT INTO addr VALUES (?,?,?,?,?,?)", addr_rows)
    print(f"{len(rows)} addresses on {len(streets)} streets")

    n_places = 0
    with open(places) as f:
        for line in f:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            feat = json.loads(line)
            p = feat.get("properties", {})
            nm = p.get("name")
            if not nm:
                continue
            kind = next((p[k] if p[k] != "yes" else k for k in ("place", "amenity", "shop", "tourism", "leisure", "healthcare", "office", "natural", "historic") if k in p), "")
            g = feat["geometry"]
            pts = []
            def walk(c):
                if isinstance(c[0], (int, float)):
                    pts.append(c)
                else:
                    for x in c:
                        walk(x)
            walk(g["coordinates"])
            lon = sum(x[0] for x in pts) / len(pts)
            lat = sum(x[1] for x in pts) / len(pts)
            n_places += 1
            db.execute("INSERT INTO places VALUES (?,?,?,?,?)", (n_places, nm, kind.replace("_", " "), round(lon, 6), round(lat, 6)))
            db.execute("INSERT INTO search VALUES (?,?)", (f"{norm(nm)} {norm(kind)}", f"p{n_places}"))
    print(f"{n_places} places")

    db.execute("CREATE INDEX addr_street ON addr(street, n)")
    db.executemany("INSERT INTO meta VALUES (?,?)", [
        ("name", name), ("format", "1"),
        ("attribution", "Addresses: Overture Maps Foundation (OpenAddresses, US DOT National Address Database and others). Places: © OpenStreetMap contributors (ODbL)."),
    ])
    db.execute("INSERT INTO search(search) VALUES('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()


if __name__ == "__main__":
    main(*sys.argv[1:5])
