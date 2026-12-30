#!/usr/bin/env python3
"""Puts the pictures back into a Gutenberg EPUB that was made without them.

Gutenberg sometimes serves the "with images" EPUB with each picture replaced by
<span id="img_images_fig001.png">description</span>. The original web page still
has the pictures, so fetch them from there and turn the spans back into <img>.

Usage: restore_images.py book.epub   (does nothing if no pictures are missing)
Exits 1 if any picture could not be put back.
"""
import html, io, mimetypes, posixpath, re, subprocess, sys, tempfile, zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, unquote

SPAN = re.compile(r'<span\b([^>]*)\bid="img_([^"]+)"([^>]*)>(.*?)</span>', re.S)

def get(url):
    r = subprocess.run(["curl", "-fsSL", "--retry", "2", "--connect-timeout", "15", "--max-time", "60",
                        "-A", "Mozilla/5.0 (Android 12; Mobile)", url], capture_output=True)
    return r.stdout if r.returncode == 0 else None

def key(src):
    return re.sub(r"[^A-Za-z0-9.-]", "_", unquote(src))

def main(path):
    z = zipfile.ZipFile(path)
    files = {i.filename: z.read(i) for i in z.infolist()}
    order = [i.filename for i in z.infolist()]
    pages = [n for n in order if n.endswith((".xhtml", ".html", ".htm"))]
    wanted = {m[1] for n in pages for m in SPAN.findall(files[n].decode("utf-8"))}
    if not wanted:
        return 0
    opf = next(n for n in order if n.endswith(".opf"))
    opf_text = files[opf].decode("utf-8")
    source = re.search(r"<dc:source>([^<]+)</dc:source>", opf_text)[1].strip()
    page = (get(source) or b"").decode("utf-8", "replace")
    by_key = {key(html.unescape(s)): html.unescape(s)
              for s in re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+\.(?:jpe?g|png|gif))["\']', page, re.I)}

    def fetch(k):
        src = by_key.get(key(k)) or by_key.get(re.sub(r"_\d+$", "", k)) or (k.replace("images_", "images/", 1) if k.startswith("images_") else None)
        data = get(urljoin(source, src)) if src else None
        ok = data and data[:3] in (b"\xff\xd8\xff", b"\x89PN", b"GIF")
        return k, data if ok else None

    with ThreadPoolExecutor(4) as pool:
        got = {k: d for k, d in pool.map(fetch, sorted(wanted)) if d}
    folder = posixpath.dirname(opf)
    names, items = {}, []
    for i, (k, data) in enumerate(sorted(got.items())):
        ext = {b"\xff\xd8\xff": "jpg", b"\x89PN": "png", b"GIF": "gif"}[data[:3]]
        name = f"restored-{i:04d}.{ext}"
        names[k] = name
        full = posixpath.join(folder, name)
        files[full] = data; order.append(full)
        items.append(f'<item href="{name}" id="restored{i:04d}" media-type="{mimetypes.types_map["." + ext]}"/>')

    def back(m, rel):
        before, k, after, text = m.groups()
        if k not in names:
            return m[0]
        alt = html.escape(html.unescape(re.sub(r"<[^>]+>", "", text)), quote=True)
        return f'<img{" " + before.strip() if before.strip() else ""} id="img_{k}"{after} src="{rel}{names[k]}" alt="{alt}"/>'

    for n in pages:
        rel = posixpath.relpath(folder or ".", posixpath.dirname(n) or ".") + "/"
        rel = "" if rel == "./" else rel
        files[n] = SPAN.sub(lambda m: back(m, rel), files[n].decode("utf-8")).encode("utf-8")
    files[opf] = opf_text.replace("</manifest>", "\n".join(items) + "\n</manifest>").encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for n in order:
            stored = n == "mimetype" or n.lower().endswith((".jpg", ".png", ".gif"))
            out.writestr(zipfile.ZipInfo(n, (2026, 1, 1, 0, 0, 0)), files[n],
                         zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
    open(path, "wb").write(buf.getvalue())
    lost = sorted(wanted - set(got))
    print(f"PICTURES {posixpath.basename(path)}: put back {len(got)} of {len(wanted)}" + (f", missing {lost[:5]}" if lost else ""))
    return 1 if lost else 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
