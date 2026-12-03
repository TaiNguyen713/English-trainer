ENGLISH DAILY TRAINER — Windows

1. Giải nén thư mục zip, bấm đúp EnglishDailyTrainer.exe.
   - Windows có thể hiện "Windows protected your PC" (file chưa ký số).
     Bấm "More info" -> "Run anyway".
   - Một cửa sổ đen (console) mở ra và trình duyệt tự mở http://localhost:8000.
     Đóng cửa sổ đen là tắt app.
2. Lần đầu: mở file cài đặt  %LOCALAPPDATA%\EnglishDailyTrainer\.env  bằng Notepad,
   dán OPENAI_API_KEY=... rồi lưu, đóng và mở lại app.
   Không có key thì bài học vẫn mở nhưng giọng đọc, chấm bài và AI không hoạt động.
3. Dữ liệu (tiến độ, bản ghi âm, sách) nằm trong %LOCALAPPDATA%\EnglishDailyTrainer\data.
   Muốn sao lưu thì copy thư mục này. Xoá file exe không làm mất dữ liệu.

Ghi âm: trình duyệt sẽ hỏi quyền microphone ở lần đầu, hãy bấm Allow.
Mọi thứ chạy trên máy bạn (127.0.0.1), chỉ gọi OpenAI khi dùng AI.
