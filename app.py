"""
VoiceCraft — Free AI Voiceover Generator
=========================================
Deploy on PythonAnywhere (free tier) — zero cost.

Features:
  - Paste transcript with timestamps → get synced audio
  - 50+ AI voices (male/female, multiple accents)
  - Speed control, prologue support
  - Download as MP3
  - No API key needed
"""

import asyncio
import os
import uuid
import json
import shutil
import time
import threading
from datetime import datetime

from flask import (
    Flask, render_template, request, jsonify,
    send_file, url_for
)

import edge_tts
from pydub import AudioSegment

# ============================================================
# APP SETUP
# ============================================================

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5MB max upload

# Folders
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs")
TEMP_DIR = os.path.join(BASE_DIR, "temp_clips")
os.makedirs(OUTPUT_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)

# Job tracking (in-memory — works for free tier)
jobs = {}

# Auto-cleanup old files (older than 1 hour)
CLEANUP_AGE_SECONDS = 3600


# ============================================================
# VOICE CATALOG
# ============================================================

VOICE_CATALOG = {
    "English (US)": [
        {"id": "en-US-GuyNeural", "name": "Guy", "gender": "Male", "tag": "Professional"},
        {"id": "en-US-ChristopherNeural", "name": "Christopher", "gender": "Male", "tag": "Warm"},
        {"id": "en-US-EricNeural", "name": "Eric", "gender": "Male", "tag": "Calm"},
        {"id": "en-US-JennyNeural", "name": "Jenny", "gender": "Female", "tag": "Friendly"},
        {"id": "en-US-AriaNeural", "name": "Aria", "gender": "Female", "tag": "Expressive"},
        {"id": "en-US-SaraNeural", "name": "Sara", "gender": "Female", "tag": "Clear"},
    ],
    "English (UK)": [
        {"id": "en-GB-RyanNeural", "name": "Ryan", "gender": "Male", "tag": "Formal"},
        {"id": "en-GB-ThomasNeural", "name": "Thomas", "gender": "Male", "tag": "Narrator"},
        {"id": "en-GB-SoniaNeural", "name": "Sonia", "gender": "Female", "tag": "Professional"},
        {"id": "en-GB-LibbyNeural", "name": "Libby", "gender": "Female", "tag": "Natural"},
    ],
    "English (Australia)": [
        {"id": "en-AU-WilliamNeural", "name": "William", "gender": "Male", "tag": "Clear"},
        {"id": "en-AU-NatashaNeural", "name": "Natasha", "gender": "Female", "tag": "Warm"},
    ],
    "English (India)": [
        {"id": "en-IN-PrabhatNeural", "name": "Prabhat", "gender": "Male", "tag": "Professional"},
        {"id": "en-IN-NeerjaNeural", "name": "Neerja", "gender": "Female", "tag": "Clear"},
    ],
    "Hindi": [
        {"id": "hi-IN-MadhurNeural", "name": "Madhur", "gender": "Male", "tag": "Natural"},
        {"id": "hi-IN-SwaraNeural", "name": "Swara", "gender": "Female", "tag": "Warm"},
    ],
    "Portuguese (Brazil)": [
        {"id": "pt-BR-AntonioNeural", "name": "Antonio", "gender": "Male", "tag": "Professional"},
        {"id": "pt-BR-FranciscaNeural", "name": "Francisca", "gender": "Female", "tag": "Clear"},
    ],
    "Portuguese (Portugal)": [
        {"id": "pt-PT-DuarteNeural", "name": "Duarte", "gender": "Male", "tag": "Formal"},
        {"id": "pt-PT-RaquelNeural", "name": "Raquel", "gender": "Female", "tag": "Warm"},
    ],
    "Spanish": [
        {"id": "es-ES-AlvaroNeural", "name": "Alvaro", "gender": "Male", "tag": "Professional"},
        {"id": "es-ES-ElviraNeural", "name": "Elvira", "gender": "Female", "tag": "Clear"},
        {"id": "es-MX-JorgeNeural", "name": "Jorge (MX)", "gender": "Male", "tag": "Warm"},
    ],
    "French": [
        {"id": "fr-FR-HenriNeural", "name": "Henri", "gender": "Male", "tag": "Formal"},
        {"id": "fr-FR-DeniseNeural", "name": "Denise", "gender": "Female", "tag": "Professional"},
    ],
    "German": [
        {"id": "de-DE-ConradNeural", "name": "Conrad", "gender": "Male", "tag": "Professional"},
        {"id": "de-DE-KatjaNeural", "name": "Katja", "gender": "Female", "tag": "Clear"},
    ],
    "Gujarati": [
        {"id": "gu-IN-NiranjanNeural", "name": "Niranjan", "gender": "Male", "tag": "Natural"},
        {"id": "gu-IN-DhwaniNeural", "name": "Dhwani", "gender": "Female", "tag": "Warm"},
    ],
    "Arabic": [
        {"id": "ar-SA-HamedNeural", "name": "Hamed", "gender": "Male", "tag": "Formal"},
        {"id": "ar-SA-ZariyahNeural", "name": "Zariyah", "gender": "Female", "tag": "Clear"},
    ],
    "Japanese": [
        {"id": "ja-JP-KeitaNeural", "name": "Keita", "gender": "Male", "tag": "Professional"},
        {"id": "ja-JP-NanamiNeural", "name": "Nanami", "gender": "Female", "tag": "Natural"},
    ],
    "Chinese (Mandarin)": [
        {"id": "zh-CN-YunxiNeural", "name": "Yunxi", "gender": "Male", "tag": "Narrator"},
        {"id": "zh-CN-XiaoxiaoNeural", "name": "Xiaoxiao", "gender": "Female", "tag": "Warm"},
    ],
}


