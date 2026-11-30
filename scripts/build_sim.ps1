# Build dist\VpnAutoSim.exe: console test tool, fake VPN, asks for Administrator on start.
# PyInstaller work files and the spec stay under build\ (not tracked by git).
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
python -m pytest -q tests
if ($LASTEXITCODE -ne 0) { throw "unit tests failed" }
python -m PyInstaller --noconfirm --clean --onefile --console --uac-admin --name VpnAutoSim `
    --paths $root --workpath build\work --specpath build\spec --distpath dist `
    --hidden-import vpn_auto.simulate --hidden-import vpn_auto.cisco_watchdog `
    --hidden-import vpn_auto.prehook --hidden-import vpn_auto.sessions --hidden-import vpn_auto.rdp `
    vpn_auto\sim_main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller VpnAutoSim failed" }
Get-Item dist\VpnAutoSim.exe | Select-Object Name, Length, LastWriteTime
