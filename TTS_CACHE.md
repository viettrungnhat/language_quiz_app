# Bộ nhớ đệm âm thanh TTS

Ứng dụng lưu âm thanh TTS đã tổng hợp thành công trên máy để phát lại mà không gửi yêu cầu mới tới Google Cloud TTS hoặc gTTS. Bộ nhớ đệm dùng chung cho đọc câu hỏi, flashcard, luyện phát âm và nút nghe thử giọng.

Khóa bộ nhớ đệm gồm nội dung văn bản, ngôn ngữ, dịch vụ tổng hợp, giọng đọc và tốc độ. Vì vậy, đổi giọng hoặc tốc độ sẽ tạo một bản âm thanh riêng. Cả âm thanh gTTS dự phòng cũng được lưu sau lần tổng hợp thành công đầu tiên.

## Vị trí và dung lượng

Trên Windows, tệp được lưu trong thư mục người dùng LocalAppData tại LanguageQuizApp/tts. Trên các hệ điều hành khác, ứng dụng dùng thư mục cache chuẩn của người dùng.

Cache tự dọn các tệp ít được dùng gần đây khi vượt quá 256 MiB, rồi giảm dung lượng về khoảng 192 MiB. Việc dọn được kiểm tra theo đợt ghi mới, không ảnh hưởng đến việc phát âm thanh nếu thư mục cache không ghi được.

Để xóa cache thủ công trên Windows, đóng ứng dụng rồi xóa thư mục LanguageQuizApp/tts trong LocalAppData. Lần phát tiếp theo sẽ tổng hợp và lưu lại âm thanh cần thiết.

## Khi dịch vụ lỗi

Ứng dụng chỉ chuyển sang gTTS khi bước tổng hợp Google Cloud TTS thất bại. Nếu Cloud TTS đã tạo âm thanh nhưng máy gặp lỗi phát, ứng dụng báo phát thất bại và không gọi thêm gTTS; điều này tránh gửi thêm yêu cầu mạng cho một lỗi nằm ở thiết bị phát.
