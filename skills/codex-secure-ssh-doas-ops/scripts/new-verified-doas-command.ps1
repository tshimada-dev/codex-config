#requires -Version 7.3
# Build only. The command contains the entire non-secret script, encoded for transport.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][byte[]]$ReviewedBytes,
    [Parameter(Mandatory)][ValidatePattern('\A[0-9a-fA-F]{64}\z')][string]$ExpectedSha256
)
$ErrorActionPreference = 'Stop'
$bytes = [byte[]]$ReviewedBytes.Clone()
$hash = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
if ($hash -ne $ExpectedSha256) { throw 'Reviewed script digest mismatch.' }
if (!$bytes.Length -or $bytes.Length -gt 18000 -or 0 -in $bytes -or 13 -in $bytes) {
    throw 'Use a small LF shell script without NUL bytes.'
}
$text = [Text.UTF8Encoding]::new($false, $true).GetString($bytes)
if ($text.Contains([char]0xFEFF)) { throw 'The reviewed UTF-8 script must not contain a BOM.' }
$payload = [Convert]::ToBase64String($bytes)
# Only safe ASCII operands cross the outer shell. Never expand script text there.
$directory = '/run/codex-' + [guid]::NewGuid().ToString('N')
$wrapper = @'
set -eu
unset CDPATH ENV BASH_ENV
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
mkdir -m 700 "$1"
cd "$1"
mkdir -m 700 "$1/work"
cd "$1/work"
printf "%s" "$3" | base64 -d > install.sh
actual=$(sha256sum install.sh)
[ "${actual%% *}" = "$2" ] || exit 1
/bin/sh -n ./install.sh
/bin/sh -eu ./install.sh
cd "$1"
set -C
: > success
chmod 711 .
'@
$wrapper = $wrapper.ReplaceLineEndings("`n")
[pscustomobject]@{
    Directory = $directory
    Command = "/usr/bin/doas /usr/bin/env -i /bin/sh -c '$wrapper' verified-launch $directory $hash $payload"
}
