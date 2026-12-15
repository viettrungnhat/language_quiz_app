#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Voice Quiz module using Google Cloud TTS with gTTS fallback + Whisper (OpenAI).
"""

import os
import io
import json
import base64
import hashlib
import tempfile
from pathlib import Path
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

    TTS_CACHE_MAX_BYTES = 256 * 1024 * 1024
    TTS_CACHE_PRUNE_EVERY_WRITES = 32
    
    def __init__(self):
        self._tts_cache_dir = self._get_tts_cache_dir()
        self._tts_cache_lock = threading.RLock()
        self._tts_cache_inflight = {}
        self._tts_cache_writes_since_prune = self.TTS_CACHE_PRUNE_EVERY_WRITES - 1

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
    def _get_tts_cache_dir() -> Path:
        """Return a writable, per-user cache location outside the app folder."""
        if os.name == "nt":
            cache_root = Path(
                os.environ.get("LOCALAPPDATA")
                or (Path.home() / "AppData" / "Local")
            )
        else:
            cache_root = Path(
                os.environ.get("XDG_CACHE_HOME")
                or (Path.home() / ".cache")
            )
        return cache_root / "LanguageQuizApp" / "tts"

    @staticmethod
    def _build_tts_cache_key(provider: str, **parameters) -> str:
        cache_entry = {
            "schema": 1,
            "provider": provider,
            **parameters,
        }
        serialized = json.dumps(
            cache_entry,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(serialized).hexdigest()

    def _read_cached_audio(self, cache_path: Path) -> Optional[bytes]:
        try:
            audio_bytes = cache_path.read_bytes()
        except OSError:
            return None

        if not audio_bytes:
            try:
                cache_path.unlink()
            except OSError:
                pass
            return None

        # mtime is used as a portable approximation of last use for LRU cleanup.
        try:
            os.utime(cache_path, None)
        except OSError:
            pass
        return audio_bytes

    def _prune_tts_cache(self) -> None:
        """Keep the audio cache under its size limit by removing least-recently-used files."""
        try:
            cache_files = list(self._tts_cache_dir.glob("*.mp3"))
            sized_files = []
            total_size = 0
            for cache_file in cache_files:
                try:
                    stat = cache_file.stat()
                except OSError:
                    continue
                sized_files.append((stat.st_mtime, stat.st_size, cache_file))
                total_size += stat.st_size

            if total_size <= self.TTS_CACHE_MAX_BYTES:
                return

            target_size = self.TTS_CACHE_MAX_BYTES * 3 // 4
            for _, file_size, cache_file in sorted(sized_files):
                try:
                    cache_file.unlink()
                    total_size -= file_size
                except OSError:
                    continue
                if total_size <= target_size:
                    break
        except OSError:
            # Caching is optional; synthesis should still work if the cache is unavailable.
            pass

    def _write_cached_audio(self, cache_path: Path, audio_bytes: bytes) -> None:
        temporary_path = None
        try:
            with self._tts_cache_lock:
                self._tts_cache_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    suffix=".tmp",
                    dir=self._tts_cache_dir,
                    delete=False,
                ) as temporary_file:
                    temporary_path = Path(temporary_file.name)
                    temporary_file.write(audio_bytes)

                os.replace(temporary_path, cache_path)
                temporary_path = None
                self._tts_cache_writes_since_prune += 1
                if self._tts_cache_writes_since_prune >= self.TTS_CACHE_PRUNE_EVERY_WRITES:
                    self._prune_tts_cache()
                    self._tts_cache_writes_since_prune = 0
        except OSError:
            # A read-only disk or full cache must not prevent TTS playback.
            pass
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink()
                except OSError:
                    pass

    def _get_or_synthesize_cached(self, cache_key: str, synthesize) -> bytes:
        cache_path = self._tts_cache_dir / f"{cache_key}.mp3"
        cached_audio = self._read_cached_audio(cache_path)
        if cached_audio:
            return cached_audio

        with self._tts_cache_lock:
            # Recheck while holding the lock to avoid starting duplicate requests
            # if another thread finished caching between the first check and here.
            cached_audio = self._read_cached_audio(cache_path)
            if cached_audio:
                return cached_audio

            in_flight = self._tts_cache_inflight.get(cache_key)
            if in_flight is None:
                in_flight = {
                    "event": threading.Event(),
                    "audio": None,
                    "error": None,
                }
                self._tts_cache_inflight[cache_key] = in_flight
                is_owner = True
            else:
                is_owner = False

        if not is_owner:
            in_flight["event"].wait()
            if in_flight["error"] is not None:
                raise in_flight["error"]
            if in_flight["audio"]:
                return in_flight["audio"]
            raise RuntimeError("TTS synthesis completed without audio")

        try:
            audio_bytes = synthesize()
            if not audio_bytes:
                raise RuntimeError("TTS returned no audio")
            audio_bytes = bytes(audio_bytes)
            self._write_cached_audio(cache_path, audio_bytes)
            in_flight["audio"] = audio_bytes
            return audio_bytes
        except Exception as error:
            in_flight["error"] = error
            raise
        finally:
            with self._tts_cache_lock:
                if self._tts_cache_inflight.get(cache_key) is in_flight:
                    self._tts_cache_inflight.pop(cache_key, None)
                in_flight["event"].set()

    @staticmethod
    def _cloud_language_code(language: str) -> str:
        normalized_language = str(language).lower().replace("_", "-")
        language_map = {
            "en": "en-US", "en-us": "en-US", "en-gb": "en-GB",
            "vi": "vi-VN", "vi-vn": "vi-VN",
            "chinese": "cmn-CN", "zh": "cmn-CN", "zh-cn": "cmn-CN",
            "zh-tw": "cmn-TW",
            "japanese": "ja-JP", "ja": "ja-JP", "ja-jp": "ja-JP",
        }
        return language_map.get(normalized_language, "en-US")

    def _synthesize_google_cloud_tts_cached(
        self,
        text: str,
        language: str,
        slow: bool,
        api_key: str,
        voice_name: Optional[str] = None,
    ) -> Tuple[bytes, str]:
        cloud_language = self._cloud_language_code(language)
        speaking_rate = 0.8 if slow else 1.0
        cache_key = self._build_tts_cache_key(
            "google-cloud",
            text=text,
            language=cloud_language,
            voice=voice_name or "",
            speaking_rate=speaking_rate,
            audio_encoding="MP3",
        )
        audio_bytes = self._get_or_synthesize_cached(
            cache_key,
            lambda: self._synthesize_google_cloud_tts(
                text, language, slow, api_key, voice_name=voice_name
            )[0],
        )
        return audio_bytes, cloud_language
    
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
                audio_bytes, cloud_language = self._synthesize_google_cloud_tts_cached(
                    text, language, slow, api_key, voice_name=voice_name
                )
            except Exception as e:
                # Never include request headers or credentials in diagnostic output.
                print(f"Google Cloud TTS synthesis failed ({type(e).__name__}); falling back to gTTS.")
            else:
                # Playback failures are local audio/device problems, not synthesis
                # failures. Do not make a second network request through gTTS.
                try:
                    return self._play_audio_bytes(audio_bytes, cloud_language)
                except Exception as e:
                    print(f"Google Cloud TTS playback failed ({type(e).__name__}).")
                    return False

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

        audio_bytes, cloud_language = self._synthesize_google_cloud_tts_cached(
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
        cloud_language = self._cloud_language_code(language)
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
            gtts_lang = self._gtts_language_code(language)
            cache_key = self._build_tts_cache_key(
                "gtts",
                text=text,
                language=gtts_lang,
                slow=bool(slow),
            )
            audio_bytes = self._get_or_synthesize_cached(
                cache_key,
                lambda: self._synthesize_gtts(text, gtts_lang, slow),
            )
            return self._play_audio_bytes(audio_bytes, gtts_lang)
        except Exception as e:
            print(f"gTTS error: {e}")
            return False

    @staticmethod
    def _gtts_language_code(language: str) -> str:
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
        normalized_language = str(language).lower().replace("_", "-")
        return lang_map.get(normalized_language, "en")

    @staticmethod
    def _synthesize_gtts(text: str, language: str, slow: bool) -> bytes:
        tts = gTTS(text=text, lang=language, slow=slow)
        audio_fp = io.BytesIO()
        tts.write_to_fp(audio_fp)
        return audio_fp.getvalue()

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
