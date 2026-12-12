$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
Write-Host "Starting AI Tech Consultant services from $RootDir..."

$jobs = @()
$jobs += Start-Job -ScriptBlock {
    param($dir)
    Set-Location "$dir\knowledge-brain"
    uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
} -ArgumentList $RootDir

$jobs += Start-Job -ScriptBlock {
    param($dir)
    Set-Location "$dir\meeting-to-scope"
    uvicorn app.main:app --host 0.0.0.0 --port 8003 --reload
} -ArgumentList $RootDir

if (Test-Path "$RootDir\inbox-agent\node_modules") {
    $jobs += Start-Job -ScriptBlock {
        param($dir)
        Set-Location "$dir\inbox-agent"
        npm run dev
    } -ArgumentList $RootDir
}

if (Test-Path "$RootDir\frontend\node_modules") {
    $jobs += Start-Job -ScriptBlock {
        param($dir)
        Set-Location "$dir\frontend"
        npm run dev
    } -ArgumentList $RootDir
}

Write-Host "Services launched in background jobs. Press Ctrl+C to stop."
try {
    while ($true) {
        Start-Sleep -Seconds 2
        foreach ($job in $jobs) {
            Receive-Job -Job $job
        }
    }
} finally {
    $jobs | Stop-Job
    $jobs | Remove-Job
}
