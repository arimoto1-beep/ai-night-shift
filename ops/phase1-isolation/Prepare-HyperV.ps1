# Windows PowerShell 5.1. Inspect and un-applied actions are read-only.
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('Inspect','EnableHyperV','CreateVm','AttachWorkDisk','VerifyVm')][string]$Action = 'Inspect',
    [ValidatePattern('\Aans-p1-[a-z0-9][a-z0-9-]{0,26}\z')][string]$Name = 'ans-p1-claude',
    [string]$StorageParent,
    [string]$IsoAssetRoot,
    [string]$VerifiedIso,
    [ValidatePattern('\A[0-9a-fA-F]{64}\z')][string]$VerifiedIsoSha256,
    [ValidateRange(24,128)][int]$SystemGiB = 32,
    [ValidateRange(4,32)][int]$WorkGiB = 8,
    [guid]$RestartApprovalId,
    [switch]$Apply
)
$ErrorActionPreference = 'Stop'
$hasApproval = $PSBoundParameters.ContainsKey('RestartApprovalId')
if ($hasApproval -and ($Action -ne 'EnableHyperV' -or $RestartApprovalId -eq [guid]::Empty)) {
    throw 'RestartApprovalId requires a nonempty ID and the EnableHyperV action.'
}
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
    if ((Get-FileHash -InputStream $commonFile -Algorithm SHA256).Hash -cne '8B37AF5BDD69EC7284041926D5B9D3256A433CBCD953053FABC8CCA5997645F4') {
        throw 'Common.ps1 does not match the reviewed bytes.'
    }
    . $commonPath
} finally { $commonFile.Dispose() }
$feature = 'Microsoft-Hyper-V-All'
$switchName = $Name + '-private'
if ($admin) {
    Assert-ProtectedIsolationPath $PSScriptRoot -Confidential
    Assert-ProtectedIsolationPath $PSCommandPath -Confidential
    Assert-ProtectedIsolationPath $commonPath -Confidential
}
$cmdlets = @('Get-VM','Get-VMSwitch','New-VM','New-VHD','New-VMSwitch','Set-VMFirmware')
$available = @($cmdlets | Where-Object { Get-Command $_ -ErrorAction SilentlyContinue })

if ($Action -eq 'Inspect') {
    $restart = Get-WindowsRestartReadiness -IncludeFeatureState:$admin
    $version = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    $featureStatus = 'Unknown'
    try {
        $featureStatus = (Get-CimInstance Win32_OptionalFeature -Filter "Name='$feature'").InstallState
    } catch { }
    $vmCount = $switchCount = 'Unavailable'
    if ($available -contains 'Get-VM' -and $available -contains 'Get-VMSwitch') {
        try { $vmCount = @(Get-VM).Count; $switchCount = @(Get-VMSwitch).Count } catch { }
    }
    [pscustomobject]@{ Edition=$version.EditionID; Build=$version.CurrentBuildNumber; PowerShell=$PSVersionTable.PSVersion.ToString();
        Elevated=$admin; HyperVInstallState=$featureStatus; AvailableCmdlets=$available; VMCount=$vmCount; SwitchCount=$switchCount;
        CbsRebootPending=$restart.CbsRebootPending; WindowsUpdateRebootRequired=$restart.WindowsUpdateRebootRequired;
        WindowsUpdateApiRebootRequired=$restart.WindowsUpdateApiRebootRequired; WindowsUpdateInstallBusy=$restart.WindowsUpdateInstallBusy;
        WindowsFeatureChangePending=$restart.WindowsFeatureChangePending; HyperVFeatureState=$restart.HyperVFeatureState;
        PendingFileRenameOperations=$restart.PendingFileRenameOperations; FileReservations=$restart.FileReservations;
        CFreeBytes=$restart.CFreeBytes }
    return
}

