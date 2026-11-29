#!/bin/sh
# Contact sheets of every still in out/stills/<id>, 12 per sheet: sh tools/sheets.sh Trailer
cd "$(dirname "$0")/.." || exit 1
dir=out/stills/${1:-Trailer}
files=$(ls "$dir" | sed 's/^t//; s/\.png$//' | sort -g | sed "s|^|$dir/t|; s|$|.png|")
set -- $files
n=0
while [ $# -gt 0 ]; do
  batch=""
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do [ $# -gt 0 ] && batch="$batch $1" && shift; done
  ../.venv/Scripts/python tools/sheet.py out/check/sheet$n.png $batch
  n=$((n + 1))
done
echo "$n sheets"
