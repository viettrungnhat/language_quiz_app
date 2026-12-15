#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Voice Quiz module using Google Cloud TTS with gTTS fallback + Whisper (OpenAI).
"""

import os
import io
import json
import base64
import tempfile
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from typing import Tuple, Optional
from difflib import SequenceMatcher
import threading
try:
    from gtts import gTTS
except ImportError:
    gTTS = None

try:
    import speech_recognition as sr
except ImportError:
    sr = None

try:
    import openai
except ImportError:
    openai = None

try:
    import pygame
except ImportError:
    pygame = None

try:
    import winsound
except ImportError:
    winsound = None

class VoiceManager:
    """Quản lý Google TTS và speech-to-text."""
    
    def __init__(self):
        # Google TTS
        self.gtts_available = gTTS is not None
        
        # Speech Recognition
        self.recognizer = sr.Recognizer() if sr else None
        if self.recognizer:
            # ⚠️ QUAN TRỌNG: Cố định energy_threshold (không auto-adjust)
            # Giảm energy_threshold để nhạy hơn (mặc định 300, thấp = nhạy hơn)
            # Giá trị: 2-5 = cực kỳ nhạy (nghe cả tiếng nhỏ), 10-20 = nhạy vừa
            self.recognizer.energy_threshold = 3  # Giảm từ 5 xuống 3 để nhạy hơn
            self.recognizer.dynamic_energy_threshold = False  # KHÔNG auto-adjust
            print(f"[OK] STT Energy Threshold: {self.recognizer.energy_threshold} (ultra-sensitive - improved recognition)")


        
        # Pygame cho audio playback
        self.pygame_available = pygame is not None
        if self.pygame_available:
            try:
                pygame.mixer.init()
            except Exception as e:
                print(f"[WARN] Pygame init error: {e}")
                self.pygame_available = False
    
    @staticmethod
    def list_microphones():
        """List all available microphones"""
        try:
            if not sr:
                return []
            
            mics = []
            for i, mic_name in enumerate(sr.Microphone.list_microphone_names()):
                mics.append((i, mic_name))
            return mics
        except Exception as e:
            print(f"⚠️ Error listing microphones: {e}")
            return [(None, "(Mặc định)")]
    
    def speak_google_tts(
        self,
        text: str,
        language: str = "en",
        slow: bool = False,
        voice_name: Optional[str] = None,
    ) -> bool:
        """Use Google Cloud TTS when configured, then fall back to free gTTS."""
        api_key = os.environ.get("GOOGLE_TTS_API_KEY")
        if api_key:
            try:
                audio_bytes, cloud_language = self._synthesize_google_cloud_tts(
                    text, language, slow, api_key, voice_name=voice_name
                )
                if not self._play_audio_bytes(audio_bytes, cloud_language):
                    raise RuntimeError("Google TTS audio could not be played")
                return True
            except Exception as e:
                # Never include request headers or credentials in diagnostic output.
                print(f"Google Cloud TTS failed ({type(e).__name__}); falling back to gTTS.")

        return self._speak_with_gtts(text, language, slow)

    def preview_google_cloud_tts(
        self,
        text: str,
        language: str = "en",
        voice_name: Optional[str] = None,
    ) -> bool:
        """Play a Cloud TTS sample without falling back to gTTS."""
        api_key = os.environ.get("GOOGLE_TTS_API_KEY")
        if not api_key:
            raise RuntimeError("Chưa cấu hình GOOGLE_TTS_API_KEY trong file .env.")

        audio_bytes, cloud_language = self._synthesize_google_cloud_tts(
            text, language, False, api_key, voice_name=voice_name
        )
        if not self._play_audio_bytes(audio_bytes, cloud_language):
            raise RuntimeError("Không phát được âm thanh nghe thử.")
        return True

    def _synthesize_google_cloud_tts(
        self,
        text: str,
        language: str,
        slow: bool,
        api_key: str,
        voice_name: Optional[str] = None,
    ):
        """Return synthesized MP3 bytes and the normalized language code."""
        normalized_language = language.lower().replace("_", "-")
        language_map = {
            "en": "en-US", "en-us": "en-US", "en-gb": "en-GB",
            "vi": "vi-VN", "vi-vn": "vi-VN",
            "chinese": "cmn-CN", "zh": "cmn-CN", "zh-cn": "cmn-CN",
            "zh-tw": "cmn-TW",
            "japanese": "ja-JP", "ja": "ja-JP", "ja-jp": "ja-JP",
        }
        cloud_language = language_map.get(normalized_language, "en-US")
        voice_config = {"languageCode": cloud_language}
        if voice_name:
            voice_config["name"] = voice_name
        payload = {
            "input": {"text": text},
            "voice": voice_config,
            "audioConfig": {
                "audioEncoding": "MP3",
                "speakingRate": 0.8 if slow else 1.0,
            },
        }
        request = Request(
            "https://texttospeech.googleapis.com/v1/text:synthesize",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "X-Goog-Api-Key": api_key,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))
        except HTTPError as e:
            # Keep the HTTP status useful without exposing the API key.
            raise RuntimeError(f"Google TTS HTTP {e.code}") from None

        encoded_audio = result.get("audioContent")
        if not encoded_audio:
            raise RuntimeError("Google TTS returned no audio")
        audio_bytes = base64.b64decode(encoded_audio, validate=True)
        if not audio_bytes:
            raise RuntimeError("Google TTS returned empty audio")
        return audio_bytes, cloud_language

    def _play_audio_bytes(self, audio_bytes: bytes, language: str) -> bool:
        """Play synthesized audio bytes using the app's existing playback paths."""
        audio_fp = io.BytesIO(audio_bytes)
        if self.pygame_available:
            return self._play_audio_pygame(audio_fp, language=language)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as temp_file:
            temp_file.write(audio_bytes)
            temp_path = temp_file.name
        return self._play_audio_file(temp_path)

    def _speak_with_gtts(self, text: str, language: str, slow: bool) -> bool:
        if not self.gtts_available:
            print("gTTS not installed. Run: pip install gtts")
            return False

        try:
            lang_map = {
                "en": "en",
                "en-us": "en",
                "en-gb": "en",
                "vi": "vi",
                "chinese": "zh-cn",
                "zh": "zh-cn",
                "zh-cn": "zh-cn",
                "zh-tw": "zh-tw",
                "japanese": "ja",
                "ja": "ja",
                "ja-jp": "ja",
            }
            normalized_language = language.lower().replace("_", "-")
            gtts_lang = lang_map.get(normalized_language, "en")
            tts = gTTS(text=text, lang=gtts_lang, slow=slow)
            audio_fp = io.BytesIO()
            tts.write_to_fp(audio_fp)
            return self._play_audio_bytes(audio_fp.getvalue(), gtts_lang)
        except Exception as e:
            print(f"gTTS error: {e}")
            return False

    def _play_audio_pygame(self, audio_fp, language="en"):
        """Phát audio bằng pygame với volume khác nhau per language"""
        try:
            # Ensure pygame mixer is initialized
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            
            # Volume mapping: Anh/Trung/Nhật max, Việt giảm xuống
            volume_map = {
                "en": 1.0,      # English: max
                "zh": 1.0,      # Chinese: max
                "ja": 1.0,      # Japanese: max
                "vi": 0.5,      # Vietnamese: 50% (hạ xuống)
            }
            
            lang_key = language.lower()[:2]  # Lấy 2 ký tự đầu (en, zh, ja, vi)
            volume = volume_map.get(lang_key, 1.0)
            
            pygame.mixer.music.load(audio_fp)
            pygame.mixer.music.set_volume(volume)
            pygame.mixer.music.play()
            
            # Chờ phát xong
            while pygame.mixer.music.get_busy():
                pass
            return True
        except Exception as e:
            print(f"Pygame playback error: {e}")
            return False
    
    def _play_audio_file(self, filepath):
        """Phát audio từ file"""
        try:
            if os.path.exists(filepath):
                os.system(f'start {filepath}')  # Windows
                return True
            return False
        except Exception as e:
            print(f"Audio file error: {e}")
            return False
    
    def listen_to_microphone(self, timeout: int = 10, language: str = "en-US", quiz_type: str = "meaning", phrase_time_limit: float = None, countdown_callback=None) -> Optional[str]:
        """
        Lắng nghe từ microphone và chuyển thành text
        Dùng Google Speech Recognition hoặc Whisper
        
        Args:
            timeout: Tổng thời gian lắng nghe (giây)
            language: Ngôn ngữ STT
            quiz_type: Loại quiz ("meaning", "example", "vietnamese", "pronunciation") để điều chỉnh thời gian lắng nghe
            phrase_time_limit: Thời gian limit cho một phrase (giây) - nếu None sẽ tính tự động từ quiz_type
            countdown_callback: Hàm callback để cập nhật countdown timer (nhận remaining_time)
        
        Returns: text hoặc None nếu lỗi
        """
        if not sr:
            print("❌ speech_recognition not installed")
            return None
        
        # Điều chỉnh phrase_time_limit dựa vào quiz_type nếu không được truyền vào
        if phrase_time_limit is None:
            if quiz_type == "meaning":
                phrase_time_limit = 4  # Từ đơn, ngắn
            elif quiz_type == "pronunciation":
                phrase_time_limit = 5  # Phát âm, cần thêm thời gian
            else:  # "example", "vietnamese"
                phrase_time_limit = 12  # Câu dài
        
        # Điều chỉnh pause_threshold tùy theo loại quiz
        pause_threshold = 0.5 if quiz_type == "meaning" else 0.6
        
        try:
            with sr.Microphone() as source:
                print("🎤 Đang lắng nghe... Hãy nói câu trả lời của bạn")
                
                # 🔊 Phát beep báo hiệu bắt đầu
                if winsound:
                    winsound.Beep(1000, 200)  # 1000 Hz, 200ms
                
                # ⚠️ KHÔNG dùng adjust_for_ambient_noise - nó sẽ ghi đè energy_threshold!
                # Chỉ cần pause_threshold để cho phép giọng nói tự nhiên
                self.recognizer.pause_threshold = pause_threshold
                self.recognizer.phrase_time_limit = phrase_time_limit  # ⏱️ Thay đổi tùy theo loại quiz
                
                print(f"⚙️ Energy threshold: {self.recognizer.energy_threshold} (fixed)")
                print(f"⏱️ Thời gian lắng nghe: {phrase_time_limit}s ({quiz_type})")
                
                # Ghi âm với countdown timer
                import threading
                import time as time_module
                
                audio = None
                listen_done = threading.Event()
                
                def listen_thread():
                    nonlocal audio
                    try:
                        audio = self.recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
                    finally:
                        listen_done.set()
                
                # Bắt đầu thread lắng nghe
                thread = threading.Thread(target=listen_thread, daemon=True)
                thread.start()
                
                # Countdown timer
                if countdown_callback:
                    start_time = time_module.time()
                    while not listen_done.is_set():
                        elapsed = time_module.time() - start_time
                        remaining = max(0, phrase_time_limit - elapsed)
                        countdown_callback(remaining)
                        time_module.sleep(0.1)  # Cập nhật mỗi 0.1s
                
                # Chờ thread hoàn thành
                thread.join(timeout=timeout + 2)
                
                if audio is None:
                    print("❌ Không ghi được âm thanh")
                    return None
                
                # 🔊 Phát beep báo hiệu kết thúc
                if winsound:
                    winsound.Beep(800, 150)  # 800 Hz, 150ms
                
                # Nhận dạng
                print("🔄 Đang xử lý giọng nói...")
                
                try:
                    # Thử dùng Google Speech Recognition
                    text = self.recognizer.recognize_google(audio, language=language)
                    print(f"✅ Nhận dạng: {text}")
                    return text.strip()
                except sr.UnknownValueError:
                    print(f"❌ Không thể nhận dạng: Không nghe được giọng nói rõ ràng")
                    return None
                except sr.RequestError:
                    print("⚠️ Lỗi kết nối. Kiểm tra internet connection.")
                    return None
        
        except Exception as e:
            if "timed out" in str(e).lower():
                print("❌ Hết thời gian. Hãy nói câu trả lời.")
            else:
                print(f"❌ Lỗi microphone: {str(e)}")
            return None


