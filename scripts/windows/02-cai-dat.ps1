<#
.SYNOPSIS
  Cài đặt DuyAI cạnh Chatwoot hiện có. Chạy lại nhiều lần được (không tạo trùng, không đổi khóa đã có).
.PARAMETER CheDo
  local  : chạy trên máy/LAN. SAFE_FETCH_ALLOW_PRIVATE_NETWORK mặc định tắt; chỉ bật khi chủ sở hữu truyền -ChoPhepSafeFetch, hoặc dùng webhook HTTPS công khai được kiểm soát.
  public : chạy thật cho nhiều khách. DuyAI có URL HTTPS công khai (-WebhookUrl), giữ nguyên bảo vệ SSRF của Chatwoot.
.EXAMPLE
  .\02-cai-dat.ps1 -ChatwootDir E:\chatwoot
  .\02-cai-dat.ps1 -CheDo public -PublicUrl https://ai.tenmien.vn -WebhookUrl https://ai.tenmien.vn -ChatwootPublicUrl https://chat.tenmien.vn
#>
param(
    [string]$ChatwootDir = "",
    [ValidateSet("local", "public")][string]$CheDo = "local",
    [int]$Port = 3100,
    [string]$PublicUrl = "",
    [string]$WebhookUrl = "",
    [string]$ChatwootPublicUrl = "",
    [string]$BackupRoot = "",
    [switch]$KhongSaoLuu,
    [switch]$KhongHoi,
    [switch]$ChoPhepSafeFetch
)
. (Join-Path $PSScriptRoot "common.ps1")

Write-Step "1/8 Kiểm tra Docker và Chatwoot"
if (-not (Test-Docker)) { Write-Bad "Docker chưa chạy. Mở Docker Desktop rồi chạy lại."; exit 1 }
$cw = Find-Chatwoot
if ($cw.Error) { Write-Bad $cw.Error; exit 1 }
if (-not $cw.Rails -or -not $cw.Postgres -or -not $cw.Redis) { Write-Bad "Không tìm thấy đủ container Chatwoot (rails/postgres/redis). Hãy chạy 00-kiem-tra-chatwoot.ps1 và gửi báo cáo."; exit 1 }
$notRunning = @(@($cw.Rails, $cw.Postgres, $cw.Redis) | Where-Object { $_.State -ne "running" })
if ($notRunning.Count -gt 0) { Write-Bad "Container Chatwoot chưa chạy: $(($notRunning | ForEach-Object { $_.Name }) -join ', ')"; exit 1 }
Write-Ok "Rails=$($cw.Rails.Name)  Postgres=$($cw.Postgres.Name)  Redis=$($cw.Redis.Name)  Mạng=$($cw.Network)"
try { $ChatwootDir = Resolve-ChatwootDir $ChatwootDir $cw } catch { Write-Bad $_.Exception.Message; exit 1 }
$cwEnvPath = Join-Path $ChatwootDir ".env"
$cwEnv = Read-EnvFile $cwEnvPath
if ($cwEnv.Count -eq 0) { Write-Bad "Không đọc được $cwEnvPath"; exit 1 }
$pgUser = if ($cwEnv["POSTGRES_USERNAME"]) { $cwEnv["POSTGRES_USERNAME"] } else { "postgres" }
$pgPass = $cwEnv["POSTGRES_PASSWORD"]
$redisPass = $cwEnv["REDIS_PASSWORD"]
$pgHost = (docker inspect $cw.Postgres.Name | Out-String | ConvertFrom-Json)[0].Config.Labels."com.docker.compose.service"
$redisHost = (docker inspect $cw.Redis.Name | Out-String | ConvertFrom-Json)[0].Config.Labels."com.docker.compose.service"
$railsHost = $cw.Rails.Service
if (-not $pgHost) { $pgHost = "postgres" }; if (-not $redisHost) { $redisHost = "redis" }; if (-not $railsHost) { $railsHost = "rails" }
$chatwootLoginPathSeeded = (-not [string]::IsNullOrWhiteSpace($ChatwootPublicUrl)) -or (-not [string]::IsNullOrWhiteSpace($cwEnv["FRONTEND_URL"]))
if (-not $ChatwootPublicUrl) { $ChatwootPublicUrl = if ($cwEnv["FRONTEND_URL"]) { $cwEnv["FRONTEND_URL"].TrimEnd("/") } else { "http://127.0.0.1:3000" } }
if (([uri]$ChatwootPublicUrl).Host -eq "0.0.0.0") { $ChatwootPublicUrl = "http://127.0.0.1:" + ([uri]$ChatwootPublicUrl).Port }
# DuyAI dùng CÙNG tên máy với Chatwoot để tab "Trợ lý AI" (nhúng trong Chatwoot) giữ được phiên đăng nhập
if (-not $PublicUrl) { $PublicUrl = ([uri]$ChatwootPublicUrl).Scheme + "://" + ([uri]$ChatwootPublicUrl).Host + ":$Port" }
if ($CheDo -eq "public" -and -not $WebhookUrl) { Write-Bad "Chế độ public cần -WebhookUrl https://... (địa chỉ Chatwoot gọi được tới DuyAI)"; exit 1 }
if (-not $WebhookUrl) { $WebhookUrl = "http://duyai.internal:8000" }

