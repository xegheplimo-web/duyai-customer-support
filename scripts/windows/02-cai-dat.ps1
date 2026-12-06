<#
.SYNOPSIS
  Cài đặt DuyAI cạnh Chatwoot hiện có. Chạy lại nhiều lần được (không tạo trùng, không đổi khóa đã có).
.PARAMETER CheDo
  local  : chạy trên máy/LAN. Chatwoot gửi tin tới DuyAI qua mạng Docker nội bộ (cần SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true).
  public : chạy thật cho nhiều khách. DuyAI có URL HTTPS công khai (-WebhookUrl), giữ nguyên bảo vệ SSRF của Chatwoot.
.EXAMPLE
  .\02-cai-dat.ps1 -ChatwootDir E:\chatwoot
  .\02-cai-dat.ps1 -CheDo public -PublicUrl https://ai.tenmien.vn -WebhookUrl https://ai.tenmien.vn -ChatwootPublicUrl https://chat.tenmien.vn
#>
param(
    [string]$ChatwootDir = "E:\chatwoot",
    [ValidateSet("local", "public")][string]$CheDo = "local",
    [int]$Port = 3100,
    [string]$PublicUrl = "",
    [string]$WebhookUrl = "",
    [string]$ChatwootPublicUrl = "",
    [string]$BackupRoot = "E:\duyai-backups",
    [switch]$KhongSaoLuu,
    [switch]$KhongHoi
)
. (Join-Path $PSScriptRoot "common.ps1")

Write-Step "1/8 Kiểm tra Docker và Chatwoot"
if (-not (Test-Docker)) { Write-Bad "Docker chưa chạy. Mở Docker Desktop rồi chạy lại."; exit 1 }
$cw = Find-Chatwoot
if (-not $cw.Rails -or -not $cw.Postgres -or -not $cw.Redis) { Write-Bad "Không tìm thấy đủ container Chatwoot (rails/postgres/redis). Hãy chạy 00-kiem-tra-chatwoot.ps1 và gửi báo cáo."; exit 1 }
Write-Ok "Rails=$($cw.Rails.Name)  Postgres=$($cw.Postgres.Name)  Redis=$($cw.Redis.Name)  Mạng=$($cw.Network)"
$cwEnvPath = Join-Path $ChatwootDir ".env"
if (-not (Test-Path $cwEnvPath) -and $cw.WorkDir) { $cwEnvPath = Join-Path $cw.WorkDir ".env" }
$cwEnv = Read-EnvFile $cwEnvPath
if ($cwEnv.Count -eq 0) { Write-Bad "Không đọc được $cwEnvPath"; exit 1 }
$pgUser = if ($cwEnv["POSTGRES_USERNAME"]) { $cwEnv["POSTGRES_USERNAME"] } else { "postgres" }
$pgPass = $cwEnv["POSTGRES_PASSWORD"]
$redisPass = $cwEnv["REDIS_PASSWORD"]
$pgHost = (docker inspect $cw.Postgres.Name | Out-String | ConvertFrom-Json)[0].Config.Labels."com.docker.compose.service"
$redisHost = (docker inspect $cw.Redis.Name | Out-String | ConvertFrom-Json)[0].Config.Labels."com.docker.compose.service"
$railsHost = $cw.Rails.Service
if (-not $pgHost) { $pgHost = "postgres" }; if (-not $redisHost) { $redisHost = "redis" }; if (-not $railsHost) { $railsHost = "rails" }
if (-not $ChatwootPublicUrl) { $ChatwootPublicUrl = if ($cwEnv["FRONTEND_URL"]) { $cwEnv["FRONTEND_URL"].TrimEnd("/") } else { "http://127.0.0.1:3000" } }
if (([uri]$ChatwootPublicUrl).Host -eq "0.0.0.0") { $ChatwootPublicUrl = "http://127.0.0.1:" + ([uri]$ChatwootPublicUrl).Port }
# DuyAI dùng CÙNG tên máy với Chatwoot để tab "Trợ lý AI" (nhúng trong Chatwoot) giữ được phiên đăng nhập
if (-not $PublicUrl) { $PublicUrl = ([uri]$ChatwootPublicUrl).Scheme + "://" + ([uri]$ChatwootPublicUrl).Host + ":$Port" }
if ($CheDo -eq "public" -and -not $WebhookUrl) { Write-Bad "Chế độ public cần -WebhookUrl https://... (địa chỉ Chatwoot gọi được tới DuyAI)"; exit 1 }
if (-not $WebhookUrl) { $WebhookUrl = "http://duyai.internal:8000" }

