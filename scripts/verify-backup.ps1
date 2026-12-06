# Restores to a UNIQUE, isolated Compose project. Existing TriageDock DB is untouched.
# Persistent verification volume is retained until you explicitly authorize cleanup.
param([Parameter(Mandatory=$true)][string]$Backup)
Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$full = [IO.Path]::GetFullPath($Backup)
$allowed = [IO.Path]::GetFullPath((Join-Path $root "backups")) + [IO.Path]::DirectorySeparatorChar
if (-not $full.StartsWith($allowed, [StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $full -PathType Leaf)) {
    throw "Backup must be an existing file under this repository's backups folder"
}
# Refuse junctions, symbolic links and other reparse points in the entire
# existing path before reading or copying any backup. Never follow a link.
$item = Get-Item -LiteralPath $full -Force
while ($null -ne $item) {
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw "Backup path contains a reparse point; refusing to restore"
    }
    $item = if ($item -is [IO.FileInfo]) { $item.Directory } else { $item.Parent }
}
$disk = Get-PSDrive -Name ((Get-Item $root).PSDrive.Name)
$os = Get-CimInstance Win32_OperatingSystem
$memory = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory
if ($null -eq $os -or $null -eq $memory) { throw "Cannot measure resource budget" }
if ($disk.Free -lt 5GB -or [int64]$os.FreePhysicalMemory -lt 2097152 -or
    ([int64]$memory.CommitLimit - [int64]$memory.CommittedBytes) -lt 2147483648) {
    throw "Insufficient disk, physical RAM or commit headroom for isolated restore"
}
$sourceDigest = (Get-FileHash -LiteralPath $full -Algorithm SHA256).Hash
$project = "triagedock-restore-" + [guid]::NewGuid().ToString("N").Substring(0,8)
Push-Location $root
try {
    docker compose -p $project up -d db
    if ($LASTEXITCODE -ne 0) { throw "Isolated database did not start" }
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        docker compose -p $project exec -T db sh -c 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | Out-Null
        if ($LASTEXITCODE -eq 0) { $ready = $true; break }
        Start-Sleep -Seconds 2
    }
    if (-not $ready) { throw "Isolated PostgreSQL did not become ready" }
    docker compose -p $project cp $full "db:/tmp/restore-check.dump"
    if ($LASTEXITCODE -ne 0) { throw "Could not copy backup to isolated database" }
    $hashLine = [string](docker compose -p $project exec -T db sha256sum /tmp/restore-check.dump)
    if ($LASTEXITCODE -ne 0) { throw "Cannot hash copied backup" }
    $hashMatch = [regex]::Match($hashLine, '^[a-fA-F0-9]{64}(?=\s)')
    if (-not $hashMatch.Success -or $hashMatch.Value.ToUpperInvariant() -ne $sourceDigest) {
        throw "Copied archive does not match source backup"
    }
    docker compose -p $project exec -T db pg_restore --list /tmp/restore-check.dump | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Backup archive manifest invalid" }
    docker compose -p $project exec -T db sh -c 'pg_restore --single-transaction --exit-on-error --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB" "/tmp/restore-check.dump"'
    if ($LASTEXITCODE -ne 0) { throw "Restore failed; isolated verification data retained for inspection" }
    foreach ($table in @("incidents_incident", "incidents_incidentevent", "incidents_notificationdelivery", "incidents_ingestcredential")) {
        $query = "SELECT COUNT(*) FROM $table"
        $count = [string](docker compose -p $project exec -T db sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "$1"' sh $query)
        if ($LASTEXITCODE -ne 0 -or $count.Trim() -notmatch '^\d+
} finally {
    docker compose -p $project down
    Pop-Location
}
) {
            throw "Restored schema verification failed for $table"
        }
        Write-Host "$table rows: $($count.Trim())"
    }
    Write-Host "Archive checksum matched and atomic restore completed. Verification project: $project"
    Write-Host "Compare restored counts and content to the authorized source snapshot before claiming recoverability."
} finally {
    docker compose -p $project down
    Pop-Location
}
