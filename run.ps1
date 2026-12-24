# Job Hunter — one-click local launcher (Windows PowerShell).
# Right-click → 'Run with PowerShell', or run from a terminal.
# First run builds the Docker images and pulls Ollama models (10–20 min).
$ErrorActionPreference = 'Stop'

Write-Host ""
Write-Host "  ==========================================="
Write-Host "   Job Hunter - one-click local run"
Write-Host "  ==========================================="
Write-Host ""

# Work no matter where the file is launched from
Set-Location $PSScriptRoot

# --- 1. Prerequisites ------------------------------------------------------
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "Docker is not installed." -ForegroundColor Red
    Write-Host "  -> Install Docker Desktop for Windows: https://www.docker.com/products/docker-desktop/"
    Write-Host "     (WSL2 backend is required; you'll be prompted during setup)"
    exit 1
}

docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker is installed but not running." -ForegroundColor Red
    Write-Host "  -> Start Docker Desktop (tray icon -> whale must be green), wait for 'Engine running', then re-run."
    exit 1
}

docker compose version 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker Compose is missing." -ForegroundColor Red
    Write-Host "  -> Use Docker Desktop (bundles Compose) or: winget install Docker.DockerDesktop"
    exit 1
}

# --- 2. First-run .env with fresh secrets -----------------------------------
if (-not (Test-Path .env)) {
    Write-Host "No .env found - creating it from .env.example with random secrets." -ForegroundColor Yellow
    Copy-Item .env.example .env

    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)

    $jwt = ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
    $cronBytes = New-Object byte[] 32
    $rng2 = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng2.GetBytes($cronBytes)
    $cron = ($cronBytes | ForEach-Object { $_.ToString('x2') }) -join ''

    $content = Get-Content .env -Raw
    $content = $content -replace '^JWT_SECRET=.*$', "JWT_SECRET=$jwt" -replace '^CRON_SECRET=.*$', "CRON_SECRET=$cron"
    Set-Content .env $content -NoNewline
    Write-Host "  -> wrote .env (JWT_SECRET + CRON_SECRET generated; .env is git-ignored)."
}
else {
    Write-Host "  -> using existing .env"
}

# --- 3. Build & start -------------------------------------------------------
Write-Host ""
Write-Host "Building images if needed and starting all services..." -ForegroundColor Yellow
Write-Host "(First run: Docker image build + Ollama model download can take a while)"

$jhTag = $null
if (Test-Path .env) {
    foreach ($line in Get-Content .env) {
        if ($line -match '^\s*JOBHUNTER_IMAGE_TAG\s*=\s*(.+)\s*$') {
            $jhTag = $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
}
if ($jhTag -and $jhTag -ne 'local') {
    Write-Host "Using GHCR images (tag: $jhTag) — pulling backend, worker, frontend..." -ForegroundColor Yellow
    docker compose pull backend worker frontend
    docker compose up -d
}
else {
    docker compose up -d --build
}
docker compose --profile update build updater

# --- 4. Wait for health -----------------------------------------------------
Write-Host ""
Write-Host "Waiting for the backend to become healthy..." -ForegroundColor Yellow
$ok = $false
for ($i = 0; $i -lt 120; $i++) {
    try {
        $r = Invoke-WebRequest -Uri 'http://localhost:8000/api/v1/health' -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -eq 200) { $ok = $true; break }
    } catch { }
    Start-Sleep -Seconds 5
}

if ($ok) {
    Write-Host ""
    Write-Host "  OK - Job Hunter is up and running!" -ForegroundColor Green
    Write-Host ""
    Write-Host "     UI:        http://localhost:8080/login   (ADMIN_EMAIL / ADMIN_PASSWORD from .env)"
    Write-Host "     Health:    http://localhost:8000/api/v1/health"
    Write-Host ""
    Write-Host "     Stop with: docker compose down   (data is kept)"
    Write-Host "     Logs:      docker compose logs -f backend"
    Start-Process 'http://localhost:8080'
}
else {
    Write-Host "Backend did not become healthy in time." -ForegroundColor Red
    Write-Host "  Run these to see what happened:"
    Write-Host "    docker compose ps"
    Write-Host "    docker compose logs --tail 50 backend"
    exit 1
}