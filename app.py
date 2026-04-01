"""
VoiceCraft — Free AI Voiceover Generator
=========================================
Engine: gTTS (Google Text-to-Speech)
No API key needed.
"""

import os
import uuid
import re
import shutil
import time
import threading
from datetime import datetime
from io import BytesIO

from flask import (
    Flask, render_template, request, jsonify,
    send_file
)

from gtts import gTTS
from pydub import AudioSegment

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
TEMP_DIR = os.path.join(BASE_DIR, "temp_clips")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)

jobs = {}
CLEANUP_AGE_SECONDS = 3600


# ============================================================
# VOICE LIST — one per language, flat list
# ============================================================

VOICES = [
    {"id": "en", "lang": "en", "name": "English", "flag": "🇺🇸"},
    {"id": "hi", "lang": "hi", "name": "Hindi", "flag": "🇮🇳"},
    {"id": "gu", "lang": "gu", "name": "Gujarati", "flag": "🇮🇳"},
    {"id": "mr", "lang": "mr", "name": "Marathi", "flag": "🇮🇳"},
    {"id": "ta", "lang": "ta", "name": "Tamil", "flag": "🇮🇳"},
    {"id": "te", "lang": "te", "name": "Telugu", "flag": "🇮🇳"},
    {"id": "bn", "lang": "bn", "name": "Bengali", "flag": "🇮🇳"},
    {"id": "kn", "lang": "kn", "name": "Kannada", "flag": "🇮🇳"},
    {"id": "ml", "lang": "ml", "name": "Malayalam", "flag": "🇮🇳"},
    {"id": "pt", "lang": "pt", "name": "Portuguese", "flag": "🇧🇷"},
    {"id": "es", "lang": "es", "name": "Spanish", "flag": "🇪🇸"},
    {"id": "fr", "lang": "fr", "name": "French", "flag": "🇫🇷"},
    {"id": "de", "lang": "de", "name": "German", "flag": "🇩🇪"},
    {"id": "it", "lang": "it", "name": "Italian", "flag": "🇮🇹"},
    {"id": "nl", "lang": "nl", "name": "Dutch", "flag": "🇳🇱"},
    {"id": "ru", "lang": "ru", "name": "Russian", "flag": "🇷🇺"},
    {"id": "ja", "lang": "ja", "name": "Japanese", "flag": "🇯🇵"},
    {"id": "ko", "lang": "ko", "name": "Korean", "flag": "🇰🇷"},
    {"id": "zh-CN", "lang": "zh-CN", "name": "Chinese", "flag": "🇨🇳"},
    {"id": "ar", "lang": "ar", "name": "Arabic", "flag": "🇸🇦"},
    {"id": "tr", "lang": "tr", "name": "Turkish", "flag": "🇹🇷"},
    {"id": "th", "lang": "th", "name": "Thai", "flag": "🇹🇭"},
    {"id": "vi", "lang": "vi", "name": "Vietnamese", "flag": "🇻🇳"},
    {"id": "id", "lang": "id", "name": "Indonesian", "flag": "🇮🇩"},
    {"id": "sw", "lang": "sw", "name": "Swahili", "flag": "🇰🇪"},
]

VOICE_LOOKUP = {v["id"]: v["lang"] for v in VOICES}


# ============================================================
# HELPERS
# ============================================================

def time_to_ms(time_str):
    parts = time_str.strip().split(":")
    if len(parts) == 3:
        h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    elif len(parts) == 2:
        h = 0
        m, s = int(parts[0]), float(parts[1])
    else:
        raise ValueError(f"Invalid time: {time_str}")
    return int((h * 3600 + m * 60 + s) * 1000)


