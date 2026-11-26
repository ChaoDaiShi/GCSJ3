# Install the project Conda virtual environment, with all new files on F:.
param(
    [string]$Prefix = (Join-Path $PSScriptRoot '.venv'),
    [string]$Micromamba = 'F:\rs-tools\bin\micromamba-2.0.5.exe'
)

$ErrorActionPreference = 'Stop'
if (-not (Test-Path -LiteralPath $Micromamba)) {
    throw "未找到 Micromamba：$Micromamba。安装说明见 docs/14-project-environment.md。"
}
$env:MAMBA_ROOT_PREFIX = 'F:\rs-tools\mamba'
$env:CONDA_PKGS_DIRS = 'F:\rs-tools\cache\conda-pkgs'
$env:PIP_CACHE_DIR = 'F:\rs-tools\cache\pip'
$env:TEMP = 'F:\rs-tools\tmp\gcsj3'
$env:TMP = $env:TEMP
$env:PYTHONNOUSERSITE = '1'
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null

# Install exact native builds rather than resolving a different GIS ABI set.
# Stage the spec on an ASCII path for the Windows package manager.
$specDirectory = 'F:\rs-tools\tmp\gcsj3-install'
New-Item -ItemType Directory -Force -Path $specDirectory | Out-Null
$specPath = Join-Path $specDirectory 'conda-win-64.lock.txt'
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'conda-win-64.lock.txt') -Destination $specPath

if (Test-Path -LiteralPath (Join-Path $Prefix 'conda-meta')) {
    Write-Host "使用现有项目 Conda 环境：$Prefix。原生包不重复安装。"
} else {
    $mambaArgs = @('create', '--no-rc', '--prefix', $Prefix, '--file', $specPath, '--yes')
    & $Micromamba @mambaArgs
    if ($LASTEXITCODE -ne 0) { throw "Conda 环境安装失败，退出码 $LASTEXITCODE。" }
}

$env:RS_CITY_PREFIX = $Prefix
. (Join-Path $PSScriptRoot 'activate-rs-city.ps1')
python -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw "requirements.txt 安装失败，退出码 $LASTEXITCODE。" }
python -m pip check
if ($LASTEXITCODE -ne 0) { throw "依赖一致性检查失败，退出码 $LASTEXITCODE。" }
Write-Host "项目环境已就绪：$Prefix。以后执行 . .\activate-rs-city.ps1。"
