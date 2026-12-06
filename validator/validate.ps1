<#
.SYNOPSIS
  Validate one invoice XML with the pinned KoSIT validator in Docker (Windows equivalent of `make validate`).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\validator\validate.ps1 -File .\validator\fixtures\01.01a-INVOICE_ubl.xml
#>
param(
  [Parameter(Mandatory = $true)][string]$File,
  [string]$Image = "nocap-validator:1.6.3-xr3.0.2-2026-08-31",
  [string]$Out = ""
)
# $PSScriptRoot is empty inside param() defaults in Windows PowerShell 5.1, so resolve it here.
if (-not $Out) { $Out = Join-Path $PSScriptRoot "out" }
# No global ErrorActionPreference=Stop: in Windows PowerShell 5.1, docker's build progress on
# stderr would then abort the script. We check $LASTEXITCODE instead.
$full = (Resolve-Path $File -ErrorAction Stop).Path
$dir = Split-Path $full -Parent
$name = Split-Path $full -Leaf
New-Item -ItemType Directory -Force $Out | Out-Null

docker build -t $Image $PSScriptRoot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

docker run --rm --network none --read-only --tmpfs /tmp --tmpfs /jansi:exec,size=4m `
  -v "${dir}:/in:ro" -v "${Out}:/out" $Image "/in/$name"
$code = $LASTEXITCODE
Write-Host "Reports: $Out (exit code ${code}: 0 = acceptable, non-zero = rejected)"
exit $code
