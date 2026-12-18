param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$')]
    [string]$Version,

    [switch]$SimulateFailure
)

$ErrorActionPreference = "Stop"

Write-Host "Deployment script started."
Write-Host "Requested release: $Version"

$Project = "paylink-deployment"
$Root = Split-Path $PSScriptRoot -Parent

Write-Host "Setting deployment working directory..."
Set-Location -LiteralPath $Root

$env:PAYLINK_API_PORT = "8006"

if (-not $env:PAYLINK_SETTLEMENT_HOST_DIRECTORY) {
    $env:PAYLINK_SETTLEMENT_HOST_DIRECTORY = "./settlements-deployment"
}

$Services = @(
    "api",
    "notifications-worker",
    "resolution-worker",
    "reconciliation-worker"
)

$Infrastructure = @(
    "db",
    "electroco",
    "aquaco",
    "topupnet"
)

$ComposeArgs = @(
    "compose",
    "-p", $Project,
    "-f", "compose.yaml",
    "-f", "compose.deploy.yaml"
)

function Invoke-Docker {
    param([string[]]$Arguments)

    Write-Host "Running Docker command: docker $($Arguments -join ' ')"

    & docker @Arguments

    if ($LASTEXITCODE -ne 0) {
        throw "Docker command failed: $($Arguments -join ' ')"
    }

    Write-Host "Docker command completed."
}

function Test-DeploymentHealth {

    for ($attempt = 1; $attempt -le 30; $attempt++) {

        Write-Host "Health check attempt $attempt of 30"

        try {
            $health = Invoke-RestMethod `
                "http://127.0.0.1:8006/health" `
                -TimeoutSec 5

            $dbHealth = Invoke-RestMethod `
                "http://127.0.0.1:8006/db-health" `
                -TimeoutSec 5

            if (
                $health.status -eq "healthy" -and
                $dbHealth.database -eq "connected"
            ) {
                return $true
            }
        }
        catch {
            Write-Host "Waiting for API health..."
        }

        Start-Sleep -Seconds 2
    }

    return $false
}

function Test-ReleaseServices {
    param([string]$Tag)

    foreach ($service in $Services) {

        $container = "$Project-$service-1"

        Write-Host "Verifying service: $service"

        $running = & docker inspect `
            --format '{{.State.Running}}' `
            $container

        if (
            $LASTEXITCODE -ne 0 -or
            $running -ne "true"
        ) {
            throw "Service is not running: $service"
        }

        $image = & docker inspect `
            --format '{{.Config.Image}}' `
            $container

        if (
            $LASTEXITCODE -ne 0 -or
            $image -ne "paylink-release:$Tag"
        ) {
            throw "Incorrect release image: $service"
        }
    }
}

function Start-Release {
    param([string]$Tag)

    $env:PAYLINK_IMAGE_TAG = $Tag

    Invoke-Docker -Arguments (
        $ComposeArgs + @(
            "up", "-d",
            "--no-build",
            "--no-deps"
        ) + $Services
    )
}

Write-Host "Preparing settlement directory..."

New-Item -ItemType Directory `
    -Path $env:PAYLINK_SETTLEMENT_HOST_DIRECTORY `
    -Force | Out-Null

$env:PAYLINK_IMAGE_TAG = $Version

Write-Host "Validating Docker Compose configuration..."

Invoke-Docker -Arguments ($ComposeArgs + @("config", "--quiet"))

# Detect the previous release safely.

$previousVersion = $null

Write-Host "Checking existing deployment containers..."

$existingContainer = & docker ps -a `
    --filter "name=^/${Project}-api-1$" `
    --format '{{.Names}}'

if ($LASTEXITCODE -ne 0) {
    throw "Unable to check existing containers."
}

if ($existingContainer -eq "$Project-api-1") {

    Write-Host "Inspecting previous release image..."

    $previousImage = & docker inspect `
        --format '{{.Config.Image}}' `
        "$Project-api-1"

    if ($LASTEXITCODE -ne 0) {
        throw "Unable to inspect previous release."
    }

    if ($previousImage -like "paylink-release:*") {
        $previousVersion = $previousImage.Substring(
            "paylink-release:".Length
        )
    }
}

Write-Host "Previous version: $previousVersion"
Write-Host "New version: $Version"

if ($previousVersion -eq $Version) {
    throw "Choose a new release version."
}

Write-Host "Building release image..."

Invoke-Docker -Arguments @(
    "build",
    "-t", "paylink-release:$Version",
    "."
)

Write-Host "Building current biller simulators..."

Invoke-Docker -Arguments (
    $ComposeArgs + @(
        "build",
        "electroco",
        "aquaco",
        "topupnet"
    )
)

Write-Host "Starting infrastructure..."

Invoke-Docker -Arguments (
    $ComposeArgs + @(
        "up", "-d",
        "--wait",
        "--wait-timeout", "300",
        "--no-deps"
    ) + $Infrastructure
)

# Verify infrastructure health explicitly.

foreach ($service in $Infrastructure) {

    Write-Host "Checking infrastructure health: $service"

    $healthStatus = & docker inspect `
        --format '{{.State.Health.Status}}' `
        "$Project-$service-1"

    if (
        $LASTEXITCODE -ne 0 -or
        $healthStatus -ne "healthy"
    ) {
        throw "Infrastructure is unhealthy: $service"
    }
}

Write-Host "Initializing database..."

Invoke-Docker -Arguments (
    $ComposeArgs + @(
        "run", "--rm", "--no-deps", "db-init"
    )
)

try {

    Write-Host "Deploying version $Version"

    Start-Release -Tag $Version

    if ($SimulateFailure) {
        throw "Simulated deployment failure."
    }

    if (-not (Test-DeploymentHealth)) {
        throw "Deployment health checks failed."
    }

    Test-ReleaseServices -Tag $Version

    Write-Host "DEPLOYMENT SUCCESSFUL" `
        -ForegroundColor Green
}
catch {

    Write-Host "DEPLOYMENT FAILED: $_" `
        -ForegroundColor Red

    if ($previousVersion) {

        Write-Host "Rolling back to $previousVersion"

        Start-Release -Tag $previousVersion

        if (-not (Test-DeploymentHealth)) {
            throw "Rollback health verification failed."
        }

        Test-ReleaseServices -Tag $previousVersion

        Write-Host "ROLLBACK SUCCESSFUL" `
            -ForegroundColor Green
    }
    else {

        Write-Host "No previous release available."

        Invoke-Docker -Arguments (
            $ComposeArgs + @("stop") + $Services
        )
    }

    exit 1
}

exit 0