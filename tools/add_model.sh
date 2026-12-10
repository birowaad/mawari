#!/usr/bin/env bash
# Add a downloaded 3D model to HeritageGuide.AI.
#   Usage: tools/add_model.sh <model_id> <path/to/downloaded.glb>
#   Example: tools/add_model.sh jeddah_roshan ~/Downloads/beit_jokhdar.glb
# <model_id> must match an object in Mawarii/app/adaptive/catalog.json
# (e.g. qasr_al_farid, alula_old_town, alula_old_house, elephant_rock,
#  jeddah_albalad, jeddah_facade, jeddah_doorway, jeddah_roshan).
# The model is resized/compressed for mobile AR and saved as
#   Mawarii/app/static/models/opt/<model_id>.glb
# On the next app start the object switches from the Sketchfab embed to the
# native viewer (hotspots, camera fly-to, WebXR AR, performance logging).
# Requires Node.js:  npm i -g @gltf-transform/cli
set -euo pipefail
id="$1"; src="$2"
root="$(cd "$(dirname "$0")/.." && pwd)"
out="$root/Mawarii/app/static/models/opt/$id.glb"
grep -q "\"model_id\": \"$id\"" "$root/Mawarii/app/adaptive/catalog.json" || { echo "Unknown model_id: $id"; exit 1; }
tmp="$(mktemp -d)"
gltf-transform resize "$src" "$tmp/r.glb" --width 1024 --height 1024
# photogrammetry scans are very dense: keep ~25% of triangles (adjust if details are lost)
gltf-transform optimize "$tmp/r.glb" "$out" --compress meshopt --texture-compress false --simplify-ratio 0.25
echo "Saved $out ($(du -h "$out" | cut -f1)). Restart the app / redeploy."
rm -rf "$tmp"
