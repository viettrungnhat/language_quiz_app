# Tùy chọn giọng đọc Google TTS Standard

Trong ứng dụng, mở **Cài đặt API** để chọn giọng riêng cho tiếng Việt, Trung, Nhật và Anh. Mỗi ngôn ngữ có bốn giọng Standard và bốn giọng WaveNet (mỗi nhóm gồm hai giọng nữ, hai giọng nam), cùng lựa chọn **Google tự chọn**. Nút **Nghe thử** phát một câu mẫu bằng giọng đang chọn.

Ứng dụng mặc định dùng giọng Standard cho cả bốn ngôn ngữ. Lựa chọn được lưu trong `user_settings.json`. Khi Google Cloud TTS đọc bài, ứng dụng gửi tên giọng đã chọn. Nếu Cloud TTS gặp lỗi, ứng dụng vẫn chuyển sang gTTS như trước; gTTS không hỗ trợ lựa chọn tên giọng này.

Nghe thử gửi yêu cầu tổng hợp âm thanh tới Google Cloud TTS và cần `GOOGLE_TTS_API_KEY` được cấu hình trong `.env`. Việc sử dụng Cloud TTS tuân theo billing của Google Cloud project. Bảng giá hiện hành liệt kê Standard ở mức 4 triệu ký tự miễn phí mỗi tháng, sau đó US$4 cho mỗi triệu ký tự. Bảng giá hiện tại cũng liệt kê WaveNet cùng mức đơn giá này, nên Standard không rẻ hơn WaveNet theo đơn giá ký tự; Standard có đơn giá thấp hơn Neural2 và Chirp 3 HD.

Danh sách và mã giọng được chọn từ tài liệu chính thức: [Google Cloud TTS supported voices](https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types). Xem mức phí hiện hành tại [Google Cloud TTS pricing](https://cloud.google.com/text-to-speech/pricing).
