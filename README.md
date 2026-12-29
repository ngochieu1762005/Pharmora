# PharmaVision AI

## Vận hành và cài đặt trên Ubuntu

Sau khi kéo mã về, chạy trong thư mục dự án bằng root trên VPS đang sử dụng cấu hình chuẩn.

~~~bash
apt-get update &&
apt-get install -y python3-openpyxl python3-defusedxml &&
bash tools/upgrade-ubuntu.sh
~~~

- Vào **Vận hành** để mở/chốt ca, đổi giao diện và bật xác thực hai lớp. Khai báo tài khoản TOTP trong ứng dụng xác thực bằng khóa thủ công, 6 số, chu kỳ 30 giây. Lưu mã dự phòng một lần ở nơi riêng. Đồng bộ giờ trên máy chủ và điện thoại. Khóa TOTP nằm trong SQLite, cần bảo vệ cả bản sao lưu. Sau khi bật, các phiên khác bị đăng xuất.
- Quản trị viên tải mẫu Excel trong **Vận hành → Nhập danh mục Excel**. Ghi tối đa 500 dòng liên tiếp vào trang đầu của tệp xlsx tối đa 4 MB. Giữ SKU và mã vạch dạng văn bản. Điền giá VND nguyên, ngưỡng tồn và cột kê đơn 0/1. Chỉ thêm mới sản phẩm, không sửa sản phẩm cũ hoặc tự tăng tồn.
- Mở ca trước khi bán. Tiền dự kiến gồm tiền đầu ca cộng tiền mặt bán hàng, trừ hoàn tiền mặt do chính tài khoản ghi trong ca. Các khoản chi và công nợ có sổ riêng. Quản trị nhập hóa đơn nợ thủ công và ghi từng khoản đã trả. Kiểm tra chứng từ trước khi lưu.
- Đặt chương trình giảm giá phần trăm đến hết ngày đã chọn cho toàn bộ danh mục không kê đơn, nhập 0 để tắt. Giá đã giảm được tính lại khi lưu đơn. Điểm tích lũy tính theo từng đơn còn hiệu lực (1 điểm mỗi 10.000 đồng, làm tròn xuống). Chưa có quy đổi điểm thành tiền.
- **Lịch sử bán hàng → Phiếu bán → Trả hàng** ghi nhận hoàn toàn bộ đơn sau khi đã hoàn tiền bên ngoài và giữ riêng hàng trả. Doanh thu, điểm và lượng bán được điều chỉnh ở kỳ bán gốc. Không tự gửi tiền từ tài khoản ngân hàng. Không dùng hủy đơn chưa giao cho đơn đã chốt ca hoặc đơn QR đã nhận tiền.
- **Trợ lý dược sĩ** ghi nhớ sản phẩm khớp duy nhất gần nhất trong tab cho các câu tiếp như “Giá bán?” hoặc “Tài liệu?”. Xóa hội thoại để bỏ ngữ cảnh. Truy xuất BM25 theo đoạn và trang, trích câu kèm nguồn ngay trên máy chủ. Nội dung tài liệu không được chuyển cho nhà cung cấp AI. Có thể hỏi “Dự báo nhập hàng 30 ngày?” hoặc “Công nợ nhà cung cấp?” (quản trị).
- **Dự báo** dùng hồi quy Ridge trên doanh số 12 tuần hoàn chỉnh khi có ít nhất 8 tuần bán và có doanh số trong hai tuần đầu. Chỉ dùng nếu dự báo thử hai tuần cuối tốt hơn trung bình 4 tuần, còn lại giữ bình quân 30 ngày. Cần duyệt đề xuất, đặc biệt khi từng hết hàng.
- Trên HTTPS, dùng tùy chọn cài ứng dụng của trình duyệt. Service worker chỉ lưu trang thông báo mất kết nối. Khi mạng gián đoạn cần đối chiếu lịch sử trước khi thử lại.

### VietQR qua SePay

1. Liên kết tài khoản nhận tiền với SePay. Cấu hình webhook JSON cho giao dịch tiền vào, URL https://pharmavision.hieuds.com/api/sepay (đổi tên miền nếu cần). Chọn xác thực HMAC-SHA256 và thiết lập khóa bí mật. Mã chuyển khoản gồm PV theo sau bởi 12 chữ số.
2. Vào Vận hành xem ID nhà thuốc. Trên VPS chạy lệnh dưới đây và điền ID, mã ngân hàng, số tài khoản, khóa HMAC tại dấu nhắc ẩn. Cấu hình riêng cho một nhà thuốc mỗi VPS. Việc lưu sẽ khởi động lại dịch vụ.

~~~bash
cd /opt/Pharmora
python3 tools/setup-sepay.py
~~~

3. Mở quầy, chọn VietQR, tạo mã và kiểm tra tên chủ tài khoản trên ứng dụng ngân hàng. Ảnh QR tải từ qr.sepay.vn với mã ngân hàng, số tài khoản, số tiền và nội dung chuyển khoản. Chỉ sau khi nhận webhook hợp lệ mới có thể lưu đơn QR. Dược sĩ vẫn cần xác nhận hoàn tất. Chưa giữ trước hàng trong kho. Đối chiếu giao dịch chưa gắn đơn tại Vận hành nếu bỏ giỏ, mất kết nối hoặc đổi giá. Không yêu cầu khách trả lại khi chưa kiểm tra giao dịch trước.
4. Kiểm tra một giao dịch thử có kiểm soát trước khi vận hành. Nếu không nhận thông báo, kiểm tra nhật ký giao dịch trong SePay, đồng hồ VPS, cấu hình và chữ ký. Khóa nằm trong /etc/pharmora/sepay.env với quyền 600. Không chia sẻ khóa trong chat.



