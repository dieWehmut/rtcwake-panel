[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$BaseUrl,

    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$Token,

    [switch]$Destructive
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$pythonScript = Join-Path -Path $PSScriptRoot -ChildPath 'e2e_check.py'
if (-not (Test-Path -LiteralPath $pythonScript -PathType Leaf)) {
    throw "Python e2e script not found: $pythonScript"
}

$pythonArguments = @(
    $pythonScript
    '--base-url'
    $BaseUrl
    '--token'
    $Token
)
if ($Destructive) {
    $pythonArguments += '--destructive'
}

& python @pythonArguments
$exitCode = $LASTEXITCODE
exit $exitCode