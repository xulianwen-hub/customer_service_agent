[CmdletBinding()]
param(
    [ValidateRange(0, 65535)]
    [int]$Port = 0,

    [switch]$NoBrowser,
    [switch]$SkipReset,
    [switch]$RebuildFrontend,
    [switch]$CheckOnly,
    [switch]$SmokeTest,
    [switch]$Background,
    [switch]$Stop,

    [ValidateRange(3, 120)]
    [int]$TimeoutSeconds = 20
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ProjectRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $ProjectRoot "frontend"
$FrontendIndex = Join-Path $FrontendDir "dist\index.html"
$DemoUrl = ""

function Get-ChildProcessIds {
    param([int]$ParentProcessId)

    $children = @(
        Get-CimInstance Win32_Process `
            -Filter "ParentProcessId=$ParentProcessId" `
            -ErrorAction SilentlyContinue
    )
    foreach ($child in $children) {
        [int]$child.ProcessId
        Get-ChildProcessIds -ParentProcessId ([int]$child.ProcessId)
    }
}

function Stop-DemoProcess {
    param([System.Diagnostics.Process]$Process)

    if ($null -eq $Process) {
        return
    }

    $childIds = @(Get-ChildProcessIds -ParentProcessId $Process.Id)
    [array]::Reverse($childIds)
    foreach ($childId in $childIds) {
        Stop-Process -Id $childId -Force -ErrorAction SilentlyContinue
    }

    if (-not $Process.HasExited) {
        Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue
        Wait-Process -Id $Process.Id -Timeout 5 -ErrorAction SilentlyContinue
    }
}

function Show-ServerLogs {
    param([string]$StandardOutput, [string]$StandardError)

    foreach ($log in @($StandardError, $StandardOutput)) {
        if (Test-Path -LiteralPath $log) {
            Write-Host "`n--- $log ---" -ForegroundColor DarkGray
            Get-Content -LiteralPath $log -Tail 25 -Encoding UTF8 -ErrorAction SilentlyContinue
        }
    }
}

function Test-LocalPortInUse {
    param([int]$CandidatePort)

    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new(
            [System.Net.IPAddress]::Loopback,
            $CandidatePort
        )
        $listener.Start()
        return $false
    }
    catch {
        return $true
    }
    finally {
        if ($null -ne $listener) {
            $listener.Stop()
        }
    }
}

function Test-ShopCareService {
    param([int]$CandidatePort)

    $candidateUrl = "http://127.0.0.1:$CandidatePort"
    try {
        $health = Invoke-RestMethod -Uri "$candidateUrl/health" -TimeoutSec 2
        $openApi = Invoke-RestMethod -Uri "$candidateUrl/openapi.json" -TimeoutSec 2
        $paths = @($openApi.paths.PSObject.Properties.Name)
        return (
            $health.status -eq "ok" -and
            $openApi.info.title -eq "ShopCare Agent" -and
            $paths -contains "/api/chat/stream"
        )
    }
    catch {
        return $false
    }
}

function Stop-ExistingShopCareService {
    param([int]$CandidatePort)

    if (-not (Test-ShopCareService -CandidatePort $CandidatePort)) {
        return $false
    }

    $connection = Get-NetTCPConnection `
        -LocalPort $CandidatePort `
        -State Listen `
        -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -eq $connection) {
        return $false
    }

    $listenerInfo = Get-CimInstance Win32_Process `
        -Filter "ProcessId=$($connection.OwningProcess)"
    $rootId = [int]$listenerInfo.ProcessId
    $currentInfo = $listenerInfo

    for ($depth = 0; $depth -lt 4; $depth += 1) {
        if ($currentInfo.ParentProcessId -eq 0) {
            break
        }
        $parentInfo = Get-CimInstance Win32_Process `
            -Filter "ProcessId=$($currentInfo.ParentProcessId)" `
            -ErrorAction SilentlyContinue
        if ($null -eq $parentInfo) {
            break
        }
        if (
            $parentInfo.CommandLine -like "*uvicorn*app.main:app*" -and
            (
                $parentInfo.CommandLine -like "*$ProjectRoot*" -or
                $parentInfo.CommandLine -like "*shopcare-agent*"
            )
        ) {
            $rootId = [int]$parentInfo.ProcessId
            break
        }
        $currentInfo = $parentInfo
    }

    $rootProcess = Get-Process -Id $rootId -ErrorAction SilentlyContinue
    if ($null -ne $rootProcess) {
        Stop-DemoProcess -Process $rootProcess
    }
    Stop-Process -Id $connection.OwningProcess -Force -ErrorAction SilentlyContinue

    $deadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        if (-not (Test-LocalPortInUse -CandidatePort $CandidatePort)) {
            return $true
        }
        Start-Sleep -Milliseconds 200
    }
    return $false
}