## Copilot qua OpenRouter (tùy chọn)

Copilot tự dùng AI khi gửi câu hỏi nếu tài khoản đã được cấp quyền và máy chủ đã cấu hình. Tài khoản khác tiếp tục tra cứu nội bộ. Khu vực sau đăng nhập dùng Roboto tiếng Việt phục vụ từ máy chủ. Để bật AI trên VPS Ubuntu đã cài phiên bản 0.4.0, chạy bằng root sau khi cập nhật mã nguồn và database:

```bash
cd /opt/Pharmora
python3 tools/setup-openrouter.py
```

Nếu terminal báo lỗi UTF-8, tắt bộ gõ tiếng Việt và chạy `python3 tools/setup-openrouter.py --email ten@example.com` với email của bạn. Chỉ nhập khóa ở dấu nhắc ẩn.

Nhập email tài khoản **trên website**, kiểm tra đúng tên nhà thuốc và ID, xác nhận bằng `y`, rồi nhập khóa OpenRouter mới ở dấu nhắc ẩn. Chỉ dùng khóa riêng có hạn mức tại https://openrouter.ai/settings/keys. Thu hồi ngay khóa đã lộ. Không đặt khóa trong Git, JavaScript hoặc tin nhắn.

Công cụ thay thế cấu hình OpenRouter, giới hạn ở tài khoản được chọn và khởi động lại dịch vụ. Tệp môi trường `/etc/pharmora/openrouter.env` do root quản lý, quyền 600. Biến dùng riêng là `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (lưu riêng trên máy chủ, nhập mã mô hình khi cài lần đầu, giữ nguyên khi đổi khóa) và `PHARMORA_AI_USER_IDS` (các ID cách nhau bằng dấu phẩy). Khi đổi database hoặc phục hồi bản sao, kiểm tra lại các ID trước khi bật AI. Để tắt, đặt `PHARMORA_AI_USER_IDS=` trống và khởi động lại dịch vụ.

Mở **Trợ lý dược sĩ** và gửi “Lô nào sắp hết hạn trong 30 ngày tới?”. Giao diện không hiển thị tên nhà cung cấp hoặc mô hình. Khi gặp lỗi, quản trị viên có thể xem nhật ký dịch vụ trên máy chủ. Chỉ gửi câu hỏi hiện tại kèm chỉ dẫn phân loại và cấu trúc JSON. Không gửi nội dung tệp, giỏ hàng, danh sách thuốc hay lịch sử trò chuyện từ database. Không đưa thông tin bệnh nhân hay bí mật vào câu hỏi. Hệ thống yêu cầu nhà cung cấp hỗ trợ ZDR và structured outputs. Lỗi API, timeout hoặc quá 8 yêu cầu/phút sẽ có thông báo và chuyển về tìm kiếm nội bộ.

Mô hình xác định loại câu hỏi và từ khóa. Backend lấy kết quả từ dữ liệu đã lưu, không cho mô hình thực thi SQL hay sửa kho. Hỗ trợ tìm thuốc và tài liệu, lô cách ly, lô hết hạn, tồn thấp, hạn dùng sắp tới và tổng doanh thu nhà thuốc trong 1, 7, 30, 60 hoặc 90 ngày. Không hỗ trợ chẩn đoán hoặc tư vấn điều trị. Không cần embeddings.

## 0.4.0 · Báo cáo, kho và bán hàng

- **Bán hàng** hỗ trợ quét mã bằng Enter, tính tiền thừa, kiểm tra giá trước khi ghi đơn, in hoặc lưu PDF phiếu bán nội bộ. Khoản tiền mặt khách đưa được lưu trên đơn để in lại phiếu. Xem lại phiếu tại Lịch sử bán hàng.
- **Báo cáo bán hàng** có bộ lọc 1–366 ngày, so sánh doanh thu với kỳ liền trước cùng độ dài, tổng theo sản phẩm và xuất CSV. Báo cáo dùng tên hiện tại để nhóm theo mã sản phẩm. Phiếu bán lưu tên và đơn vị tại thời điểm bán từ phiên bản này. Phiếu cũ dùng danh mục hiện tại nếu thiếu thông tin.
- **Nhật ký kho** truy xuất nhập, bán, kiểm kê, tồn đầu theo ngày, lô hoặc lý do. CSV lấy trang đang xem (40 dòng). Báo cáo bán hàng xuất toàn kỳ đã lọc.
- **Quản lý kho** tìm theo lô, nhà cung cấp, hoạt chất và mã. CSV cần nhập lấy tất cả mặt hàng dưới ngưỡng và tính số lượng còn thiếu đến ngưỡng. Dự báo thống kê là chức năng riêng.
- **Cài đặt** hỗ trợ khóa và mở lại tài khoản nhân viên. Khi khóa, các phiên hiện tại bị thu hồi. Các đơn bán và giao dịch cũ được giữ nguyên.

### Nâng cấp Ubuntu với systemd và Caddy

Dành cho cấu hình `pharmora.service` chạy bằng tài khoản `pharmora`, thư mục `/opt/Pharmora`, cổng 8080 và `PHARMAVISION_DB=/var/lib/pharmora/pharmavision.sqlite3` đặt trực tiếp trong Environment. Thực hiện ngoài giờ bán hàng. Chạy bằng root trong SSH. Đợi thông báo hoàn tất trước khi mở lại trang.

```bash
cd /opt/Pharmora &&
git pull --ff-only origin main &&
bash tools/upgrade-ubuntu.sh &&
curl -fsS https://pharmavision.hieuds.com/api/health
```

Script kiểm tra cấu hình, CSS và các bài kiểm thử trước khi tạm dừng dịch vụ. Nó sao lưu SQLite bằng API backup, kiểm tra toàn vẹn và khóa ngoại rồi mới khởi động lại. Các cột bổ sung được tạo khi khởi động. Nếu sao lưu lỗi, dịch vụ giữ trạng thái dừng để tránh thay đổi database khi chưa có bản sao. Xem `journalctl -u pharmora -n 50 --no-pager`. Kiểm tra lại mã nguồn, dung lượng và quyền truy cập trước khi bật lại. API health trả về `{"ok":true}` khi đọc được các cột mới.

### Sao lưu thủ công và phục hồi

Chạy `python3 tools/backup.py` trên VPS để tạo một bản sao tại `/var/backups/pharmora`. Thay đổi vị trí bằng `--db` và `--out`. Công cụ không tự đặt lịch, tải lên dịch vụ ngoài hay xóa bản cũ. Bản sao gồm toàn bộ tài khoản, phiên và dữ liệu, cần giới hạn truy cập và cất riêng ngoài máy chủ. Theo dõi dung lượng lưu trữ.

Để phục hồi, chọn đúng thời điểm và kiểm tra trên bản sao riêng trước. Dừng dịch vụ, giữ lại database hiện tại cùng hai tệp `-wal`, `-shm` nếu có trong thư mục riêng. Sao chép bản đã kiểm tra vào đường dẫn database, cấp chủ sở hữu `pharmora:pharmora` và quyền 600, xóa các phiên trong bảng `sessions` của bản phục hồi trước khi mở dịch vụ. Khởi động với phiên bản tương thích, kiểm tra tài khoản, tồn kho và giao dịch. Các giao dịch phát sinh sau thời điểm sao lưu cần được đối soát riêng.

### Kiểm thử

```bash
python3 -m unittest -v test_app.py
python3 tools/build_assets.py --check
# Tùy chọn trên máy phát triển có Playwright và Chromium
python3 tools/smoke_ui.py
```

Đặt biến `CHROMIUM` nếu cần chỉ định file thực thi. Các bài kiểm thử dùng dữ liệu tạm. Đây vẫn là ứng dụng thử nghiệm. Không dùng hồ sơ bệnh nhân thật. Phiếu in không thay thế hóa đơn điện tử. Hệ thống chưa liên thông đơn thuốc hay xác minh tương tác thuốc.

## Phiên bản 0.3.0 — Giao diện thống nhất, thao tác ổn định

- **Bộ giao diện được build thành một file** `static/app.css`, từ các nguồn CSS có chú thích thứ tự. Không còn tải bốn stylesheet độc lập trên mỗi trang.
- **Tiếng Việt:** font hệ thống Arial / Segoe UI / Roboto / Noto Sans, không cần Google Fonts; giảm giãn chữ ở các nhãn có dấu.
- **Dashboard desktop + mobile:** điều hướng thống nhất, thanh công cụ và sidebar/bottom navigation; màn hình tải có skeleton dễ nhận biết.
- **Bán thuốc:** tìm kiếm không dấu (ví dụ `duoc` tìm được `dược`), lọc ngay không reset biểu mẫu, giữ trạng thái đơn bán khi tăng giảm số lượng, ngăn gửi lặp khi nhấn hai lần.
- **Điều hướng:** trạng thái URL `?view=...`, hỗ trợ Back/Forward, chống phản hồi bất đồng bộ từ màn hình cũ ghi đè màn hình đang xem.
- **Hộp thoại:** Escape để đóng, điều hướng Tab trong popup, trả focus về nút trước đó.
- **Chất lượng triển khai:** `tools/build_assets.py --check`, kiểm thử tích hợp, CI GitHub Actions cho Python 3.11/3.13, script deploy có sao lưu SQLite và cố gắng rollback khi thất bại.
- **Không thay đổi dữ liệu:** giữ nguyên database SQLite và API; đây vẫn là bản demo, **không phải** hệ thống đã chứng nhận GPP hay AI tư vấn lâm sàng.

Xem [Bảng QA và giới hạn phiên bản](docs/QA_RELEASE.md), [Hướng dẫn triển khai Windows](docs/DEPLOY_WINDOWS.md) và [Lịch sử thay đổi](CHANGELOG.md).


**Nền tảng quản trị và hỗ trợ ra quyết định thông minh cho nhà thuốc**

Phiên bản: **0.3.0 — Technical MVP / Design Stabilization** · Giao diện tiếng Việt · Python + SQLite + HTML/CSS/JavaScript

> **Quan trọng:** Đây là phiên bản MVP để trình diễn và phát triển sản phẩm. Không dùng với thông tin bệnh nhân thật, không phải hệ thống nhà thuốc đã được chứng nhận GPP, không kết nối trực tiếp với Bộ Y tế và **chưa cung cấp AI lâm sàng**. Mọi thông tin về thuốc, đơn kê, cảnh báo thu hồi cần được dược sĩ kiểm tra bằng nguồn có thẩm quyền.

## Bắt đầu nhanh — Windows

Cài **Python 3.10+** (khuyến nghị 3.11/3.12/3.13). Giải nén ZIP, mở CMD trong thư mục `PharmaVision-AI` và chạy:

```bat
py server.py
```

Hoặc nhấp đúp `run.bat`. Mở trình duyệt tại **http://127.0.0.1:8000**.

1. Trên trang giới thiệu, chọn **Bắt đầu miễn phí**.
2. Nhập **tên nhà thuốc, họ tên, email và mật khẩu tối thiểu 10 ký tự**.
3. Bật **dữ liệu mẫu** nếu muốn thấy ngay các sản phẩm và lô minh họa.
4. Nhấp **Tạo workspace**. Bạn sẽ tự động đăng nhập vào dashboard và có quyền quản trị viên trong nhà thuốc vừa tạo.
5. Tạo tài khoản nhân viên tại **Cài đặt & tài khoản**.

**Không có tài khoản hoặc mật khẩu mặc định.** Không cần đăng nhập bằng ChatGPT, không cần OpenAI key, không cần Node.js, không cần cài package Python cho chức năng cơ bản.

Linux/macOS:

```bash
python3 server.py
# hoặc ./run.sh
```

Truy cập:

| URL | Nội dung |
| --- | --- |
| `/` | Trang giới thiệu giải pháp (landing page) |
| `/register` | Đăng ký nhà thuốc, tạo workspace |
| `/login` | Đăng nhập bằng email/mật khẩu |
| `/app` | Workspace quản lý nhà thuốc |

Để chạy ở cổng khác: `py server.py --port 8080`.

**Quên mật khẩu:** người có quyền quản lý máy chủ có thể dừng server và chạy:

```bat
py server.py --reset-email admin@example.com
```

Đổi `admin@example.com` thành email của tài khoản cần khôi phục. Chương trình sẽ hỏi mật khẩu mới bằng cách nhập ẩn; mọi phiên cũ bị thu hồi.

## Tính năng đang hoạt động

| Nhóm | Đã triển khai trong bản MVP |
| --- | --- |
| Website giới thiệu | Hero, giới thiệu 2 giải pháp, tính năng, quy trình, bảo mật, FAQ, CTA đăng ký; responsive desktop/mobile |
| Tài khoản | Đăng ký công khai, mật khẩu băm bằng scrypt, phiên đăng nhập cookie HttpOnly, CSRF token, đổi mật khẩu, tạo nhân viên, vai trò admin/staff |
| Đa nhà thuốc | Mỗi tài khoản thuộc một workspace riêng; API lọc dữ liệu bằng `pharmacy_id` phía server, có bài kiểm thử cách ly dữ liệu |
| Smart Inventory | Thêm danh mục, hoạt chất, hàm lượng, dạng bào chế, Rx, barcode, giá, ngưỡng tồn; nhập lô và nhà cung cấp; xem tồn theo lô và HSD; kiểm kê có nhật ký |
| Xuất bán | Giỏ hàng, chọn khách, FEFO theo hạn dùng, chống xuất âm và chặn lô hết hạn/cách ly; giao dịch SQLite atomic; bắt buộc người phụ trách xác nhận; thuốc Rx yêu cầu tích xác nhận và mã đơn *do người dùng cung cấp* |
| Cảnh báo | Sắp hết hạn, tồn thấp, lô cách ly; quản trị viên nhập thông báo thu hồi nội bộ và tự động cách ly các lô trùng khớp |
| Barcode | Nhập bằng USB/manual; thử quét camera nếu trình duyệt có hỗ trợ `BarcodeDetector` |
| OCR | API nhận diện văn bản tiếng Việt/Anh qua **Tesseract cài tại máy chủ** (tùy chọn), gợi ý số lô/ngày, **không tự động ghi kho** |
| Forecast | Hồi quy Ridge theo tuần hoặc bình quân 30 ngày, có thời gian giao hàng và đệm tồn kho |
| Pharmacist Copilot | Tra cứu danh mục thuốc, hoạt chất, lô, số lượng có thể bán và trạng thái cách ly **từ DB nội bộ** |
| Smart Customer Profile | Tên, liên hệ, cờ đồng ý, ghi chú sức khỏe tự khai nếu đã đồng ý; xem lịch sử đơn mua và mã đơn; quản trị viên xóa hồ sơ |
| Theo dõi | Dashboard KPI dựa trên dữ liệu đã ghi, lịch sử bán, nhật ký thao tác, xuất CSV danh mục |

## Những tính năng **chưa triển khai**

- **AI chuyên sâu:** chưa có mô hình ML dự báo đa biến có mùa vụ/dịch tễ hoặc mô hình thực tế đã hiệu chỉnh.
- **Dữ liệu thuốc và tương tác:** chưa có bộ dữ liệu lâm sàng được thẩm định, không xác nhận tương tác, liều dùng, chống chỉ định và thay thế thuốc.
- **Hệ thống CSDL về dược Bộ Y tế và đơn thuốc điện tử:** chưa được cấp quyền kết nối/kiểm thử, không xác minh mã đơn, chưa có gửi dữ liệu liên thông.
- **Tự động lấy cảnh báo thu hồi:** bản này chỉ có thao tác nhập thủ công từ nguồn được xác minh.
- **Zalo OA:** chưa gửi thông báo/hướng dẫn hoặc nhắc lịch.
- **Chuỗi nhà thuốc nhiều chi nhánh:** hiện có nhiều workspace độc lập, chưa có vận hành đa chi nhánh trong một pháp nhân.
- **SaaS production:** chưa có HTTPS proxy, chống bot toàn diện, mã hóa dữ liệu sức khỏe ở tầng ứng dụng, kiểm thử xâm nhập, chu trình xóa/lưu trữ theo luật, backup vận hành, SSO/OAuth, quản lý tác vụ nền, billing.
- **OCR chuẩn hóa danh mục:** văn bản được trích xuất, nhưng tên thuốc, hàm lượng, lô và hạn dùng vẫn phải được người dùng xác nhận và nhập chính xác.

## OCR trên Ubuntu

```bash
sudo apt update
sudo apt install -y tesseract-ocr tesseract-ocr-vie tesseract-ocr-eng
sudo -u pharmora tesseract --list-langs
sudo systemctl restart pharmora
```

Trong **Quản lý kho → Nhập bằng ảnh OCR**, kiểm tra trạng thái tiếng Việt và tiếng Anh.
Chọn một nhãn mỗi lần. Trình duyệt thu nhỏ ảnh tối đa 24 MB trước khi gửi tới máy chủ nhà thuốc (giới hạn API 3 MB).
Chỉ gợi ý ngày đủ ngày, tháng, năm có nhãn hạn dùng. Kiểm tra số lô, hạn dùng, chọn sản phẩm và điền số lượng trước khi lưu.

## OCR trên Windows (tùy chọn)

1. Cài **Tesseract OCR** cho Windows (bản phân phối đáng tin cậy).
2. Cài đặt traineddata `vie` và `eng` (nếu có) để xử lý tiếng Việt/Anh.
3. Đảm bảo lệnh `tesseract --version` chạy được trong CMD (thêm đường dẫn cài vào `PATH`).
4. Khởi động lại `py server.py`, mở **Quản lý kho → Nhập bằng ảnh OCR**, chọn ảnh PNG/JPEG/WEBP tối đa 24 MB.
5. Đối chiếu lại số lô/hạn sử dụng với chứng từ gốc. Sau đó nhập kho thủ công.

**Lưu ý:** Trình duyệt camera thường cần `localhost` hoặc HTTPS và `BarcodeDetector` chưa có trên mọi trình duyệt. Máy quét mã vạch USB có thể nhập vào trường barcode bình thường.

## Bảo mật và kiến trúc

- Python `http.server` **chỉ dùng cục bộ**. Mặc định chỉ lắng nghe `127.0.0.1`.
- Mật khẩu được băm **scrypt có salt**; cookie session `HttpOnly`, `SameSite=Lax`, hết hạn 12 giờ. Đặt `PHARMAVISION_SECURE_COOKIE=1` **chỉ khi** phục vụ qua HTTPS.
- Mọi API thay đổi dữ liệu (ngoại trừ đăng ký/đăng nhập) yêu cầu session và **CSRF token**.
- Quyền quản trị được kiểm tra phía máy chủ (thêm nhân viên, kiểm kê, cách ly, thu hồi, xóa hồ sơ).
- `pharmacy_id` được lấy từ session trên server; không tin giá trị tenant truyền từ client.
- Mọi đơn bán được cập nhật tồn trong transaction có khóa ghi `BEGIN IMMEDIATE`, thứ tự lô theo `expires` tăng dần.
- Hành động quan trọng có dòng `audit`; **không phải immutable ledger**.
- Dữ liệu nằm trong `pharmavision.sqlite3` (tự tạo). **Không đưa file này lên Git.** Để thay đường dẫn DB: `PHARMAVISION_DB=/path/to/db.sqlite3`.
- Tra cứu nội bộ hoạt động độc lập. Chủ máy chủ có thể bật OpenRouter để phân tích câu hỏi theo tài khoản.

## Kiểm thử

```bat
py -m unittest -v test_app.py
```

Bộ kiểm thử kiểm tra đăng ký/đăng nhập, CSRF, phân quyền, cách ly nhiều nhà thuốc, nhập/xuất FEFO, chống xuất vượt tồn, thu hồi/cách ly, yêu cầu Rx, ràng buộc sự đồng ý và các trang frontend.

## Cấu trúc mã nguồn

```text
PharmaVision-AI/
├─ server.py                 # HTTP/API, SQLite, auth, kho, khách hàng, forecast, OCR
├─ static/
│  ├─ index.html             # Website giới thiệu
│  ├─ login.html             # Đăng nhập
│  ├─ register.html          # Đăng ký nhà thuốc
│  ├─ workspace.html         # Dashboard / shell
│  ├─ styles.css             # Design system responsive
│  ├─ site.js                # Landing + xác thực
│  └─ workspace.js           # UI quản trị và API calls
├─ legacy/                   # Bản giao diện Pharmora cũ để đối chiếu (không chạy)
├─ test_app.py               # Kiểm thử API
├─ docs/ARCHITECTURE.md      # Kiến trúc và quy trình dữ liệu
├─ docs/ROADMAP.md           # Mô-đun tiếp theo
├─ run.bat / run.sh          # Khởi động nhanh
└─ .gitignore
```

## Tài liệu pháp lý để định hướng phát triển

Những văn bản dưới đây là **tài liệu tham chiếu và yêu cầu cần đánh giá**, không đồng nghĩa hệ thống đã đạt chứng nhận hay đã liên thông:

- [Thông tư 11/2025/TT-BYT của Bộ Y tế](https://dav.gov.vn/images/upload_file/2025/thong-tu-11_2025_tt_bytsigned_1747821215.pdf): cập nhật quy định quản lý cơ sở bán lẻ thuốc và yêu cầu dữ liệu.
- [Quyết định 522/QĐ-TTYQG (18/12/2025), tài liệu đặc tả API CSDL về dược](https://www.nhic.vn/cong-bo-tai-lieu-ky-thuat-dac-ta-api-he-thong-co-so-du-lieu-ve-duoc/): kiến trúc tích hợp cần xây ở giai đoạn triển khai được cấp quyền.
- [Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15](https://vanban.chinhphu.vn/?docid=214590&pageid=27160), hiệu lực 01/01/2026: cần đánh giá phạm vi, mục đích, sự đồng ý, bảo vệ và vòng đời dữ liệu.

## Nâng cấp từ source Pharmora trước đó

Bản này là **thiết kế lại thành đa nhà thuốc**, không ghi đè trực tiếp schema SQLite/JSON phiên bản Pharmora cũ. Giao diện cũ được lưu trong `legacy/` để tham khảo. Nếu có dữ liệu thực cần chuyển, phải viết và kiểm thử quy trình migration riêng; **không** copy file `pharmora.sqlite3` vào project mới.

**Không triển khai công khai trên Internet hoặc dùng để điều hành nhà thuốc thật khi chưa qua đánh giá kỹ thuật, an toàn thông tin, quy trình dược và pháp lý.**


## Triển khai trên VPS Windows, HTTPS và cập nhật từ GitHub

Tài liệu chi tiết với các lệnh **SSH, cài Python, tải ZIP khi chưa có Git, Cloudflare DNS, Caddy, HTTPS, kiểm tra lỗi 502/522 và cập nhật**: **[Hướng dẫn triển khai Windows Server](docs/DEPLOY_WINDOWS.md)**.

**Truy cập demo:** https://pharmavision.hieuds.com (phụ thuộc trạng thái VPS và Cloudflare; URL không đồng nghĩa dịch vụ luôn sẵn sàng).

### Cập nhật sau khi push lên GitHub (VPS không cài Git)

Trước khi cập nhật, **dừng Python trong terminal đang chạy bằng Ctrl+C**; không dừng Caddy. Dữ liệu SQLite phải được sao lưu và không được ghi đè bằng ZIP GitHub.

```powershell
# Trên máy cá nhân:
ssh Administrator@103.77.172.235
# Nếu SSH mở CMD, gõ: powershell

