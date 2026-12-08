# Local startup on Windows with an isolated PostgreSQL cluster inside the project.
# Run: powershell -ExecutionPolicy Bypass -File .\start.ps1
# Native tools write notes to stderr; failures are detected through exit codes instead.
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot

function Invoke-Checked {
    param([string]$Step, [scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Step failed: $Step" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

foreach ($tool in "pg_ctl", "initdb", "psql", "createdb") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        Write-Host "PostgreSQL 14+ is required. Install it and add its bin folder to PATH,"
        Write-Host "for example: C:\Program Files\PostgreSQL\17\bin"
        Write-Host "Alternatively, use Docker as described in README.md."
        exit 1
    }
}

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        Invoke-Checked "create virtual environment" { py -3 -m venv .venv }
    } else {
        Invoke-Checked "create virtual environment" { python -m venv .venv }
    }
}
Invoke-Checked "install requirements" { & $python -m pip install -r requirements.txt --disable-pip-version-check }
Invoke-Checked "create .env" { & $python seed\configure_demo.py }

$port = if ($env:MINILMS_POSTGRES_PORT) { $env:MINILMS_POSTGRES_PORT } else { "55432" }
$env:POSTGRES_DB = "mini_lms"
$env:POSTGRES_USER = "mini_lms"
$env:POSTGRES_HOST = "127.0.0.1"
$env:POSTGRES_PORT = $port
$env:PGHOST = "127.0.0.1"
$env:PGPORT = $port
$env:PGUSER = "mini_lms"

$cluster = Join-Path $PSScriptRoot ".postgres"
$data = Join-Path $cluster "data"
if (-not (Test-Path (Join-Path $data "PG_VERSION"))) {
    New-Item -ItemType Directory -Force -Path $cluster | Out-Null
    # Trust is limited to this development cluster on the loopback address.
    Invoke-Checked "initialize PostgreSQL" { initdb -D $data -U mini_lms -A trust --encoding=UTF8 --locale=C | Out-Null }
}
& pg_ctl -D $data status *> $null
if ($LASTEXITCODE -ne 0) {
    Invoke-Checked "start PostgreSQL" { pg_ctl -D $data -l (Join-Path $cluster "server.log") -o "-h 127.0.0.1 -p $port" -w start }
}
$exists = & psql -d postgres -Atqc "SELECT 1 FROM pg_database WHERE datname = 'mini_lms'"
if ("$exists".Trim() -ne "1") {
    Invoke-Checked "create database" { createdb mini_lms }
}

Invoke-Checked "apply migrations" { & $python manage.py migrate --noinput }
Invoke-Checked "seed demo data" { & $python manage.py seed_demo --with-demo-manager }
Invoke-Checked "seed room demo" { & $python manage.py seed_room_demo }

$httpPort = if ($env:MINILMS_HTTP_PORT) { $env:MINILMS_HTTP_PORT } else { "8000" }
Write-Host "MiniLMS: http://127.0.0.1:$httpPort | teacher, student, manager | New login password: MINILMS_DEMO_PASSWORD in .env"
& $python manage.py runserver "127.0.0.1:$httpPort"
