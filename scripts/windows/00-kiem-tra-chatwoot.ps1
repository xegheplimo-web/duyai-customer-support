<#
.SYNOPSIS
  Kiểm tra hệ thống Chatwoot hiện tại (CHỈ ĐỌC, không thay đổi gì) và xuất báo cáo.
.EXAMPLE
  .\00-kiem-tra-chatwoot.ps1 -ChatwootDir E:\chatwoot
#>
param(
    [string]$ChatwootDir = "",
    [string]$ChatwootUrl = "http://127.0.0.1:3000",
    [string]$Out = ""
)
. (Join-Path $PSScriptRoot "common.ps1")
if (-not $Out) { $Out = Join-Path $Script:Root ("bao-cao-kiem-tra-" + (Get-Date -Format "yyyyMMdd-HHmm") + ".txt") }
$report = New-Object System.Collections.Generic.List[string]
function R([string]$line) { $report.Add($line); Write-Host $line }

R "BÁO CÁO KIỂM TRA HỆ THỐNG CHATWOOT – $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
R ""
if (-not (Test-Docker)) { R "[LỖI] Không chạy được Docker. Hãy mở Docker Desktop rồi chạy lại."; Write-Utf8NoBom $Out ($report -join "`r`n"); exit 1 }
R "Docker: $(docker version --format '{{.Server.Version}}')"

R ""; R "== CONTAINER =="
$cw = Find-Chatwoot
$resolvedChatwootDir = ""
try {
    $resolvedChatwootDir = Resolve-ChatwootDir $ChatwootDir $cw
    R "Thư mục Chatwoot: $resolvedChatwootDir"
} catch {
    R "Thư mục Chatwoot: KHÔNG XÁC ĐỊNH"
    R "[!] $($_.Exception.Message)"
}
if ($cw.Error) { R "[LỖI] $($cw.Error)" }
foreach ($c in (Get-Containers)) { R ("{0,-40} {1,-38} {2}" -f $c.Name, $c.Image, $c.Status) }
R ""
R ("Rails:    " + $(if ($cw.Rails) { $cw.Rails.Name } else { "KHÔNG TÌM THẤY" }))
R ("Sidekiq:  " + $(if ($cw.Sidekiq) { $cw.Sidekiq.Name } else { "KHÔNG TÌM THẤY" }))
R ("Postgres: " + $(if ($cw.Postgres) { $cw.Postgres.Name + " (" + $cw.Postgres.Image + ")" } else { "KHÔNG TÌM THẤY" }))
R ("Redis:    " + $(if ($cw.Redis) { $cw.Redis.Name } else { "KHÔNG TÌM THẤY" }))
R "Mạng Docker: $($cw.Network)   Project: $($cw.Project)"
R "Compose: $($cw.ConfigFiles)"

R ""; R "== API =="
try {
    $api = Invoke-RestMethod -Uri "$ChatwootUrl/api" -TimeoutSec 10
    R ("Chatwoot trả lời: " + ($api | ConvertTo-Json -Compress))
} catch { R "[LỖI] Không gọi được $ChatwootUrl/api : $($_.Exception.Message)" }

R ""; R "== CẤU HÌNH (.env – đã che mật khẩu) =="
$envs = @{}
if ($resolvedChatwootDir) {
    $envPath = Join-Path $resolvedChatwootDir ".env"
    $envs = Read-EnvFile $envPath
    if ($envs.Count -eq 0) { R "[!] Không đọc được $envPath" }
    $keys = "FRONTEND_URL","INSTALLATION_ENV","RAILS_ENV","ENABLE_ACCOUNT_SIGNUP","SAFE_FETCH_ALLOW_PRIVATE_NETWORK","ACTIVE_STORAGE_SERVICE",
            "POSTGRES_HOST","POSTGRES_DATABASE","POSTGRES_USERNAME","REDIS_URL","SMTP_ADDRESS","SMTP_PORT","MAILER_SENDER_EMAIL",
            "FB_APP_ID","TELEGRAM_BOT_TOKEN","DEFAULT_LOCALE","FORCE_SSL"
    foreach ($k in $keys) { R ("{0,-34} = {1}" -f $k, $(if ($envs.ContainsKey($k)) { $envs[$k] } else { "(không đặt)" })) }
    foreach ($k in "POSTGRES_PASSWORD","REDIS_PASSWORD","SECRET_KEY_BASE","SMTP_PASSWORD") {
        R ("{0,-34} = {1}" -f $k, $(if ($envs[$k]) { "(đã đặt, " + $envs[$k].Length + " ký tự)" } else { "(TRỐNG)" }))
    }
} else {
    R "[!] Bỏ qua đọc .env vì chưa xác định được thư mục Chatwoot."
}

