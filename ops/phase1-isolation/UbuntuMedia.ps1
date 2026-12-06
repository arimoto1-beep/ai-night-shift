# Runs with a standard user. Plan and Verify do not download anything.
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('Plan','Download','Verify')][string]$Action = 'Plan',
    [Parameter(Mandatory)][ValidatePattern('\Aubuntu-24\.04(?:\.[0-9]{1,2})?-live-server-amd64\.iso\z')][string]$ImageName,
    [Parameter(Mandatory)][string]$AssetRoot,
    [string]$TrustedKeyring,
    [string]$GpgvPath,
    [ValidatePattern('\A[0-9A-Fa-f]{40}\z')][string]$SigningFingerprint,
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'
$commonPath = Join-Path $PSScriptRoot 'Common.ps1'
$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
$admin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ((Get-Item -LiteralPath $commonPath -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'The reviewed dependency cannot be a reparse point.'
}
if ($admin) {
    # Check the dependency before loading it. Common performs the full ancestor check after loading.
    $acl = Get-Acl -LiteralPath $commonPath
    $descriptor = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
    $trusted = @('S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    if (!$acl.AreAccessRulesCanonical -or !$descriptor.Owner -or $descriptor.Owner.Value -notin $trusted -or
        $null -eq $descriptor.DiscretionaryAcl) { throw 'The reviewed dependency has an unverified ACL.' }
    $writeMask = 0x50000000 -bor [int][Security.AccessControl.FileSystemRights]'Write, Delete, ChangePermissions, TakeOwnership'
    foreach ($ace in $descriptor.DiscretionaryAcl) {
        if ($ace -isnot [Security.AccessControl.CommonAce] -or $ace.IsCallback -or
            ($ace.AceQualifier -eq 'AccessAllowed' -and $ace.SecurityIdentifier.Value -notin $trusted -and
             ($ace.AccessMask -band $writeMask))) {
            throw 'The reviewed dependency is writable by an unapproved principal or has an unsupported ACL.'
        }
    }
}
$commonFile = [IO.File]::Open($commonPath, 'Open', 'Read', 'Read')
try {
    if ((Get-FileHash -InputStream $commonFile -Algorithm SHA256).Hash -cne 'E31B04B34EDD0E5328F0DED472E9E7B9A3587E42ED8EE5903693007689FE45F6') {
        throw 'Common.ps1 does not match the reviewed bytes.'
    }
    . $commonPath
} finally { $commonFile.Dispose() }
if ($admin) {
    Assert-ProtectedIsolationPath $PSScriptRoot -Confidential
    Assert-ProtectedIsolationPath $PSCommandPath -Confidential
    Assert-ProtectedIsolationPath $commonPath -Confidential
}
$root = Get-IsolationPath $AssetRoot
$directory = Join-Path $root ($ImageName -replace '\.iso$','')
$base = 'https://releases.ubuntu.com/24.04/'
$names = @('SHA256SUMS','SHA256SUMS.gpg',$ImageName)
[pscustomobject]@{ Action=$Action; AssetDirectory=$directory; URLs=@($names | ForEach-Object { $base + $_ }) }
if ($Action -eq 'Plan' -or ($Action -eq 'Download' -and -not $Apply)) { return }
if ($admin -and $Action -eq 'Download' -and $Apply) {
    throw 'Acquire media in the standard-user acquisition area, then verify the protected copy separately.'
}

if (!$TrustedKeyring -or !$GpgvPath -or !$SigningFingerprint) {
    throw 'Supply an approved gpgv.exe, Canonical image-signing keyring, and independently verified full fingerprint.'
}
$keyring = Get-IsolationPath $TrustedKeyring
$gpgv = Get-IsolationPath $GpgvPath
if ((Split-Path $gpgv -Leaf) -ine 'gpgv.exe' -or !(Test-Path -LiteralPath $gpgv -PathType Leaf) -or
    !(Test-Path -LiteralPath $keyring -PathType Leaf)) { throw 'The verifier or keyring is unavailable.' }
if ($admin) {
    Assert-ProtectedIsolationPath $gpgv
    Assert-ProtectedIsolationPath $keyring
    foreach ($path in @($root, $directory) + @($names | ForEach-Object { Join-Path $directory $_ })) {
        Assert-ProtectedIsolationPath $path
    }
}

function Assert-SignedManifest {
    param([string]$Folder)
    foreach ($name in $names[0..1]) {
        if (!(Test-Path -LiteralPath (Get-IsolationPath (Join-Path $Folder $name)) -PathType Leaf)) {
            throw "Missing media asset: $name"
        }
    }
    $sums = Join-Path $Folder 'SHA256SUMS'
    $signatures = @(& $gpgv --status-fd 1 --keyring $keyring (Join-Path $Folder 'SHA256SUMS.gpg') $sums)
    if ($LASTEXITCODE -ne 0) { throw 'The checksum manifest signature could not be verified.' }
    # VALIDSIG has the signing fingerprint first and the primary fingerprint last.
    $matching = @($signatures | Where-Object {
        if ($_ -match '^\[GNUPG:\] VALIDSIG ') {
            $parts = $_ -split '\s+'
            $parts[2] -ieq $SigningFingerprint -or ($parts.Count -ge 12 -and $parts[-1] -ieq $SigningFingerprint)
        }
    })
    if (!$matching) { throw 'None of the valid signatures matches the approved fingerprint.' }
    return Get-UbuntuIsoHash -Lines (Get-Content -LiteralPath $sums) -ImageName $ImageName
}

function Assert-IsoDigest {
    param([string]$Folder, [string]$Expected)
    $iso = Get-IsolationPath (Join-Path $Folder $ImageName)
    if ((Get-FileHash -LiteralPath $iso -Algorithm SHA256).Hash -ne $expected) { throw 'ISO SHA-256 mismatch.' }
}

if ($Action -eq 'Verify') {
    $sha = Assert-SignedManifest $directory
    Assert-IsoDigest $directory $sha
} else {
    if (!(Test-Path -LiteralPath $root -PathType Container) -or (Test-Path -LiteralPath $directory)) {
        throw 'Select an existing approved root and a fresh media directory.'
    }
    if (!$PSCmdlet.ShouldProcess($directory, 'Download and verify official Ubuntu media')) { return }
    $staging = Join-Path $root ('.media-incomplete-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $staging | Out-Null
    $log = Join-Path $staging 'media.jsonl'
    try {
        Write-IsolationEvent $log 'download' 'started' @{ image=$ImageName }
        # Use TLS 1.2 in this PowerShell process; do not change the host TLS configuration.
        $previousTls = [Net.ServicePointManager]::SecurityProtocol
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            foreach ($name in $names[0..1]) {
                Invoke-WebRequest -UseBasicParsing -MaximumRedirection 0 -Uri ($base+$name) -OutFile (Join-Path $staging $name)
            }
            $sha = Assert-SignedManifest $staging
            Invoke-WebRequest -UseBasicParsing -MaximumRedirection 0 -Uri ($base+$ImageName) -OutFile (Join-Path $staging $ImageName)
        } finally {
            [Net.ServicePointManager]::SecurityProtocol = $previousTls
        }
        Assert-IsoDigest $staging $sha
        Write-IsolationEvent $log 'verify' 'verified' @{ image=$ImageName; sha256=$sha; signer=$SigningFingerprint.ToUpperInvariant() }
        [IO.Directory]::Move($staging, $directory)
    } catch {
        Write-IsolationEvent $log 'download-or-verify' 'failed' @{ category=$_.CategoryInfo.Category.ToString() }
        throw "Media was not promoted. Inspect the incomplete directory: $staging"
    }
}
[pscustomobject]@{ VerifiedIso=(Join-Path $directory $ImageName); SHA256=$sha; Signature='Verified with approved keyring' }
