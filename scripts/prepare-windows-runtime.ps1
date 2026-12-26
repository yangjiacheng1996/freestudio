$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = Split-Path -Parent $PSScriptRoot
$Dest = Join-Path $RepoRoot "apps\desktop\build\runtime"
$EmbedDir = Join-Path $Dest "python_embeded"
$RuntimeDir = Join-Path $RepoRoot "runtime"

if (Test-Path $Dest) {
  Remove-Item -Recurse -Force $Dest
}
New-Item -ItemType Directory -Force -Path $Dest | Out-Null

Write-Host "Installing standalone Python 3.12 via uv..."
uv python install 3.12
$PythonExe = (uv python find 3.12).Trim()
$PythonDir = Split-Path $PythonExe -Parent
Write-Host "Copying standalone Python from $PythonDir"
Copy-Item -Recurse -Path $PythonDir -Destination $EmbedDir

Write-Host "Exporting runtime requirements..."
$Requirements = Join-Path $Dest "requirements.txt"
Push-Location $RuntimeDir
try {
  uv export --frozen --no-dev --no-emit-project --format requirements-txt --no-hashes --output-file $Requirements
} finally {
  Pop-Location
}

$EmbedPython = Join-Path $EmbedDir "python.exe"
$SitePackages = Join-Path $EmbedDir "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null

Write-Host "Installing runtime dependencies into embedded Python..."
uv pip install --python $EmbedPython --target $SitePackages -r $Requirements

Write-Host "Copying freestudio_runtime package..."
Copy-Item -Recurse -Path (Join-Path $RuntimeDir "src\freestudio_runtime") -Destination (Join-Path $SitePackages "freestudio_runtime")

Write-Host "Verifying embedded runtime..."
& $EmbedPython -m freestudio_runtime info
if ($LASTEXITCODE -ne 0) {
  throw "Embedded runtime smoke check failed"
}
Write-Host "Embedded Windows runtime prepared at $EmbedDir"
