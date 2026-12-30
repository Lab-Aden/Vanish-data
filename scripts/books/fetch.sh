#!/bin/bash
# Usage: fetch.sh <asset name> <url> [more urls...]
# Saves out/<asset name> from the first source that gives a real, copyright-free book.
name=$1; shift
f="out/$name"
for u in "$@"; do
  if curl -fsSL --retry 2 --connect-timeout 15 --max-time 120 -A "Mozilla/5.0 (Android 12; Mobile)" -o "$f" "$u"; then
    case "$name" in
      *.epub)
        opf=$(unzip -p "$f" '*.opf' 2>/dev/null)
        title=$(grep -o '<dc:title[^>]*>[^<]*' <<<"$opf" | head -1 | sed 's/.*>//')
        rights=$(grep -o '<dc:rights[^>]*>[^<]*' <<<"$opf" | head -1 | sed 's/.*>//')
        # A few Gutenberg books are still copyrighted; those can't go in the app.
        if [ -n "$opf" ] && [[ "$rights" != "Public domain in the USA"* ]]; then
          echo "NOT PUBLIC DOMAIN $name: $rights"; break
        fi
        if [ -n "$opf" ]; then
          python3 scripts/books/restore_images.py "$f" || echo "SOME PICTURES MISSING $name"
          echo "OK   $name  $(stat -c %s "$f") bytes  from $u  | $title | $rights"; exit 0
        fi ;;
      *.pdf)
        if [ "$(head -c 4 "$f")" = "%PDF" ]; then
          title=$(pdftotext -l 3 "$f" - 2>/dev/null | tr -s '[:space:]' ' ' | cut -c1-200)
          # Government manuals sometimes borrow copyrighted pages; print any hint of that for a person to check.
          pdftotext "$f" - 2>/dev/null | tr -s '[:space:]' ' ' | grep -oiE '.{80}(copyright|with permission|reprinted).{80}' | head -5 | sed "s/^/CHECK RIGHTS $name: /"
          echo "OK   $name  $(stat -c %s "$f") bytes  from $u  | $title | $(pdfinfo "$f" 2>/dev/null | grep Pages)"; exit 0
        fi ;;
    esac
  fi
  echo "skip $name  $u"
done
echo "MISSING $name"; rm -f "$f"; touch missing