if (!$StorageParent -or !$IsoAssetRoot) { throw 'Supply separate approved StorageParent and IsoAssetRoot directories.' }
$parent = Get-IsolationPath $StorageParent
$acquisition = Get-IsolationPath $IsoAssetRoot
$directory = Get-IsolationPath (Join-Path $parent $Name)
$receiptPath = Join-Path $directory 'vm-receipt.json'
$systemDisk = Join-Path $directory 'system.vhdx'
$workDisk = Join-Path $directory 'work.vhdx'
$steps = @{
    EnableHyperV = 'Enable Microsoft-Hyper-V-All with NoRestart. Restart remains a separate admin step.'
    CreateVm = 'Create fresh private switch, Generation 2 VM, system disk and ISO attachment; leave VM off.'
    AttachWorkDisk = 'After guest OS installation and shutdown, attach only the registered work disk and set system disk first.'
    VerifyVm = 'Read settings, checkpoints, switch membership and disk paths for the registered VM.'
}
[pscustomobject]@{ Action=$Action; Changes=$steps[$Action]; VM=$Name; PrivateSwitch=$switchName; Root=$directory;
    IsoAcquisitionRoot=$acquisition; ProtectedMediaRoot=(Join-Path $parent 'media');
    RestartApprovalId=$RestartApprovalId;
    SystemDiskGiB=$SystemGiB; WorkDiskGiB=$WorkGiB; Elevated=$admin; ApplyRequested=[bool]$Apply;
    HyperVCmdletsAvailable=($available.Count -eq $cmdlets.Count); AssetPathExists=(Test-Path -LiteralPath $directory) }
if ($Action -ne 'VerifyVm' -and !$Apply) { return }

if ($Action -ne 'VerifyVm' -and (!$PSCmdlet.ShouldProcess($directory,$steps[$Action]))) { return }
if ($Action -ne 'VerifyVm' -and !$admin) { throw 'This action requires an elevated Windows PowerShell session.' }
Assert-IsolationStoragePair $acquisition $parent
Assert-ProtectedIsolationPath $parent -Confidential
$drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($parent))
if ($Action -eq 'EnableHyperV') {
    $approval = $null
    if ($hasApproval) { $approval = Read-HyperVRestartApproval $PSScriptRoot $RestartApprovalId }
    $readiness = Get-WindowsRestartReadiness -IncludeFeatureState
    Assert-WindowsRestartReady $readiness $approval
    $log = Join-Path $parent ('hyperv-' + [guid]::NewGuid().ToString('N') + '.jsonl')
    Write-IsolationEvent $log 'hyperv' 'started' @{ feature=$feature; noRestart=$true; restart_approval_id=$RestartApprovalId }
    try {
        if ($readiness.HyperVFeatureState -eq 'Enabled') {
            Write-IsolationEvent $log 'hyperv' 'already-enabled'
            return
        }
        if ($hasApproval) { $approval = Read-HyperVRestartApproval $PSScriptRoot $RestartApprovalId -Consume }
        $readiness = Get-WindowsRestartReadiness -IncludeFeatureState
        Assert-WindowsRestartReady $readiness $approval
        if ($readiness.HyperVFeatureState -eq 'Enabled') {
            Write-IsolationEvent $log 'hyperv' 'already-enabled'
            return
        }
        $outcome = Enable-WindowsOptionalFeature -Online -FeatureName $feature -All -NoRestart
        Write-IsolationEvent $log 'hyperv' 'completed' @{ restartNeeded=[bool]$outcome.RestartNeeded }
        $outcome
    } catch { Write-IsolationEvent $log 'hyperv' 'failed' @{ category=$_.CategoryInfo.Category.ToString() }; throw }
    return
}

if ($available.Count -ne $cmdlets.Count -or (Get-Service vmms).Status -ne 'Running') {
    throw 'Hyper-V management is unavailable. Use Inspect after the approved restart.'
}

function Read-LabReceipt {
    Assert-ProtectedIsolationPath $receiptPath -Confidential
    $record = Get-Content -LiteralPath $receiptPath -Raw | ConvertFrom-Json
    if ($record.version -ne 1 -or $record.name -cne $Name -or $record.switch_name -cne $switchName -or
        $record.system_disk -ine $systemDisk -or $record.work_disk -ine $workDisk -or
        $record.work_gib -notin 4..32) { throw 'The receipt does not match this workspace.' }
    return $record
}

