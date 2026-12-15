# Bản Voice dùng cho cá nhân

Bản nên dùng là `LanguageQuizApp_Portable_Voice`.

The Voice build keeps microphone/STT and pygame playback. TTS uses Google Cloud Text-to-Speech when `GOOGLE_TTS_API_KEY` is set in `.env`, then falls back to gTTS if the Cloud request fails. Both services require internet. The `.env` file also supports the optional Discord webhook.

Kích thước EXE khoảng 86 MB. Camera/OpenCV và OpenAI/Whisper không được đóng gói vì không thuộc luồng microphone/phát âm chính.
