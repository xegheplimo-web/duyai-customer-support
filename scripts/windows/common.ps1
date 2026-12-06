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

function Test-Docker {
    try { docker version --format "{{.Server.Version}}" | Out-Null; return $true } catch { return $false }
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
    $raw = docker ps -a --format "{{json .}}"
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
    $cw = $all | Where-Object { $_.Image -like "chatwoot/chatwoot*" -or $_.Image -like "*chatwoot*" }
    $rails = $cw | Where-Object { $_.Service -eq "rails" -or $_.Name -like "*rails*" } | Select-Object -First 1
    $sidekiq = $cw | Where-Object { $_.Service -eq "sidekiq" -or $_.Name -like "*sidekiq*" } | Select-Object -First 1
    $proj = if ($rails) { $rails.Project } else { $null }
    $pg = $all | Where-Object { ($_.Image -like "*pgvector*" -or $_.Image -like "postgres*") -and (-not $proj -or $_.Project -eq $proj) } | Select-Object -First 1
    $redis = $all | Where-Object { $_.Image -like "redis*" -and (-not $proj -or $_.Project -eq $proj) } | Select-Object -First 1
    $network = $null; $workdir = $null; $configFiles = $null
    if ($rails) {
        $info = (docker inspect $rails.Name | Out-String | ConvertFrom-Json)[0]
        $network = ($info.NetworkSettings.Networks.PSObject.Properties | Select-Object -First 1).Name
        $workdir = $info.Config.Labels."com.docker.compose.project.working_dir"
        $configFiles = $info.Config.Labels."com.docker.compose.project.config_files"
    }
    return [pscustomobject]@{ Rails = $rails; Sidekiq = $sidekiq; Postgres = $pg; Redis = $redis; Project = $proj;
        Network = $network; WorkDir = $workdir; ConfigFiles = $configFiles }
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
