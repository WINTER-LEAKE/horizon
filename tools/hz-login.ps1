<#
.SYNOPSIS
    Start the Horizon client signed in as a Minecraft account, through --session-file.

.DESCRIPTION
    Writes the launcher's session file (docs/microsoft-account.md) to a random name under
    the temp folder, checks it the way the client does, then starts the client with
    --session-file. The client reads the file once and deletes it (crates/horizon-client-render/
    src/auth.rs, AuthSession::load), so the access token never lands in the repository and is
    never printed.

    Checked before the client starts:
      - the UUID is 32 hexadecimal digits, with or without dashes;
      - the token is three dot-separated JWT parts;
      - the JWT payload's "exp" is readable, in the future, and more than 60 seconds away
        (AuthSession::expired refuses a token with a minute or less left).

    The script makes no network calls: the token is decoded, never asked about. It waits for
    the client to exit, and deletes the session file if the client did not, so a failed start
    does not leave a token behind.

.PARAMETER Name
    Player name, 1 to 16 characters (the session file's "name").

.PARAMETER Uuid
    The account's Minecraft profile UUID: 32 hex digits, with or without dashes.

.PARAMETER Token
    The Minecraft access token (the JWT from Microsoft's services). It is written to the
    session file and never printed. Surrounding and line-wrapped whitespace is removed.

.PARAMETER Xuid
    The account's Xbox user id; written as the session file's "xuid" when given.

.PARAMETER Server
    HOST[:PORT] to join at start (the client's --server).

.PARAMETER Resources
    Prepared resources folder, passed as --resources. Default:
    .local\horizon-client\1.21.11. A relative path is resolved against the repository root.

.PARAMETER Exe
    The client binary. Default: target\fast\horizon-client.exe. A relative path is resolved
    against the repository root.

.PARAMETER DryRun
    Write the session file, print what would run, then delete the file and exit without
    starting the client.

.EXAMPLE
    PS> $token = '<the access token>'
    PS> .\tools\hz-login.ps1 -Name Notch -Uuid 069a79f4-44e9-4726-a5be-fca90e38aaf5 -Token $token

.EXAMPLE
    PS> .\tools\hz-login.ps1 -Name Notch -Uuid 069a79f444e94726a5befca90e38aaf5 -Token $token `
            -Server play.example.net:25565 -DryRun

.NOTES
    The client refuses a session file older than 120 seconds (MAX_SESSION_FILE_AGE), so the
    file is written and read back to back. Do not park a token between the two.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Name,

    [Parameter(Mandatory = $true)]
    [string]$Uuid,

    [Parameter(Mandatory = $true)]
    [string]$Token,

    [string]$Xuid,

    [string]$Server,

    [string]$Resources = '.local\horizon-client\1.21.11',

    [string]$Exe = 'target\fast\horizon-client.exe',

    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
# A game that exits non-zero is a result, not a PowerShell error (PowerShell 7.3+ opt-in).
$PSNativeCommandUseErrorActionPreference = $false

# Usage errors exit 2, the same code the client uses for a bad command line.
function Stop-WithError {
    param([string]$Message)
    [Console]::Error.WriteLine('hz-login: ' + $Message)
    exit 2
}

# A display-only quote: the real call quotes through the array splat below.
function Format-Argument {
    param([string]$Value)
    if ($Value -match '\s|"') {
        return '"' + $Value.Replace('"', '\"') + '"'
    }
    return $Value
}

$root = Split-Path -Parent $PSScriptRoot
if (-not $root) {
    Stop-WithError 'cannot tell the repository root from the script path'
}

function Resolve-RepoPath {
    param([string]$Path, [string]$Root)
    if ([System.IO.Path]::IsPathRooted($Path)) {
        return [System.IO.Path]::GetFullPath($Path)
    }
    return [System.IO.Path]::GetFullPath([System.IO.Path]::Combine($Root, $Path))
}

# --- Inputs ------------------------------------------------------------------------------

$Name = $Name.Trim()
if ($Name.Length -lt 1 -or $Name.Length -gt 16) {
    Stop-WithError ('the player name must be 1 to 16 characters; got ' + $Name.Length)
}

$Xuid = "$Xuid".Trim()

$uuidHex = $Uuid.Replace('-', '').ToLowerInvariant()
if ($uuidHex -notmatch '^[0-9a-f]{32}$') {
    Stop-WithError ('the UUID must be 32 hexadecimal digits, with or without dashes; got "' + $Uuid + '"')
}

# A token pasted through a terminal is often wrapped; a JWT holds no whitespace.
$Token = $Token -replace '\s', ''
$tokenParts = $Token.Split('.')
if ($tokenParts.Length -ne 3 -or $tokenParts[0].Length -eq 0 -or $tokenParts[1].Length -eq 0 -or $tokenParts[2].Length -eq 0) {
    Stop-WithError 'the access token must be a JWT: three dot-separated parts'
}

$base64 = $tokenParts[1].Replace('-', '+').Replace('_', '/')
switch ($base64.Length % 4) {
    0 { }
    2 { $base64 += '==' }
    3 { $base64 += '=' }
    default { Stop-WithError 'the access token''s payload is not base64url' }
}

$payloadText = $null
try {
    $payloadText = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($base64))
}
catch {
    Stop-WithError 'the access token''s payload is not base64url'
}

$payload = $null
try {
    $payload = ConvertFrom-Json -InputObject $payloadText
}
catch {
    Stop-WithError 'the access token''s payload is not JSON'
}

$exp = $null
foreach ($property in $payload.PSObject.Properties) {
    if ($property.Name -eq 'exp') {
        $exp = $property.Value
    }
}
if ($null -eq $exp) {
    Stop-WithError 'the access token has no exp: it is not a Minecraft access token'
}

$expSeconds = 0.0
if (-not [double]::TryParse([string]$exp, [ref]$expSeconds)) {
    Stop-WithError ('the access token''s exp is not a number: ' + $exp)
}

$epoch = [datetime]::SpecifyKind([datetime]'1970-01-01', [System.DateTimeKind]::Utc)
$now = [long]($epoch.Subtract([datetime]::UtcNow).TotalSeconds * -1)
$remaining = $expSeconds - $now

if ($remaining -le 0) {
    $ago = [long](-$remaining)
    Stop-WithError ('the access token expired ' + $ago + ' s ago; sign in again and pass the new token')
}
if ($remaining -le 60) {
    Stop-WithError ('the access token expires in ' + [long]$remaining + ' s; the client refuses a token with 60 s or less left')
}

# Last check before anything is written: a bad address must not leave a token file behind.
$Server = "$Server".Trim()
if ($Server -match '^(.+):(\d{1,5})$') {
    $port = [int]$Matches[2]
    if ($port -lt 1 -or $port -gt 65535) {
        Stop-WithError ('the server port must be 1 to 65535; got ' + $port)
    }
}

# --- Paths -------------------------------------------------------------------------------

$exePath = Resolve-RepoPath -Path $Exe -Root $root
if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
    Stop-WithError ('client binary not found: ' + $exePath + ' (build it: cargo build --profile fast -p horizon-game --bin horizon-client)')
}

$resourcesPath = Resolve-RepoPath -Path $Resources -Root $root
if (-not (Test-Path -LiteralPath $resourcesPath -PathType Container)) {
    Write-Warning ('resources folder not found: ' + $resourcesPath + ' (prepare it with horizon-prepare; passing it anyway)')
}

# --- Session file ------------------------------------------------------------------------

$sessionPath = [System.IO.Path]::Combine(
    [System.IO.Path]::GetTempPath(),
    'horizon-session-' + [guid]::NewGuid().ToString('N') + '.json'
)

$session = [ordered]@{
    name         = $Name
    uuid         = $uuidHex
    access_token = $Token
    user_type    = 'msa'
}
if ($Xuid.Length -gt 0) {
    $session['xuid'] = $Xuid
}

$json = ConvertTo-Json -InputObject $session -Compress -Depth 4
$utf8 = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($sessionPath, $json, $utf8)

# --- Reports -----------------------------------------------------------------------------

$expUtc = $epoch.AddSeconds($expSeconds).ToString('yyyy-MM-dd HH:mm:ss') + ' UTC'

$clientArgs = @('--resources', $resourcesPath, '--session-file', $sessionPath, '--name', $Name)
if ($Server.Length -gt 0) {
    $clientArgs += @('--server', $Server)
}

$displayArgs = @()
foreach ($argument in $clientArgs) {
    $displayArgs += (Format-Argument -Value $argument)
}
$commandLine = (Format-Argument -Value $exePath) + ' ' + ($displayArgs -join ' ')

Write-Host ''
Write-Host ('Horizon client: ' + $Name)
Write-Host ('  name      : ' + $Name)
Write-Host ('  uuid      : ' + $uuidHex)
if ($Xuid.Length -gt 0) {
    Write-Host ('  xuid      : ' + $Xuid)
}
Write-Host ('  expires   : ' + $expUtc + ' (in ' + [long]$remaining + ' s)')
Write-Host ('  session   : ' + $sessionPath + ' (read once, then deleted)')
Write-Host ('  command   : ' + $commandLine)
Write-Host ''

if ($DryRun) {
    [System.IO.File]::Delete($sessionPath)
    Write-Host 'Dry run: the session file is deleted and the client is not started.'
    exit 0
}

# --- Launch ------------------------------------------------------------------------------

$exitCode = 0
try {
    Push-Location -LiteralPath $root
    & $exePath @clientArgs
    $exitCode = $LASTEXITCODE
}
catch {
    [Console]::Error.WriteLine('hz-login: could not start the client: ' + $_.Exception.Message)
    $exitCode = 1
}
finally {
    Pop-Location
    # The client deletes the file once it has read it; one left behind was never read.
    if (Test-Path -LiteralPath $sessionPath) {
        [System.IO.File]::Delete($sessionPath)
        Write-Warning ('the client did not read the session file; deleted ' + $sessionPath)
    }
}

exit $exitCode
