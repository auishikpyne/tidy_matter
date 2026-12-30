#!/usr/bin/env bash
# Makes the public website (tidymatter.com) as plain files in .website/out: the app's own home page, with the demo
# video and without the sign-in buttons. No server, no database, no settings files.
#   bash scripts/build_website.sh
set -euo pipefail
cd "$(dirname "$0")/.."
B=.website
V=demo/tidy_matter_demo.mp4
KEEP=$(mktemp -d); trap 'rm -rf "$KEEP"' EXIT
[ "$B/public/demo.mp4" -nt "$V" ] && cp "$B/public/demo.mp4" "$KEEP/"      # same video as last time: no need to compress it again
rm -rf "$B" && mkdir -p "$B/src/app" "$B/src/components" "$B/public"

# Only the home page is copied: no sign-in pages, no API, no .env files.
cp src/app/{page.tsx,page.module.css,layout.tsx,globals.css,favicon.ico} "$B/src/app/"
cp -R src/components/landing "$B/src/components/"
cp tsconfig.json "$B/"
echo '{ "name": "tidymatter-website", "private": true }' > "$B/package.json"
echo 'export default { output: "export", turbopack: { root: process.cwd() + "/.." } };' > "$B/next.config.mjs"

if [ -f "$KEEP/demo.mp4" ]; then
  cp "$KEEP/demo.mp4" "$B/public/demo.mp4"
else
  FF=${FFMPEG:-$(command -v ffmpeg || "$HOME/miniconda3/envs/agent/bin/python" -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())")}
  "$FF" -v error -y -i "$V" -c:v libx264 -crf 24 -preset medium -pix_fmt yuv420p -c:a aac -b:a 128k -movflags +faststart "$B/public/demo.mp4"
fi
cp demo/poster.jpg "$B/public/demo-poster.jpg"
echo "tidymatter.com" > "$B/public/CNAME"      # tells GitHub Pages which domain this is
touch "$B/public/.nojekyll"                    # GitHub Pages must serve the _next folder as it is

(cd "$B" && NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_WEBSITE_ONLY=1 ../node_modules/.bin/next build)
echo "Done: $B/out"