class VoiceQuizManager:
    """Quản lý toàn bộ voice quiz (v2.0)"""
    
    def __init__(self):
        self.voice_manager = VoiceManager()
        self.results = []
    
    def ask_question_voice(self, question_text: str, language: str = "en", repeat: int = 2, quiz_type: str = "meaning") -> Optional[str]:
        """
        Hỏi câu hỏi bằng giọng nói (lặp lại) + tự động lắng nghe trả lời
        
        Args:
            question_text: Nội dung câu hỏi
            language: Ngôn ngữ ("en", "vi", "zh", "ja")
            repeat: Số lần đọc câu hỏi
            quiz_type: Loại quiz ("meaning", "example", "vietnamese") để điều chỉnh thời gian lắng nghe
        
        Returns: Câu trả lời của người dùng hoặc None
        """
        # 1. Đọc câu hỏi lặp lại
        for i in range(repeat):
            print(f"\n[Lần {i+1}/{repeat}] 📢 Đọc câu hỏi...")
            self.voice_manager.speak_google_tts(question_text, language=language)
            
            if i < repeat - 1:
                print("⏳ Chờ 1 giây...")
                import time
                time.sleep(1)
        
        # 2. Tự động lắng nghe trả lời
        print("\n▶️ Tự động lắng nghe trả lời...")
        answer = self.voice_manager.listen_to_microphone(timeout=10, language='en-US', quiz_type=quiz_type)
        
        return answer
    
    def compare_answers(self, user_answer: str, correct_answer: str) -> Tuple[bool, float, str, bool]:
        """
        So sánh câu trả lời của người dùng với câu trả lời đúng
        Dùng Scorer từ app cho consistent comparison
        Returns: (is_correct, similarity_score, feedback, is_semantic)
        """
        if not user_answer:
            return False, 0.0, "❌ Không có câu trả lời", False
        
        # Import scorer để dùng logic consistent
        try:
            from scorer import Scorer
            scorer = Scorer()
            score, feedback, is_semantic = scorer.calculate_score(user_answer, correct_answer, attempt=1)
            
            # Convert score to similarity (10 = 1.0, 0 = 0.0)
            similarity = score / 10.0
            is_correct = score >= 5  # Coi >= 5 là đúng
            
            return is_correct, similarity, feedback, is_semantic
        except ImportError:
            # Fallback nếu không có scorer
            print("⚠️ Scorer not found, using fallback comparison")
            
            import re
            import unicodedata
            
            def normalize_text(text):
                # Loại bỏ dấu thanh Unicode
                nfd_text = unicodedata.normalize('NFD', text)
                text_clean = ''.join(c for c in nfd_text if unicodedata.category(c) != 'Mn')
                # Loại bỏ dấu câu (,;:.!?)
                text_clean = re.sub(r'[^\w\s]', '', text_clean)
                # Loại bỏ khoảng trắng dư thừa
                return re.sub(r'\s+', ' ', text_clean.strip().lower())
            
            user_normalized = normalize_text(user_answer)
            correct_normalized = normalize_text(correct_answer)
            
            if user_normalized == correct_normalized:
                return True, 1.0, "✅ Hoàn hảo!", False
            
            # Fallback simple check
            matcher = SequenceMatcher(None, user_normalized, correct_normalized)
            similarity = matcher.ratio()
            
            if similarity >= 0.95:
                return True, similarity, f"✔️ Gần đúng ({similarity*100:.0f}%)", False
            
            return False, similarity, f"❌ Sai. Trả lời đúng là: {correct_answer}", False


# Test
if __name__ == "__main__":
    print("🧪 Test Voice Manager v2.0...")
    
    manager = VoiceQuizManager()
    
    # Test TTS
    print("\n🔊 Test Google Text-to-Speech...")
    manager.voice_manager.speak_google_tts("Hello, how are you today?", language="en")
    
    print("\n✅ Test hoàn thành!")
