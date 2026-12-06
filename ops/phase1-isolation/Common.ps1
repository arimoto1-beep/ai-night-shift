Set-StrictMode -Version Latest

function Get-IsolationPath {
    param([Parameter(Mandatory)][string]$Path)
    if ($Path -notmatch '\A[A-Za-z]:\\[^\\/]' -or $Path.Contains('/')) {
        throw 'Use an absolute path on a local drive with Windows separators.'
    }
    if ($Path.Substring(3) -match '[:<>"|?*\[\]\x00-\x1f]|(^|[\\/])\.{1,2}([\\/]|$)|[. ]([\\/]|$)') {
        throw 'The path contains an ambiguous Windows component.'
    }
    $full = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    $cursor = $full
    while ($cursor) {
        $entry = $null
        try { $entry = Get-Item -LiteralPath $cursor -Force -ErrorAction Stop }
        catch [System.Management.Automation.ItemNotFoundException] { }
        if ($entry -and ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'Reparse points are not allowed in isolation asset paths.'
        }
        if (Test-Path -LiteralPath (Join-Path $cursor '.git')) { throw 'Choose a location outside Git worktrees.' }
        $cursor = Split-Path -LiteralPath $cursor
    }
    return $full
}

function Test-PathBelow {
    param([string]$Path, [string]$Root)
    return $Path.StartsWith($Root.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)
}

function Get-LocalVolumeTarget {
    param([string]$Root)
    if (!('AiNightShift.StorageVolume' -as [type])) {
        Add-Type -Name StorageVolume -Namespace AiNightShift -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode)]
