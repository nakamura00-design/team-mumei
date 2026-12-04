"""台本 → 音声（Gemini TTS、ひとりの声）→ mp3。

Thesis_Podcast の step4_audio.py から、2人の声の設定（multi_speaker_voice_config）を外し、
1人の声（voice_config）で読むようにしたもの。

設定は .env で変えられる:
  GEMINI_API_KEY    必須
  GEMINI_TTS_MODEL  既定 gemini-3.8-flash-tts
  TTS_VOICE         既定 Charon（落ち着いた説明向きの声）
  TTS_STYLE         話し方の指示。空なら既定（ニュースの読み手）、none なら指示を付けずに読む
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import wave
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_VOICE = "Charon"
DEFAULT_STYLE = (
    "ニュース番組の読み手。落ち着いた、聞き取りやすい声で、はっきりと読む。"
    "急がず、文の切れ目で少し間を取る。感情は込めすぎない"
)
MAX_CHARS_PER_CALL = 2400       # 1回の生成は約10分が上限。日本語1分≒300字なので余裕をもって約8分
SAMPLE_RATE = 24000             # Gemini TTS の出力（16bit・モノラル・24kHz）


class TTSError(RuntimeError):
    pass


@dataclass(frozen=True)
class TTSSettings:
    model: str = DEFAULT_TTS_MODEL
    voice: str = DEFAULT_VOICE
    style: str = DEFAULT_STYLE

    @classmethod
    def from_env(cls) -> TTSSettings:
        style = (os.getenv("TTS_STYLE") or "").strip()
        if not style:
            style = DEFAULT_STYLE
        elif style.lower() == "none":       # 話し方の指示を付けずに読ませる
            style = ""
        return cls(
            model=os.getenv("GEMINI_TTS_MODEL") or DEFAULT_TTS_MODEL,
            voice=os.getenv("TTS_VOICE") or DEFAULT_VOICE,
            style=style,
        )


def chunk_paragraphs(paragraphs: list[str], max_chars: int = MAX_CHARS_PER_CALL) -> list[list[str]]:
    """段落を、1回の生成で読める長さのまとまりに分ける（段落の途中では切らない）"""
    chunks: list[list[str]] = []
    current: list[str] = []
    size = 0
    for p in paragraphs:
        if current and size + len(p) > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(p)
        size += len(p)
    if current:
        chunks.append(current)
    return chunks


def make_client():
    """Gemini のクライアント。音声合成は v1beta でないと speech_config が使えない"""
    from google import genai
    from google.genai import types

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise TTSError("GEMINI_API_KEY を .env に設定してください")
    return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))


def save_audio(data: bytes, wav_path: Path) -> None:
    """APIから返ってきた音声をWAVとして保存する"""
    if data[:4] == b"RIFF":                 # すでにWAV形式ならそのまま
        wav_path.write_bytes(data)
        return
    with wave.open(str(wav_path), "wb") as w:   # 生のPCMならWAVに包む
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(data)


def synthesize(client, settings: TTSSettings, paragraphs: list[str], wav_path: Path, retries: int = 3) -> None:
    """段落のまとまり1つを、ひとりの声で音声にする"""
    from google.genai import types

    parts = []
    for p in paragraphs:                    # 本文はそのまま読まれるので、話し方の指示は metadata に分ける
        part: dict = {"text": p}
        if settings.style:
            part["speech_metadata"] = {"style": settings.style}
        parts.append(part)

    speech_config = types.SpeechConfig(
        voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=settings.voice)
        )
    )
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            response = client.models.generate_content(
                model=settings.model,
                contents=[{"role": "user", "parts": parts}],
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=speech_config,
                ),
            )
            data = response.candidates[0].content.parts[0].inline_data.data
            save_audio(data, wav_path)
            return
        except Exception as exc:            # noqa: BLE001 - 通信エラーなどはやり直す
            last_error = exc
            print(f"      失敗 ({attempt}/{retries}): {exc}")
            time.sleep(5 * attempt)
    raise TTSError(f"音声生成に失敗しました: {wav_path.name}: {last_error}")


def concat_wavs(wav_paths: list[Path], out_path: Path, gap_sec: float = 0.8) -> None:
    """複数のWAVを、間に短い無音をはさんで1つにつなぐ"""
    with wave.open(str(out_path), "wb") as out:
        silence = b""
        for i, path in enumerate(wav_paths):
            with wave.open(str(path), "rb") as w:
                if i == 0:
                    out.setparams(w.getparams())
                    n_frames = int(w.getframerate() * gap_sec)
                    silence = b"\x00" * (n_frames * w.getsampwidth() * w.getnchannels())
                else:
                    out.writeframes(silence)
                out.writeframes(w.readframes(w.getnframes()))


def to_mp3(wav_path: Path, mp3_path: Path) -> None:
    """ffmpeg で WAV を mp3 にする（64kbps は声なら十分）"""
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav_path), "-b:a", "64k", str(mp3_path)],
        check=True,
    )


def make_audio(paragraphs: list[str], out_dir: Path, name: str, settings: TTSSettings | None = None) -> Path:
    """台本の段落をすべて音声にし、mp3（ffmpeg が無ければ wav）のパスを返す"""
    settings = settings or TTSSettings.from_env()
    client = make_client()
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    chunks = chunk_paragraphs(paragraphs)
    wav_paths = []
    for i, chunk in enumerate(chunks, start=1):
        wav_path = clips_dir / f"{i:02d}.wav"
        print(f"  音声 {i}/{len(chunks)} を生成中…（{sum(len(p) for p in chunk)}字）")
        synthesize(client, settings, chunk, wav_path)
        wav_paths.append(wav_path)

    full_wav = out_dir / f"{name}.wav"
    concat_wavs(wav_paths, full_wav)
    if shutil.which("ffmpeg") is None:
        print("  ffmpeg が見つからないので、wav のまま保存します")
        return full_wav
    mp3_path = out_dir / f"{name}.mp3"
    to_mp3(full_wav, mp3_path)
    full_wav.unlink()
    return mp3_path
