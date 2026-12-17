param()
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
& python (Join-Path $PSScriptRoot "build_catalog.py")
if ($LASTEXITCODE -ne 0) { throw "Catalog build failed with exit code $LASTEXITCODE" }
