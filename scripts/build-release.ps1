[CmdletBinding()]
param(
    [Parameter(Mandatory = $true, Position = 0)]
    [ValidatePattern('^v[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$')]
    [string]$Version
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$DistDir = Join-Path $ProjectRoot 'dist'
$PackageName = "rtcwake-panel-$Version"
$ArchivePath = Join-Path $DistDir "$PackageName.zip"
$StagingDir = $null

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Name,
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    Write-Host ("==> {0} {1}" -f $Name, ($Arguments -join ' '))
    & $Name @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("Command failed with exit code {0}: {1} {2}" -f $LASTEXITCODE, $Name, ($Arguments -join ' '))
    }
}

try {
    Invoke-NativeCommand -Name 'npm.cmd' -Arguments @('ci')
    Invoke-NativeCommand -Name 'npm.cmd' -Arguments @('run', 'build')
    Invoke-NativeCommand -Name 'python' -Arguments @('-m', 'py_compile', 'server/rtcwake_panel.py')

    $releaseItems = @(
        'server',
        'web',
        'install.sh',
        'systemd',
        'README.md',
        'LICENSE',
        'docs'
    )

    foreach ($item in $releaseItems) {
        $sourcePath = Join-Path $ProjectRoot $item
        if (-not (Test-Path -LiteralPath $sourcePath)) {
            throw "Required release item not found: $item"
        }
    }

    New-Item -ItemType Directory -Path $DistDir -Force | Out-Null
    if (Test-Path -LiteralPath $ArchivePath) {
        Remove-Item -LiteralPath $ArchivePath -Force
    }

    $StagingDir = Join-Path $DistDir ('.stage-' + [Guid]::NewGuid().ToString('N'))
    $PackageRoot = Join-Path $StagingDir $PackageName
    New-Item -ItemType Directory -Path $PackageRoot -Force | Out-Null

    foreach ($item in $releaseItems) {
        $sourcePath = Join-Path $ProjectRoot $item
        Copy-Item -LiteralPath $sourcePath -Destination $PackageRoot -Recurse -Force
    }

    # Keep generated Python bytecode out of the release archive.
    Get-ChildItem -LiteralPath $PackageRoot -Directory -Recurse -Force |
        Where-Object { $_.Name -eq '__pycache__' } |
        Sort-Object { $_.FullName.Length } -Descending |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }

    Get-ChildItem -LiteralPath $PackageRoot -File -Recurse -Force |
        Where-Object { $_.Extension -in @('.pyc', '.pyo') } |
        ForEach-Object { Remove-Item -LiteralPath $_.FullName -Force }

    Compress-Archive -LiteralPath $PackageRoot -DestinationPath $ArchivePath -CompressionLevel Optimal -Force

    $archive = Get-Item -LiteralPath $ArchivePath
    $hash = (Get-FileHash -LiteralPath $ArchivePath -Algorithm SHA256).Hash
    $sizeKiB = [math]::Round($archive.Length / 1KB, 2)

    Write-Host ''
    Write-Host 'Release archive created:'
    Write-Host ("  Path:   {0}" -f $archive.FullName)
    Write-Host ("  Size:   {0} bytes ({1} KiB)" -f $archive.Length, $sizeKiB)
    Write-Host ("  SHA256: {0}" -f $hash)
}
finally {
    if ($null -ne $StagingDir -and (Test-Path -LiteralPath $StagingDir)) {
        $resolvedDist = (Resolve-Path -LiteralPath $DistDir).Path.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
        $resolvedStaging = (Resolve-Path -LiteralPath $StagingDir).Path
        $expectedPrefix = $resolvedDist + [IO.Path]::DirectorySeparatorChar

        if ($resolvedStaging.StartsWith($expectedPrefix, [StringComparison]::OrdinalIgnoreCase)) {
            Remove-Item -LiteralPath $resolvedStaging -Recurse -Force
        }
        else {
            Write-Warning "Refusing to remove staging directory outside dist: $resolvedStaging"
        }
    }
}