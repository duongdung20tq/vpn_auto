# VPN Auto: Pulse Secure / Cisco Secure Client + token FPT-CA

Ứng dụng Windows giữ kết nối VPN luôn bật, tự nhập PIN token FPT-CA, hỗ trợ hai loại client:

- **Cisco Secure Client** (gateway `btcvpn.mof.gov.vn`, nhóm `Cert-kyso`).
- **Pulse Secure** (server `vpn.mof.gov.vn`).

Việc tool làm:

- Có mạng là tự kết nối; mất kết nối thì tự nối lại; mất mạng thì chờ rồi nối ngay khi có mạng.
- Hộp thoại **Xác nhận PIN** của FPT-CA hiện ra lúc nào thì tự nhập PIN (kể cả khi token hỏi lại sau một thời gian).
- Với Cisco: tự chọn nhóm `Cert-kyso`, điền tài khoản, mật khẩu, và chấp nhận banner.
- Với Pulse: tự điền tài khoản, mật khẩu, tích **Save settings**.
- PIN hoặc mật khẩu bị từ chối thì **dừng tự điền** để không khóa token/tài khoản.
- Mỗi lần kết nối chạy theo trình tự: **đăng xuất mọi phiên Windows khác** trừ Administrator và tài khoản đang chạy tool (`logoff_others = 1`) → **tắt Remote Desktop** (`block_rdp = 1`) → kết nối VPN → **tạo phiên cho mọi tài khoản local đang bật** (`create_sessions = 1`, xem *Tạo phiên sau khi kết nối*) → **bật lại Remote Desktop**. Tạm dừng, bị khóa, thoát tool cũng bật lại RDP. Cần chạy tool bằng quyền Administrator; nếu RDP vốn đã tắt thì tool không bật lên.
- Với Cisco, nếu **chưa cắm token** (không thấy chứng thư FPT-CA) thì báo rõ thay vì thử kết nối vô ích.

Đã chạy thật end-to-end với Cisco Secure Client 5.1.17 và FPT-CA Token Manager v4 trên Windows 11 (xem *Kết quả test*).

## Yêu cầu trên máy chạy tool

- Windows 10/11. `VpnAuto.exe` chạy độc lập, không cần cài Python.
- **Cisco**: đã cài Cisco Secure Client; token FPT-CA đang cắm và FPT-CA Token Manager đang chạy (để đẩy chứng thư vào kho Windows).
- **Pulse**: đã cài Pulse Secure với một kết nối tới server; token FPT-CA đang cắm.

## Triển khai nhiều máy bằng file cấu hình