def parse_transcript(raw_text):
    lines = raw_text.strip().split("\n")
    segments = []
    current_text_lines = []
    current_meta = None
    seg_id = 0

    for line in lines:
        line = line.strip()
        if not line:
            continue

        prologue_match = re.match(r'^[Pp]rologue\s*[:\uff1a]\s*(.+)', line)
        if prologue_match:
            if current_meta and current_text_lines:
                current_meta["text"] = " ".join(current_text_lines).strip()
                segments.append(current_meta)
                current_text_lines = []
            current_meta = {
                "id": seg_id, "start": "00:00:00", "end": "00:00:00",
                "is_prologue": True,
            }
            current_text_lines = [prologue_match.group(1).strip()]
            seg_id += 1
            continue

        ts_match = re.match(
            r'\[?\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[\u2013\u2014\-]+\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*\]?\s*(.*)',
            line
        )
        if ts_match:
            if current_meta and current_text_lines:
                current_meta["text"] = " ".join(current_text_lines).strip()
                segments.append(current_meta)
                current_text_lines = []

            start_str = ts_match.group(1)
            end_str = ts_match.group(2)
            rest = ts_match.group(3).strip()

            if start_str.count(":") == 1:
                start_str = "00:" + start_str
            if end_str.count(":") == 1:
                end_str = "00:" + end_str

            current_meta = {
                "id": seg_id, "start": start_str, "end": end_str,
                "is_prologue": False,
            }
            if rest:
                current_text_lines = [rest]
            seg_id += 1
        else:
            current_text_lines.append(line)

    if current_meta and current_text_lines:
        current_meta["text"] = " ".join(current_text_lines).strip()
        segments.append(current_meta)

    for seg in segments:
        seg["text"] = (
            seg["text"]
            .replace("&quot;", '"').replace("&amp;", "&")
            .replace("&lt;", "<").replace("&gt;", ">")
            .replace("&#39;", "'")
        )
    return segments


def generate_clip_gtts(text, output_path, voice_id, speed_percent):
    lang = VOICE_LOOKUP.get(voice_id, "en")

    tts = gTTS(text=text, lang=lang, slow=False)
    buf = BytesIO()
    tts.write_to_fp(buf)
    buf.seek(0)

    audio = AudioSegment.from_mp3(buf)

    if speed_percent != 0:
        speed_factor = 1.0 + (speed_percent / 100.0)
        speed_factor = max(0.7, min(1.3, speed_factor))
        new_frame_rate = int(audio.frame_rate * speed_factor)
        audio = audio._spawn(audio.raw_data, overrides={
            "frame_rate": new_frame_rate
        }).set_frame_rate(audio.frame_rate)

    audio.export(output_path, format="mp3")


