<#
.SYNOPSIS
  Sao lưu trước khi thay đổi: CSDL Chatwoot, CSDL DuyAI, cấu hình, tệp đính kèm.
.EXAMPLE
  .\01-sao-luu.ps1 -ChatwootDir E:\chatwoot -BackupRoot E:\duyai-backups
#>
param(
    [string]$ChatwootDir = "",
    [string]$BackupRoot = "",
    [switch]$BoQuaTepDinhKem
)
. (Join-Path $PSScriptRoot "common.ps1")
if (-not (Test-Docker)) { Write-Bad "Docker chưa chạy"; exit 1 }

$cw = Find-Chatwoot
if ($cw.Error) { Write-Bad $cw.Error; exit 1 }
if (-not $cw.Rails -or -not $cw.Postgres -or -not $cw.Redis) {
    Write-Bad "Không tìm thấy đủ bộ container Chatwoot rails/postgres/redis cùng compose project. Từ chối sao lưu từ container không liên quan."
    exit 1
}
$tuple = @($cw.Rails, $cw.Postgres, $cw.Redis)
$notRunning = @($tuple | Where-Object { -not $_ -or $_.State -ne "running" })
if ($notRunning.Count -gt 0) {
    $names = ($notRunning | ForEach-Object { if ($_) { $_.Name } else { "(thiếu)" } }) -join ", "
    Write-Bad "Sao lưu yêu cầu rails/postgres/redis đang chạy; chưa chạy: $names"
    exit 1
}
try {
    $ChatwootDir = Resolve-ChatwootDir $ChatwootDir $cw
    $BackupRoot = Resolve-BackupRoot $BackupRoot $ChatwootDir
} catch {
    Write-Bad $_.Exception.Message
    exit 1
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$dest = Join-Path $BackupRoot $stamp
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$envs = Read-EnvFile (Join-Path $ChatwootDir ".env")
$pgUser = if ($envs["POSTGRES_USERNAME"]) { $envs["POSTGRES_USERNAME"] } else { "postgres" }
$cwDb = if ($envs["POSTGRES_DATABASE"]) { $envs["POSTGRES_DATABASE"] } else { "chatwoot_production" }
$manifest = [ordered]@{ created = (Get-Date).ToString("s"); chatwoot_dir = $ChatwootDir; files = @() }

function Dump-Db([string]$db, [string]$file) {
    $tmp = "/tmp/$file"
    docker exec $cw.Postgres.Name sh -c "pg_dump -U $pgUser -Fc $db > $tmp"
    if ($LASTEXITCODE -ne 0) { throw "pg_dump $db lỗi" }
    docker cp "$($cw.Postgres.Name):$tmp" (Join-Path $dest $file) | Out-Null
    docker exec $cw.Postgres.Name rm -f $tmp | Out-Null
    $script:manifest.files += $file
    Write-Ok "Đã sao lưu CSDL $db -> $file"
}

Write-Step "Sao lưu cơ sở dữ liệu"
Dump-Db $cwDb "chatwoot.dump"
$hasDuyai = Invoke-Psql $cw.Postgres.Name $pgUser "postgres" "SELECT 1 FROM pg_database WHERE datname='duyai';"
if ($hasDuyai -eq "1") { Dump-Db "duyai" "duyai.dump" } else { Write-Note "Chưa có CSDL DuyAI – bỏ qua" }

Write-Step "Sao lưu cấu hình"
foreach ($f in @(".env", "docker-compose.yaml", "docker-compose.yml", "docker-compose.production.yaml")) {
    $p = Join-Path $ChatwootDir $f
    if (Test-Path $p) { Copy-Item $p (Join-Path $dest ("chatwoot-" + $f.TrimStart("."))) ; $manifest.files += ("chatwoot-" + $f.TrimStart(".")); Write-Ok "Chatwoot $f" }
}
if (Test-Path $Script:EnvFile) { Copy-Item $Script:EnvFile (Join-Path $dest "duyai.env"); $manifest.files += "duyai.env"; Write-Ok "DuyAI .env" }

if (-not $BoQuaTepDinhKem) {
    Write-Step "Sao lưu tệp đính kèm"
    docker cp "$($cw.Rails.Name):/app/storage" (Join-Path $dest "chatwoot-storage") 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { $manifest.files += "chatwoot-storage"; Write-Ok "Tệp đính kèm Chatwoot" } else { Write-Note "Không sao chép được /app/storage (có thể dùng S3)" }
    $api = (Get-Containers | Where-Object { $_.Project -eq "duyai" -and $_.Service -eq "duyai-api" } | Select-Object -First 1)
    if ($api) { docker cp "$($api.Name):/data/uploads" (Join-Path $dest "duyai-uploads") | Out-Null; $manifest.files += "duyai-uploads"; Write-Ok "Tài liệu Kho kiến thức" }
}
Write-Utf8NoBom (Join-Path $dest "manifest.json") ($manifest | ConvertTo-Json)
Write-Host ""
Write-Host "Bản sao lưu: $dest" -ForegroundColor Green
$dest
