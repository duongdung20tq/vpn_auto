# Build dist\VpnAuto-release.zip: VpnAuto.exe (VPN) + RdpAuto.exe (RDP retry) + ini template + README.
# PyInstaller work files, specs and the bare exes stay under build\ (neither folder is tracked by git).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
python -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw "unit tests failed" }

$release = "build\release"
Remove-Item $release -Recurse -Force -ErrorAction SilentlyContinue

$common = @(
    "--noconfirm", "--clean", "--onefile", "--noconsole", "--paths", $PSScriptRoot,
    "--workpath", "build\work", "--specpath", "build\spec", "--distpath", $release,
    "--hidden-import", "vpn_auto.cisco", "--hidden-import", "vpn_auto.cisco_watchdog",
    "--hidden-import", "vpn_auto.pulse", "--hidden-import", "vpn_auto.watchdog",
    "--hidden-import", "vpn_auto.prehook", "--hidden-import", "vpn_auto.sessions",
    "--hidden-import", "vpn_auto.rdp",
    "--hidden-import", "vpn_auto.rdp_ui", "--hidden-import", "vpn_auto.rdp_store",
    "--hidden-import", "vpn_auto.incense", "--hidden-import", "vpn_auto.incense_page"
)

python -m PyInstaller @common --name VpnAuto --hidden-import pystray._win32 vpn_auto\__main__.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller VpnAuto failed" }

python -m PyInstaller @common --name RdpAuto vpn_auto\rdp_main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller RdpAuto failed" }

Copy-Item vpn_auto.example.ini, README.md $release
New-Item -ItemType Directory dist -Force | Out-Null
Compress-Archive -Path "$release\*" -DestinationPath dist\VpnAuto-release.zip -Force
Get-Item dist\VpnAuto-release.zip | Select-Object Name, Length, LastWriteTime