Write-Step "2/8 Sao lưu trước khi thay đổi"
if (-not $KhongSaoLuu) {
    $backup = & (Join-Path $PSScriptRoot "01-sao-luu.ps1") -ChatwootDir $ChatwootDir -BackupRoot $BackupRoot -BoQuaTepDinhKem | Select-Object -Last 1
    Write-Ok "Đã sao lưu: $backup"
    Set-Content -Path (Join-Path $Script:Deploy "last-backup.txt") -Value $backup -Encoding UTF8
} else { Write-Note "Bỏ qua sao lưu theo yêu cầu" }

Write-Step "3/8 Tạo cấu hình DuyAI (deploy\.env)"
if (-not (Test-Path $Script:EnvFile)) { Copy-Item (Join-Path $Script:Deploy ".env.example") $Script:EnvFile; Write-Ok "Đã tạo deploy\.env từ mẫu" }
$cur = Read-EnvFile $Script:EnvFile
if (-not $cur["DUYAI_SECRET_KEY"]) { Set-EnvValue $Script:EnvFile "DUYAI_SECRET_KEY" (New-RandomString 48) }
if (-not $cur["DUYAI_MASTER_KEY"]) { Set-EnvValue $Script:EnvFile "DUYAI_MASTER_KEY" (New-FernetKey); Write-Note "Đã sinh DUYAI_MASTER_KEY – KHÔNG được đổi/xóa (mất khóa = mất các token đã mã hóa). Đã có bản sao trong thư mục sao lưu ở lần chạy sau." }
$appPass = $cur["DUYAI_DB_APP_PASSWORD"]
if (-not $appPass) { $appPass = New-RandomString 28; Set-EnvValue $Script:EnvFile "DUYAI_DB_APP_PASSWORD" $appPass }
$encPg = [uri]::EscapeDataString($pgPass)
$encRedis = [uri]::EscapeDataString($redisPass)
Set-EnvValue $Script:EnvFile "CHATWOOT_NETWORK" $cw.Network
Set-EnvValue $Script:EnvFile "DUYAI_PORT" "$Port"
Set-EnvValue $Script:EnvFile "DUYAI_PUBLIC_URL" $PublicUrl.TrimEnd("/")
Set-EnvValue $Script:EnvFile "DUYAI_WEBHOOK_BASE_URL" $WebhookUrl.TrimEnd("/")
Set-EnvValue $Script:EnvFile "CHATWOOT_INTERNAL_URL" "http://$($railsHost):3000"
Set-EnvValue $Script:EnvFile "CHATWOOT_PUBLIC_URL" $ChatwootPublicUrl
Set-EnvValue $Script:EnvFile "DUYAI_DATABASE_URL" "postgresql://duyai_app:$appPass@$($pgHost):5432/duyai"
Set-EnvValue $Script:EnvFile "DUYAI_DATABASE_ADMIN_URL" "postgresql://$($pgUser):$encPg@$($pgHost):5432/duyai"
$redisUrl = if ($redisPass) { "redis://:$encRedis@$($redisHost):6379/5" } else { "redis://$($redisHost):6379/5" }
Set-EnvValue $Script:EnvFile "DUYAI_REDIS_URL" $redisUrl
if ($PublicUrl.StartsWith("https://")) { Set-EnvValue $Script:EnvFile "DUYAI_COOKIE_SECURE" "true" }
$pubHost = ([uri]$PublicUrl).Host; $cwHost = ([uri]$ChatwootPublicUrl).Host
$site = { param($h) $p = $h.Split("."); if ($p.Count -ge 2) { ($p[-2..-1] -join ".") } else { $h } }
if ((& $site $pubHost) -ne (& $site $cwHost)) {
    Write-Note "DuyAI ($pubHost) và Chatwoot ($cwHost) khác tên miền gốc: tab Trợ lý AI cần cookie SameSite=None (bắt buộc HTTPS)."
    if ($PublicUrl.StartsWith("https://")) { Set-EnvValue $Script:EnvFile "DUYAI_COOKIE_SAMESITE" "none" }
}
$cur = Read-EnvFile $Script:EnvFile
if (-not $cur["DUYAI_SUPER_ADMIN_EMAILS"] -and -not $KhongHoi) {
    $em = Read-Host "Email quản trị hệ thống DuyAI (email tài khoản Chatwoot của bạn)"
    if ($em) { Set-EnvValue $Script:EnvFile "DUYAI_SUPER_ADMIN_EMAILS" $em.Trim() }
}
if (-not $cur["LLM_API_KEY"] -and $cur["LLM_PROVIDER"] -ne "fake" -and -not $KhongHoi) {
    Write-Host ""
    Write-Host "Chọn nhà cung cấp mô hình AI:" -ForegroundColor Cyan
    Write-Host "  1) OpenAI   2) Google Gemini   3) Anthropic Claude   4) OpenRouter   5) Ollama (chạy trên máy)   6) Để sau"
    $ch = Read-Host "Lựa chọn"
    $presets = @{
        "1" = @{ LLM_PROVIDER = "openai_compat"; LLM_BASE_URL = "https://api.openai.com/v1"; LLM_MODEL = "gpt-4o-mini"; EMBED_PROVIDER = "openai_compat"; EMBED_MODEL = "text-embedding-3-small"; EMBED_DIM = "1536" }
        "2" = @{ LLM_PROVIDER = "openai_compat"; LLM_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"; LLM_MODEL = "gemini-2.5-flash"; EMBED_PROVIDER = "openai_compat"; EMBED_MODEL = "gemini-embedding-001"; EMBED_DIM = "768" }
        "3" = @{ LLM_PROVIDER = "anthropic"; LLM_BASE_URL = ""; LLM_MODEL = "claude-haiku-5-5"; EMBED_PROVIDER = "hash"; EMBED_MODEL = ""; EMBED_DIM = "1536" }
        "4" = @{ LLM_PROVIDER = "openai_compat"; LLM_BASE_URL = "https://openrouter.ai/api/v1"; LLM_MODEL = "openai/gpt-4o-mini"; EMBED_PROVIDER = "hash"; EMBED_MODEL = ""; EMBED_DIM = "1536" }
        "5" = @{ LLM_PROVIDER = "openai_compat"; LLM_BASE_URL = "http://host.docker.internal:11434/v1"; LLM_MODEL = "qwen2.5:7b-instruct"; EMBED_PROVIDER = "openai_compat"; EMBED_MODEL = "nomic-embed-text"; EMBED_DIM = "768" }
    }
    if ($presets.ContainsKey($ch)) {
        foreach ($k in $presets[$ch].Keys) { Set-EnvValue $Script:EnvFile $k $presets[$ch][$k] }
        if ($ch -ne "5") {
            $sec = Read-Host "Dán API key (không hiển thị)" -AsSecureString
            $key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
            if ($key) { Set-EnvValue $Script:EnvFile "LLM_API_KEY" $key.Trim() }
        }
        Write-Note "Tên mô hình là gợi ý – kiểm tra lại tên mô hình hiện hành của nhà cung cấp trong deploy\.env (LLM_MODEL, EMBED_MODEL, EMBED_DIM)."
        if ($ch -in @("3", "4")) { Write-Note "Nhà cung cấp này không có embedding qua cùng khóa: đang dùng tìm kiếm cục bộ (EMBED_PROVIDER=hash). Có thể thêm EMBED_BASE_URL/EMBED_API_KEY của OpenAI để tìm theo ngữ nghĩa tốt hơn." }
    } else { Write-Note "Chưa có khóa mô hình AI: điền LLM_API_KEY trong deploy\.env rồi chạy lại script." }
}
Write-Ok "deploy\.env đã sẵn sàng"

Write-Step "4/8 Tạo cơ sở dữ liệu riêng cho DuyAI (không đụng dữ liệu Chatwoot)"
$sql = @"
DO `$`$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'duyai_app') THEN
    CREATE ROLE duyai_app LOGIN PASSWORD '$appPass' NOSUPERUSER NOCREATEDB NOCREATEROLE;
  ELSE
    ALTER ROLE duyai_app WITH LOGIN PASSWORD '$appPass' NOSUPERUSER;
  END IF;
