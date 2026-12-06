<#
.SYNOPSIS
  Gỡ DuyAI / quay về trạng thái trước khi cài (rollback).
  Mặc định: gỡ bot khỏi các kênh (hội thoại đang chờ bot được mở cho nhân viên), xóa tab Trợ lý AI, dừng DuyAI,
  khôi phục .env của Chatwoot. Dữ liệu DuyAI được GIỮ LẠI để cài lại khi cần.
.PARAMETER XoaDuLieuDuyAI      Xóa hẳn CSDL + tệp của DuyAI.
.PARAMETER KhoiPhucCSDLChatwoot Khôi phục CSDL Chatwoot từ bản sao lưu (-BackupDir). NGUY HIỂM: mất dữ liệu phát sinh sau thời điểm sao lưu.
.EXAMPLE
  .\03-rollback.ps1 -ChatwootDir E:\chatwoot
#>
param(
    [string]$ChatwootDir = "E:\chatwoot",
    [string]$BackupDir = "",
    [switch]$XoaDuLieuDuyAI,
    [switch]$KhoiPhucCSDLChatwoot,
    [switch]$GiuEnvChatwoot
)
. (Join-Path $PSScriptRoot "common.ps1")
if (-not (Test-Docker)) { Write-Bad "Docker chưa chạy"; exit 1 }
$cw = Find-Chatwoot
$cwEnvPath = Join-Path $ChatwootDir ".env"
$envs = Read-EnvFile $cwEnvPath
$pgUser = if ($envs["POSTGRES_USERNAME"]) { $envs["POSTGRES_USERNAME"] } else { "postgres" }
$cwDb = if ($envs["POSTGRES_DATABASE"]) { $envs["POSTGRES_DATABASE"] } else { "chatwoot_production" }
if (-not $BackupDir) { $lb = Join-Path $Script:Deploy "last-backup.txt"; if (Test-Path $lb) { $BackupDir = (Get-Content $lb | Select-Object -First 1).Trim() } }

Write-Host "Sẽ thực hiện:" -ForegroundColor Cyan
Write-Host "  - Sao lưu lần cuối trước khi gỡ"
Write-Host "  - Gỡ Agent Bot DuyAI khỏi các kênh; hội thoại đang chờ bot chuyển sang 'Mở' cho nhân viên"
Write-Host "  - Xóa tab 'Trợ lý AI' (Dashboard App) do DuyAI tạo"
Write-Host ("  - Dừng DuyAI" + $(if ($XoaDuLieuDuyAI) { " và XÓA dữ liệu DuyAI" } else { " (giữ dữ liệu)" }))
if (-not $GiuEnvChatwoot) { Write-Host "  - Khôi phục .env Chatwoot về bản trước khi cài DuyAI (nếu có)" }
if ($KhoiPhucCSDLChatwoot) { Write-Host "  - KHÔI PHỤC CSDL CHATWOOT từ $BackupDir" -ForegroundColor Red }
if (-not (Confirm-Yes "Tiếp tục?")) { exit 0 }

Write-Step "Sao lưu lần cuối"
& (Join-Path $PSScriptRoot "01-sao-luu.ps1") -ChatwootDir $ChatwootDir -BoQuaTepDinhKem | Out-Null

Write-Step "Gỡ DuyAI khỏi Chatwoot"
$panel = (Read-EnvFile $Script:EnvFile)["DUYAI_PUBLIC_URL"]
if (-not $panel) { $panel = "/panel" } else { $panel = $panel.TrimEnd("/") + "/panel" }
$sql = @"
UPDATE conversations SET status = 0
 WHERE status = 2 AND inbox_id IN (SELECT abi.inbox_id FROM agent_bot_inboxes abi JOIN agent_bots b ON b.id = abi.agent_bot_id
                                   WHERE b.outgoing_url LIKE '%/webhooks/chatwoot/%');
DELETE FROM agent_bot_inboxes WHERE agent_bot_id IN (SELECT id FROM agent_bots WHERE outgoing_url LIKE '%/webhooks/chatwoot/%');
UPDATE agent_bots SET name = '(đã gỡ) ' || name WHERE outgoing_url LIKE '%/webhooks/chatwoot/%' AND name NOT LIKE '(đã gỡ)%';
DELETE FROM dashboard_apps WHERE content::text LIKE '%$panel%';
"@
Invoke-Psql $cw.Postgres.Name $pgUser $cwDb $sql | Out-Null
Write-Ok "Đã gỡ bot khỏi kênh, mở các hội thoại đang chờ, xóa tab Trợ lý AI"

Write-Step "Dừng DuyAI"
if (Test-Path $Script:EnvFile) {
    if ($XoaDuLieuDuyAI) { Invoke-DuyAICompose @("down", "-v") } else { Invoke-DuyAICompose @("down") }
}
if ($XoaDuLieuDuyAI) {
    Invoke-Psql $cw.Postgres.Name $pgUser "postgres" "DROP DATABASE IF EXISTS duyai WITH (FORCE); DROP ROLE IF EXISTS duyai_app;" | Out-Null
    Write-Ok "Đã xóa CSDL DuyAI"
}

if (-not $GiuEnvChatwoot) {
    $old = Get-ChildItem $ChatwootDir -Filter ".env.truoc-duyai-*" -Force -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -First 1
    if ($old) {
        Copy-Item $cwEnvPath (Join-Path $ChatwootDir (".env.sau-duyai-" + (Get-Date -Format "yyyyMMddHHmmss")))
        Copy-Item $old.FullName $cwEnvPath -Force
        Write-Ok "Đã khôi phục .env Chatwoot từ $($old.Name)"
        Restart-Chatwoot $cw
    } else { Write-Note "Không có bản .env cũ (cài đặt không đổi .env Chatwoot)" }
}

if ($KhoiPhucCSDLChatwoot) {
    $dump = Join-Path $BackupDir "chatwoot.dump"
    if (-not (Test-Path $dump)) { Write-Bad "Không thấy $dump"; exit 1 }
    $c = Read-Host "Gõ KHOI PHUC để xác nhận khôi phục CSDL Chatwoot"
    if ($c -ne "KHOI PHUC") { Write-Note "Đã hủy khôi phục CSDL"; exit 0 }
    if ($cw.Rails) { docker stop $cw.Rails.Name | Out-Null }; if ($cw.Sidekiq) { docker stop $cw.Sidekiq.Name | Out-Null }
    docker cp $dump "$($cw.Postgres.Name):/tmp/chatwoot.dump" | Out-Null
    docker exec $cw.Postgres.Name pg_restore -U $pgUser -d $cwDb --clean --if-exists /tmp/chatwoot.dump
    docker exec $cw.Postgres.Name rm -f /tmp/chatwoot.dump | Out-Null
    if ($cw.Rails) { docker start $cw.Rails.Name | Out-Null }; if ($cw.Sidekiq) { docker start $cw.Sidekiq.Name | Out-Null }
    Write-Ok "Đã khôi phục CSDL Chatwoot"
}
Write-Host ""
Write-Host "Đã gỡ DuyAI. Chatwoot hoạt động như trước khi cài." -ForegroundColor Green
