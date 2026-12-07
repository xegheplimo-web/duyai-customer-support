# Hàm dùng chung cho các script DuyAI (Windows PowerShell 5.1+)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$Script:Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Script:Deploy = Join-Path $Script:Root "deploy"
$Script:ComposeFile = Join-Path $Script:Deploy "docker-compose.duyai.yml"
$Script:EnvFile = Join-Path $Script:Deploy ".env"

function Write-Step([string]$m) { Write-Host ""; Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok([string]$m) { Write-Host "  [OK] $m" -ForegroundColor Green }
function Write-Note([string]$m) { Write-Host "  [!] $m" -ForegroundColor Yellow }
function Write-Bad([string]$m) { Write-Host "  [LOI] $m" -ForegroundColor Red }

# `R` is a legacy shorthand used by the operator checker; PowerShell ships an
# Invoke-History alias with the same name, so replace it with a writer.
Remove-Item Alias:R -Force -ErrorAction SilentlyContinue
function R { param([Parameter(ValueFromRemainingArguments = $true)]$Parts) Write-Host ($Parts -join ' ') }

function Test-Docker {
    try {
        docker version --format "{{.Server.Version}}" | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Write-Utf8NoBom([string]$Path, [string]$Content) {
    [System.IO.File]::WriteAllText($Path, $Content, (New-Object System.Text.UTF8Encoding($false)))
}

function Read-EnvFile([string]$Path) {
    $h = @{}
    if (-not (Test-Path $Path)) { return $h }
    foreach ($line in [System.IO.File]::ReadAllLines($Path)) {
        $t = $line.Trim()
        if ($t -eq "" -or $t.StartsWith("#") -or -not $t.Contains("=")) { continue }
        $i = $t.IndexOf("=")
        $k = $t.Substring(0, $i).Trim().TrimStart([char]0xFEFF)
        $v = $t.Substring($i + 1).Trim()
        if (($v.StartsWith('"') -and $v.EndsWith('"')) -or ($v.StartsWith("'") -and $v.EndsWith("'"))) { $v = $v.Substring(1, $v.Length - 2) }
        $h[$k] = $v
    }
    return $h
}

function Set-EnvValue([string]$Path, [string]$Key, [string]$Value) {
    $text = ""
    if (Test-Path $Path) { $text = [System.IO.File]::ReadAllText($Path) }
    $pattern = "(?m)^\s*" + [regex]::Escape($Key) + "\s*=.*$"
    if ([regex]::IsMatch($text, $pattern)) {
        $text = [regex]::Replace($text, $pattern, ($Key + "=" + $Value.Replace('$', '$$')))
    } else {
        if ($text.Length -gt 0 -and -not $text.EndsWith("`n")) { $text += "`r`n" }
        $text += "$Key=$Value`r`n"
    }
    Write-Utf8NoBom $Path $text
}

function New-RandomString([int]$Length = 32) {
    $chars = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789".ToCharArray()
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $bytes = New-Object byte[] $Length
    $rng.GetBytes($bytes)
    $sb = New-Object System.Text.StringBuilder
    foreach ($b in $bytes) { [void]$sb.Append($chars[$b % $chars.Length]) }
    return $sb.ToString()
}

function New-FernetKey {
    $bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    return [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_")
}

function Get-Containers {
    $list = @()
    $raw = docker ps -a --format "{{json .}}" 2>&1
    if ($LASTEXITCODE -ne 0) { throw "docker ps lỗi: $raw" }
    foreach ($line in $raw) {
        if (-not $line) { continue }
        $c = $line | ConvertFrom-Json
        $labels = @{}
        foreach ($pair in ($c.Labels -split ",")) { $kv = $pair -split "=", 2; if ($kv.Count -eq 2) { $labels[$kv[0]] = $kv[1] } }
        $list += [pscustomobject]@{ Name = $c.Names; Image = $c.Image; State = $c.State; Status = $c.Status;
            Service = $labels["com.docker.compose.service"]; Project = $labels["com.docker.compose.project"] }
    }
    return $list
}

function Find-Chatwoot {
    $all = Get-Containers
    $result = [pscustomobject]@{ Rails = $null; Sidekiq = $null; Postgres = $null; Redis = $null; Project = $null;
        Network = $null; WorkDir = $null; ConfigFiles = $null; Error = $null }

    $railsCandidates = @($all | Where-Object {
        $_.Project -and $_.Service -eq "rails" -and ($_.Image -like "chatwoot/chatwoot*" -or $_.Image -like "*chatwoot*")
    })
    if ($railsCandidates.Count -eq 0) {
        $chatwootImages = @($all | Where-Object { $_.Image -like "chatwoot/chatwoot*" -or $_.Image -like "*chatwoot*" })
        if ($chatwootImages.Count -gt 0) {
            $result.Error = "Tìm thấy image Chatwoot nhưng không có container rails với nhãn compose project/service đúng. Từ chối đoán container."
        }
        return $result
    }

    $valid = @()
    foreach ($rails in $railsCandidates) {
        $proj = $rails.Project
        $pgMatches = @($all | Where-Object {
            $_.Project -eq $proj -and $_.Service -eq "postgres" -and ($_.Image -like "*pgvector*" -or $_.Image -like "postgres*")
        })
        $redisMatches = @($all | Where-Object {
            $_.Project -eq $proj -and $_.Service -eq "redis" -and $_.Image -like "redis*"
        })
        $sidekiq = @($all | Where-Object {
            $_.Project -eq $proj -and $_.Service -eq "sidekiq" -and ($_.Image -like "chatwoot/chatwoot*" -or $_.Image -like "*chatwoot*")
        }) | Select-Object -First 1
        if ($pgMatches.Count -eq 1 -and $redisMatches.Count -eq 1) {
            $valid += [pscustomobject]@{ Rails = $rails; Sidekiq = $sidekiq; Postgres = $pgMatches[0]; Redis = $redisMatches[0]; Project = $proj }
        }
    }

    if ($valid.Count -eq 0) {
        $projects = @($railsCandidates | Group-Object Project)
        if ($projects.Count -gt 1) {
            $names = ($projects | ForEach-Object { $_.Name }) -join ", "
            $result.Error = "Có nhiều project compose chứa rails Chatwoot ($names). Từ chối chọn mờ ám; hãy giữ một project hoặc sửa nhãn compose."
        } else {
            $result.Error = "Tìm thấy rails Chatwoot nhưng không có đúng một postgres và một redis cùng compose project/service labels. Từ chối chọn container không liên quan."
        }
        return $result
    }

    $validProjects = @($valid | Group-Object Project)
    if ($validProjects.Count -gt 1 -or $valid.Count -gt 1) {
        $names = ($valid | ForEach-Object { $_.Project }) -join ", "
        $result.Error = "Có nhiều bộ Chatwoot rails/postgres/redis hợp lệ ($names). Từ chối chọn mờ ám."
        return $result
    }

    $match = $valid[0]
    try {
        $info = (docker inspect $match.Rails.Name | Out-String | ConvertFrom-Json)[0]
        $networks = $info.NetworkSettings.Networks.PSObject.Properties
        $network = if ($networks) { ($networks | Select-Object -First 1).Name } else { $null }
        $workdir = $info.Config.Labels."com.docker.compose.project.working_dir"
        $configFiles = $info.Config.Labels."com.docker.compose.project.config_files"
    } catch {
        $result.Error = "Không inspect được container rails Chatwoot '$($match.Rails.Name)': $($_.Exception.Message)"
        return $result
    }

    $result.Rails = $match.Rails
    $result.Sidekiq = $match.Sidekiq
    $result.Postgres = $match.Postgres
    $result.Redis = $match.Redis
    $result.Project = $match.Project
    $result.Network = $network
    $result.WorkDir = $workdir
    $result.ConfigFiles = $configFiles
    return $result
}

function Resolve-ChatwootDir([string]$Requested, $cw) {
    if ($cw -and $cw.WorkDir) {
        if (-not (Test-Path -LiteralPath $cw.WorkDir -PathType Container)) {
            throw "Thư mục compose của Chatwoot do container khai báo không tồn tại: $($cw.WorkDir)"
        }
        return (Resolve-Path -LiteralPath $cw.WorkDir).Path
    }
    if ($Requested) {
        if (-not (Test-Path -LiteralPath $Requested -PathType Container)) {
            throw "Thư mục Chatwoot không tồn tại: $Requested"
        }
        return (Resolve-Path -LiteralPath $Requested).Path
    }
    $default = "E:\chatwoot"
    if (Test-Path -LiteralPath $default -PathType Container) { return (Resolve-Path -LiteralPath $default).Path }
    throw "Không xác định được thư mục Chatwoot từ container compose. Hãy truyền -ChatwootDir rõ ràng; E:\chatwoot chỉ là mặc định tiện dụng khi thư mục đó thật sự tồn tại."
}

function Resolve-BackupRoot([string]$Requested, [string]$ChatwootDir) {
    $root = $Requested
    if (-not $root) {
        $parent = Split-Path -Parent $ChatwootDir
        if (-not $parent) { $parent = $ChatwootDir }
        $root = Join-Path $parent "duyai-backups"
    }
    try { $full = [System.IO.Path]::GetFullPath($root) } catch { throw "Đường dẫn sao lưu không hợp lệ: $root" }
    $drive = [System.IO.Path]::GetPathRoot($full)
    if (-not $drive -or -not (Test-Path -LiteralPath $drive -PathType Container)) {
        throw "Ổ/thư mục gốc của đường dẫn sao lưu không tồn tại: $full"
    }
    return $full
}

function Invoke-Psql([string]$Container, [string]$User, [string]$Db, [string]$Sql) {
    $out = $Sql | docker exec -i $Container psql -U $User -d $Db -v ON_ERROR_STOP=1 -At 2>&1
    if ($LASTEXITCODE -ne 0) { throw "psql lỗi: $out" }
    return $out
}

function Restart-Chatwoot($cw) {
    if (-not $cw.WorkDir -or -not $cw.ConfigFiles) { Write-Note "Không xác định được thư mục compose của Chatwoot – hãy tự khởi động lại Chatwoot (docker compose up -d)."; return }
    $args2 = @("compose", "-p", $cw.Project)
    foreach ($f in ($cw.ConfigFiles -split ",")) { $args2 += @("-f", $f) }
    $args2 += @("up", "-d")
    Push-Location $cw.WorkDir
    try { & docker @args2 } finally { Pop-Location }
}

function Invoke-DuyAICompose([string[]]$Extra) {
    $a = @("compose", "-p", "duyai", "-f", $Script:ComposeFile, "--env-file", $Script:EnvFile) + $Extra
    & docker @a
    if ($LASTEXITCODE -ne 0) { throw "docker compose lỗi ($($Extra -join ' '))" }
}

function Confirm-Yes([string]$Question) {
    $a = Read-Host "$Question (c/k)"
    return ($a -match "^(c|co|có|y|yes)$")
}
