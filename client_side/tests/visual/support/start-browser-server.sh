#!/bin/sh
# Start the browser server of the visual tests inside the pinned Playwright
# image. The local start and the CI job "visual" both use this script; the
# commands are in playwright.visual.config.ts and .github/workflows/ci.yml.
#
# The browser normally redraws only the changed part of a page. The edges of
# that part can then look a little different from load to load, so equal pages
# gave different screenshots. --disable-partial-raster always redraws whole
# tiles (MEMORY D-318). The browser server ignores switches from the tests,
# so this script puts a small wrapper in front of the browser file.
set -eu

# One browser file is expected. After an image update its place can change:
# then stop here, because a start without the switch brings the noise back.
set -- /ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell
browser_file="$1"
if [ "$#" -ne 1 ] || [ ! -f "$browser_file" ]; then
  echo "ERROR: expected one browser file, found: $*" >&2
  exit 1
fi

# A restarted container is already wrapped; a second wrapper would call itself.
if [ -e "$browser_file.real" ]; then
  echo "ERROR: the browser is already wrapped, start a new container" >&2
  exit 1
fi

mv "$browser_file" "$browser_file.real"
cat > "$browser_file" <<WRAPPER
#!/bin/sh
exec "$browser_file.real" --disable-partial-raster "\$@"
WRAPPER
chmod +x "$browser_file"
echo "Browser wrapped with --disable-partial-raster: $browser_file"

# The version must match the image and @playwright/test in package.json.
exec npx -y playwright@1.66.0 run-server --port 3200 --host 127.0.0.1
