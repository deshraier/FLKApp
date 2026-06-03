$ErrorActionPreference = "Stop"

$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ReleaseRoot = Resolve-Path (Join-Path $ScriptRoot "..")
$ParentRoot = Split-Path -Parent $ReleaseRoot
$ZipPath = Join-Path $ParentRoot "flk_app_portfolio.zip"
$TempRoot = Join-Path $ParentRoot "_portfolio_zip_tmp"

function Assert-UnderParent($PathToCheck) {
    $fullPath = [System.IO.Path]::GetFullPath($PathToCheck)
    $fullParent = [System.IO.Path]::GetFullPath($ParentRoot)
    if (-not $fullPath.StartsWith($fullParent, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Unsafe path outside parent folder: $fullPath"
    }
}

Assert-UnderParent $ZipPath
Assert-UnderParent $TempRoot

if (Test-Path $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force
}

if (Test-Path $TempRoot) {
    Remove-Item -LiteralPath $TempRoot -Recurse -Force
}

New-Item -ItemType Directory -Path $TempRoot | Out-Null
$CopyRoot = Join-Path $TempRoot "portfolio_release"

robocopy $ReleaseRoot $CopyRoot /E /XD .venv build dist __pycache__ .pytest_cache .mypy_cache logs /XF *.log debug_* settings.yaml settings.local.yaml *.xlsx "~$*.xlsx" *.exe *.pyd *.pyc *.spec | Out-Null
if ($LASTEXITCODE -gt 7) {
    throw "robocopy failed with exit code $LASTEXITCODE"
}

$DemoDataDir = Join-Path $CopyRoot "demo_data"
New-Item -ItemType Directory -Force -Path $DemoDataDir | Out-Null
Copy-Item -LiteralPath (Join-Path $ReleaseRoot "demo_data\input_demo.csv") -Destination $DemoDataDir -Force

Compress-Archive -Path $CopyRoot -DestinationPath $ZipPath -Force
Remove-Item -LiteralPath $TempRoot -Recurse -Force

Write-Host "Created ZIP: $ZipPath"
