<#
.SYNOPSIS
  Build the Chakra CLI and UI library for Windows.

.EXAMPLE
  .\scripts\build_windows.ps1
  Build the CLI folder, UI tarball and CLI installer under CHAKRA_BUILD_DIR\Chakra.

.EXAMPLE
  .\scripts\build_windows.ps1 -Dev
  Build the CLI and UI library in CHAKRA_DEV_DIR\Chakra without an installer.

.EXAMPLE
  .\scripts\build_windows.ps1 -Part cli -Dev -BuildPath E:\Builds\Chakra
  Build only the development CLI in the specified output folder.

.EXAMPLE
  .\scripts\build_windows.ps1 -Part ui
  Build only the Chakra UI library package.

.EXAMPLE
  .\scriptsuild_windows.ps1 -Part apps
  Build only the apps (rita, mula, arpana) into <folder>\Chakrapps; -Part shell builds only the Chakra shell.

.EXAMPLE
  .\scripts\build_windows.ps1 -DryRun -Dev
  Show the command without building or changing files.
#>
[CmdletBinding()]
param(
  [ValidateSet('all', 'cli', 'ui', 'apps', 'shell')]
  [string]$Part = 'all',
  [string]$BuildPath,
  [switch]$Dev,
  [switch]$NoInstaller,
  [switch]$OneFile,
  [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $PSScriptRoot
$python = Join-Path $source 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
  $python = 'python'
}
$buildArgs = @((Join-Path $source 'scripts\build.py'))
if ($Dev) { $buildArgs += '--dev' }
if ($Part -eq 'cli') { $buildArgs += '--cli' }
if ($Part -eq 'ui') { $buildArgs += '--lib' }
if ($Part -eq 'apps') { $buildArgs += '--apps' }
if ($Part -eq 'shell') { $buildArgs += '--ui' }
if ($BuildPath) { $buildArgs += '--out', $BuildPath }
if ($NoInstaller) { $buildArgs += '--no-installer' }
if ($OneFile) { $buildArgs += '--onefile' }

if ($DryRun) {
  Write-Output ("{0} {1}" -f $python, ($buildArgs -join ' '))
  exit 0
}

& $python @buildArgs
exit $LASTEXITCODE
