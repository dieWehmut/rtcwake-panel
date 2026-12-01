[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$Url,

    [ValidateNotNullOrEmpty()]
    [string]$Token,

    [string]$Out = (Join-Path -Path (Split-Path -Parent $PSScriptRoot) -ChildPath 'docs\screenshots')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$pythonScript = Join-Path -Path $PSScriptRoot -ChildPath 'screenshot.py'
if (-not (Test-Path -LiteralPath $pythonScript -PathType Leaf)) {
    throw "Python screenshot script not found: $pythonScript"
}

$pythonArguments = @($pythonScript, '--url', $Url, '--out', $Out)
if ($PSBoundParameters.ContainsKey('Token')) {
    $pythonArguments += @('--token', $Token)
}

& python @pythonArguments
exit $LASTEXITCODE