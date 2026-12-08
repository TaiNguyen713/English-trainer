# Học trên điện thoại, tablet và laptop

Một máy chủ chạy app (giữ database, bản ghi âm, API key). Mọi thiết bị chỉ cần mở trình duyệt vào cùng một địa chỉ nên **tiến độ dùng chung**. Có hai điều kiện bắt buộc:

1. **HTTPS.** Trình duyệt chỉ cho ghi âm khi trang là `localhost` hoặc HTTPS. `http://192.168.x.x` sẽ **không ghi âm được** trên điện thoại và iPad.
2. **Mật khẩu** (`APP_PASSWORD`) khi app có thể truy cập từ ngoài laptop, để không ai khác dùng được API key của bạn.

Trong `.env` đặt tối thiểu: `OPENAI_API_KEY=...` và `APP_PASSWORD=<mật khẩu dài>`. Cookie đăng nhập sống 30 ngày. Đổi mật khẩu sẽ đăng xuất mọi thiết bị.

## Cách A (khuyến nghị): laptop làm máy chủ + Tailscale
Riêng tư, miễn phí cho cá nhân, không cần mua domain hay mở cổng router. Nhược điểm: laptop phải bật và chạy app khi bạn học.

1. Cài Tailscale trên laptop, điện thoại, iPad và đăng nhập cùng một tài khoản.
2. Trong trang quản trị Tailscale: bật **MagicDNS** và **HTTPS Certificates**.
3. Trên laptop: `python -m uvicorn backend.app.main:app_factory --factory --port 8000`
4. Trên laptop: `tailscale serve --bg 8000` (cú pháp có thể khác giữa các phiên bản, xem `tailscale serve --help`). Nó in ra địa chỉ dạng `https://<tên-máy>.<tailnet>.ts.net`.
5. Mở địa chỉ đó trên mọi thiết bị.

## Cách B: thử nhanh qua Cloudflare Tunnel
`cloudflared tunnel --url http://localhost:8000` cho một địa chỉ `https://….trycloudflare.com` tạm thời. Địa chỉ này **công khai trên internet**, nên bắt buộc đặt `APP_PASSWORD`. Chỉ nên dùng để thử.

## Cách C: máy chủ chạy 24/7 (VPS + Docker + HTTPS tự động)
Cần một VPS nhỏ (khoảng 5 USD/tháng) và một tên miền trỏ về VPS, mở cổng 80 và 443.
```bash
git clone https://github.com/TaiNguyen713/English-trainer.git && cd English-trainer
cp .env.example .env     # điền OPENAI_API_KEY, APP_PASSWORD, DOMAIN=english.example.com
docker compose up -d --build
```
Caddy tự lấy chứng chỉ HTTPS. Dữ liệu nằm trong volume `app-data`. Sao lưu: `docker compose cp app:/data ./backup` (làm định kỳ).

## Cách D: đưa lên web (dùng mọi nơi, không cần bật laptop)
Repo đã có sẵn cấu hình cho **Render** (`render.yaml`) và **Fly.io** (`fly.toml`). Ở chế độ web (`REQUIRE_AUTH=true`) app **từ chối khởi động nếu chưa đặt `APP_PASSWORD`**, để không ai vào được và dùng key OpenAI của bạn.

**Render (dễ nhất, bấm trên web):**
1. Đăng ký render.com và kết nối tài khoản GitHub.
2. *New +* → *Blueprint* → chọn repo `English-trainer`. Render đọc `render.yaml`.
3. Khi được hỏi, dán `OPENAI_API_KEY`. `APP_PASSWORD` được Render tự tạo ngẫu nhiên: xem ở tab *Environment* của dịch vụ.
4. Đợi deploy xong rồi mở địa chỉ `https://…onrender.com`, đăng nhập bằng `APP_PASSWORD`, rồi *Thêm vào Màn hình chính* trên điện thoại/iPad.
- Cần gói trả phí vì tiến độ, bản ghi âm và sách phải nằm trên ổ đĩa lâu dài (`/data`). Gói miễn phí không có ổ đĩa và tự ngủ, nên mất dữ liệu. Xem bảng giá hiện hành của Render (thường vài USD đến khoảng 10 USD mỗi tháng).

**Fly.io:** làm theo 3 dòng lệnh ở đầu `fly.toml` (`fly launch`, `fly volumes create`, `fly secrets set …`, `fly deploy`).

**Về key trên web:** key nằm trong biến môi trường bí mật của nhà cung cấp, không nằm trong Git. Muốn đổi key, hãy đổi ở bảng điều khiển của Render/Fly (biến môi trường luôn được ưu tiên hơn trang Settings sau khi khởi động lại). Trang Settings vẫn dùng được nhưng thay đổi có thể bị biến môi trường ghi đè.

**Giới hạn:** đây là app **một người học**: một mật khẩu, một bộ tiến độ chung. Nếu hai người dùng chung địa chỉ thì họ dùng chung tiến độ và chung chi phí OpenAI. Chưa có tài khoản riêng cho từng người.

## iPhone (Safari) — checklist
1. Tailscale (App Store) đăng nhập cùng tài khoản với máy tính, bật VPN trong app.
2. Mở địa chỉ `https://….ts.net` bằng **Safari** (không phải trình duyệt nhúng trong app khác).
3. Lần đầu bấm ghi âm → **Cho phép** micro. Nếu lỡ chọn Không cho phép: Cài đặt → Safari → Micro (hoặc Cài đặt → Quyền riêng tư → Micro) → bật lại.
4. Bấm **Play** để nghe câu hỏi (iOS chỉ phát âm thanh sau khi bạn chạm). Công tắc im lặng (silent switch) và âm lượng đa phương tiện có thể làm không nghe thấy gì.
5. Muốn mở toàn màn hình: Chia sẻ → *Thêm vào Màn hình chính*. Nếu app đó hỏi lại quyền micro mỗi lần, dùng thẳng Safari.

## Cài như một ứng dụng (PWA)
- **iPhone/iPad (Safari):** Chia sẻ → *Thêm vào Màn hình chính*.
- **Android (Chrome):** menu ⋮ → *Cài đặt ứng dụng*.
- **Laptop (Chrome/Edge):** biểu tượng cài đặt ở thanh địa chỉ.

Lần đầu bấm ghi âm, trình duyệt sẽ hỏi quyền microphone. Cho phép. Trên iOS, app đã thêm vào Màn hình chính có thể hỏi lại quyền mỗi lần mở; nếu phiền, dùng thẳng Safari.

## Đã kiểm tra và chưa kiểm tra
- Đã kiểm tra: đăng nhập/đăng xuất, giới hạn thử mật khẩu, bố cục trên iPhone 13, iPad và laptop (giả lập), service worker và manifest, không tràn ngang, nút bấm đủ lớn.
- **Chưa kiểm tra:** việc deploy thật lên Render/Fly (cần tài khoản của bạn; mình chỉ chạy thử lệnh khởi động của container ở máy cục bộ), Docker/Compose/Caddy (môi trường dựng code không có Docker), lệnh Tailscale/Cloudflare, ghi âm trên iPhone/iPad thật (chỉ giả lập trình duyệt). Hãy thử một buổi ngắn trên thiết bị thật trước khi phụ thuộc vào nó.
- App cần mạng để học (AI, TTS, ghi âm gửi lên server). Service worker chỉ giúp mở giao diện nhanh, không chạy offline.
