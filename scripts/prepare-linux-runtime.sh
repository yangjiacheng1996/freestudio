#!/usr/bin/env bash
set -euo pipefail

RepoRoot="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
Dest="$RepoRoot/apps/desktop/build/runtime"
EmbedDir="$Dest/python_embeded"
RuntimeDir="$RepoRoot/runtime"

if [[ "$Dest" != "$RepoRoot/apps/desktop/build/runtime" ]]; then
  echo "Refusing unexpected runtime destination: $Dest" >&2
  exit 1
fi

rm -rf "$Dest"
mkdir -p "$Dest"

printf 'Installing standalone Python 3.12 via uv...\n'
uv python install 3.12
PythonExe="$(uv python find 3.12 --managed-python)"
PythonBinDir="$(dirname "$PythonExe")"
PythonRoot="$(readlink -f "$(dirname "$PythonBinDir")")"
printf 'Copying standalone Python from %s\n' "$PythonRoot"
cp -a "$PythonRoot" "$EmbedDir"

printf 'Exporting runtime requirements...\n'
(
  cd "$RuntimeDir"
  uv export --frozen --no-dev --no-emit-project --format requirements-txt --no-hashes \
    --output-file "$Dest/requirements.txt"
)

EmbedPython="$EmbedDir/bin/python3"
if [[ ! -x "$EmbedPython" ]]; then
  EmbedPython="$EmbedDir/bin/python3.12"
fi
SitePackages="$EmbedDir/lib/python3.12/site-packages"
mkdir -p "$SitePackages"

printf 'Installing runtime dependencies into embedded Python...\n'
uv pip install --python "$EmbedPython" --target "$SitePackages" -r "$Dest/requirements.txt"

printf 'Copying freestudio_runtime package...\n'
cp -a "$RuntimeDir/src/freestudio_runtime" "$SitePackages/"

printf 'Verifying embedded runtime...\n'
PYTHONPATH="$SitePackages" "$EmbedPython" -m freestudio_runtime info
printf 'Embedded Linux runtime prepared at %s\n' "$EmbedDir"