public static extern uint QueryDosDevice(string name, System.Text.StringBuilder target, int size);
'@
    }
    $buffer = [Text.StringBuilder]::new(4096)
    $length = [AiNightShift.StorageVolume]::QueryDosDevice($Root.TrimEnd('\'), $buffer, $buffer.Capacity)
    $target = $buffer.ToString().Split([char]0)[0]
    if (!$length -or $target -notmatch '\A\\Device\\HarddiskVolume[0-9]+\z') {
        throw 'The path uses a drive alias or the local volume mapping could not be verified.'
    }
    return $target
}

function Get-ExistingIsolationPath {
    param([string]$Path)
    $full = Get-IsolationPath $Path
    $root = [IO.Path]::GetPathRoot($full)
    $drive = [IO.DriveInfo]::new($root)
    if ($drive.DriveType -ne [IO.DriveType]::Fixed -or $drive.DriveFormat -ne 'NTFS') {
        throw 'Isolation paths require a fixed local NTFS volume.'
    }
    $null = Get-LocalVolumeTarget $root
    # Directory enumeration returns the long name even when a filter matched an 8.3 alias.
    $parent = $root
    foreach ($name in ($full.Substring($root.Length) -split '\\')) {
        $entries = @(Get-ChildItem -LiteralPath $parent -Filter $name -Force -ErrorAction Stop |
            Where-Object { $_.Name -ieq $name })
        if ($entries.Count -ne 1 -or ($entries[0].Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The isolation path is missing, aliased, or uses a reparse point.'
        }
        $parent = $entries[0].FullName
    }
    return $parent
}

function Assert-IsolationStoragePair {
    param([string]$AcquisitionRoot, [string]$StorageRoot)
    $acquisition = Get-ExistingIsolationPath $AcquisitionRoot
    $storage = Get-ExistingIsolationPath $StorageRoot
    $acquisitionVolume = Get-LocalVolumeTarget ([IO.Path]::GetPathRoot($acquisition))
    $storageVolume = Get-LocalVolumeTarget ([IO.Path]::GetPathRoot($storage))
    $acquisitionLocation = $acquisitionVolume + $acquisition.Substring(2)
    $storageLocation = $storageVolume + $storage.Substring(2)
    if ($acquisitionLocation -ieq $storageLocation -or (Test-PathBelow $acquisitionLocation $storageLocation) -or
        (Test-PathBelow $storageLocation $acquisitionLocation)) {
        throw 'ISO acquisition and VM storage must be separate and must not contain one another.'
    }
    if (!(Test-Path -LiteralPath $acquisition -PathType Container) -or
        !(Test-Path -LiteralPath $storage -PathType Container)) {
        throw 'Both storage roots must be existing directories.'
    }
}

function Assert-ProtectedAcl {
    param([System.Security.AccessControl.RawSecurityDescriptor]$Descriptor, [switch]$Ancestor, [switch]$Confidential)
    # SYSTEM, built-in Administrators, and the Windows TrustedInstaller service.
    $trusted = @('S-1-5-18','S-1-5-32-544','S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464')
    if (!$Descriptor.Owner -or $Descriptor.Owner.Value -notin $trusted -or
        $null -eq $Descriptor.DiscretionaryAcl) {
        throw 'The protected path has an untrusted owner or unverifiable permissions.'
    }
    $mask = [int][Security.AccessControl.FileSystemRights]'DeleteSubdirectoriesAndFiles, Delete, ChangePermissions, TakeOwnership, WriteAttributes, WriteExtendedAttributes'
    if (!$Ancestor) { $mask = $mask -bor [int][Security.AccessControl.FileSystemRights]'WriteData, AppendData' }
    # Generic-write and generic-all may be present in a raw ACL.
    $mask = $mask -bor 0x50000000
    if ($Confidential -and !$Ancestor) {
        $mask = $mask -bor [int][Security.AccessControl.FileSystemRights]::ReadData -bor [int]::MinValue
    }
    foreach ($ace in $Descriptor.DiscretionaryAcl) {
        if ($ace -isnot [Security.AccessControl.CommonAce] -or $ace.IsCallback -or
            $ace.AceQualifier -notin @('AccessAllowed','AccessDenied')) {
            throw 'Unsupported access rule on a protected path.'
        }
        if ($Ancestor -and ([int]$ace.AceFlags -band [int][Security.AccessControl.AceFlags]::InheritOnly)) { continue }
        # A deny or a group membership is never used to justify an unapproved allow.
        if ($ace.AceQualifier -eq 'AccessAllowed' -and $ace.SecurityIdentifier.Value -notin $trusted -and
            ($ace.AccessMask -band $mask)) {
            throw 'An unapproved principal can access the protected path in a disallowed way.'
        }
    }
}

function Assert-ProtectedIsolationPath {
    param([string]$Path, [switch]$Confidential)
    $cursor = Get-ExistingIsolationPath $Path
    $ancestor = $false
    while ($cursor) {
        $acl = Get-Acl -LiteralPath $cursor -ErrorAction Stop
        if (!$acl.AreAccessRulesCanonical) { throw 'Cannot verify a non-canonical access list.' }
        $descriptor = [Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(), 0)
        Assert-ProtectedAcl $descriptor -Ancestor:$ancestor -Confidential:$Confidential
        $ancestor = $true
        $cursor = Split-Path -LiteralPath $cursor
    }
}

function ConvertTo-WindowsFileReservations {
    param([string]$RegistryValue, [string[]]$Values)
    if ($Values.Count % 2) { throw 'The Windows file reservation list has an incomplete pair.' }
    for ($i = 0; $i -lt $Values.Count; $i += 2) {
        $source = $Values[$i]
        $destination = $Values[$i + 1]
        if ([string]::IsNullOrWhiteSpace($source)) { throw 'The Windows file reservation has no source.' }
        # Preserve the raw pair and its position. Only recognized local paths are eligible for approval.
        $path = $source -creplace '^(?:\*1)?\\\?\?\\', ''
        if ($path -notmatch '\A[A-Za-z]:\\[^\\]+(?:\\[^\\]+)*\z' -or
            $path.Substring(3) -match '[:<>"|?*/\x00-\x1f]|[. ](?:\\|$)') { $path = $null }
        [pscustomobject]@{ RegistryValue=$RegistryValue; Source=$source; Destination=$destination; Path=$path;
            Operation=$(if ($destination -ceq '') { 'Delete' } else { 'Rename' }) }
    }
}

function Get-WindowsFileReservations {
    param([Microsoft.Win32.RegistryKey]$Machine)
    $session = $Machine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager', $false)
    if (!$session) { throw 'Cannot read the Windows Session Manager key.' }
    try {
        $names = $session.GetValueNames()
        foreach ($name in 'PendingFileRenameOperations','PendingFileRenameOperations2') {
            if ($name -notin $names) { continue }
            if ($session.GetValueKind($name) -ne [Microsoft.Win32.RegistryValueKind]::MultiString) {
                throw 'Unexpected registry type for the Windows file reservation list.'
            }
            $values = $session.GetValue($name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            if ($values -isnot [string[]]) { throw 'Cannot read the Windows file reservation list.' }
            ConvertTo-WindowsFileReservations $name $values
        }
    } finally { $session.Dispose() }
}

function Get-HyperVFeatureReadiness {
    $features = @(Get-WindowsOptionalFeature -Online -ErrorAction Stop | Where-Object {
        $_.FeatureName -like 'Microsoft-Hyper-V*' -or $_.FeatureName -in
            'VirtualMachinePlatform','HypervisorPlatform','Microsoft-Windows-Subsystem-Linux','Containers','Containers-DisposableClientVM'
    })
    $target = @($features | Where-Object FeatureName -EQ 'Microsoft-Hyper-V-All')
    if ($target.Count -ne 1) { throw 'Cannot identify the Hyper-V feature state.' }
    $pending = $false
    foreach ($feature in $features) {
        if ([string]$feature.State -in 'EnablePending','DisablePending','InstallPending','UninstallPending') {
            $pending = $true
        } elseif ([string]$feature.State -notin 'Enabled','Disabled','DisabledWithPayloadRemoved','Removed') {
            throw 'Cannot identify a related Windows feature state.'
        }
    }
    [pscustomobject]@{ TargetState=[string]$target[0].State; Pending=$pending }
}

function Get-WindowsRestartReadiness {
    param([switch]$IncludeFeatureState)
    $result = [ordered]@{ CbsRebootPending=$null; WindowsUpdateRebootRequired=$null; WindowsUpdateApiRebootRequired=$null;
        WindowsUpdateInstallBusy=$null; WindowsFeatureChangePending=$null; HyperVFeatureState=$null;
        PendingFileRenameOperations=$null; FileReservations=$null; CFreeBytes=$null }
    $keys = @{
        CbsRebootPending='SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
        WindowsUpdateRebootRequired='SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
    }
    if ($IncludeFeatureState) {
        try {
            $feature = Get-HyperVFeatureReadiness
            $result.WindowsFeatureChangePending = $feature.Pending
            $result.HyperVFeatureState = $feature.TargetState
        } catch { }
    }
    try { $result.WindowsUpdateApiRebootRequired = (New-Object -ComObject Microsoft.Update.SystemInfo -ErrorAction Stop).RebootRequired } catch { }
    try {
        $session = New-Object -ComObject Microsoft.Update.Session -ErrorAction Stop
        $result.WindowsUpdateInstallBusy = $session.CreateUpdateInstaller().IsBusy
    } catch { }
    try {
        $result.CFreeBytes = [IO.DriveInfo]::new('C:\').AvailableFreeSpace
    } catch { }
    try {
        $machine = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
        try {
            foreach ($name in $keys.Keys) {
                $entry = $null
                try {
                    $entry = $machine.OpenSubKey($keys[$name], $false)
                    $result[$name] = $null -ne $entry
                } catch { }
                finally { if ($entry) { $entry.Dispose() } }
            }
            try {
                $result.FileReservations = @(Get-WindowsFileReservations $machine)
                $result.PendingFileRenameOperations = $result.FileReservations.Count -gt 0
            } catch { }
        } finally { $machine.Dispose() }
    } catch { }
    return [pscustomobject]$result
}

function Assert-WindowsRestartReady {
    param([psobject]$Readiness, [psobject]$Approval)
    foreach ($name in 'CbsRebootPending','WindowsUpdateRebootRequired','WindowsUpdateApiRebootRequired',
        'PendingFileRenameOperations','WindowsUpdateInstallBusy','WindowsFeatureChangePending') {
        if ($Readiness.$name -isnot [bool]) { throw "Cannot verify Windows restart status: $name." }
        if ($Readiness.$name -and $name -ne 'PendingFileRenameOperations') {
            throw "Windows restart is pending or servicing is active: $name. Run Inspect again after it completes."
        }
    }
    if ($null -eq $Readiness.CFreeBytes -or $Readiness.CFreeBytes -le 0) {
        throw 'C: free space is unavailable or exhausted.'
    }
    $reservations = $Readiness.FileReservations
    if ($reservations -isnot [array] -or ($reservations.Count -gt 0) -ne $Readiness.PendingFileRenameOperations) {
        throw 'Cannot verify the Windows file reservation list.'
    }
    if ($null -eq $Approval) {
        if ($reservations.Count) { throw 'Windows restart is pending: PendingFileRenameOperations. An individual approval is required.' }
        return
    }
    if ($reservations.Count -ne $Approval.Reservations.Count) { throw 'The Windows file reservation list changed after approval.' }
    for ($i = 0; $i -lt $reservations.Count; $i++) {
        $current = $reservations[$i]
        $approved = $Approval.Reservations[$i]
        foreach ($field in 'RegistryValue','Source','Destination','Path','Operation') {
            if (![string]::Equals($current.$field, $approved.$field, [StringComparison]::Ordinal)) {
                throw 'The Windows file reservation list changed after approval.'
            }
        }
    }
}

function Assert-HyperVRestartApproval {
    param([psobject]$Approval, [guid]$Id, [datetime]$BootTimeUtc)
    $approvedAt = [datetime]::MinValue
    if ($null -eq $Approval -or $Approval -isnot [pscustomobject] -or
        $Approval.Version -isnot [int] -or $Approval.Version -ne 1 -or
        $Approval.Id -isnot [string] -or $Approval.Id -cne $Id.ToString('D') -or
        $Approval.Action -isnot [string] -or $Approval.Action -cne 'EnableHyperV' -or
        $Approval.Feature -isnot [string] -or $Approval.Feature -cne 'Microsoft-Hyper-V-All' -or
        $Approval.ApprovedAtUtc -isnot [string] -or
        ![datetime]::TryParseExact($Approval.ApprovedAtUtc, 'o', [Globalization.CultureInfo]::InvariantCulture,
            [Globalization.DateTimeStyles]::RoundtripKind, [ref]$approvedAt) -or
        $approvedAt.Kind -ne [DateTimeKind]::Utc -or $approvedAt -lt $BootTimeUtc -or $approvedAt -gt [datetime]::UtcNow -or
        $Approval.Reservations -isnot [array] -or !$Approval.Reservations.Count) {
        throw 'Invalid Hyper-V restart approval for this operation and boot.'
    }
    foreach ($entry in $Approval.Reservations) {
        if ($entry -isnot [pscustomobject] -or $entry.RegistryValue -isnot [string] -or
            $entry.RegistryValue -cnotin 'PendingFileRenameOperations','PendingFileRenameOperations2' -or
            $entry.Source -isnot [string] -or $entry.Destination -isnot [string] -or $entry.Destination -cne '' -or
            $entry.Path -isnot [string] -or $entry.Operation -isnot [string] -or $entry.Operation -cne 'Delete' -or
            $entry.Application -isnot [string] -or [string]::IsNullOrWhiteSpace($entry.Application) -or
            $entry.PlatformImpact -isnot [bool] -or $entry.PlatformImpact -or
            $entry.Evidence -isnot [string] -or [string]::IsNullOrWhiteSpace($entry.Evidence)) {
            throw 'Approval requires an investigated application deletion with no platform impact.'
        }
        $parsed = ConvertTo-WindowsFileReservations $entry.RegistryValue @($entry.Source,$entry.Destination)
        if (!$parsed.Path -or ![string]::Equals($parsed.Path, $entry.Path, [StringComparison]::Ordinal)) {
            throw 'The approved deletion path could not be verified.'
        }
        if ((Test-PathBelow $parsed.Path $env:SystemRoot) -and
            $parsed.Path.Substring($env:SystemRoot.TrimEnd('\').Length + 1) -match
            '\A(?:WinSxS|servicing|SoftwareDistribution|Boot|System32\\(?:drivers|DriverStore|config))(?:\\|$)') {
            throw 'A Windows servicing or platform file reservation cannot be approved.'
        }
    }
}

function Read-HyperVRestartApproval {
    param([string]$ProtectedRoot, [guid]$Id, [switch]$Consume)
    $folder = Join-Path $ProtectedRoot 'restart-approvals'
    $baseName = $Id.ToString('D')
    $file = Join-Path $folder "$baseName.json"
    $used = Join-Path $folder "$baseName.used.json"
    Assert-ProtectedIsolationPath $folder -Confidential
    if (Test-Path -LiteralPath $used -ErrorAction Stop) { throw 'This Hyper-V restart approval has already been used.' }
    Assert-ProtectedIsolationPath $file -Confidential
    $bootTime = (Get-CimInstance Win32_OperatingSystem -ErrorAction Stop).LastBootUpTime
    if ($bootTime -isnot [datetime]) { throw 'Cannot verify the current Windows boot for approval.' }
    if ($Consume) {
        # A same-directory, no-replace move claims a single attempt, even across processes.
        [IO.File]::Move($file, $used)
        $file = $used
        Assert-ProtectedIsolationPath $file -Confidential
    }
    $json = [IO.File]::ReadAllText($file)
    if (!$json.TrimStart().StartsWith('{', [StringComparison]::Ordinal)) { throw 'Invalid restart approval document.' }
    $approval = ConvertFrom-Json -InputObject $json -ErrorAction Stop
    Assert-HyperVRestartApproval $approval $Id $bootTime.ToUniversalTime()
    return $approval
}

function Assert-NewLabAssets {
    param([string]$Name, [string]$SwitchName, [string]$Directory, [object[]]$VMs, [object[]]$Switches)
    if (@($VMs | Where-Object Name -EQ $Name).Count -or @($Switches | Where-Object Name -EQ $SwitchName).Count -or
        (Test-Path -LiteralPath $Directory)) {
        throw 'The VM, switch, or asset directory already exists. Inspect the receipt and do not adopt the asset.'
    }
}

function Get-UbuntuIsoHash {
    param([string[]]$Lines, [string]$ImageName)
    $pattern = '\A([a-fA-F0-9]{64}) [ *]' + [regex]::Escape($ImageName) + '\z'
    $hashes = @($Lines | ForEach-Object {
        $match = [regex]::Match($_, $pattern)
        if ($match.Success) { $match.Groups[1].Value.ToUpperInvariant() }
    })
    if ($hashes.Count -ne 1) { throw 'The signed manifest must have exactly one entry for the selected ISO.' }
    return $hashes[0]
}

function Write-IsolationEvent {
    param([string]$File, [string]$Phase, [string]$Result, [hashtable]$Data = @{})
    $row = [ordered]@{ utc = [DateTime]::UtcNow.ToString('o'); phase = $Phase; result = $Result; data = $Data }
    $line = (ConvertTo-Json -InputObject $row -Compress -Depth 5) + "`n"
    [IO.File]::AppendAllText($File, $line, [Text.UTF8Encoding]::new($false))
}