if ($KhongHoi) {
    $seedPath = $Script:EnvFile
    if (-not (Test-Path $seedPath)) { $seedPath = Join-Path $Script:Deploy ".env.example" }
    $preseed = Read-EnvFile $seedPath
    $missing = @()
    $llmProvider = $preseed["LLM_PROVIDER"]
    if (-not $llmProvider) { $llmProvider = "openai_compat" }
    if ($llmProvider.ToLowerInvariant() -ne "fake" -and [string]::IsNullOrWhiteSpace($preseed["LLM_API_KEY"])) {
        $missing += "LLM_API_KEY trong deploy\.env (dùng provider thật cho nghiệm thu cuối)"
    }
    if ($llmProvider.ToLowerInvariant() -eq "fake") {
        Write-Note "LLM_PROVIDER=fake chỉ là demo và không đạt nghiệm thu thật; hãy dùng provider thật cho nghiệm thu cuối."
    }
    if ([string]::IsNullOrWhiteSpace($preseed["DUYAI_SUPER_ADMIN_EMAILS"])) {
        $missing += "DUYAI_SUPER_ADMIN_EMAILS trong deploy\.env"
    }
    if (-not $chatwootLoginPathSeeded) {
        $missing += "đường đăng nhập Chatwoot cho admin/user (FRONTEND_URL trong Chatwoot .env hoặc -ChatwootPublicUrl)"
    }
    if ($missing.Count -eq 0) {
        $emailList = @($preseed["DUYAI_SUPER_ADMIN_EMAILS"] -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        $quoted = @($emailList | ForEach-Object { "'" + $_.Replace("'", "''").ToLowerInvariant() + "'" })
        $cwDbName = if ($cwEnv["POSTGRES_DATABASE"]) { $cwEnv["POSTGRES_DATABASE"] } else { "chatwoot_production" }
        $sqlAdmin = "SELECT count(*) FROM users u JOIN account_users au ON au.user_id = u.id WHERE au.role = 1 AND lower(u.email) IN (" + ($quoted -join ",") + ");"
        try {
            $adminCount = [int]((Invoke-Psql $cw.Postgres.Name $pgUser $cwDbName $sqlAdmin) | Select-Object -First 1)
        } catch {
            Write-Bad "Không kiểm tra được tài khoản admin Chatwoot trước khi cài không tương tác: $($_.Exception.Message)"
            exit 1
        }
        if ($adminCount -lt 1) {
            $missing += "ít nhất một email trong DUYAI_SUPER_ADMIN_EMAILS phải là tài khoản administrator đã tạo thủ công trong Chatwoot"
        }
    }
    if ($missing.Count -gt 0) {
        Write-Bad "Chế độ -KhongHoi thiếu dữ liệu đã chuẩn bị trước; chưa thay đổi Chatwoot/CSDL/tệp nào:"
        foreach ($m in $missing) { Write-Bad "  - $m" }
        Write-Bad "Hãy tạo/cập nhật deploy\.env và đường đăng nhập Chatwoot rồi chạy lại."
        exit 1
    }
}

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
if ($cwEnv["ENABLE_ACCOUNT_SIGNUP"] -ne "false") {
    if (-not $changed) { Copy-Item $cwEnvPath $copy }
    Set-EnvValue $cwEnvPath "ENABLE_ACCOUNT_SIGNUP" "false"; $changed = $true
    Write-Note "Đã tắt đăng ký công khai (ENABLE_ACCOUNT_SIGNUP=false); tạo admin/user thủ công trong Chatwoot."
}
$safeFetchOptIn = ($CheDo -eq "local" -and $ChoPhepSafeFetch)
if ($safeFetchOptIn) {
    Write-Host "  CẢNH BÁO OWNER OPT-IN: SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true làm Chatwoot có thể gọi vào mạng nội bộ." -ForegroundColor Red
    Write-Host "  Chỉ dùng cho môi trường local có kiểm soát. Không dùng cho hệ thống public hoặc nhiều khách lạ." -ForegroundColor Yellow
    Write-Note "Bằng chứng phê duyệt của chủ sở hữu: lệnh chạy có -ChoPhepSafeFetch; -KhongHoi không tự bật SafeFetch."
    if ($cwEnv["SAFE_FETCH_ALLOW_PRIVATE_NETWORK"] -ne "true") {
        if (-not $changed) { Copy-Item $cwEnvPath $copy }
        $evidenceDir = Join-Path $Script:Root "evidence"
        if (-not (Test-Path $evidenceDir)) { New-Item -ItemType Directory -Force -Path $evidenceDir | Out-Null }
        Add-Content -Path (Join-Path $evidenceDir "safefetch-owner-approval.txt") -Value ((Get-Date -Format "s") + " owner opt-in recorded: -ChoPhepSafeFetch mode=local") -Encoding UTF8
        Set-EnvValue $cwEnvPath "SAFE_FETCH_ALLOW_PRIVATE_NETWORK" "true"; $changed = $true
        Write-Note "Đã ghi owner approval vào evidence\safefetch-owner-approval.txt."
        Write-Note "Đã bật SAFE_FETCH_ALLOW_PRIVATE_NETWORK=true theo owner opt-in."
    } else { Write-Note "SAFE_FETCH_ALLOW_PRIVATE_NETWORK đã bật sẵn; giữ nguyên theo owner opt-in." }
} else {
    if ($ChoPhepSafeFetch -and $CheDo -ne "local") { Write-Note "-ChoPhepSafeFetch chỉ áp dụng cho chế độ local; chế độ public giữ bảo vệ SSRF của Chatwoot." }
    if ($cwEnv["SAFE_FETCH_ALLOW_PRIVATE_NETWORK"] -eq "true") {
        if (-not $changed) { Copy-Item $cwEnvPath $copy }
        Set-EnvValue $cwEnvPath "SAFE_FETCH_ALLOW_PRIVATE_NETWORK" "false"; $changed = $true
        Write-Note "Đã tắt SAFE_FETCH_ALLOW_PRIVATE_NETWORK vì lần chạy này không có owner opt-in -ChoPhepSafeFetch."
    }
    if ($CheDo -eq "local") {
        Write-Note "SAFE_FETCH_ALLOW_PRIVATE_NETWORK đang tắt. Ở chế độ local, Chatwoot có thể không gửi webhook tới địa chỉ private; hãy dùng webhook HTTPS công khai được kiểm soát hoặc chạy lại với -ChoPhepSafeFetch sau khi chủ sở hữu duyệt."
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
Write-Host "  ENABLE_ACCOUNT_SIGNUP: đã tắt; không mở đăng ký công khai trong giai đoạn này (tạo admin/user thủ công)." -ForegroundColor Green
if ($safeFetchOptIn) {
    Write-Host "  SAFE_FETCH_ALLOW_PRIVATE_NETWORK: BẬT do owner opt-in -ChoPhepSafeFetch (chỉ local có kiểm soát)." -ForegroundColor Yellow
} else {
    Write-Host "  SAFE_FETCH_ALLOW_PRIVATE_NETWORK: TẮT; script không tự bật. Dùng webhook HTTPS công khai hoặc owner opt-in rõ ràng." -ForegroundColor Green
}
Write-Host "  Gỡ / quay lại trạng thái cũ: scripts\windows\03-rollback.ps1"
