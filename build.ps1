# Build dist\VpnAuto.exe (VPN), dist\RdpAuto.exe (RDP auto-retry), dist\RdpRelay.exe (relay on a
# machine of the VPN machine's subnet) and dist\VpnAuto-release.zip with the three + ini + README.
# PyInstaller work files and specs stay under build\ (neither folder is tracked by git).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw "unit tests failed" }

$common = @(
    "--noconfirm", "--clean", "--onefile", "--noconsole", "--paths", $PSScriptRoot,
    "--workpath", "build\work", "--specpath", "build\spec", "--distpath", "dist",
    "--hidden-import", "vpn_auto.cisco", "--hidden-import", "vpn_auto.cisco_watchdog",
    "--hidden-import", "vpn_auto.pulse", "--hidden-import", "vpn_auto.watchdog",
    "--hidden-import", "vpn_auto.prehook", "--hidden-import", "vpn_auto.sessions",
    "--hidden-import", "vpn_auto.rdp",
    "--hidden-import", "vpn_auto.rdp_ui", "--hidden-import", "vpn_auto.rdp_store",
    "--hidden-import", "vpn_auto.incense", "--hidden-import", "vpn_auto.incense_page",
    "--hidden-import", "vpn_auto.relay", "--hidden-import", "vpn_auto.relay_ui"
)

python -m PyInstaller @common --name VpnAuto --hidden-import pystray._win32 vpn_auto\__main__.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller VpnAuto failed" }

python -m PyInstaller @common --name RdpAuto vpn_auto\rdp_main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller RdpAuto failed" }

python -m PyInstaller @common --name RdpRelay --uac-admin vpn_auto\relay_main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller RdpRelay failed" }

$files = "dist\VpnAuto.exe", "dist\RdpAuto.exe", "dist\RdpRelay.exe", "vpn_auto.example.ini", "README.md"
Compress-Archive -Path $files -DestinationPath dist\VpnAuto-release.zip -Force
Get-Item dist\VpnAuto.exe, dist\RdpAuto.exe, dist\RdpRelay.exe, dist\VpnAuto-release.zip |
    Select-Object Name, Length, LastWriteTime
