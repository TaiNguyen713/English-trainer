ENGLISH DAILY TRAINER — Windows

1. Giải nén thư mục zip, bấm đúp EnglishDailyTrainer.exe.
   - Windows có thể hiện "Windows protected your PC" (file chưa ký số).
     Bấm "More info" -> "Run anyway".
   - Một cửa sổ đen (console) mở ra và trình duyệt tự mở http://localhost:8000.
     Đóng cửa sổ đen là tắt app.
2. Lần đầu: vào trang "Settings" trong app, dán OpenAI API key (sk-...) rồi bấm Save.
   Key chỉ được lưu trên máy bạn, trong %LOCALAPPDATA%\EnglishDailyTrainer\.env,
   không bao giờ gửi lên Git. Không cần mở lại app.
   Chưa có key: bài ngữ pháp, thẻ ôn tập và tìm kiếm sách vẫn dùng được; vòng nghe-nói-chấm
   (giọng đọc, ghi âm, chấm bài) cần key.
3. Dữ liệu (tiến độ, bản ghi âm, sách) nằm trong %LOCALAPPDATA%\EnglishDailyTrainer\data.
   Muốn sao lưu thì copy thư mục này. Xoá file exe không làm mất dữ liệu.

Ghi âm: trình duyệt sẽ hỏi quyền microphone ở lần đầu, hãy bấm Allow.
Mọi thứ chạy trên máy bạn (127.0.0.1), chỉ gọi OpenAI khi dùng AI.
