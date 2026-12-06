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
    WindowsUpdateApiRebootRequired=$false; WindowsUpdateInstallBusy=$false; WindowsFeatureChangePending=$false;
    PendingFileRenameOperations=$false; FileReservations=@(); CFreeBytes=1GB}
Test-Accepted 'clear restart indicators' { Assert-WindowsRestartReady $ready }
foreach ($name in 'CbsRebootPending','WindowsUpdateRebootRequired','PendingFileRenameOperations') {
    $ready.$name = $true
    if ($name -eq 'PendingFileRenameOperations') {
        $ready.FileReservations = @(ConvertTo-WindowsFileReservations $name @('\??\C:\Apps\example.tmp',''))
    }
    Test-Refused "pending $name" $name { Assert-WindowsRestartReady $ready }
    $ready.$name = $null
    Test-Refused "unreadable $name" "Cannot verify Windows restart status: $name" { Assert-WindowsRestartReady $ready }
    $ready.$name = $false
    $ready.FileReservations = @()
}
foreach ($free in $null,0) {
    $ready.CFreeBytes = $free
    Test-Refused "missing or exhausted C: ($free)" 'C: free space' { Assert-WindowsRestartReady $ready }
}
$ready.CFreeBytes = 1GB

$registryName = 'PendingFileRenameOperations'
$source = '*1\??\C:\Apps\example.tmp'
$id = [guid]::NewGuid()
$boot = [datetime]::UtcNow.AddHours(-1)
function New-TestApproval {
    $entry = ConvertTo-WindowsFileReservations $registryName @($source,'')
    $entry | Add-Member -NotePropertyMembers @{ Application='Example app'; PlatformImpact=$false; Evidence='Deployment evidence and file identity' }
    [pscustomobject]@{ Version=1; Id=$id.ToString('D'); Action='EnableHyperV'; Feature='Microsoft-Hyper-V-All';
        ApprovedAtUtc=[datetime]::UtcNow.ToString('o'); Reservations=@($entry) }
}
function New-TestReadiness {
    param([string[]]$Pairs = @($source,''), [string]$ValueName = $registryName)
    $snapshot = $ready.PSObject.Copy()
    $snapshot.FileReservations = @(ConvertTo-WindowsFileReservations $ValueName $Pairs)
    $snapshot.PendingFileRenameOperations = $snapshot.FileReservations.Count -gt 0
    return $snapshot
}
Test-Accepted 'approval matches the raw deletion and local path' {
    $approval = New-TestApproval
    Assert-HyperVRestartApproval $approval $id $boot
    Assert-WindowsRestartReady (New-TestReadiness) $approval
}
Test-Refused 'changing reservation order invalidates approval' 'list changed after approval' {
    $otherSource = '\??\C:\Apps\other.tmp'
    $approval = New-TestApproval
    $approvedOther = ConvertTo-WindowsFileReservations $registryName @($otherSource,'')
    $approvedOther | Add-Member -NotePropertyMembers @{ Application='Example app'; PlatformImpact=$false; Evidence='File provenance' }
    $approval.Reservations += $approvedOther
    Assert-HyperVRestartApproval $approval $id $boot
    Assert-WindowsRestartReady (New-TestReadiness @($otherSource,'',$source,'')) $approval
}
foreach ($change in @(
    @{ Name='additional deletion'; Pairs=@($source,'','\??\C:\Apps\extra.tmp',''); ValueName=$registryName }
    @{ Name='different source'; Pairs=@('\??\C:\Apps\replaced.tmp',''); ValueName=$registryName }
    @{ Name='different raw prefix'; Pairs=@('\??\C:\Apps\example.tmp',''); ValueName=$registryName }
    @{ Name='different destination'; Pairs=@($source,'\??\C:\Apps\destination.tmp'); ValueName=$registryName }
    @{ Name='deleted reservation'; Pairs=@(); ValueName=$registryName }
    @{ Name='different registry value'; Pairs=@($source,''); ValueName='PendingFileRenameOperations2' }
)) {
    Test-Refused $change.Name 'list changed after approval' {
        Assert-WindowsRestartReady (New-TestReadiness $change.Pairs $change.ValueName) (New-TestApproval)
    }
}
Test-Refused 'malformed registry pairs' 'incomplete pair' { ConvertTo-WindowsFileReservations $registryName @($source) }
Test-Refused 'missing reservation snapshot' 'Cannot verify the Windows file reservation list' {
    $snapshot = New-TestReadiness
    $snapshot.FileReservations = $null
    Assert-WindowsRestartReady $snapshot (New-TestApproval)
}
foreach ($flag in 'CbsRebootPending','WindowsUpdateRebootRequired','WindowsUpdateApiRebootRequired',
    'WindowsUpdateInstallBusy','WindowsFeatureChangePending') {
    $snapshot = New-TestReadiness
    $snapshot.$flag = $true
    Test-Refused "approval cannot override $flag" $flag { Assert-WindowsRestartReady $snapshot (New-TestApproval) }
    $snapshot.$flag = $null
    Test-Refused "approval cannot override unknown $flag" "Cannot verify Windows restart status: $flag" {
        Assert-WindowsRestartReady $snapshot (New-TestApproval)
    }
}
foreach ($change in @(
    @{ Field='Action'; Value='CreateVm' }
    @{ Field='Action'; Value=@('EnableHyperV') }
    @{ Field='Feature'; Value='VirtualMachinePlatform' }
    @{ Field='Id'; Value=[guid]::NewGuid().ToString('D') }
    @{ Field='ApprovedAtUtc'; Value=$boot.AddSeconds(-1).ToString('o') }
    @{ Field='ApprovedAtUtc'; Value='bad date' }
    @{ Field='Reservations'; Value=@() }
)) {
    Test-Refused "invalid approval $($change.Field) $($change.Value)" 'Invalid Hyper-V restart approval' {
        $approval = New-TestApproval
        $approval.($change.Field) = $change.Value
        Assert-HyperVRestartApproval $approval $id $boot
    }
}
foreach ($change in @(
    @{ Field='Evidence'; Value=' ' }
    @{ Field='Application'; Value='' }
    @{ Field='PlatformImpact'; Value=$true }
    @{ Field='PlatformImpact'; Value='false' }
    @{ Field='Operation'; Value='Rename' }
    @{ Field='Operation'; Value=@('Delete') }
    @{ Field='Destination'; Value='\??\C:\Apps\other.tmp' }
)) {
    Test-Refused "invalid reservation $($change.Field) $($change.Value)" 'investigated application deletion' {
        $approval = New-TestApproval
        $approval.Reservations[0].($change.Field) = $change.Value
        Assert-HyperVRestartApproval $approval $id $boot
    }
}
Test-Refused 'approval has missing evidence field' 'Evidence' {
    $approval = New-TestApproval
    $approval.Reservations[0].PSObject.Properties.Remove('Evidence')
    Assert-HyperVRestartApproval $approval $id $boot
}
Test-Refused 'unsupported reservation source is not approvable' 'path could not be verified' {
    $approval = New-TestApproval
    $approval.Reservations[0].Source = '\Device\HarddiskVolume3\Apps\example.tmp'
    Assert-HyperVRestartApproval $approval $id $boot
}
Test-Refused 'Windows servicing paths are excluded' 'platform file reservation' {
    $approval = New-TestApproval
    $approval.Reservations[0].Path = "$env:SystemRoot\WinSxS\example.tmp"
    $approval.Reservations[0].Source = '\??\' + $approval.Reservations[0].Path
    Assert-HyperVRestartApproval $approval $id $boot
}
Test-Accepted 'a pending related feature is detected' {
    function Get-WindowsOptionalFeature {
        [CmdletBinding()] param([switch]$Online)
        [pscustomobject]@{ FeatureName='Microsoft-Hyper-V-All'; State='Disabled' }
        [pscustomobject]@{ FeatureName='VirtualMachinePlatform'; State='EnablePending' }
    }
    if (!(Get-HyperVFeatureReadiness).Pending) { throw 'The related feature did not block activation.' }
}
Test-Refused 'an unknown related feature state is rejected' 'Cannot identify a related Windows feature state' {
    function Get-WindowsOptionalFeature {
        [CmdletBinding()] param([switch]$Online)
        [pscustomobject]@{ FeatureName='Microsoft-Hyper-V-All'; State='Disabled' }
        [pscustomobject]@{ FeatureName='Microsoft-Hyper-V-Services'; State='Unknown' }
    }
    Get-HyperVFeatureReadiness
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
$approvalFolder = Join-Path $fixture 'restart-approvals'
$approvalFile = Join-Path $approvalFolder "$id.json"
$usedApprovalFile = Join-Path $approvalFolder "$id.used.json"
try {
    foreach ($directory in $fixture,$acquisition,$storage,$child,$approvalFolder) {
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
    Test-Refused 'the script rejects an approval ID on another action' 'requires a nonempty ID and the EnableHyperV action' {
        & (Join-Path $operations 'Prepare-HyperV.ps1') -Action CreateVm -RestartApprovalId $id
    }
    $approvalJson = ConvertTo-Json -InputObject (New-TestApproval) -Depth 4
    [IO.File]::WriteAllText($approvalFile, $approvalJson)
    Test-Refused 'approval fixture in a user-controlled area is rejected' 'untrusted owner or unverifiable permissions' {
        Read-HyperVRestartApproval $fixture $id
    }
    Test-Refused 'an approval document must contain one JSON object' 'Invalid restart approval document' {
        function Assert-ProtectedIsolationPath { param([string]$Path, [switch]$Confidential) }
        function Get-CimInstance {
            [CmdletBinding()] param([string]$ClassName)
            [pscustomobject]@{ LastBootUpTime=$boot }
        }
        try {
            [IO.File]::WriteAllText($approvalFile, "[$approvalJson]")
            Read-HyperVRestartApproval $fixture $id
        } finally { [IO.File]::WriteAllText($approvalFile,$approvalJson) }
    }
    Test-Accepted 'approval is read without spending it and can be consumed only once' {
        # The ACL refusal above uses real permissions. Only this fixture bypasses them to exercise an atomic move.
        function Assert-ProtectedIsolationPath { param([string]$Path, [switch]$Confidential) }
        function Get-CimInstance {
            [CmdletBinding()] param([string]$ClassName)
            [pscustomobject]@{ LastBootUpTime=$boot }
        }
        $approval = Read-HyperVRestartApproval $fixture $id
        if ($approval.Id -cne $id.ToString('D') -or ![IO.File]::Exists($approvalFile) -or [IO.File]::Exists($usedApprovalFile)) {
            throw 'Reading the approval changed its state.'
        }
        $approval = Read-HyperVRestartApproval $fixture $id -Consume
        if ($approval.Id -cne $id.ToString('D') -or [IO.File]::Exists($approvalFile) -or
            [IO.File]::ReadAllText($usedApprovalFile) -cne $approvalJson) {
            throw 'Consuming the approval did not preserve the approval record.'
        }
        [IO.File]::WriteAllText($approvalFile, $approvalJson)
        $refusal = $null
        try { Read-HyperVRestartApproval $fixture $id -Consume } catch { $refusal = $_.Exception.Message }
        if ($refusal -notlike '*approval has already been used*') { throw "Wrong replay result: $refusal" }
    }
    Test-Accepted 'Inspect reports the four readiness fields' {
        $inspect = & (Join-Path $operations 'Prepare-HyperV.ps1') -Action Inspect
        foreach ($field in 'CbsRebootPending','WindowsUpdateRebootRequired','PendingFileRenameOperations','CFreeBytes') {
            if ($null -eq $inspect.PSObject.Properties[$field]) { throw "Missing Inspect field: $field" }
        }
        $inspect | Select-Object CbsRebootPending, WindowsUpdateRebootRequired, PendingFileRenameOperations, CFreeBytes |
            ConvertTo-Json -Compress
    }
    Test-Accepted 'Inspect reports new readiness fields and ordered reservations' {
        $result = & (Join-Path $operations 'Prepare-HyperV.ps1') -Action Inspect
        foreach ($field in 'WindowsUpdateApiRebootRequired','WindowsUpdateInstallBusy','WindowsFeatureChangePending',
            'HyperVFeatureState','FileReservations') {
            if ($null -eq $result.PSObject.Properties[$field]) { throw "Missing Inspect field: $field" }
        }
        if ($result.PendingFileRenameOperations -is [bool] -and $result.FileReservations -isnot [array]) {
            throw 'A known file reservation status must include the ordered list.'
        }
    }
} finally {
    foreach ($file in $tampered,$copied,$approvalFile,$usedApprovalFile) { [IO.File]::Delete($file) }
    foreach ($directory in $link,$child,$storage,$acquisition,$approvalFolder,$fixture) {
        if ([IO.Directory]::Exists($directory)) { [IO.Directory]::Delete($directory, $false) }
    }
}
Write-Output "$script:passed preflight checks passed."