END `$`$;
SELECT 'CREATE DATABASE duyai' WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'duyai')\gexec
"@
Invoke-Psql $cw.Postgres.Name $pgUser "postgres" $sql | Out-Null
Invoke-Psql $cw.Postgres.Name $pgUser "duyai" "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS unaccent; CREATE EXTENSION IF NOT EXISTS pg_trgm; GRANT CONNECT ON DATABASE duyai TO duyai_app; GRANT USAGE ON SCHEMA public TO duyai_app;" | Out-Null
$chk = Invoke-Psql $cw.Postgres.Name $pgUser "postgres" "SELECT rolsuper FROM pg_roles WHERE rolname='duyai_app';"
if ($chk -ne "f") { Write-Bad "duyai_app không được là superuser (RLS sẽ mất tác dụng)"; exit 1 }
Write-Ok "CSDL 'duyai' + tài khoản 'duyai_app' (không phải superuser) + pgvector/unaccent/pg_trgm"

Write-Step "5/8 Cấu hình Chatwoot (chỉ biến môi trường, KHÔNG sửa mã nguồn)"
$changed = $false
$copy = Join-Path $ChatwootDir (".env.truoc-duyai-" + (Get-Date -Format "yyyyMMddHHmmss"))
if ($CheDo -eq "local" -and $cwEnv["SAFE_FETCH_ALLOW_PRIVATE_NETWORK"] -ne "true") {
    Write-Host "  Chatwoot $($cw.Rails.Image) chặn gửi webhook/Agent Bot tới mạng nội bộ. Để Chatwoot gửi tin tới DuyAI trong Docker"
    Write-Host "  cần SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true. Lưu ý: khi nhiều khách lạ tự đăng ký, nên dùng chế độ -CheDo public thay thế."
    if ($KhongHoi -or (Confirm-Yes "Bật SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true cho Chatwoot?")) {
        if (-not $changed) { Copy-Item $cwEnvPath $copy }
        Set-EnvValue $cwEnvPath "SAFE_FETCH_ALLOW_PRIVATE_NETWORK" "true"; $changed = $true
    } else { Write-Note "Không bật: Chatwoot sẽ không gửi được tin tới DuyAI ở chế độ local." }
}
if ($cwEnv["ENABLE_ACCOUNT_SIGNUP"] -ne "true") {
    if ($KhongHoi -or (Confirm-Yes "Cho phép khách tự đăng ký tài khoản (ENABLE_ACCOUNT_SIGNUP=true)?")) {
        if (-not $changed) { Copy-Item $cwEnvPath $copy }
        Set-EnvValue $cwEnvPath "ENABLE_ACCOUNT_SIGNUP" "true"; $changed = $true
        if (-not $cwEnv["SMTP_ADDRESS"]) { Write-Note "Chưa có SMTP: khách đăng ký sẽ không nhận email xác thực. Cấu hình SMTP_* trong $cwEnvPath." }
    }
}
if ($changed) {
    Write-Ok "Đã lưu bản cũ: $copy"
    Write-Host "  Khởi động lại Chatwoot để áp dụng..."
    Restart-Chatwoot $cw
    Write-Ok "Chatwoot đã khởi động lại"
} else { Write-Ok "Không cần thay đổi Chatwoot" }

