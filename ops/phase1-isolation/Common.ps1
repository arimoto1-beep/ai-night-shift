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

function Get-WindowsRestartReadiness {
    $result = [ordered]@{ CbsRebootPending=$null; WindowsUpdateRebootRequired=$null;
        PendingFileRenameOperations=$null; CFreeBytes=$null }
    $keys = [ordered]@{
        CbsRebootPending='SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending'
        WindowsUpdateRebootRequired='SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
        PendingFileRenameOperations='SYSTEM\CurrentControlSet\Control\Session Manager'
    }
    try {
        $machine = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine', 'Registry64')
        try {
            foreach ($name in $keys.Keys) {
                $entry = $null
                try {
                    $entry = $machine.OpenSubKey($keys[$name], $false)
                    if ($name -eq 'PendingFileRenameOperations') {
                        if ($entry) {
                            $values = $entry.GetValue($name)
                            if ($null -eq $values -or $values -is [string[]]) {
                                $result[$name] = @($values | Where-Object { $_ }).Count -gt 0
                            }
                        }
                    } else {
                        $result[$name] = $null -ne $entry
                    }
                } catch { }
                finally { if ($entry) { $entry.Dispose() } }
            }
        } finally { $machine.Dispose() }
    } catch { }
    try {
        $result.CFreeBytes = [IO.DriveInfo]::new('C:\').AvailableFreeSpace
    } catch { }
    return [pscustomobject]$result
}

function Assert-WindowsRestartReady {
    param([psobject]$Readiness)
    foreach ($name in 'CbsRebootPending','WindowsUpdateRebootRequired','PendingFileRenameOperations') {
        if ($Readiness.$name -isnot [bool]) { throw "Cannot verify Windows restart status: $name." }
        if ($Readiness.$name) { throw "Windows restart is pending: $name. Complete it separately and run Inspect again." }
    }
    if ($null -eq $Readiness.CFreeBytes -or $Readiness.CFreeBytes -le 0) {
        throw 'C: free space is unavailable or exhausted.'
    }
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
