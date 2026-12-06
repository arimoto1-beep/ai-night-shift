# Windows PowerShell 5.1. Read-only host checks and disposable, non-elevated fixtures.
$ErrorActionPreference = 'Stop'
$operations = Split-Path -Parent $PSScriptRoot
. (Join-Path $operations 'Common.ps1')
$script:passed = 0

function Test-Accepted {
    param([string]$Name, [scriptblock]$Body)
    & $Body
    $script:passed++
    Write-Output "PASS: $Name"
}

function Test-Refused {
    param([string]$Name, [string]$Expected, [scriptblock]$Body)
    $actual = $null
    try { & $Body | Out-Null } catch { $actual = $_.Exception.Message }
    if ($actual -notlike "*$Expected*") { throw "Wrong refusal for ${Name}: $actual" }
    $script:passed++
    Write-Output "PASS: $Name"
}

$ready = [pscustomobject]@{CbsRebootPending=$false; WindowsUpdateRebootRequired=$false;
    PendingFileRenameOperations=$false; CFreeBytes=1GB}
Test-Accepted 'clear restart indicators' { Assert-WindowsRestartReady $ready }
foreach ($name in 'CbsRebootPending','WindowsUpdateRebootRequired','PendingFileRenameOperations') {
    $ready.$name = $true
    Test-Refused "pending $name" "Windows restart is pending: $name" { Assert-WindowsRestartReady $ready }
    $ready.$name = $null
    Test-Refused "unreadable $name" "Cannot verify Windows restart status: $name" { Assert-WindowsRestartReady $ready }
    $ready.$name = $false
}
foreach ($free in $null,0) {
    $ready.CFreeBytes = $free
    Test-Refused "missing or exhausted C: ($free)" 'C: free space' { Assert-WindowsRestartReady $ready }
}

function New-Descriptor {
    param([string]$Rules, [string]$Owner = 'BA')
    return [Security.AccessControl.RawSecurityDescriptor]::new("O:${Owner}G:BAD:P$Rules")
}

Test-Accepted 'admin and SYSTEM write access with ordinary read access' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;;FA;;;SY)(A;;FR;;;BU)')
}
Test-Refused 'ordinary read access to confidential assets' 'unapproved principal' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;;FR;;;BU)') -Confidential
}
Test-Refused 'ordinary user owns protected path' 'untrusted owner' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)' 'BU')
}
Test-Refused 'an otherwise unknown group can write' 'unapproved principal' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;;0x2;;;S-1-5-21-1-2-3-1001)')
}
Test-Refused 'an inherited allow grants write access' 'unapproved principal' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;ID;0x2;;;BU)')
}
Test-Refused 'an inherit-only rule can make new protected children writable' 'unapproved principal' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;OICIIO;FA;;;BU)')
}
Test-Refused 'ancestor allows deleting protected children' 'unapproved principal' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;;0x40;;;BU)') -Ancestor
}
Test-Accepted 'ancestor permits creating siblings without granting path mutation' {
    Assert-ProtectedAcl (New-Descriptor '(A;;FA;;;BA)(A;;0x4;;;BU)') -Ancestor
}
Test-Refused 'an ACL owner without a DACL' 'untrusted owner or unverifiable permissions' {
    Assert-ProtectedAcl ([Security.AccessControl.RawSecurityDescriptor]::new('O:BAG:BA'))
}

$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$fixture = Join-Path $temp ('ans-preflight-test-' + [guid]::NewGuid().ToString('N'))
if ((Split-Path -Parent $fixture).TrimEnd('\') -ine $temp.TrimEnd('\')) {
    throw 'Unexpected fixture location.'
}
$acquisition = Join-Path $fixture 'iso'
$storage = Join-Path $fixture 'vm'
$child = Join-Path $storage 'iso'
$link = Join-Path $fixture 'link'
$tampered = Join-Path $fixture 'Common.ps1'
$copied = Join-Path $fixture 'Prepare-HyperV.ps1'
try {
    foreach ($directory in $fixture,$acquisition,$storage,$child) {
        New-Item -Path $directory -ItemType Directory | Out-Null
    }
    Test-Accepted 'separate local acquisition and storage roots' { Assert-IsolationStoragePair $acquisition $storage }
    Test-Refused 'same acquisition and storage root' 'must be separate' {
        Assert-IsolationStoragePair $storage $storage
    }
    Test-Refused 'acquisition nested inside VM storage' 'must be separate' {
        Assert-IsolationStoragePair $child $storage
    }
    Test-Refused 'VM storage nested inside acquisition' 'must be separate' {
        Assert-IsolationStoragePair $storage $child
    }
    Test-Refused 'unverifiable path' 'missing, aliased' {
        Assert-IsolationStoragePair $acquisition (Join-Path $fixture 'missing')
    }
    New-Item -Path $link -ItemType Junction -Target $storage | Out-Null
    Test-Refused 'junction in acquisition path' 'Reparse points' {
        Assert-IsolationStoragePair (Join-Path $link 'iso') $storage
    }
    Copy-Item -LiteralPath (Join-Path $operations 'Prepare-HyperV.ps1') -Destination $copied
    [IO.File]::WriteAllText($tampered, 'throw "Tampered dependency executed"')
    Test-Refused 'changed dependency rejected before it is run' 'Common.ps1 does not match' {
        & $copied -Action Inspect
    }
    Test-Accepted 'Inspect reports the four readiness fields' {
        $inspect = & (Join-Path $operations 'Prepare-HyperV.ps1') -Action Inspect
        foreach ($field in 'CbsRebootPending','WindowsUpdateRebootRequired','PendingFileRenameOperations','CFreeBytes') {
            if ($null -eq $inspect.PSObject.Properties[$field]) { throw "Missing Inspect field: $field" }
        }
        $inspect | Select-Object CbsRebootPending, WindowsUpdateRebootRequired, PendingFileRenameOperations, CFreeBytes |
            ConvertTo-Json -Compress
    }
} finally {
    foreach ($file in $tampered,$copied) { [IO.File]::Delete($file) }
    foreach ($directory in $link,$child,$storage,$acquisition,$fixture) {
        if ([IO.Directory]::Exists($directory)) { [IO.Directory]::Delete($directory, $false) }
    }
}
Write-Output "$script:passed preflight checks passed."