Write-Step "6/8 Dựng và chạy DuyAI"
Invoke-DuyAICompose @("up", "-d", "--build")
Write-Ok "Đã khởi chạy duyai-api và duyai-worker"

Write-Step "7/8 Chờ DuyAI sẵn sàng"
$ok = $false
for ($i = 0; $i -lt 60; $i++) {
    try { $h = Invoke-RestMethod -Uri "http://localhost:$Port/healthz" -TimeoutSec 5; if ($h.ok) { $ok = $true; break } } catch { }
    Start-Sleep -Seconds 3
}
if (-not $ok) { Write-Bad "DuyAI chưa phản hồi. Xem log: docker compose -p duyai logs duyai-api"; exit 1 }
Write-Ok "DuyAI hoạt động: http://localhost:$Port/healthz"

Write-Step "8/8 Kiểm tra kết nối (CSDL, Redis, Chatwoot, mô hình AI)"
Invoke-DuyAICompose @("exec", "-T", "duyai-api", "python", "-m", "duyai.cli", "check")

Write-Host ""
Write-Host "HOÀN TẤT." -ForegroundColor Green
Write-Host "  1. Mở $PublicUrl  → đăng nhập bằng tài khoản Chatwoot (Quản trị viên)."
Write-Host "     Luôn mở Chatwoot bằng $ChatwootPublicUrl (cùng tên máy) để tab Trợ lý AI tự đăng nhập."
Write-Host "  2. Trang Thiết lập → bấm Kết nối → chọn kênh → tải kiến thức → thử → kích hoạt."
Write-Host "  3. Trong Chatwoot, mở một hội thoại → tab 'Trợ lý AI'."
Write-Host "  Gỡ / quay lại trạng thái cũ: scripts\windows\03-rollback.ps1"