# ============================================================
# HELPERS
# ============================================================

def time_to_ms(time_str: str) -> int:
    """Convert HH:MM:SS or MM:SS to milliseconds."""
    parts = time_str.strip().split(":")
    if len(parts) == 3:
        h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    elif len(parts) == 2:
        h = 0
        m, s = int(parts[0]), float(parts[1])
    else:
        raise ValueError(f"Invalid time: {time_str}")
    return int((h * 3600 + m * 60 + s) * 1000)


def parse_transcript(raw_text: str) -> list:
    """
    Parse user transcript into segments.
    Supports formats:
      Prologue: Some text here
      [00:00 – 00:10] Some text here
      [00:00 - 00:10] Some text here
      00:00 – 00:10 Some text here
    """
    import re
    lines = raw_text.strip().split("\n")
    segments = []
    current_text_lines = []
    current_meta = None
    seg_id = 0

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Check for prologue
        prologue_match = re.match(r'^[Pp]rologue\s*[:：]\s*(.+)', line)
        if prologue_match:
            if current_meta and current_text_lines:
                current_meta["text"] = " ".join(current_text_lines).strip()
                segments.append(current_meta)
                current_text_lines = []

            current_meta = {
                "id": seg_id,
                "start": "00:00:00",
                "end": "00:00:00",
                "is_prologue": True,
            }
            current_text_lines = [prologue_match.group(1).strip()]
            seg_id += 1
            continue

        # Check for timestamp line: [00:00 – 00:10] or 00:00 – 00:10
        ts_match = re.match(
            r'\[?\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*[–\-—]\s*(\d{1,2}:\d{2}(?::\d{2})?)\s*\]?\s*(.*)',
            line
        )
        if ts_match:
            # Save previous segment
            if current_meta and current_text_lines:
                current_meta["text"] = " ".join(current_text_lines).strip()
                segments.append(current_meta)
                current_text_lines = []

            start_str = ts_match.group(1)
            end_str = ts_match.group(2)
            rest = ts_match.group(3).strip()

            # Normalize to HH:MM:SS
            if start_str.count(":") == 1:
                start_str = "00:" + start_str
            if end_str.count(":") == 1:
                end_str = "00:" + end_str

            current_meta = {
                "id": seg_id,
                "start": start_str,
                "end": end_str,
                "is_prologue": False,
            }
            if rest:
                current_text_lines = [rest]
            seg_id += 1
        else:
            # Continuation of previous segment text
            current_text_lines.append(line)

    # Save last segment
    if current_meta and current_text_lines:
        current_meta["text"] = " ".join(current_text_lines).strip()
        segments.append(current_meta)

    # Clean up HTML entities
    for seg in segments:
        seg["text"] = (
            seg["text"]
            .replace("&quot;", '"')
            .replace("&amp;", "&")
            .replace("&lt;", "<")
            .replace("&gt;", ">")
            .replace("&#39;", "'")
        )

    return segments


async def generate_clip(text, output_path, voice, rate):
    """Generate one audio clip."""
    communicate = edge_tts.Communicate(text, voice, rate=rate)
    await communicate.save(output_path)


