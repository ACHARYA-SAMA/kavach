# Starts Kavach on Windows: PostgreSQL and MySQL in Docker (inside WSL), then the app on http://localhost:8765
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1            all three databases
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -SqliteOnly   no Docker needed
#   add -Real to leave demo mode off: authenticator sign-in only, Support limited to assigned customers
param([switch]$SqliteOnly, [switch]$Real, [string]$Distro = "Ubuntu-22.04")
$root = Split-Path $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) { throw "Set up first: see 'Run it' in README.md" }
if (-not (Test-Path (Join-Path $root "frontend\dist\index.html"))) { throw "Build the console first: npm.cmd --prefix frontend run build" }

if ($SqliteOnly) {
    $env:KAVACH_BACKENDS = "sqlite"
} else {
    # WSL switches itself off when nothing is open in it, and the databases with it: keep one quiet process alive
    Start-Process wsl.exe -ArgumentList "-d", $Distro, "-u", "root", "--", "sleep", "43200" -WindowStyle Hidden
    Write-Host "Starting PostgreSQL and MySQL (first time: 1 to 3 minutes)..."
    wsl.exe -d $Distro -u root --cd "$root" -- docker compose up -d --wait postgres mysql
    if ($LASTEXITCODE -ne 0) { Write-Warning "The databases didn't start. Carrying on with SQLite."; $env:KAVACH_BACKENDS = "sqlite" }
}
if ($Real) { $env:KAVACH_DEMO = "0"; Write-Host "Demo mode off: sign in with an authenticator (kavach enroll <username>)." }
else { $env:KAVACH_DEMO = "1"; Write-Host "Demo mode on: the nine sample badges work by name. Synthetic data only." }
Write-Host "Kavach: http://localhost:8765  (Ctrl+C to stop)"
& $python -m uvicorn kavach.api:app --app-dir (Join-Path $root "backend") --port 8765
