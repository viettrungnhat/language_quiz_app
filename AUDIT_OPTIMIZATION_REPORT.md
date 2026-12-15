# Audit và tối ưu Language Quiz App

Ngày audit: 2026-07-31

## Kết luận

Kiến trúc hiện tại phù hợp cho ứng dụng Windows local, nhưng repo đã phát triển theo kiểu tích lũy: có nhiều entry point GUI, nhiều script đóng gói cũ và các tính năng tùy chọn bị kéo vào cùng một executable. Bản phát hành nên dùng `gui_main_v2_new.py` và profile `LanguageQuizApp_Lite.spec`.

## Phát hiện chính

| Hạng mục | Trạng thái | Nhận xét |
|---|---|---|
| Luồng quiz/chấm điểm | Hợp lý | `quiz_engine.py`, `scorer.py`, `data_loader.py` tách tương đối rõ |
| Giao diện | Cần giữ một entry point | `gui_main.py`, `gui_main_v2.py` và `gui_main_v2_new.py` cùng tồn tại; bản mới là entry point phát hành |
| Dữ liệu | Chạy local được | Excel/SQLite phù hợp cho portable; không nên đưa database cá nhân vào bản phát hành |
| Dependency | Trước đây quá nặng | Camera, AWS, Whisper/OpenAI và voice bị quét vào executable dù là tùy chọn |
| Đóng gói cũ | Rườm rà | Hai spec và script portable cũ copy cả source/docs/dependency không cần thiết |
| Bảo mật | Có rủi ro | Không nhúng `.env`/AWS credentials vào executable hoặc gói chia sẻ |
| Frozen paths | Đã sửa | Dữ liệu người dùng được lưu cạnh EXE, không mất khi one-file giải nén vào thư mục tạm |

## Thay đổi đã thực hiện

- Thêm `APP_DIR` cho chế độ PyInstaller trong GUI, voice module và hai database manager.
- Tách dependency thành `requirements.txt` tối thiểu và `requirements-optional.txt`.
- The Lite spec excludes camera, microphone STT, Whisper/OpenAI, and heavy data packages; the Voice build uses Google Cloud TTS with gTTS fallback.
- Nhúng Tcl/Tk trực tiếp và thêm `tk_runtime_hook.py` vì Python environment hiện tại không được PyInstaller nhận diện Tcl/Tk tự động.
- Do not bundle `.env`; keep the Google TTS API key and optional Discord webhook local to the user.

## Kết quả build

- EXE cũ: khoảng 354.75 MB.
- EXE Lite mới: khoảng 23.32 MB.
- Smoke test: EXE khởi chạy, tiến trình GUI sống qua 8 giây kiểm tra.
- Hash SHA-256 của build hiện tại được ghi trong kết quả bàn giao cuối cùng.

## Giới hạn có chủ ý của bản Lite

The Lite build focuses on local quiz, Excel, SQLite, and UI features. The Voice build uses Google Cloud TTS when `GOOGLE_TTS_API_KEY` is set, with gTTS fallback.

## Việc chưa nên làm ngay

Không nên xóa hàng loạt các GUI/script cũ trong cùng lần thay đổi này vì chúng có thể đang được dùng để chuyển đổi dữ liệu hoặc phục hồi phiên bản. Sau khi xác nhận bản Lite ổn định, có thể chuyển chúng vào thư mục `legacy/` trong một commit riêng.
