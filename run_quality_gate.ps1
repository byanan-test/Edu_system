# 教务系统一键质量门：自动化测试、覆盖率、Ruff、Python 编译检查、前端 JS 语法检查。
# 用法：在项目根目录执行 .\run_quality_gate.ps1
# 如需运行真实 MySQL 集成测试，请先在当前终端设置 CMS_TEST_MYSQL_PASSWORD；未设置时这些用例会自动跳过。

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = "python"
}

$reportDir = Join-Path $PSScriptRoot "reports"
if (-not (Test-Path -LiteralPath $reportDir)) {
    New-Item -ItemType Directory -Path $reportDir | Out-Null
}

function Invoke-Step {
    param(
        [string]$Name,
        [scriptblock]$Action
    )

    Write-Host ""
    Write-Host "==> $Name" -ForegroundColor Cyan
    & $Action
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[$Name] 失败，退出码：$LASTEXITCODE" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

$coverageAvailable = $false
& $python -c "import coverage" 2>$null
if ($LASTEXITCODE -eq 0) {
    $coverageAvailable = $true
}

if ($coverageAvailable) {
    Invoke-Step "运行 pytest 自动化测试并统计覆盖率" {
        & $python -m coverage run -m pytest tests --junitxml="reports/pytest-junit.xml"
    }
    & $python -m coverage xml -o "reports/coverage.xml"
    & $python -m coverage html -d "reports/htmlcov"
    Write-Host "覆盖率报告：reports/htmlcov/index.html" -ForegroundColor DarkGray
} else {
    Write-Host "未安装 coverage，将只生成 JUnit 报告。可执行 pip install -r requirements-dev.txt。" -ForegroundColor Yellow
    Invoke-Step "运行 pytest 自动化测试" {
        & $python -m pytest tests --junitxml="reports/pytest-junit.xml"
    }
}

Invoke-Step "运行 Ruff 静态检查" {
    & $python -m ruff check .
}

Invoke-Step "运行 Python 编译检查" {
    & $python -m compileall -q web dao models tests
}

$node = Get-Command node -ErrorAction SilentlyContinue
if ($null -ne $node) {
    Invoke-Step "检查前端 JavaScript 语法" {
        node --check "web/app.js"
    }
} else {
    Write-Host "未找到 node，已跳过前端 JavaScript 语法检查。" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "质量门全部通过。JUnit 报告：reports/pytest-junit.xml" -ForegroundColor Green
