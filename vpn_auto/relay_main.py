"""Entry point for RdpRelay.exe: forward Remote Desktop to VPN machines of this subnet."""
from vpn_auto.cli import main

raise SystemExit(main(["relay"]))
