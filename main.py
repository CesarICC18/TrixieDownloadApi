from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse
from pydantic import BaseModel
import yt_dlp
import tempfile
import uuid
import os
import re

app = FastAPI(title="TrixieDownloads API")

class AudioRequest(BaseModel):
    url: str
    quality: int = 192

class VideoRequest(BaseModel):
    url: str
    quality: int = 720

def sanitize_filename(name: str) -> str:
    clean = re.sub(r'[\\/*?:"<>|]', "", name)
    return clean.strip()[:100] or "media"

def remove_file(path: str):
    if os.path.exists(path):
        os.remove(path)

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.get("/info")
def get_media_info(url: str):
    ydl_opts = {
        "quiet": True,
        "noplaylist": True,
        "js_runtimes": {"node": {"path": "/usr/local/bin/node"}},
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            formats = info.get("formats", [])

            heights = set()
            max_audio_abr = 0
            for f in formats:
                vcodec = f.get("vcodec")
                acodec = f.get("acodec")
                height = f.get("height")
                abr = f.get("abr") or 0

                if vcodec and vcodec != "none" and height:
                    heights.add(int(height))
                if acodec and acodec != "none" and abr > max_audio_abr:
                    max_audio_abr = abr

            video_qualities = sorted(list(heights)) if heights else [720]

            standard_bitrates = [128, 192, 256, 320]
            audio_qualities = [b for b in standard_bitrates if b <= max(max_audio_abr + 64, 192)]
            if not audio_qualities:
                audio_qualities = [128, 192]

            return {
                "title": info.get("title"),
                "thumbnail": info.get("thumbnail"),
                "duration": info.get("duration"),
                "platform": info.get("extractor_key"),
                "video_qualities": video_qualities,
                "audio_qualities": audio_qualities
            }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/download-audio")
def download_audio(request: AudioRequest, background_tasks: BackgroundTasks):
    temp_dir = tempfile.gettempdir()
    file_id = str(uuid.uuid4())
    output_template = os.path.join(temp_dir, f"{file_id}.%(ext)s")
    final_path = os.path.join(temp_dir, f"{file_id}.mp3")

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "noplaylist": True,
        "js_runtimes": {"node": {"path": "/usr/local/bin/node"}},
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": str(request.quality),
        }],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(request.url, download=True)
            title = sanitize_filename(info.get("title", "audio"))

        background_tasks.add_task(remove_file, final_path)
        return FileResponse(
            final_path,
            media_type="audio/mpeg",
            filename=f"{title}.mp3"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/download-video")
def download_video(request: VideoRequest, background_tasks: BackgroundTasks):
    temp_dir = tempfile.gettempdir()
    file_id = str(uuid.uuid4())
    output_template = os.path.join(temp_dir, f"{file_id}.%(ext)s")
    final_path = os.path.join(temp_dir, f"{file_id}.mp4")

    # Busca exactamente la resolución elegida o la más cercana inferior disponible
    ydl_opts = {
        "format": f"bestvideo[height<={request.quality}][ext=mp4]+bestaudio[ext=m4a]/best[height<={request.quality}][ext=mp4]/best",
        "outtmpl": output_template,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "js_runtimes": {"node": {"path": "/usr/local/bin/node"}},
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(request.url, download=True)
            title = sanitize_filename(info.get("title", "video"))

        background_tasks.add_task(remove_file, final_path)
        return FileResponse(
            final_path,
            media_type="video/mp4",
            filename=f"{title}.mp4"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
