# Update JobHunter to the latest GitHub release (Windows PowerShell).
# Rolls back if the backend does not become healthy.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

Write-Host ""
Write-Host "  Job Hunter - update"
Write-Host ""

docker info 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Docker is not running." -ForegroundColor Red
    exit 1
}

$latestTag = 'latest'
try {
    $rel = Invoke-RestMethod -Uri 'https://api.github.com/repos/pdanielpaul186/jobHunter_monorepo/releases/latest' -Headers @{ Accept = 'application/vnd.github+json' }
    if ($rel.tag_name) { $latestTag = $rel.tag_name }
} catch {
    Write-Host "Could not read the latest GitHub release; using tag 'latest'." -ForegroundColor Yellow
}
Write-Host "  Latest release: $latestTag"

$prevTag = $null
if (Test-Path .env) {
    foreach ($line in Get-Content .env) {
        if ($line -match '^\s*JOBHUNTER_IMAGE_TAG\s*=\s*(.+)\s*$') {
            $prevTag = $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
}

$useGhcr = $false
if ($prevTag -and $prevTag -ne 'local') { $useGhcr = $true }
if ($args -contains '--ghcr') { $useGhcr = $true }
if ($args -contains '--source') { $useGhcr = $false }

function Set-EnvTag([string]$tag) {
    if (-not (Test-Path .env)) { Copy-Item .env.example .env }
    $content = Get-Content .env -Raw
    if ($content -match '(?m)^JOBHUNTER_IMAGE_TAG=') {
        $content = $content -replace '(?m)^JOBHUNTER_IMAGE_TAG=.*$', "JOBHUNTER_IMAGE_TAG=$tag"
    } elseif ($content -match '(?m)^# JOBHUNTER_IMAGE_TAG=') {
        $content = $content -replace '(?m)^# JOBHUNTER_IMAGE_TAG=.*$', "JOBHUNTER_IMAGE_TAG=$tag"
    } else {
        $content = $content.TrimEnd() + "`nJOBHUNTER_IMAGE_TAG=$tag`n"
    }
    Set-Content .env $content -NoNewline
}

function Wait-Healthy {
    for ($i = 0; $i -lt 60; $i++) {
        try {
            $r = Invoke-WebRequest -Uri 'http://localhost:8000/api/v1/health' -UseBasicParsing -TimeoutSec 5
            if ($r.StatusCode -eq 200) { return $true }
        } catch { }
        Start-Sleep -Seconds 3
    }
    return $false
}

function Rollback {
    Write-Host "Update failed - rolling back." -ForegroundColor Red
    if ($useGhcr -and $prevTag) { Set-EnvTag $prevTag }
    docker compose up -d
}

try {
    if ($useGhcr) {
        Write-Host "Pulling GHCR images for $latestTag..." -ForegroundColor Yellow
        Set-EnvTag $latestTag
        docker compose pull backend worker frontend
        docker compose up -d --no-build backend worker frontend
    } else {
        Write-Host "Updating source and rebuilding..." -ForegroundColor Yellow
        if (Test-Path .git) {
            git fetch origin release
            git checkout release
            git pull --ff-only origin release
        }
        docker compose up -d --build
    }
} catch {
    Rollback
    exit 1
}

Write-Host "Waiting for health..." -ForegroundColor Yellow
if (Wait-Healthy) {
    Write-Host "Updated to $latestTag" -ForegroundColor Green
    Write-Host "     UI: http://localhost:8080"
} else {
    Rollback
    exit 1
}