function Resolve-StartupPort {
    param([int]$RequestedPort)

    if ($RequestedPort -ne 0) {
        return @{
            Port = $RequestedPort
            AutoSelected = $false
            ExistingService = $false
        }
    }

    foreach ($candidate in 8000..8099) {
        if (
            (Test-LocalPortInUse -CandidatePort $candidate) -and
            (Test-ShopCareService -CandidatePort $candidate)
        ) {
            return @{
                Port = $candidate
                AutoSelected = $false
                ExistingService = $true
            }
        }
    }

    foreach ($candidate in 8000..8099) {
        if (-not (Test-LocalPortInUse -CandidatePort $candidate)) {
            return @{
                Port = $candidate
                AutoSelected = $true
                ExistingService = $false
            }
        }
    }

    throw "No free ShopCare demo port was found between 8000 and 8099."
}

if ($Port -eq 0) {
    try {
        $selection = Resolve-StartupPort -RequestedPort $Port
    }
    catch {
        Write-Host "[FAIL] $($_.Exception.Message)" -ForegroundColor Red
        exit 1
    }
    $Port = [int]$selection.Port
    if ($selection.AutoSelected) {
        Write-Host "Port 8000 is busy; ShopCare will use automatic port $Port." -ForegroundColor Yellow
    }
    elseif ($selection.ExistingService) {
        Write-Host "Found an existing ShopCare service on port $Port." -ForegroundColor DarkGray
    }
}

$DemoUrl = "http://127.0.0.1:$Port"

if ($Stop) {
    if (-not (Test-LocalPortInUse -CandidatePort $Port)) {
        Write-Host "No ShopCare service is running on port $Port." -ForegroundColor Yellow
        exit 0
    }
    if (-not (Test-ShopCareService -CandidatePort $Port)) {
        Write-Host "[FAIL] Port $Port is used by another application." -ForegroundColor Red
        exit 1
    }
    if (-not (Stop-ExistingShopCareService -CandidatePort $Port)) {
        Write-Host "[FAIL] Could not stop the ShopCare service." -ForegroundColor Red
        exit 1
    }
    Write-Host "ShopCare service stopped." -ForegroundColor Green
    exit 0
}

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Host "[FAIL] Python virtual environment not found: $Python" -ForegroundColor Red
    Write-Host "Action: run `python -m venv .venv` and install dependencies."
    exit 1
}

if ($RebuildFrontend) {
    $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($null -eq $npm) {
        $npm = Get-Command npm -ErrorAction SilentlyContinue
    }
    if ($null -eq $npm) {
        Write-Host "[FAIL] npm was not found, so the frontend cannot be rebuilt." -ForegroundColor Red
        Write-Host "Action: install Node.js 20+, or omit -RebuildFrontend to use the existing build."
        exit 1
    }

    Write-Host "Building frontend..."
    Push-Location $FrontendDir
    try {
        & $npm.Source "run" "build"
        if ($LASTEXITCODE -ne 0) {
            Write-Host "[FAIL] Frontend build failed." -ForegroundColor Red
            exit 1
        }
    }
    finally {
        Pop-Location
    }
}

Write-Host "`nRunning local demo preflight checks..."
& $Python (Join-Path $PSScriptRoot "demo_preflight.py")
if ($LASTEXITCODE -ne 0) {
    Write-Host "`n[FAIL] Preflight failed. Fix the items above and run again." -ForegroundColor Red
    exit 1
}

if (Test-LocalPortInUse -CandidatePort $Port) {
    if (Test-ShopCareService -CandidatePort $Port) {
        if ($CheckOnly) {
            Write-Host "[OK   ] Existing ShopCare service is already running at $DemoUrl"
            Write-Host "`nDemo preflight passed. No new server was started (-CheckOnly)." -ForegroundColor Green
            exit 0
        }
        Write-Host "`nAn older ShopCare service is running on port $Port. Restarting it..."
        if (-not (Stop-ExistingShopCareService -CandidatePort $Port)) {
            Write-Host "[FAIL] Could not stop the existing ShopCare service." -ForegroundColor Red
            exit 1
        }
        Write-Host "[OK   ] Previous ShopCare service stopped"
    }
    else {
        Write-Host "`n[FAIL] Port $Port is already in use by another application." -ForegroundColor Red
        Write-Host "Action: use -Port 8010 or stop the other application."
        exit 1
    }
}