# Trên VPS, trong PowerShell:
Invoke-WebRequest "https://raw.githubusercontent.com/ngochieu1762005/Pharmora-/main/deploy.ps1" -OutFile "C:\web\deploy.ps1"
& "C:\web\deploy.ps1"

# Khi kiểm thử và cập nhật thành công, khởi động lại Python:
cd C:\web\pharmora
$env:PHARMAVISION_SECURE_COOKIE="1"
& "C:\Program Files\Python313\python.exe" server.py
```

**Caddy không cần khởi động lại khi chỉ đổi code Python/HTML/CSS/JS.** Khi sửa Caddyfile, dùng `C:\caddy\caddy.exe validate --config C:\caddy\Caddyfile` và `C:\caddy\caddy.exe reload --config C:\caddy\Caddyfile`. Bản demo đang chạy thủ công từ SSH chưa tự khởi động 24/7.

### Giao diện điện thoại

- `static/mobile.css`: tinh chỉnh bố cục landing, xác thực, workspace, bảng thẻ, modal, các nút cảm ứng và chiều rộng màn hình nhỏ mà không thay giao diện desktop.
- `static/mobile.js`: bổ sung đóng menu bằng Escape/chạm bên ngoài; ngăn cuộn nền khi mở drawer/modal; gắn nhãn cột cho bảng được dựng động.
- Màn bán thuốc không còn dựng lại toàn bộ trang mỗi lần gõ tìm kiếm, giảm tình trạng mất focus/bàn phím; duy trì lựa chọn khách hàng và xác nhận khi cập nhật giỏ hàng.
- Kiểm thử thủ công khuyến nghị tại 360px, 390px, 768px, iOS Safari và Android Chrome. **Chưa thể xác nhận mọi thiết bị thực tế đều hết lỗi** chỉ từ kiểm tra mã nguồn.

> **Cảnh báo:** Đây vẫn là Local MVP chưa được đánh giá bảo mật để dùng với dữ liệu nhà thuốc/bệnh nhân thật. Không coi HTTPS là bằng chứng ứng dụng đã đủ an toàn cho production.


## Thiết kế Mobile 2.0

Giao diện mới dành riêng cho điện thoại và tablet (rộng không quá 900px), trong khi desktop giữ nguyên:

- Trang giới thiệu: header và menu điều hướng dễ chạm; hero, thẻ giải pháp, dashboard minh họa bố trí một cột cho điện thoại.
- Đăng nhập/đăng ký: biểu mẫu rõ ràng, ô nhập 16px tránh Safari iPhone tự zoom, vùng chạm lớn.
- Workspace: thanh điều hướng 5 mục cố định phía dưới (Tổng quan / Kho / Bán thuốc / Trợ lý / Khác), có menu đầy đủ kiểu drawer và nút đóng.
- Bảng: hiển thị dạng thẻ hai cột trên điện thoại, có nhãn từng trường; modal dạng bottom sheet, có hỗ trợ safe area.
- Các thay đổi giữ nguyên API, dữ liệu và cơ chế đăng nhập bằng tài khoản; không cần cài thư viện mới.

Các file liên quan: `static/mobile.css`, `static/mobile.js`, `static/workspace.html`. Nên kiểm thử với viewport 320, 360, 390, 430 và 768px, trên Chrome Android và Safari iOS. Các chỉnh sửa chưa đồng nghĩa đã được kiểm thử trên mọi điện thoại thực tế.

### Cập nhật trên VPS Windows đang chạy services

Sau khi push GitHub, SSH vào VPS và trong PowerShell chạy:

```powershell
Stop-Service PharmoraBackend
Invoke-WebRequest "https://raw.githubusercontent.com/ngochieu1762005/Pharmora-/main/deploy.ps1" -OutFile C:\web\deploy.ps1
& C:\web\deploy.ps1
Start-Service PharmoraBackend
Get-Service PharmoraBackend,CaddyWeb
```

Giữ `CaddyWeb` đang chạy; không mở thêm `python server.py` hoặc `caddy.exe run` song song với dịch vụ NSSM. Kiểm tra bằng điện thoại qua HTTPS sau khi cập nhật. Chỉ sử dụng dữ liệu thử nghiệm, không dùng hồ sơ bệnh nhân thật.


## Thiết kế giao diện 3.0 — Desktop và Mobile

Bộ giao diện mới sử dụng **hệ thống thiết kế thống nhất** cho website giới thiệu, đăng ký/đăng nhập và toàn bộ không gian quản lý nhà thuốc. Bản nâng cấp chỉ tác động **HTML/CSS/JavaScript phía trình duyệt**, không thay đổi bảng SQLite, API, cơ chế đăng nhập hoặc quyền quản trị.

- **Desktop:** sidebar dễ quan sát hơn, header có tìm kiếm nhanh `Ctrl+K` và thao tác tạo đơn bán; KPI, biểu đồ, danh sách thuốc, bảng dữ liệu và form dùng cùng ngôn ngữ màu sắc, khoảng cách và trạng thái.
- **Mobile/tablet:** bố cục được tinh chỉnh riêng tại 900px/640px, thanh điều hướng phía dưới và menu mở rộng, bảng dữ liệu dạng thẻ, popup nhập liệu có vùng an toàn cho điện thoại.
- **Landing page:** cải thiện phân cấp thông tin, minh họa dashboard, thẻ giải pháp, FAQ và CTA.
- **Authentication:** nâng cấp trang đăng nhập/đăng ký, cỡ chữ, vùng bấm, khả năng nhận biết focus và thông báo lỗi.
- **Khả năng sử dụng:** hỗ trợ giảm chuyển động khi người dùng bật Reduce Motion, cải thiện focus bàn phím; ô tìm kiếm nhanh hỗ trợ bàn phím hoặc cảm ứng.
- **Không thêm package hoặc CDN JavaScript**; chỉ sử dụng font chữ Google hiện có.

Tệp triển khai: `static/design.css`, `static/design.js`, các trang HTML và các route static mới trong `server.py`.

Để deploy lên VPS đang chạy NSSM services, chạy PowerShell theo đúng thứ tự và chỉ khởi động lại backend sau khi script cập nhật kiểm thử thành công:

```powershell
Stop-Service PharmoraBackend
Invoke-WebRequest "https://raw.githubusercontent.com/ngochieu1762005/Pharmora-/main/deploy.ps1" -OutFile "C:\web\deploy.ps1"
& "C:\web\deploy.ps1"
Start-Service PharmoraBackend
Get-Service PharmoraBackend,CaddyWeb
```

Không dừng `CaddyWeb` khi chỉ thay mã nguồn ứng dụng. Sau deploy, kiểm tra từ điện thoại và desktop; **chưa thể xác nhận hiển thị trên mọi thiết bị thực nếu chưa kiểm thử trực tiếp bằng trình duyệt**. Dự án vẫn là bản thử nghiệm kỹ thuật, không đưa dữ liệu bệnh nhân thật vào.


## Typography & iconography — Be Vietnam Pro + SVG

PharmaVision dùng **Be Vietnam Pro** cho toàn bộ trang chủ, đăng nhập/đăng ký, sidebar, dashboard, bảng kho, giỏ hàng, popup và trình bày trên điện thoại. Font có bộ glyph tiếng Việt, giúp hiển thị đúng dấu tiếng Việt (ví dụ **“Tiếng Việt: Đường, Trường, Dược sĩ, Ngưỡng, Quản lý, Viễn, Hướng dẫn, Cộng đồng, Ổn định, Ứng dụng”**). Bộ font được nạp qua Google Fonts ở các trọng lượng 400/500/600/700/800, có `display=swap` và fallback `Segoe UI`, `Noto Sans`, Arial, sans-serif khi mạng chặn Google Fonts. File HTML giữ UTF-8.

Icon sử dụng SVG `currentColor`, viewBox 24×24, stroke bo tròn đồng nhất, không sử dụng icon font hoặc emoji hệ thống làm icon điều hướng. Các ký hiệu văn bản cũ trong sidebar, KPI, cảnh báo, biểu tượng tác vụ, landing page được thay thế khi tải trang, kể cả nội dung workspace được render động. Hệ thống vẫn giữ được chức năng khi script bổ trợ không tải.

- `static/typography.css`: font, cỡ chữ, khoảng dòng, icon CSS cho desktop/tablet/mobile.
- `static/icons.js`: bộ icon SVG, không gọi CDN script, không cần Node.js.
- `THIRD_PARTY_NOTICES.md`: thông tin nguồn gốc và giấy phép font / hệ icon.

### Checklist xem trên thiết bị thực

1. Kiểm tra trang chủ, đăng nhập, đăng ký, kho, bán thuốc, dự báo, khách hàng, tài khoản.
2. Kiểm tra chữ tiếng Việt đậm và thường: **“Tiếng Việt – Đường – Trường – Dược sĩ – Chữ ữ, ự, ễ, ỗ, ẳ, ộ”** trên Windows, Android Chrome và iPhone Safari.
3. Kiểm tra icon trong sidebar, các nút thêm thuốc, chuyển trang, báo động và bảng; không còn các ô vuông thay thế cho icon.
4. Kiểm tra font tải chậm hoặc không có mạng đến Google Fonts: fallback của hệ điều hành vẫn hiển thị được tiếng Việt.

**Triển khai:** GitHub chỉ cập nhật mã nguồn, không tự deploy đến VPS. Sau khi push, trong PowerShell trên VPS chạy `Stop-Service PharmoraBackend`, tải `deploy.ps1` từ GitHub, chạy script, rồi `Start-Service PharmoraBackend` khi script báo thành công. Không dừng `CaddyWeb` và không chạy `server.py` thủ công trùng cổng.


### Khắc phục lỗi chữ tiếng Việt trên toàn trang (font hệ thống)

Bản cập nhật tiếp theo **ngừng tải Google Fonts** và chuyển sang `Arial, Segoe UI, Roboto, Noto Sans, sans-serif` để giảm nguy cơ lỗi font, mất dấu hoặc tải web font không đủ glyph tiếng Việt. Font được sử dụng thống nhất cho trang chủ, tài khoản và workspace; không yêu cầu Internet để tải font riêng. Điều chỉnh `font-weight` về 600/700 cho nhãn và tiêu đề chính, bỏ giãn chữ quá lớn ở `02 / NĂNG LỰC NỀN TẢNG` và các nhãn tương tự, hạn chế chữ tiếng Việt bị rời dấu trên trình duyệt Windows và điện thoại. Icon SVG vẫn được giữ nguyên.

Tệp thay đổi: `static/typography.css`, `static/styles.css`, `static/index.html`, `static/login.html`, `static/register.html`, `static/workspace.html`. Sau khi deploy cần **tải lại trang bằng Ctrl+Shift+R** hoặc mở tab ẩn danh. Chưa xác minh trên tất cả thiết bị thật.


**Font hiện hành:** Bộ font hệ thống Arial / Segoe UI / Roboto / Noto Sans đã thay cho Be Vietnam Pro. Các hướng dẫn mô tả Be Vietnam Pro ở các mục lịch sử trước đây không còn áp dụng; xem mục Khắc phục lỗi chữ tiếng Việt bên trên.


## Cập nhật 0.3.0 trên VPS có Windows Services

Lệnh mới tự kiểm tra, sao lưu, dừng/khởi động lại **PharmoraBackend** nếu dịch vụ đang chạy, và kiểm tra trạng thái qua API. Bạn không cần dừng Caddy hay chạy Python thủ công:

```powershell
ssh Administrator@103.77.172.235
# Trên VPS, chuyển sang PowerShell nếu SSH vào CMD.
Invoke-WebRequest "https://raw.githubusercontent.com/ngochieu1762005/Pharmora-/main/deploy.ps1" -OutFile "C:\web\deploy.ps1"
& "C:\web\deploy.ps1"
Get-Service PharmoraBackend,CaddyWeb
```

**Nếu trước khi deploy bạn đã tự dừng PharmoraBackend, script sẽ giữ dịch vụ ở trạng thái dừng; hãy chạy `Start-Service PharmoraBackend` sau khi script báo thành công.** Thư mục backup: `C:\web\backups\<timestamp>`. SQLite, file `.env` và thư mục tải lên không bị ghi đè. Khi giao diện cũ vẫn còn, thử `Ctrl+Shift+R` hoặc cửa sổ ẩn danh.

Thay đổi CSS tại các file nguồn `static/styles.css`, `static/mobile.css`, `static/design.css`, `static/typography.css`, `static/polish.css`, rồi chạy `python tools/build_assets.py` để cập nhật `static/app.css`. CI yêu cầu file tổng hợp này đồng bộ với nguồn.

## Vận hành quầy và đối soát

- Khi nhập hàng, chọn đơn vị bán nhỏ nhất đã khai báo. Ví dụ nhập 2 hộp, mỗi hộp 30 viên với giá 60.000 đ/hộp thì điền 2, 30 và 60.000. Kiểm tra dòng xem trước phải hiện 60 viên, tổng 120.000 đ. Không đổi tên đơn vị đang có tồn để thay thế việc quy đổi.
- OCR đọc tối đa 6 ảnh mỗi lượt, một nhãn mỗi ảnh. Mở lại OCR trong cùng trang để chọn ảnh tiếp theo. Kiểm tra thủ công từng lô trước khi lưu và xóa danh sách ảnh sau khi xong.
- Ba giỏ tạm tồn tại trong bộ nhớ của tab. Tải lại trang sẽ mất giỏ. Phải kiểm tra lại tồn khi bán. Thẻ và chuyển khoản ghi nhận phương thức do nhân viên xác nhận, chưa tích hợp ngân hàng.
- Chỉ quản trị viên được hủy đơn chưa giao từ phiếu bán hàng. Hệ thống hoàn số lượng vào đúng lô, giữ nguyên trạng thái cách ly, ghi nhật ký và loại đơn khỏi báo cáo bán. Tiền cần xử lý riêng. Không dùng để nhận lại thuốc đã giao.
- Để in K58/K80, chọn khổ phiếu trên web và chọn đúng cuộn giấy trong trình điều khiển máy in. Kiểm tra bản in thử.
- Báo cáo quản trị dùng giá vốn bình quân lô làm tròn đến đồng tại lúc bán. Giá 0 được coi là thiếu. Đơn cũ thiếu giá vốn sẽ làm ẩn lãi kỳ đó. Giá trị nhập theo nhà cung cấp chỉ gồm các lượt có bản ghi giá từ phiên bản này. Hàng tồn tính ở thời điểm xem. Ghi chi phí theo ngày máy chủ, tránh ghi trùng tiền nhập hàng đã tính trong giá vốn.

### Sao lưu tự động trên Ubuntu

Dành cho cấu hình chuẩn ở /opt/Pharmora với SQLite tại /var/lib/pharmora/pharmavision.sqlite3.
Chạy sau khi cập nhật thành công bằng tài khoản root.

```bash
cd /opt/Pharmora &&
install -m 0644 tools/pharmora-backup.{service,timer} /etc/systemd/system/ &&
systemctl daemon-reload &&
systemctl start pharmora-backup.service &&
systemctl enable --now pharmora-backup.timer &&
systemctl list-timers pharmora-backup.timer
```

Lịch chạy 02:30 giờ Việt Nam. Giữ 14 bản gần nhất tại /var/backups/pharmora/daily sau khi kiểm tra toàn vẹn. Bản chụp trước mỗi lần nâng cấp được lưu riêng. Kiểm tra dung lượng ổ đĩa, sao chép bản dự phòng sang nơi lưu trữ an toàn khác và thử phục hồi trên máy riêng định kỳ. Xem kết quả bằng `journalctl -u pharmora-backup.service`.

Chạy kiểm thử trình duyệt với Playwright, Chromium và Tesseract có dữ liệu tiếng Anh bằng `TEST_OCR=1 python3 tools/smoke_ui.py`.
