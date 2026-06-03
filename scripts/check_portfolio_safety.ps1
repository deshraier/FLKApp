$ErrorActionPreference = "Stop"

$ScriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ReleaseRoot = (Resolve-Path (Join-Path $ScriptRoot "..")).Path
$SelfPath = (Resolve-Path $MyInvocation.MyCommand.Path).Path

$blockedFilePatterns = @(
    "*.log",
    "debug_*",
    "settings.yaml",
    "settings.local.yaml",
    "*.xlsx",
    "~$*.xlsx",
    "*.exe",
    "*.pyd",
    "*.pyc"
)

$blockedDirs = @(
    ".venv",
    "build",
    "dist",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "logs"
)

$textPatterns = @(
    "password",
    "pwd",
    "uid",
    "server",
    "C:\\Users",
    "SRZ_X",
    "\bTEMP\.dbo",
    "3943529",
    "MPI =",
    "СНИЛС",
    "паспорт",
    "\b\d{16}\b"
)

$allowedTextFiles = @(".py", ".ps1", ".md", ".txt", ".yaml", ".yml", ".sql", ".csv", ".gitignore")
$findings = New-Object System.Collections.Generic.List[string]

foreach ($dirName in $blockedDirs) {
    Get-ChildItem -Path $ReleaseRoot -Recurse -Directory -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -eq $dirName } |
        ForEach-Object { $findings.Add("Blocked directory: $($_.FullName)") }
}

foreach ($pattern in $blockedFilePatterns) {
    Get-ChildItem -Path $ReleaseRoot -Recurse -File -Force -Filter $pattern -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notlike "*\demo_data\input_demo.csv" } |
        ForEach-Object { $findings.Add("Blocked file pattern '$pattern': $($_.FullName)") }
}

$textFiles = Get-ChildItem -Path $ReleaseRoot -Recurse -File -Force |
    Where-Object {
        ($allowedTextFiles -contains $_.Extension.ToLowerInvariant() -or $_.Name -eq ".gitignore") -and
        $_.FullName -ne $SelfPath
    }

foreach ($file in $textFiles) {
    $relative = $file.FullName.Substring($ReleaseRoot.Length).TrimStart("\", "/")
    $content = Get-Content -Raw -Encoding UTF8 -Path $file.FullName
    foreach ($pattern in $textPatterns) {
        if ($content -match $pattern) {
            $findings.Add("Text match '$pattern': $relative")
        }
    }
}

if ($findings.Count -eq 0) {
    Write-Host "Portfolio safety check: no matches found."
    exit 0
}

Write-Host "Portfolio safety check found potential issues. Review manually:"
$findings | Sort-Object -Unique | ForEach-Object { Write-Host " - $_" }
exit 1
