#!/usr/bin/env bash
# Publish all demo packages to the server configured for rion.
# Needs a logged-in maintainer or admin (rion login). Packages are created
# on first publish and the publisher receives publish permission.
set -euo pipefail
cd "$(dirname "$0")"
python3 build_packages.py dist >/dev/null
for archive in $(python3 -c "
import build_packages as b
for name in b.ORDER:
    for version in sorted(b.PACKAGES[name]):
        print(f'dist/{name}-{version}.tar.gz')
"); do
  rion publish "$archive"
done
