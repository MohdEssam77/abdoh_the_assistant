#!/bin/bash
# pv.sh "t t t" ["t t t"]: type check, then contact sheets p1.jpg, p2.jpg side by side in time
S=out; mkdir -p out; npx tsc -p . | head -20; i=0
for l in "$@"; do i=$((i+1)); (node preview.mjs $S/p$i.jpg ${Q:-.4} $l 2>&1 | grep -vi "memory\|webpack\|PackFile") & sleep 3; done; wait
