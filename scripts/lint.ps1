[CmdletBinding()]
param(
    [switch]$Fix
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $repoRoot

try {
    if ($Fix) {
        Write-Host '[1/2] Format: src/**/*.{ts,vue,css}'
        & npx prettier --write "src/**/*.{ts,vue,css}"
    } else {
        Write-Host '[1/2] Check formatting: src/**/*.{ts,vue,css}'
        & npx prettier --check "src/**/*.{ts,vue,css}"
    }
    $prettierExitCode = $LASTEXITCODE
    if ($prettierExitCode -eq 0) {
        Write-Host '[1/2] PASS: Prettier'
    } else {
        Write-Host "[1/2] FAIL: Prettier (exit code $prettierExitCode)"
    }

    Write-Host '[2/2] Type check: vue-tsc --noEmit'
    & npx vue-tsc --noEmit
    $typeCheckExitCode = $LASTEXITCODE
    if ($typeCheckExitCode -eq 0) {
        Write-Host '[2/2] PASS: vue-tsc'
    } else {
        Write-Host "[2/2] FAIL: vue-tsc (exit code $typeCheckExitCode)"
    }

    if ($prettierExitCode -ne 0 -or $typeCheckExitCode -ne 0) {
        Write-Host 'Lint failed.'
        exit 1
    }

    Write-Host 'Lint passed.'
    exit 0
} finally {
    Pop-Location
}