if ($cw.Postgres -and $cw.Postgres.State -eq "running") {
    $pgUser = if ($envs["POSTGRES_USERNAME"]) { $envs["POSTGRES_USERNAME"] } else { "postgres" }
    $db = if ($envs["POSTGRES_DATABASE"]) { $envs["POSTGRES_DATABASE"] } else { "chatwoot_production" }
    R ""; R "== CƠ SỞ DỮ LIỆU ($db) =="
    $q = @"
SELECT 'PostgreSQL: ' || version();
SELECT 'pgvector: ' || coalesce((SELECT extversion FROM pg_extension WHERE extname='vector'),'CHƯA CÀI');
SELECT 'Dung lượng: ' || pg_size_pretty(pg_database_size(current_database()));
SELECT 'Tài khoản: ' || count(*) FROM accounts;
SELECT 'Người dùng: ' || count(*) FROM users;
SELECT 'Liên hệ: ' || count(*) FROM contacts;
SELECT 'Hội thoại: ' || count(*) FROM conversations;
SELECT 'Kênh ' || channel_type || ': ' || count(*) FROM inboxes GROUP BY channel_type;
SELECT 'Agent bot #' || id || ' ' || name || ' -> ' || coalesce(outgoing_url,'') FROM agent_bots;
SELECT 'Bot gắn kênh: ' || count(*) FROM agent_bot_inboxes;
SELECT 'Dashboard app #' || id || ' ' || title FROM dashboard_apps;
SELECT 'Webhook tài khoản: ' || count(*) FROM webhooks;
SELECT 'Cấu hình ' || name || ' = ' || left(coalesce(serialized_value::text,''),80) FROM installation_configs
  WHERE name IN ('ENABLE_ACCOUNT_SIGNUP','INSTALLATION_NAME','DASHBOARD_SCRIPTS','LOGO','BRAND_NAME');
SELECT 'Database DuyAI: ' || CASE WHEN EXISTS (SELECT 1 FROM pg_database WHERE datname='duyai') THEN 'ĐÃ CÓ' ELSE 'chưa có' END;
"@
    try { foreach ($l in (Invoke-Psql $cw.Postgres.Name $pgUser $db $q)) { R "  $l" } } catch { R "[LỖI] $($_.Exception.Message)" }
} elseif ($cw.Postgres) {
    R "[!] Container Postgres của Chatwoot không chạy; bỏ qua kiểm tra CSDL."
}

R ""; R "== MÃ NGUỒN =="
if ($resolvedChatwootDir) {
    if (Test-Path (Join-Path $resolvedChatwootDir ".git")) {
        Push-Location $resolvedChatwootDir
        try { R "Git: $(git rev-parse --short HEAD 2>$null)"; $chg = git status --short 2>$null; R ("Tệp đã sửa so với bản gốc: " + ($(if ($chg) { ($chg | Measure-Object).Count } else { 0 }))); foreach ($l in ($chg | Select-Object -First 40)) { R "  $l" } } finally { Pop-Location }
    } else { R "Thư mục Chatwoot không phải git (dùng image chính thức – không sửa mã nguồn)." }
    Get-ChildItem $resolvedChatwootDir -File -ErrorAction SilentlyContinue | ForEach-Object { R ("  {0,-40} {1,10} byte  {2}" -f $_.Name, $_.Length, $_.LastWriteTime) }
} else {
    R "[!] Bỏ qua kiểm tra thư mục vì chưa xác định được thư mục Chatwoot."
}

R ""; R "== ĐÁNH GIÁ NHANH =="
if ($cw.Rails -and $cw.Rails.Image -match "v?(\d+)\.(\d+)") {
    $maj = [int]$Matches[1]; $min = [int]$Matches[2]
    if ($maj -gt 4 -or ($maj -eq 4 -and $min -ge 14)) {
        if ($envs["SAFE_FETCH_ALLOW_PRIVATE_NETWORK"] -ne "true") {
            R "[!] Chatwoot >= 4.14 chặn webhook/Agent Bot tới địa chỉ mạng nội bộ. SAFE_FETCH đang tắt; chỉ bật bằng owner opt-in -ChoPhepSafeFetch cho local, hoặc tốt hơn dùng URL HTTPS công khai được kiểm soát."
        } else { R "[OK] SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true – Chatwoot gửi được tin tới DuyAI trong mạng Docker. Chỉ nên dùng cho local có kiểm soát." }
    }
}
if ($envs["ENABLE_ACCOUNT_SIGNUP"] -ne "true") { R "[OK] Đăng ký công khai đang tắt hoặc chưa bật – đúng yêu cầu giai đoạn này; tạo tài khoản quản trị/người dùng thủ công." }
if (-not $envs["SMTP_ADDRESS"]) { R "[!] Chưa cấu hình email (SMTP) – thư mời/đặt lại mật khẩu có thể không gửi được." }

Write-Utf8NoBom $Out ($report -join "`r`n")
Write-Host ""
Write-Host "Đã lưu báo cáo: $Out" -ForegroundColor Green
Write-Host "Gửi file này cho kỹ thuật (hoặc Claude) để đối chiếu trước khi cài." -ForegroundColor Green
