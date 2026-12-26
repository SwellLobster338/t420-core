param(
    [string]$OutputDirectory = (Join-Path $PWD ('T420-PM-diagnostics-' + (Get-Date -Format 'yyyyMMdd-HHmmss')))
)

$ErrorActionPreference = 'Stop'
if (Test-Path -LiteralPath $OutputDirectory) {
    if (@(Get-ChildItem -LiteralPath $OutputDirectory -Force).Count -gt 0) {
        throw 'Output directory must be empty or new to avoid overwriting existing files.'
    }
}
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$report = Join-Path $OutputDirectory 'report.txt'
function Write-Report([string]$Text) {
    Add-Content -LiteralPath $report -Value $Text -Encoding UTF8
}
Write-Report ('Collected: ' + (Get-Date -Format o))
try {
    $os = Get-CimInstance Win32_OperatingSystem
    Write-Report ($os | Select-Object Caption, Version, BuildNumber, OSArchitecture | Format-List | Out-String)
    $devices = Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -match '^ACPI\\(LEN0068|IBM0068|LEN0168|LEN0268)' }
    Write-Report 'Matching PnP devices'
    Write-Report ($devices | Select-Object Name, PNPDeviceID, Status, ConfigManagerErrorCode, Service | Format-List | Out-String)
    $ids = @($devices | ForEach-Object { $_.PNPDeviceID })
    $drivers = Get-CimInstance Win32_PnPSignedDriver | Where-Object { $_.DeviceID -in $ids }
    Write-Report 'Matching signed drivers'
    Write-Report ($drivers | Select-Object DeviceName, DeviceID, DriverVersion, DriverDate, InfName, Manufacturer, IsSigned | Format-List | Out-String)
    Write-Report 'IBMPMDRV service'
    Write-Report (Get-CimInstance Win32_SystemDriver -Filter "Name='IBMPMDRV'" | Select-Object Name, State, StartMode, PathName | Format-List | Out-String)
} catch { Write-Report ('PnP collection error: ' + $_.Exception.Message) }
try {
    Write-Report 'Recent bugcheck events'
    $events = Get-WinEvent -FilterHashtable @{LogName='System'; Id=1001} -MaxEvents 10 -ErrorAction Stop
    Write-Report ($events | Select-Object TimeCreated, ProviderName, Id, Message | Format-List | Out-String)
} catch { Write-Report ('Event collection: ' + $_.Exception.Message) }
try {
    if (-not ('T420FirmwareTables' -as [type])) {
        Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class T420FirmwareTables {
    [DllImport("kernel32.dll", SetLastError=true)]
    public static extern uint GetSystemFirmwareTable(uint provider, uint id, byte[] buffer, uint size);
}
'@
    }
    foreach ($signature in @('DSDT','SSDT','FACP')) {
        # Provider is the C multi-character constant 'ACPI'; table ID is little endian.
        $id = [BitConverter]::ToUInt32([Text.Encoding]::ASCII.GetBytes($signature), 0)
        $size = [T420FirmwareTables]::GetSystemFirmwareTable(0x41435049, $id, $null, 0)
        if ($size -eq 0) { Write-Report ($signature + ' unavailable'); continue }
        $buffer = New-Object byte[] $size
        $actual = [T420FirmwareTables]::GetSystemFirmwareTable(0x41435049, $id, $buffer, $size)
        if ($actual -ne $size) { Write-Report ($signature + ' read failed'); continue }
        $extension = if ($signature -eq 'FACP') { '.bin' } else { '.aml' }
        [IO.File]::WriteAllBytes((Join-Path (Resolve-Path $OutputDirectory).Path ($signature + $extension)), $buffer)
        Write-Report ($signature + ' saved, bytes ' + $size)
    }
} catch { Write-Report ('ACPI collection error: ' + $_.Exception.Message) }
Write-Report 'Only the first SSDT is available through this API. Review files for sensitive information before sharing.'
Write-Output ('Diagnostics saved to ' + (Resolve-Path $OutputDirectory).Path)