Write-Host "[OK   ] Port $Port is available"

if ($CheckOnly) {
    Write-Host "`nDemo preflight passed. No server was started (-CheckOnly)." -ForegroundColor Green
    exit 0
}

if (-not $SkipReset) {
    Write-Host "`nResetting demo data and checkpoints..."
    & $Python (Join-Path $PSScriptRoot "demo_reset.py")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[FAIL] Demo reset failed. Server was not started." -ForegroundColor Red
        exit 1
    }
}

$DataDir = Join-Path $ProjectRoot "data"
New-Item -ItemType Directory -Path $DataDir -Force | Out-Null
$StandardOutput = Join-Path $DataDir "demo-server-$Port.out.log"
$StandardError = Join-Path $DataDir "demo-server-$Port.err.log"
foreach ($log in @($StandardOutput, $StandardError)) {
    if (Test-Path -LiteralPath $log) {
        Remove-Item -LiteralPath $log -Force
    }
}

Write-Host "`nStarting ShopCare Agent on $DemoUrl ..."
$serverProcess = $null
try {
    $serverArguments = @(
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        [string]$Port
    )
    $serverProcess = Start-Process `
        -FilePath $Python `
        -ArgumentList $serverArguments `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden `
        -PassThru `
        -RedirectStandardOutput $StandardOutput `
        -RedirectStandardError $StandardError

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        if ($serverProcess.HasExited) {
            break
        }
        try {
            $health = Invoke-RestMethod -Uri "$DemoUrl/health" -TimeoutSec 2
            if ($health.status -eq "ok") {
                $ready = $true
                break
            }
        }
        catch {
            Start-Sleep -Milliseconds 400
        }
    }

    if (-not $ready) {
        Write-Host "`n[FAIL] Server did not become ready within $TimeoutSeconds seconds." -ForegroundColor Red
        Show-ServerLogs -StandardOutput $StandardOutput -StandardError $StandardError
        exit 1
    }
    Write-Host "[OK   ] API health endpoint is ready"

    try {
        $page = Invoke-WebRequest -Uri $DemoUrl -UseBasicParsing -TimeoutSec 5
        if ($page.StatusCode -ne 200 -or $page.Content -notmatch 'id="root"') {
            throw "Unexpected frontend response"
        }
    }
    catch {
        Write-Host "`n[FAIL] Frontend page did not respond as expected." -ForegroundColor Red
        Show-ServerLogs -StandardOutput $StandardOutput -StandardError $StandardError
        exit 1
    }
    Write-Host "[OK   ] Frontend page is reachable"

    $openApi = Invoke-RestMethod -Uri "$DemoUrl/openapi.json" -TimeoutSec 5
    $apiPaths = @($openApi.paths.PSObject.Properties.Name)
    if ($apiPaths -notcontains "/api/chat/stream") {
        Write-Host "`n[FAIL] Chat API route is missing from OpenAPI." -ForegroundColor Red
        exit 1
    }
    Write-Host "[OK   ] Chat API is registered"

    if ($SmokeTest) {
        Write-Host "`nDemo smoke test passed. Server is being stopped (-SmokeTest)." -ForegroundColor Green
        exit 0
    }

    if (-not $NoBrowser) {
        Start-Process $DemoUrl
    }

    if ($Background) {
        Write-Host "`nShopCare service started in the background: $DemoUrl" -ForegroundColor Green
        Write-Host "Double-click the launcher again to restart with clean data."
        $serverProcess = $null
        exit 0
    }

    Write-Host "`nShopCare demo is ready: $DemoUrl" -ForegroundColor Green
    Write-Host "Server logs: $StandardOutput"
    Write-Host "Press Enter to stop the demo (or Ctrl+C)."
    [void](Read-Host)
}
finally {
    if ($null -ne $serverProcess) {
        Stop-DemoProcess -Process $serverProcess
        Write-Host "Demo server stopped."
    }
}
