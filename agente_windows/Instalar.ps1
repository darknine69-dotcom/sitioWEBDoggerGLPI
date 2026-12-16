param(
    [Parameter(Mandatory=$true)][uri]$Url,
    [string]$Destino = 'D:\Dogger\Backups',
    [ValidateRange(1,365)][int]$Retencion = 7,
    [ValidateRange(1,1440)][int]$Minutos = 5,
    [string]$Python = 'python.exe'
)
$ErrorActionPreference = 'Stop'
if ($Url.Scheme -ne 'https' -or $Url.UserInfo -or $Url.Query -or $Url.Fragment) { throw 'Se requiere HTTPS sin credenciales en la URL' }
$directorio = Join-Path $env:LOCALAPPDATA 'DoggerAgent'
$config = Join-Path $directorio 'config.json'
$cuenta = [Security.Principal.WindowsIdentity]::GetCurrent().Name
foreach ($ruta in @($directorio,$Destino)) {
    if (-not (Test-Path -LiteralPath $ruta)) {
        New-Item -ItemType Directory -Path $ruta | Out-Null
        & icacls.exe $ruta /inheritance:r /grant:r ($cuenta + ':(OI)(CI)F') '*S-1-5-18:(OI)(CI)F' | Out-Null
        if ($LASTEXITCODE) { throw 'No se pudo restringir la carpeta' }
    } elseif ((Get-Item -LiteralPath $ruta).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'No se permiten enlaces de directorio'
    } elseif ((Get-Acl -LiteralPath $ruta).Access | Where-Object { $_.AccessControlType -eq 'Allow' -and $_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin @([Security.Principal.WindowsIdentity]::GetCurrent().User.Value,'S-1-5-18','S-1-5-32-544') }) {
        throw 'La carpeta existente permite acceso adicional. Use una carpeta privada dedicada.'
    }
}
& $Python -c 'import sys; sys.exit(sys.version_info < (3,12))'
if ($LASTEXITCODE) { throw 'Se necesita Python 3.12 o superior' }
& $Python -m venv (Join-Path $directorio 'venv')
if ($LASTEXITCODE) { throw 'Error creando entorno' }
$exe = Join-Path $directorio 'venv\Scripts\python.exe'
& $exe -m pip install 'cryptography>=43' 'pyzipper==0.4.0'
if ($LASTEXITCODE) { throw 'Error instalando cryptography' }
$script = Join-Path $directorio 'agente.py'
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'agente.py') -Destination $script -Force
if (-not (Test-Path -LiteralPath $config)) {
    function New-DoggerSecret {
        $bytes = New-Object byte[] 32
        $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
        return [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
    }
    $datos = @{url=$Url.AbsoluteUri;destino=$Destino;retencion=$Retencion;token=(New-DoggerSecret);key=(New-DoggerSecret)}
    $datos | ConvertTo-Json | Set-Content -LiteralPath $config -Encoding UTF8
} else {
    $datos = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json
    if ($datos.url -ne $Url.AbsoluteUri -or $datos.destino -ne $Destino) { throw 'Configuración existente diferente. No se reemplazó.' }
}
$hash = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes($datos.token))
Write-Output ('DOGGER_AGENT_SHA256=' + [BitConverter]::ToString($hash).Replace('-','').ToLowerInvariant())
$accion = New-ScheduledTaskAction -Execute $exe -Argument ('"' + $script + '" "' + $config + '"')
$inicio = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes $Minutos)
$opciones = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 40)
$usuario = New-ScheduledTaskPrincipal -UserId $cuenta -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName 'Dogger-Backups-Windows' -Action $accion -Trigger $inicio -Settings $opciones -Principal $usuario -Force | Out-Null
Write-Output 'Tarea instalada para la sesión del usuario actual. Proteja una copia externa de la configuración.'