function Get-RegisteredLab {
    param($Record)
    $vm = Get-VM -Id ([guid]$Record.vm_id)
    $switch = Get-VMSwitch -Id ([guid]$Record.switch_id)
    $nics = @(Get-VMNetworkAdapter -VM $vm)
    if ($vm.Name -ine $Name -or $vm.Generation -ne 2 -or $switch.Name -ine $switchName -or $switch.SwitchType -ne 'Private' -or
        $nics.Count -ne 1 -or $nics[0].SwitchId -ne $switch.Id) { throw 'The registered VM or private switch has drifted.' }
    $peers = @(Get-VM | ForEach-Object { Get-VMNetworkAdapter -VM $_ } | Where-Object SwitchId -EQ $switch.Id)
    if ($peers.Count -ne 1) { throw 'The private switch has unexpected VM adapters.' }
    return $vm
}

function Get-GuestCopyService {
    param($VM)
    $matchesById = @(Get-VMIntegrationService -VM $VM | Where-Object {
        [string]$_.Id -match '6c09bb55-d683-4da0-8931-c9bf705f6480\z'
    })
    if ($matchesById.Count -ne 1) { throw 'Could not uniquely identify the Guest Service Interface.' }
    return $matchesById[0]
}

if ($Action -eq 'CreateVm') {
    if ($drive.AvailableFreeSpace -lt ($SystemGiB + $WorkGiB + 5) * 1GB) { throw 'Insufficient storage for the maximum disk allocation.' }
    if (!$VerifiedIso -or !$VerifiedIsoSha256) { throw 'Provide the protected ISO copy and the SHA-256 from its signed-manifest verification.' }
    $iso = Get-ExistingIsolationPath $VerifiedIso
    if (!(Test-PathBelow $iso (Join-Path $parent 'media'))) { throw 'The ISO must be imported into the protected VM media directory.' }
    Assert-ProtectedIsolationPath $iso
    if ((Split-Path $iso -Leaf) -notmatch '\Aubuntu-24\.04(?:\.[0-9]{1,2})?-live-server-amd64\.iso\z' -or
        (Get-FileHash -LiteralPath $iso -Algorithm SHA256).Hash -ne $VerifiedIsoSha256) { throw 'The ISO name or verified SHA-256 does not match.' }
    Assert-NewLabAssets $Name $switchName $directory @(Get-VM) @(Get-VMSwitch)
    New-Item -Path $directory -ItemType Directory | Out-Null
    Assert-ProtectedIsolationPath $directory -Confidential
    $log = Join-Path $directory 'build.jsonl'
    try {
        Write-IsolationEvent $log 'create' 'started' @{ name=$Name; switch=$switchName; iso_sha256=$VerifiedIsoSha256 }
        $switch = New-VMSwitch -Name $switchName -SwitchType Private
        Write-IsolationEvent $log 'private-switch' 'created' @{ id=$switch.Id.ToString() }
        $vm = New-VM -Name $Name -Generation 2 -Path $directory -MemoryStartupBytes 4GB -NoVHD -SwitchName $switch.Name
        Write-IsolationEvent $log 'vm' 'created' @{ id=$vm.Id.ToString() }
        Set-VM -VM $vm -ProcessorCount 2 -StaticMemory -AutomaticCheckpointsEnabled $false -CheckpointType Disabled `
            -AutomaticStartAction Nothing -AutomaticStopAction ShutDown
        # Disable the guest file-copy service for this VM only. No host-wide Enhanced Session change.
        $guestCopy = Get-GuestCopyService $vm
        if ($guestCopy.Enabled) { $guestCopy | Disable-VMIntegrationService }
        if ((Get-GuestCopyService $vm).Enabled) { throw 'Guest file copy was not disabled.' }
        New-VHD -Path $systemDisk -SizeBytes ($SystemGiB * 1GB) -Dynamic | Out-Null
        Write-IsolationEvent $log 'system-disk' 'created' @{ name='system.vhdx' }
        Add-VMHardDiskDrive -VM $vm -Path $systemDisk
        $dvd = Add-VMDvdDrive -VM $vm -Path $iso -Passthru
        Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate MicrosoftUEFICertificateAuthority -FirstBootDevice $dvd
        $record = @{ version=1; name=$Name; vm_id=$vm.Id.ToString(); switch_name=$switchName; switch_id=$switch.Id.ToString();
            system_disk=$systemDisk; work_disk=$workDisk; work_gib=$WorkGiB; iso_sha256=$VerifiedIsoSha256.ToUpperInvariant() }
        [IO.File]::WriteAllText($receiptPath,(ConvertTo-Json $record),[Text.UTF8Encoding]::new($false))
        Write-IsolationEvent $log 'create' 'completed' @{ vm_id=$vm.Id.ToString() }
        [pscustomobject]$record
    } catch { Write-IsolationEvent $log 'create' 'failed' @{ category=$_.CategoryInfo.Category.ToString() }; throw }
    return
}

Assert-ProtectedIsolationPath $directory -Confidential
$receipt = Read-LabReceipt
$vm = Get-RegisteredLab $receipt
$null = Get-IsolationPath $systemDisk
$null = Get-IsolationPath $workDisk
$disks = @(Get-VMHardDiskDrive -VM $vm)
$checkpointCount = @(Get-VMSnapshot -VM $vm).Count
$guestCopyEnabled = (Get-GuestCopyService $vm).Enabled
$unsafe = $guestCopyEnabled -or $vm.AutomaticCheckpointsEnabled -or $vm.CheckpointType -ne 'Disabled' -or
    $vm.AutomaticStartAction -ne 'Nothing' -or $vm.AutomaticStopAction -ne 'ShutDown' -or
    $vm.State -eq 'Saved' -or $checkpointCount -ne 0 -or $disks.Count -notin 1,2 -or
    @($disks | Where-Object { $_.Path -ieq $systemDisk }).Count -ne 1 -or
    @($disks | Where-Object { $_.Path -notin $systemDisk,$workDisk }).Count -ne 0
if ($Action -eq 'VerifyVm') {
    $firmware = Get-VMFirmware -VM $vm
    [pscustomobject]@{ VMId=$vm.Id; State=$vm.State.ToString(); Checkpoints=$checkpointCount; DiskCount=$disks.Count;
        SecureBoot=$firmware.SecureBoot.ToString(); GuestCopyEnabled=$guestCopyEnabled; PrivateSwitch=$switchName;
        ExpectedSettings=(!$unsafe -and $firmware.SecureBoot -eq 'On') }
    if ($unsafe -or $firmware.SecureBoot -ne 'On') { throw 'The registered VM does not match the expected setup.' }
    return
}

if ($unsafe -or $vm.State -ne 'Off' -or $disks.Count -ne 1 -or (Test-Path -LiteralPath $workDisk)) {
    throw 'Work disk changes require the registered VM Off with only its original system disk and no work-disk collision.'
}
if ($drive.AvailableFreeSpace -lt ([int]$receipt.work_gib + 5) * 1GB) { throw 'Insufficient storage for the work disk.' }
$log = Join-Path $directory 'build.jsonl'
try {
    Write-IsolationEvent $log 'attach-work-disk' 'started' @{ vm_id=$vm.Id.ToString() }
    New-VHD -Path $workDisk -SizeBytes ([int]$receipt.work_gib * 1GB) -Dynamic | Out-Null
    Write-IsolationEvent $log 'work-disk' 'created' @{ name='work.vhdx' }
    Add-VMHardDiskDrive -VM $vm -Path $workDisk
    Set-VMFirmware -VM $vm -FirstBootDevice $disks[0]
    Write-IsolationEvent $log 'attach-work-disk' 'completed'
} catch { Write-IsolationEvent $log 'attach-work-disk' 'failed' @{ category=$_.CategoryInfo.Category.ToString() }; throw }
