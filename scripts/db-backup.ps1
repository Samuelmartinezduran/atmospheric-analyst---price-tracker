# Copia de seguridad de la base de datos de Lowmark (servicio `db` de docker-compose.yml).
#
#   .\scripts\db-backup.ps1                  # guarda backups\tracker-AAAAMMDD-HHMMSS.dump
#   .\scripts\db-backup.ps1 -OutputDir D:\copias
#
# Se ejecuta desde la carpeta del proyecto, con el stack en marcha. Usa el formato propio de
# pg_dump (-Fc): se genera dentro del contenedor y se copia tal cual, sin pasar por la
# redirección de PowerShell (que en Windows PowerShell 5.1 guardaba el volcado en UTF-16).
param(
    [string]$OutputDir = ".\backups"
)

$ErrorActionPreference = "Stop"

function Get-EnvValue([string]$Name, [string]$Default) {
    if (Test-Path ".env") {
        $line = Get-Content ".env" | Where-Object { $_ -match "^\s*$Name\s*=" } | Select-Object -Last 1
        if ($line) {
            $value = ($line -split "=", 2)[1].Trim()
            if ($value) { return $value }
        }
    }
    return $Default
}

$pgUser = Get-EnvValue "POSTGRES_USER" "tracker"
$dbName = Get-EnvValue "POSTGRES_DB" "tracker"
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"
$fileName = "$dbName-$timestamp.dump"
$inside = "/tmp/$fileName"

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
$target = Join-Path $OutputDir $fileName

Write-Host "Copiando la base de datos $dbName en $target ..."
docker compose exec -T db pg_dump -U $pgUser -d $dbName -Fc -f $inside
if ($LASTEXITCODE -ne 0) { throw "pg_dump ha fallado. ¿Está el stack en marcha (docker compose ps)?" }

docker compose cp "db:$inside" $target
if ($LASTEXITCODE -ne 0) { throw "No se pudo copiar la copia fuera del contenedor." }
docker compose exec -T db rm -f $inside | Out-Null

$size = [math]::Round((Get-Item $target).Length / 1KB, 1)
Write-Host "Copia guardada en $target ($size KB)."
Write-Host "Para restaurarla (sustituye los datos actuales):"
Write-Host "  docker compose cp $target db:/tmp/restaurar.dump"
Write-Host "  docker compose exec -T db pg_restore -U $pgUser -d $dbName --clean --if-exists /tmp/restaurar.dump"
