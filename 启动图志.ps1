[CmdletBinding()]
param(
    [switch]$Rebuild,
    [ValidateRange(1024,65535)][int]$Port = 8765,
    [string]$PythonPrefix = $env:RS_CITY_PREFIX
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$atlas = Join-Path $root 'outputs\atlas'
$url = "http://127.0.0.1:$Port/"
$manifestPath = Join-Path $atlas 'unified\api\v1\manifest.json'
if (-not $PythonPrefix) {
    if (Test-Path -LiteralPath (Join-Path $root '.venv\python.exe')) { $PythonPrefix = Join-Path $root '.venv' }
    elseif ($env:CONDA_PREFIX) { $PythonPrefix = $env:CONDA_PREFIX }
    elseif (Test-Path -LiteralPath 'D:\rs-tools\envs\rs-city\python.exe') { $PythonPrefix = 'D:\rs-tools\envs\rs-city' }
    else { $PythonPrefix = Split-Path -Parent (Get-Command python.exe).Source }
}
$python = Join-Path $PythonPrefix 'python.exe'
$oldPath = $env:PATH
Push-Location -LiteralPath $root
try {
    $env:PATH = "$PythonPrefix;$PythonPrefix\Library\bin;$PythonPrefix\Scripts;$env:PATH"
    $env:PYTHONNOUSERSITE = '1'
    $env:PYTHONPATH = Join-Path $root 'src'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONUNBUFFERED = '1'
    $env:GDAL_DATA = Join-Path $PythonPrefix 'Library\share\gdal'
    $env:PROJ_DATA = Join-Path $PythonPrefix 'Library\share\proj'
    if ($Rebuild) {
        if (Test-Path (Join-Path $atlas 'inputs\catalog\atlas_sources.csv')) {
            $env:RS_DATA_ROOT = Join-Path $atlas 'inputs'
        }
        & $python -B tools/web/publish_atlas.py
        if ($LASTEXITCODE -ne 0) { throw '图志数据发布失败，请核对 web/docs/atlas.md 的输入清单。' }
        & $python -B tools/web/integrate_atlas.py
        if ($LASTEXITCODE -ne 0) { throw '合并图志和多模型成果失败。' }
        & npm.cmd --prefix web run build:atlas
        if ($LASTEXITCODE -ne 0) { throw '前端构建失败。' }
    }
    if (-not (Test-Path -LiteralPath $manifestPath) -or -not (Test-Path -LiteralPath (Join-Path $atlas 'site\index.html'))) {
        throw '缺少图志批次或前端，请先按 web/docs/atlas.md 准备原始输入，再用 -Rebuild 构建。'
    }
    $batch = (Get-Content -LiteralPath $manifestPath -Raw -Encoding UTF8 | ConvertFrom-Json).run_id
    $check = $url + 'api/v1/manifest.json'
    $listener = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() |
        Where-Object { $_.Port -eq $Port -and $_.Address.ToString() -in '127.0.0.1','0.0.0.0' }
    if (-not $listener) {
        $argsList = @('-B','-u','src/serve_web.py','--port',$Port)
        $log = Join-Path $atlas "server-$Port"
        $process = Start-Process -FilePath $python -ArgumentList $argsList -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput "$log.out.log" -RedirectStandardError "$log.err.log"
        for ($i = 0; $i -lt 80; $i++) {
            if ($process.HasExited) { throw "服务启动失败，请查看 $log.err.log" }
            if ((Get-Content -LiteralPath "$log.out.log" -Encoding UTF8 -ErrorAction SilentlyContinue) -match 'Dashboard:') { break }
            Start-Sleep -Milliseconds 150
        }
    }
    $live = Invoke-RestMethod -Uri $check -TimeoutSec 5
    if ($live.run_id -ne $batch -or $live.resources.atlas.status -ne 'ready') {
        throw "端口 $Port 当前提供其他数据。可用 -Port 指定另一个本机端口。"
    }
    Write-Output "新都遥感图志  $url"
    Write-Output "当前批次  $batch"
}
finally {
    $env:PATH = $oldPath
    Pop-Location
}
