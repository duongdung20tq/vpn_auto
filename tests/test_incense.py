from vpn_auto import incense


def test_open_page_writes_offline_page_for_the_ip(tmp_path, monkeypatch):
    monkeypatch.setenv("VPN_AUTO_HOME", str(tmp_path))
    opened = []
    monkeypatch.setattr(incense.webbrowser, "open", lambda url: opened.append(url))

    path = incense.open_page("10.15.83.37")

    text = path.read_text(encoding="utf-8")
    assert path.parent == tmp_path
    assert text.count("10.15.83.37") == 2  # subtitle + prayer
    assert "__IP__" not in text
    assert "http://" not in text and "https://" not in text  # nothing loaded from the network
    assert opened == [path.as_uri()]


def test_ip_is_html_escaped():
    text = incense.render("1.2.3.4<script>")
    assert "1.2.3.4&lt;script&gt;" in text
    assert "1.2.3.4<script>" not in text


def test_blank_ip_gets_a_placeholder():
    assert "máy cần kết nối" in incense.render("  ")


def test_write_status_is_a_script_the_page_can_load(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("VPN_AUTO_HOME", str(tmp_path))
    path = incense.write_status("connecting", "Phiên 1/2: Đang kết nối RDP (lần 3)...", "10.15.83.37")
    text = path.read_text(encoding="utf-8")
    prefix, suffix = "window.rdpStatus && window.rdpStatus(", ");\n"
    assert text.startswith(prefix) and text.endswith(suffix)
    data = json.loads(text[len(prefix):-len(suffix)])
    assert data["state"] == "connecting" and data["ip"] == "10.15.83.37"
    assert "lần 3" in data["detail"]
    incense.write_status("connected", "ok", "10.15.83.37")  # replaced in place, no temp file left
    assert sorted(p.name for p in tmp_path.iterdir()) == ["thap_huong_status.js"]


# --- the page's JavaScript, run with node when it is installed ------------------------------

import re
import shutil
import subprocess

import pytest

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def run_node(code):
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout


@needs_node
def test_page_script_has_no_syntax_errors(tmp_path):
    script = re.search(r"<script>(.*?)</script>", incense.render("1.2.3.4"), re.S).group(1)
    path = tmp_path / "page.js"
    path.write_text(script, encoding="utf-8")
    out = subprocess.run([NODE, "--check", str(path)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr


@needs_node
def test_lunar_calendar_matches_known_dates():
    block = re.search(r"/\*LUNAR-START\*/(.*?)/\*LUNAR-END\*/", incense.PAGE, re.S).group(1)
    cases = [  # solar date -> lunar day/month(L = leap) year, can chi
        ((22, 1, 2023), "1/1 2023 Quý Mão"),     # Tết Quý Mão
        ((10, 2, 2024), "1/1 2024 Giáp Thìn"),   # Tết Giáp Thìn
        ((29, 1, 2025), "1/1 2025 Ất Tỵ"),       # Tết Ất Tỵ
        ((25, 7, 2025), "1/6L 2025 Ất Tỵ"),      # first day of the leap 6th month
        ((6, 10, 2025), "15/8 2025 Ất Tỵ"),      # Trung thu 2025
        ((16, 2, 2026), "29/12 2025 Ất Tỵ"),     # the day before Tết 2026
        ((17, 2, 2026), "1/1 2026 Bính Ngọ"),    # Tết Bính Ngọ
        ((25, 9, 2026), "15/8 2026 Bính Ngọ"),   # Trung thu 2026
    ]
    code = block + "\nconst cases = " + str([list(c[0]) for c in cases]) + ";\n" + \
        "for (const [d, m, y] of cases) { const r = solarToLunar(d, m, y);" \
        " console.log(r.day + '/' + r.month + (r.leap ? 'L' : '') + ' ' + r.year + ' ' + canChiYear(r.year)); }"
    got = run_node(code).splitlines()
    assert got == [want for _, want in cases]
