<#
.SYNOPSIS
  Cập nhật DuyAI lên phiên bản mới (giữ dữ liệu). Tự sao lưu, dựng lại, chạy migration, kiểm tra.
#>
param([string]$ChatwootDir = "E:\chatwoot", [string]$BackupRoot = "E:\duyai-backups")
. (Join-Path $PSScriptRoot "common.ps1")
Write-Step "Sao lưu"
$b = & (Join-Path $PSScriptRoot "01-sao-luu.ps1") -ChatwootDir $ChatwootDir -BackupRoot $BackupRoot | Select-Object -Last 1
Set-Content -Path (Join-Path $Script:Deploy "last-backup.txt") -Value $b -Encoding UTF8
Write-Step "Dựng lại và khởi động"
Invoke-DuyAICompose @("up", "-d", "--build")
Start-Sleep -Seconds 8
Invoke-DuyAICompose @("exec", "-T", "duyai-api", "python", "-m", "duyai.cli", "check")
Write-Host "Đã cập nhật. Nếu có lỗi: khôi phục CSDL DuyAI từ $b\duyai.dump" -ForegroundColor Green