def generate_voiceover(job_id, segments, voice_id, speed_percent):
    job = jobs[job_id]
    job_temp = os.path.join(TEMP_DIR, job_id)
    os.makedirs(job_temp, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp3")

    try:
        total = len(segments)
        job["status"] = "generating"

        for i, seg in enumerate(segments):
            clip_path = os.path.join(job_temp, f"clip_{seg['id']:03d}.mp3")
            job["progress"] = int((i / total) * 60)
            job["message"] = f"Generating clip {i+1}/{total}..."
            generate_clip_gtts(seg["text"], clip_path, voice_id, speed_percent)
            seg["clip_path"] = clip_path
            time.sleep(0.3)

        job["status"] = "assembling"
        job["progress"] = 65
        job["message"] = "Assembling audio with timestamps..."

        prologue = None
        timed = []
        for seg in segments:
            if seg.get("is_prologue"):
                prologue = seg
            else:
                timed.append(seg)

        last_end_ms = max(time_to_ms(s["end"]) for s in timed) if timed else 0
        prologue_dur_ms = 0
        prologue_clip = None

        if prologue and os.path.exists(prologue.get("clip_path", "")):
            prologue_clip = AudioSegment.from_mp3(prologue["clip_path"])
            prologue_dur_ms = len(prologue_clip) + 1000

        total_ms = prologue_dur_ms + last_end_ms + 2000
        final = AudioSegment.silent(duration=total_ms)

        if prologue_clip:
            final = final.overlay(prologue_clip, position=0)

        job["progress"] = 70
        for i, seg in enumerate(timed):
            cp = seg.get("clip_path", "")
            if not os.path.exists(cp):
                continue
            clip = AudioSegment.from_mp3(cp)
            start_ms = prologue_dur_ms + time_to_ms(seg["start"])
            end_ms = prologue_dur_ms + time_to_ms(seg["end"])
            available = end_ms - start_ms

            if len(clip) > available + 500 and available > 0:
                factor = len(clip) / available
                if factor <= 1.5:
                    new_fr = int(clip.frame_rate * factor)
                    clip = clip._spawn(clip.raw_data, overrides={
                        "frame_rate": new_fr
                    }).set_frame_rate(clip.frame_rate)
                else:
                    clip = clip[:available]

            final = final.overlay(clip, position=start_ms)
            job["progress"] = 70 + int((i / max(len(timed), 1)) * 25)

        job["progress"] = 95
        job["message"] = "Exporting MP3..."
        final.export(output_path, format="mp3", bitrate="192k")

        duration_sec = total_ms / 1000
        file_size = os.path.getsize(output_path)

        job["status"] = "done"
        job["progress"] = 100
        job["message"] = "Complete!"
        job["file"] = f"{job_id}.mp3"
        job["duration"] = f"{int(duration_sec // 60)}:{int(duration_sec % 60):02d}"
        job["size_mb"] = f"{file_size / (1024*1024):.1f}"
        job["segments_count"] = total

    except Exception as e:
        job["status"] = "error"
        job["message"] = str(e)
    finally:
        if os.path.exists(job_temp):
            shutil.rmtree(job_temp, ignore_errors=True)


def cleanup_old_files():
    now = time.time()
    for f in os.listdir(OUTPUT_DIR):
        fp = os.path.join(OUTPUT_DIR, f)
        if os.path.isfile(fp) and now - os.path.getmtime(fp) > CLEANUP_AGE_SECONDS:
            os.remove(fp)


# ============================================================
# ROUTES
# ============================================================

@app.route("/")
def index():
    return render_template("index.html", voices=VOICES)


@app.route("/api/generate", methods=["POST"])
def api_generate():
    cleanup_old_files()
    data = request.get_json()
    transcript = data.get("transcript", "").strip()
    voice_id = data.get("voice", "en")
    rate_str = data.get("rate", "0%")

    if not transcript:
        return jsonify({"error": "Transcript is empty"}), 400

    segments = parse_transcript(transcript)
    if not segments:
        return jsonify({"error": "Could not parse any segments."}), 400

    speed_percent = 0
    try:
        speed_percent = int(rate_str.replace("%", "").replace("+", ""))
    except:
        pass

    job_id = str(uuid.uuid4())[:8]
    jobs[job_id] = {
        "status": "generating",
        "progress": 0,
        "message": "Starting...",
        "created": datetime.now().isoformat(),
    }

    thread = threading.Thread(
        target=generate_voiceover,
        args=(job_id, segments, voice_id, speed_percent)
    )
    thread.daemon = True
    thread.start()

    return jsonify({
        "job_id": job_id,
        "segments_found": len(segments),
    })


@app.route("/api/status/<job_id>")
def api_status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"status": "waiting", "progress": 0, "message": "Initializing..."}), 200
    return jsonify(job)


@app.route("/api/download/<filename>")
def api_download(filename):
    filepath = os.path.join(OUTPUT_DIR, filename)
    if not os.path.exists(filepath):
        return jsonify({"error": "File not found or expired"}), 404
    return send_file(filepath, as_attachment=True, download_name="voiceover.mp3")


@app.route("/api/preview", methods=["POST"])
def api_preview():
    data = request.get_json()
    voice_id = data.get("voice", "en")
    rate_str = data.get("rate", "0%")
    text = "Welcome to VoiceCraft. This is a preview of your selected voice."

    speed_percent = 0
    try:
        speed_percent = int(rate_str.replace("%", "").replace("+", ""))
    except:
        pass

    preview_id = f"preview_{uuid.uuid4().hex[:6]}"
    preview_path = os.path.join(OUTPUT_DIR, f"{preview_id}.mp3")
    generate_clip_gtts(text, preview_path, voice_id, speed_percent)
    return jsonify({"file": f"{preview_id}.mp3"})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
