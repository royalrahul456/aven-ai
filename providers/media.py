"""Gemini uploads and generation. Media is held in memory for one request."""
import asyncio
import base64
import io
import subprocess
import wave
import zipfile
from xml.etree import ElementTree

import aiohttp

from config import settings


class MediaError(Exception):
    pass


def document_part(filename, data):
    suffix = filename.lower().split(".")[-1]
    if suffix == "pdf" and data.startswith(b"%PDF"):
        return inline("application/pdf", data)
    if suffix in ("txt", "md", "csv"):
        text = data.decode("utf-8-sig")
    elif suffix == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            with archive.open("word/document.xml") as doc:
                xml = doc.read(3_000_001)
        if len(xml) > 3_000_000 or b"<!DOCTYPE" in xml or b"\x00" in xml:
            raise MediaError("Please export this document as PDF.")
        root = ElementTree.fromstring(xml)
        text = "\n".join("".join(p.itertext()) for p in root.iter() if p.tag.endswith("}p"))
    else:
        raise MediaError("Send PDF, DOCX, UTF-8 TXT, CSV or Markdown.")
    if not text.strip() or len(text) > 80000:
        raise MediaError("Send a non-empty text document up to 80,000 characters or split it into sections.")
    return {"text": "Source document\n" + text}


def inline(mime, data):
    return {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}}


async def generate(model, prompt, part=None, **options):
    if not settings.GEMINI_API_KEY:
        raise MediaError("Media tools need a Gemini API key in the bot configuration.")
    parts = ([part] if part else []) + [{"text": prompt}]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {"contents": [{"role": "user", "parts": parts}], "generationConfig": options}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as session:
        async with session.post(url, json=body, headers={"x-goog-api-key": settings.GEMINI_API_KEY}) as response:
            if response.status != 200:
                raise MediaError(f"Media request failed ({response.status}). Check model access and quota.")
            data = await response.json()
    for candidate in data.get("candidates", []):
        output = [p for p in candidate.get("content", {}).get("parts", []) if not p.get("thought")]
        if output:
            return output
    raise MediaError("The provider returned no usable output. Try another file or instruction.")


async def read_media(part, instruction):
    parts = await generate(settings.GEMINI_MODEL, instruction, part, temperature=0.2)
    text = "\n".join(p["text"] for p in parts if p.get("text"))
    if not text.strip():
        raise MediaError("I couldn't read that. Try a clearer recording, document or image.")
    return text


def binary(parts, prefix):
    for part in parts:
        blob = part.get("inlineData", {})
        if blob.get("mimeType", "").startswith(prefix):
            return base64.b64decode(blob["data"], validate=True)
    raise MediaError("No media was returned. Try a different instruction.")


async def edit_image(photo, instruction):
    parts = await generate(settings.GEMINI_IMAGE_MODEL, instruction, photo,
                           responseModalities=["TEXT", "IMAGE"])
    return binary(parts, "image/")


def encode_voice(pcm):
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        result = subprocess.run(
            [get_ffmpeg_exe(), "-v", "error", "-f", "s16le", "-ar", "24000", "-ac", "1",
             "-i", "pipe:0", "-c:a", "libopus", "-b:a", "48k", "-f", "ogg", "pipe:1"],
            input=pcm, capture_output=True, timeout=20, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return result.stdout, "ogg"
    except (ImportError, OSError, RuntimeError, subprocess.SubprocessError):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as out:
            out.setparams((1, 2, 24000, 0, "NONE", ""))
            out.writeframes(pcm)
        return buf.getvalue(), "wav"


async def narrate(text):
    parts = await generate(
        settings.GEMINI_VOICE_MODEL, "Read the following aloud naturally, exactly as written.\n" + text[:1500],
        responseModalities=["AUDIO"],
        speechConfig={"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}})
    return await asyncio.to_thread(encode_voice, binary(parts, "audio/"))