Giải nén `VpnAuto-release.zip` ra một thư mục, ví dụ `C:\VpnAuto\`. Gói gồm `VpnAuto.exe` (VPN), `RdpAuto.exe` (tự kết nối lại Remote Desktop), `RdpRelay.exe` (chuyển tiếp Remote Desktop, chạy trên máy trung gian), `vpn_auto.example.ini`, `README.md`.

1. Đổi tên `vpn_auto.example.ini` thành `vpn_auto.ini`, điền `password` và `pin`:

   ```ini
   [vpn]
   backend = cisco
   server = btcvpn.mof.gov.vn
   group = Cert-kyso
   username = caotienhai-fpt
   password = <mật khẩu VPN>
   pin = <PIN token>
   auto_connect = 1
   ```

2. Đặt `vpn_auto.ini` cạnh `VpnAuto.exe`, chạy `VpnAuto.exe`.
3. Lần chạy đầu, tool nhập cấu hình vào máy (mã hóa DPAPI) và **tự xóa `password` và `pin` khỏi file**.

Đổi file ini sau này thì tool nhập lại khi khởi động; không đổi thì tool giữ nguyên cấu hình bạn chỉnh trên giao diện.

> Cấu hình mã hóa theo máy và theo tài khoản Windows, nên **không copy `config.json` sang máy khác**. Mỗi máy nhập một lần, bằng file ini hoặc trên giao diện.

Không dùng file ini thì mở `VpnAuto.exe`, chọn **Loại VPN**, điền phần **Cấu hình**, bấm **Lưu cấu hình**.

## Giao diện

- **Trạng thái**: đèn màu, kết nối → server, chi tiết. Nút **Kết nối ngay**, **Ngắt kết nối**, **Bỏ khóa**, ô **Tự động kết nối khi có mạng**.
- **Cấu hình**: chọn Loại VPN (Cisco/Pulse). Cisco hiện ô Gateway + Nhóm; Pulse hiện ô Kết nối Pulse + Save settings. Chung: Tài khoản, Mật khẩu, PIN. Nút **Lưu cấu hình**, **Nhập từ file .ini**, **Xuất file mẫu .ini**.
- **Nhật ký**: log trực tiếp; nút **Mở ứng dụng VPN**, **Mở thư mục dữ liệu**.

Màu: xanh lá = đã kết nối, vàng = đang kết nối, đỏ = mất kết nối / chờ mạng / chưa thấy token, xám = tắt tự động, tím = dừng do PIN/mật khẩu sai (sửa rồi bấm **Bỏ khóa**).

Đóng cửa sổ = thu xuống khay, tool vẫn chạy. Chạy `VpnAuto.exe` lần nữa thì mở lại cửa sổ. **Thoát hẳn** để dừng.

Dòng lệnh: `VpnAuto.exe run --minimized` (thu nhỏ dưới khay), `VpnAuto.exe run --paused` (không tự kết nối lần này), `VpnAuto.exe status`, `VpnAuto.exe watch`.

## Cách hoạt động (Cisco)

Tool dùng công cụ dòng lệnh chính thức `vpncli.exe` để kết nối/ngắt/đọc trạng thái, và điều khiển hộp thoại PIN của FPT-CA qua Win32. Vì giao diện `csc_ui.exe` giữ quyền kết nối, tool đóng nó trước khi kết nối bằng CLI; đường hầm do dịch vụ `vpnagent` duy trì.

Trình tự một lần kết nối (đã quan sát thật):

1. `connect btcvpn.mof.gov.vn`
2. Hộp thoại **Xác nhận PIN** (FPT-CA) → tool nhập PIN, bấm Đăng nhập.
3. Posture Assessment + Hostscan (khoảng 30–45 giây).
4. Chọn nhóm → `Cert-kyso`.
5. Username → tài khoản, Password → mật khẩu.
6. Banner "This is the BTC'VPN System" → chấp nhận.
7. **Connected**.

Nếu không thấy chứng thư token (token chưa cắm hoặc FPT-CA Token Manager chưa chạy), Cisco báo "no client certificate"; tool hiển thị "Chưa thấy token - kiểm tra token đã cắm chưa" và chờ, không thử kết nối vô ích.

## Tạo phiên sau khi kết nối

Khi VPN đã kết nối, tool đăng nhập lần lượt từng tài khoản local đang bật bằng RDP vào chính máy này (`mstsc` → `127.0.0.2`) với **mật khẩu chung** (`session_password`, mã hóa DPAPI), và **giữ cửa sổ mstsc mở** để phiên luôn Active.

- Bỏ qua: Administrator, tài khoản đang chạy tool, tài khoản đã có phiên, tài khoản bị tắt/khóa, tài khoản hệ thống (Guest, DefaultAccount, WDAGUtilityAccount).
- Trong lúc tạo phiên, RDP phải bật để đăng nhập loopback, nên tool thêm rule Windows Firewall `VpnAuto-BlockExternalRDP` chặn cổng 3389 (TCP+UDP) từ mọi địa chỉ trừ loopback. Tạo xong thì gỡ rule: lúc đó người ngoài mới RDP vào được. Tool khởi động lại sẽ tự gỡ rule còn sót.
- Mỗi tài khoản thử tối đa 3 lần. Tài khoản **từ chối mật khẩu** thì bỏ qua và không thử lại cho tới khi đổi mật khẩu chung, để tránh khóa tài khoản.
- VPN rớt trong lúc tạo phiên: tool dừng bước tạo phiên, giữ RDP tắt, rồi kết nối lại từ đầu. Lần kết nối sau tool đóng các cửa sổ mstsc cũ trước khi đăng xuất các phiên.
- Chưa nhập `session_password` thì bỏ qua bước này, RDP bật lại ngay khi VPN kết nối như trước.
- Cần Windows cho phép nhiều phiên RDP cùng lúc, và các tài khoản có quyền đăng nhập Remote Desktop.

## Dữ liệu và bảo mật

- Cấu hình: `%APPDATA%\vpn_auto\config.json`. PIN và mật khẩu mã hóa bằng Windows DPAPI.
- Log: `%APPDATA%\vpn_auto\vpn_auto.log`, không ghi PIN/mật khẩu.
- Tool chỉ nhập PIN vào hộp thoại thuộc tiến trình VPN client, không đụng hộp thoại PIN của trình duyệt hay phần mềm ký số.
- Dừng tự điền khi token báo "Mã PIN sai / đã bị khóa", hoặc khi bị hỏi lại tài khoản ngay sau khi vừa điền.

## Kết quả test (2026-10-09)

| Tình huống | Kết quả |
|---|---|
| Cisco: tự kết nối (PIN → Posture → group → tài khoản → banner) | **Connected** sau ~50 giây, rồi ngắt |
| Cisco: watchdog tự nhập PIN qua hộp thoại "Xác nhận PIN" | Nhập đúng, Đăng nhập thành công |
| Cisco: token rút ra | Báo "Chưa thấy token", không thử vô ích (đã kiểm chứng) |
| Pulse: tự kết nối / nối lại / mở lại Pulse khi bị tắt | Đã kiểm chứng ở các lần test trước |

Chưa test: mất mạng thật khi đang kết nối Cisco, và việc token tự hỏi lại PIN sau nhiều giờ với Cisco.

## Tool 2: RDP Auto — tự kết nối lại Remote Desktop

Sau khi bật VPN, kết nối Remote Desktop tới máy đích hay rớt gói ở lần bắt tay đầu (dù ping thông), phải bấm Connect nhiều lần mới vào. `RdpAuto.exe` tự thử lại giúp.

Dùng: mở `RdpAuto.exe`, nhập **IP**, (tùy chọn) **Tài khoản** và **Mật khẩu**, bấm **Kết nối**.

- Có mật khẩu → tool đưa mật khẩu (mã hóa DPAPI) vào một file `.rdp` tạm, mstsc tự đăng nhập, vào thẳng. File tạm bị xóa ngay sau khi mở.
- Để trống mật khẩu → tool thử lại tới khi vào được màn hình, rồi bạn tự nhập.
- Tích **Nhớ máy này** để lần sau chỉ chọn IP là xong (mật khẩu mã hóa DPAPI). Chọn IP đã lưu thì tài khoản và mật khẩu của máy đó hiện sẵn; mật khẩu ẩn dạng `•••`, tích **Hiện** để xem. **Xóa máy đã lưu** để gỡ.
- Tích **Multi remote** và chọn **Số kết nối** (1–10) để thử vào máy đó bằng nhiều cửa sổ RDP song song, giúp vào nhanh hơn khi đường truyền rớt gói. Số này **lưu riêng cho từng IP**: máy A đặt 3 thì máy B vẫn giữ cấu hình của B. Hai lần bật cửa sổ bất kỳ (kể cả lần thử lại) luôn cách nhau **ít nhất 5 giây**, để khi mạng chập các cửa sổ không bị dồn về bật cùng lúc; mỗi cửa sổ tự thử lại riêng. **Cửa sổ nào vào được desktop trước thì giữ lại**, tool đóng ngay các cửa sổ còn lại, theo dõi thêm vài giây rồi báo **Đã kết nối**. Nếu phiên vừa vào bị ngắt (một cửa sổ khác cùng tài khoản đăng nhập sát sau và chiếm phiên), tool tự kết nối lại bằng một cửa sổ; bị ngắt liên tục 3 lần thì dừng và báo có thể có người khác đang dùng cùng tài khoản. Multi remote cần tài khoản và mật khẩu (nhập mới hoặc đã lưu), mọi cửa sổ dùng chung tài khoản đó. Nếu bị hỏi lại mật khẩu (sai mật khẩu) thì tool dừng **tất cả** để không thử sai liên tục làm khóa tài khoản.
- Hộp lỗi "Remote Desktop can't connect to the remote computer..." được tool tự đóng ngay khi hiện ra, rồi thử lại.
- Nút **Thắp hương**: trong lúc chờ kết nối, mở trang bàn thờ trên trình duyệt: chọn thắp 1/3/5 nén (hương cháy dần, khói, tàn rơi, chuông), vái 3 vái, xin quẻ, gieo âm dương, gõ mõ tích công đức (có tự gõ, phím Space), dâng lễ, văn khấn ghi IP đang remote và ngày âm lịch (nhắc riêng mùng 1, ngày rằm). Trang hiện **trạng thái kết nối trực tiếp** của RDP Auto và **bắn pháo hoa khi vào được desktop**. Có nút tắt tiếng. Trang chạy offline, lưu ở `%APPDATA%\vpn_auto\thap_huong.html` (trạng thái ở `thap_huong_status.js` cạnh đó).

Cách hoạt động: tool mở `mstsc` và chờ đến khi **cửa sổ desktop từ xa** hiện ra (không chỉ dựa vào kết nối TCP 3389). Nếu lần đó thất bại (rớt bắt tay, hiện hộp lỗi, mstsc tự đóng, hoặc quá thời gian) thì đóng cửa sổ đó và thử lại, lặp tới khi vào được. Tool không probe cổng 3389 trước, vì máy rớt gói hay làm probe thất bại dù bấm Connect vài lần vẫn vào được. Chỉ đóng đúng cửa sổ mstsc do tool mở, không đụng phiên RDP khác của bạn.

Dòng lệnh: `RdpAuto.exe` (mở giao diện) · `VpnAuto.exe rdp <ip>` (mở giao diện) · `VpnAuto.exe rdp --console <ip> --username <u>` (chạy trong console, đọc `RDP_PASSWORD` từ biến môi trường với `--from-env`; số phiên lấy theo cấu hình Multi remote đã lưu của IP đó).

Đã test thật: kết nối `10.15.68.218` tự điền mật khẩu, vào trong ~1 giây; với IP chưa tới được thì báo "đang chờ" và thử lại, không mở mstsc vô ích.

## Tool 3: RDP Relay — remote vào máy VPN từ dải mạng khác

Khi máy đang bật Cisco VPN (full tunnel), Remote Desktop chỉ vào được từ máy **cùng dải** (vd 10.15.83.x). Từ dải khác (vd 10.15.84.x) thì kết nối bị treo. Lý do: Cisco chỉ cho mạng LAN cùng dải đi ngoài VPN, còn dải nào được đi ngoài là do server VPN quyết định.

`RdpRelay.exe` chạy trên một **máy trung gian cùng dải, không bật VPN**. Máy này nhận kết nối rồi chuyển tiếp sang máy VPN, nên máy VPN thấy kết nối đến từ máy cùng dải:

```
Máy ở dải khác ──> Máy trung gian (10.15.83.38:33837) ──> Máy VPN (10.15.83.37:3389)
```

Dùng (app tự xin quyền Administrator):

1. Trên máy trung gian, mở `RdpRelay.exe`, nhập **IP máy chạy VPN**. **Cổng mở** được tự gợi ý bằng 33800 + số cuối IP (`.37` → `33837`). Bấm **Bật chuyển tiếp**.
2. Từ máy khác, remote bằng `mstsc /v:<IP máy trung gian>:<cổng mở>` (nút **Copy lệnh remote** chép sẵn lệnh này), hoặc nhập `IP:cổng` vào RdpAuto. Đăng nhập bằng **tài khoản của máy VPN**. Máy trung gian không cần tạo các tài khoản đó.
3. Bảng **Đang chuyển tiếp** liệt kê từng máy đích (tên máy, IP), trạng thái và số máy đang remote qua. Tên máy lấy từ DNS. Lần đầu tra một IP mất vài giây, trong lúc đó bảng chỉ hiện IP. Bấm **Xem chi tiết** (hoặc nhấp đúp) để mở danh sách máy đang remote qua (**tên máy, IP, bắt đầu lúc, đã remote bao lâu**) và các máy đã remote rồi ngắt từ lúc mở app. Mỗi lần có máy bắt đầu remote hoặc ngắt, app đều ghi vào nhật ký (cả file `%APPDATA%\vpn_auto\vpn_auto.log`).

- Việc chuyển tiếp do Windows làm (`netsh interface portproxy`, chạy bằng dịch vụ IP Helper). **Đóng app thì chuyển tiếp vẫn chạy**, kể cả sau khi khởi động lại máy. Muốn dừng thì chọn dòng và bấm **Tắt**. Thao tác này xóa cả quy tắc chuyển tiếp lẫn cổng firewall đã mở.
- Mỗi máy VPN dùng một cổng riêng, một máy trung gian chuyển tiếp được nhiều máy VPN. Cổng 3389 của máy trung gian không bị đụng tới, nên bản thân máy trung gian vẫn remote vào bình thường.
- Khi VPN Auto trên máy đích đang kết nối VPN hoặc đang tạo phiên, máy đích tạm đóng cổng 3389. Lúc đó app hiện "Máy đích chưa mở cổng".
- Không chạy VPN Auto trên máy trung gian.

Dòng lệnh: `RdpRelay.exe` · `VpnAuto.exe relay`.

## Phát triển

```powershell
python -m pip install -r requirements.txt
python -m pytest -q tests      # unit test, dùng engine giả, không đụng VPN thật
.\build.ps1                    # test + build dist\VpnAuto.exe, RdpAuto.exe, RdpRelay.exe + VpnAuto-release.zip
.\scripts\build_sim.ps1        # test + build dist\VpnAutoSim.exe (công cụ test VPN giả, không cần VPN thật)
python -m vpn_auto status      # trạng thái và cấu hình
```

File tạm của PyInstaller nằm trong `build\`. Cả `build\` và `dist\` không đưa vào git.

| File | Vai trò |
|---|---|
| `vpn_auto/winui.py` | Hàm Win32 |
| `vpn_auto/cisco.py`, `cisco_watchdog.py` | Điều khiển Cisco + vòng giám sát |
| `vpn_auto/pulse.py`, `watchdog.py` | Điều khiển Pulse + vòng giám sát |
| `vpn_auto/network.py` | Kiểm tra tới được server |
| `vpn_auto/prehook.py`, `sessions.py` | Đăng xuất phiên, tắt/bật RDP, tạo phiên cho các tài khoản |
| `vpn_auto/relay.py`, `relay_ui.py`, `relay_main.py` | `RdpRelay.exe`: chuyển tiếp RDP qua máy trung gian |
| `vpn_auto/simulate.py`, `sim_main.py` | `VpnAutoSim.exe`: VPN giả để test đăng xuất + tạo phiên |
| `vpn_auto/config.py`, `dpapi.py` | Cấu hình mã hóa |
| `vpn_auto/deploy.py` | Nhập/xuất `vpn_auto.ini` |
| `vpn_auto/app.py`, `ui.py`, `tray.py` | Controller, cửa sổ, khay |
| `vpn_auto/cli.py` | Lệnh dòng lệnh |