async def generate_voiceover(job_id, segments, voice, rate):
    """Full generation pipeline for a job."""
    job = jobs[job_id]
    job_temp = os.path.join(TEMP_DIR, job_id)
    os.makedirs(job_temp, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, f"{job_id}.mp3")

    try:
        total = len(segments)

        # Step 1: Generate clips
        job["status"] = "generating"
        for i, seg in enumerate(segments):
            clip_path = os.path.join(job_temp, f"clip_{seg['id']:03d}.mp3")
            job["progress"] = int((i / total) * 60)  # 0-60%
            job["message"] = f"Generating clip {i+1}/{total}..."

            await generate_clip(seg["text"], clip_path, voice, rate)
            seg["clip_path"] = clip_path

        # Step 2: Assemble
        job["status"] = "assembling"
        job["progress"] = 65
        job["message"] = "Assembling audio with timestamps..."

        # Separate prologue
        prologue = None
        timed = []
        for seg in segments:
            if seg.get("is_prologue"):
                prologue = seg
            else:
                timed.append(seg)

        # Calculate durations
        last_end_ms = max(time_to_ms(s["end"]) for s in timed) if timed else 0
        prologue_dur_ms = 0
        prologue_clip = None

        if prologue and os.path.exists(prologue.get("clip_path", "")):
            prologue_clip = AudioSegment.from_mp3(prologue["clip_path"])
            prologue_dur_ms = len(prologue_clip) + 1000

        total_ms = prologue_dur_ms + last_end_ms + 2000
        final = AudioSegment.silent(duration=total_ms)

        # Place prologue
        if prologue_clip:
            final = final.overlay(prologue_clip, position=0)

        # Place timed segments
        job["progress"] = 70
        for i, seg in enumerate(timed):
            cp = seg.get("clip_path", "")
            if not os.path.exists(cp):
                continue

            clip = AudioSegment.from_mp3(cp)
            start_ms = prologue_dur_ms + time_to_ms(seg["start"])
            end_ms = prologue_dur_ms + time_to_ms(seg["end"])
            available = end_ms - start_ms

            # Speed up if clip is too long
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
            job["progress"] = 70 + int((i / len(timed)) * 25)

        # Export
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
        # Cleanup temp clips
        if os.path.exists(job_temp):
            shutil.rmtree(job_temp, ignore_errors=True)


def run_async_job(job_id, segments, voice, rate):
    """Run async generation in a new event loop (for threading)."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(generate_voiceover(job_id, segments, voice, rate))
    loop.close()


def cleanup_old_files():
    """Remove output files older than CLEANUP_AGE_SECONDS."""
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
    return render_template("index.html", voices=VOICE_CATALOG)


@app.route("/api/generate", methods=["POST"])
def api_generate():
    """Start a voiceover generation job."""
    cleanup_old_files()

    data = request.get_json()
    transcript = data.get("transcript", "").strip()
    voice = data.get("voice", "en-US-GuyNeural")
    rate = data.get("rate", "-5%")

    if not transcript:
        return jsonify({"error": "Transcript is empty"}), 400

    # Parse segments
    segments = parse_transcript(transcript)
    if not segments:
        return jsonify({"error": "Could not parse any segments. Check your timestamp format."}), 400

    # Create job
    job_id = str(uuid.uuid4())[:8]
    jobs[job_id] = {
        "status": "queued",
        "progress": 0,
        "message": "Starting...",
        "created": datetime.now().isoformat(),
    }

    # Run in background thread
    thread = threading.Thread(
        target=run_async_job,
        args=(job_id, segments, voice, rate)
    )
    thread.daemon = True
    thread.start()

    return jsonify({
        "job_id": job_id,
        "segments_found": len(segments),
        "has_prologue": any(s.get("is_prologue") for s in segments),
    })


@app.route("/api/status/<job_id>")
def api_status(job_id):
    """Check job status."""
    job = jobs.get(job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    return jsonify(job)


@app.route("/api/download/<filename>")
def api_download(filename):
    """Download generated audio."""
    filepath = os.path.join(OUTPUT_DIR, filename)
    if not os.path.exists(filepath):
        return jsonify({"error": "File not found"}), 404
    return send_file(filepath, as_attachment=True, download_name="voiceover.mp3")


@app.route("/api/preview", methods=["POST"])
def api_preview():
    """Generate a short preview clip with selected voice."""
    data = request.get_json()
    voice = data.get("voice", "en-US-GuyNeural")
    rate = data.get("rate", "-5%")
    text = "Welcome to VoiceCraft. This is a preview of how your voiceover will sound."

    preview_id = f"preview_{uuid.uuid4().hex[:6]}"
    preview_path = os.path.join(OUTPUT_DIR, f"{preview_id}.mp3")

    async def gen():
        await generate_clip(text, preview_path, voice, rate)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(gen())
    loop.close()

    return jsonify({"file": f"{preview_id}.mp3"})


@app.route("/api/voices")
def api_voices():
    """Return voice catalog."""
    return jsonify(VOICE_CATALOG)


# ============================================================
# RUN
# ============================================================

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
