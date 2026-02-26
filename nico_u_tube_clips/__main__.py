"""
nico_u_tube_clips — Download and clip YouTube videos from the terminal.

Run with: uv run python -m nico_u_tube_clips

Architecture overview:
  - yt-dlp  = the delivery truck. Fetches the raw video file from YouTube.
  - ffmpeg  = the scissors. Cuts it to exactly the clip you want.
  - ffmpeg-python = Python wrapper that lets us call ffmpeg from code.
"""

import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import ffmpeg
import yt_dlp


# ── Time Helpers ──────────────────────────────────────────────────────────────

def parse_time(time_str: str) -> str:
    """
    Convert a period-separated time entry to HH:MM:SS format for ffmpeg.

    The user types periods instead of colons because colons are awkward to type
    quickly. Internally we convert to the standard format ffmpeg expects.

    Examples:
        "1.23.45"  →  "01:23:45"   (1 hour, 23 minutes, 45 seconds)
        "5.30"     →  "00:05:30"   (5 minutes, 30 seconds)
        "45"       →  "00:00:45"   (45 seconds)
    """
    parts = time_str.strip().split(".")

    # Unpack depending on how many components were given
    if len(parts) == 3:
        h, m, s = parts
    elif len(parts) == 2:
        h, m, s = "0", parts[0], parts[1]
    elif len(parts) == 1:
        h, m, s = "0", "0", parts[0]
    else:
        raise ValueError(f"Cannot parse '{time_str}'. Use H.MM.SS, MM.SS, or SS.")

    try:
        h_int, m_int, s_int = int(h), int(m), int(s)
    except ValueError:
        raise ValueError(f"Each time component must be a whole number. Got: '{time_str}'")

    if not (0 <= m_int < 60 and 0 <= s_int < 60):
        raise ValueError(f"Minutes and seconds must be 0–59. Got {m_int}m {s_int}s.")

    return f"{h_int:02d}:{m_int:02d}:{s_int:02d}"


def hms_to_seconds(hms: str) -> int:
    """
    Convert HH:MM:SS to a plain integer number of seconds.
    Used to calculate clip duration and to validate that end > start.
    """
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


# ── Preflight Check ───────────────────────────────────────────────────────────

def check_ffmpeg_installed():
    """
    Confirm the ffmpeg binary exists on the system PATH before doing any work.

    ffmpeg-python (the pip package) is just a Python wrapper — it calls out to
    the actual ffmpeg binary that lives on your Mac. The binary must be installed
    separately via: brew install ffmpeg
    """
    import shutil
    if shutil.which("ffmpeg") is None:
        print("\n❌  ffmpeg is not installed or not on your PATH.")
        print("    Fix it with: brew install ffmpeg\n")
        sys.exit(1)


# ── Download ──────────────────────────────────────────────────────────────────

def download_video(url: str, output_template: str) -> str:
    """
    Use yt-dlp to download the best available video+audio from YouTube.

    yt-dlp is the delivery truck: it handles all the authentication, format
    selection, and network work so ffmpeg receives a clean local file to edit.

    Args:
        url:             The full YouTube URL.
        output_template: Base file path without extension (yt-dlp adds it).

    Returns:
        The full path to the downloaded file on disk.
    """
    ydl_opts = {
        # Best quality MP4 video + M4A audio; fall back to any best format.
        # Using mp4+m4a gives us the cleanest input for ffmpeg's H.264 encode.
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",

        # %(ext)s lets yt-dlp append the correct extension automatically
        "outtmpl": output_template + ".%(ext)s",

        # If the video and audio arrive as separate streams, merge into MP4
        "merge_output_format": "mp4",

        # Skip writing subtitles or thumbnails — we only need the video
        "writesubtitles": False,
        "writeautomaticsub": False,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        ext = info.get("ext", "mp4")

    # Determine the final filename — merged output is always .mp4
    candidate = f"{output_template}.{ext}"
    if not os.path.exists(candidate):
        candidate = f"{output_template}.mp4"

    if not os.path.exists(candidate):
        raise FileNotFoundError(
            f"Downloaded file not found. Expected: '{candidate}'"
        )

    return candidate


# ── Trim ──────────────────────────────────────────────────────────────────────

def trim_clip(input_path: str, output_path: str, start: str, end: str):
    """
    Use ffmpeg to cut the clip from start to end and encode for iPhone compatibility.

    ffmpeg is the scissors: it seeks to your start point, reads exactly as many
    seconds as you need, and writes a new file. Nothing outside the clip is kept.

    Encoding choices:
        libx264  = H.264 video codec — plays on every iPhone, Android, browser
        aac      = AAC audio codec   — same universal compatibility
        faststart = moves MP4 metadata to the front so it streams/MMS cleanly

    Args:
        input_path:  Path to the downloaded source video.
        output_path: Where to write the finished clip.
        start:       Start timestamp in HH:MM:SS format.
        end:         End timestamp in HH:MM:SS format.
    """
    duration = hms_to_seconds(end) - hms_to_seconds(start)

    (
        ffmpeg
        # Placing ss BEFORE .input() is "input seeking" — ffmpeg skips to the
        # timestamp before decoding, which is much faster than output seeking.
        .input(input_path, ss=start)
        .output(
            output_path,
            t=duration,            # Capture exactly this many seconds
            vcodec="libx264",      # Re-encode to H.264
            acodec="aac",          # Re-encode audio to AAC
            video_bitrate="4000k", # High quality; adjust down if files are too large
            audio_bitrate="192k",
            movflags="faststart",  # Put metadata at file start — better for sharing
        )
        .overwrite_output()        # Overwrite if the output file already exists
        .run()
    )


# ── Entry Point ───────────────────────────────────────────────────────────────

def main():
    print("\n=== nico_u_tube_clips ===")
    print("Clip any YouTube video to an MP4\n")

    # Bail early if ffmpeg isn't installed — no point continuing without it
    check_ffmpeg_installed()

    # ── 1. YouTube URL ────────────────────────────────────────────────────────
    url = input("YouTube URL: ").strip()
    if not url:
        print("❌  No URL entered.")
        sys.exit(1)
    if "youtube.com" not in url and "youtu.be" not in url:
        print("❌  That doesn't look like a YouTube URL.")
        sys.exit(1)

    # ── 2. Start time ─────────────────────────────────────────────────────────
    raw_start = input("Start time (e.g. 1.23.45 for 1h 23m 45s): ").strip()
    try:
        start_time = parse_time(raw_start)
    except ValueError as e:
        print(f"❌  Invalid start time — {e}")
        sys.exit(1)

    # ── 3. End time ───────────────────────────────────────────────────────────
    raw_end = input("End time   (e.g. 1.25.00 for 1h 25m 00s): ").strip()
    try:
        end_time = parse_time(raw_end)
    except ValueError as e:
        print(f"❌  Invalid end time — {e}")
        sys.exit(1)

    # Confirm end comes after start
    if hms_to_seconds(end_time) <= hms_to_seconds(start_time):
        print(f"❌  End time ({end_time}) must be after start time ({start_time}).")
        sys.exit(1)

    # ── 4. File name label ────────────────────────────────────────────────────
    label = input("File name label (e.g. goalhorn): ").strip()
    if not label:
        print("❌  No label entered.")
        sys.exit(1)

    # Replace anything that isn't a letter, number, dash, or underscore
    safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)

    # Final filename: label_MM-DD.mp4  (e.g. goalhorn_02-25.mp4)
    date_str = datetime.now().strftime("%m-%d")
    output_filename = f"{safe_label}_{date_str}.mp4"

    # Create Output/ folder in the current working directory if needed
    output_dir = Path.cwd() / "Output"
    output_dir.mkdir(exist_ok=True)
    output_path = str(output_dir / output_filename)

    print(f"\n  Clip range : {start_time} → {end_time}")
    print(f"  Output     : {output_path}\n")

    # ── 5. Download ───────────────────────────────────────────────────────────
    # Download to a temp directory so partial/failed downloads clean themselves up
    print("Step 1/2 — Downloading with yt-dlp...")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_base = os.path.join(tmpdir, "source_video")

        try:
            downloaded_file = download_video(url, tmp_base)
        except yt_dlp.utils.DownloadError as e:
            print(f"\n❌  Download failed: {e}")
            sys.exit(1)
        except FileNotFoundError as e:
            print(f"\n❌  {e}")
            sys.exit(1)
        except Exception as e:
            print(f"\n❌  Unexpected download error: {e}")
            sys.exit(1)

        # ── 6. Trim ───────────────────────────────────────────────────────────
        print("\nStep 2/2 — Trimming clip with ffmpeg...")

        try:
            trim_clip(downloaded_file, output_path, start_time, end_time)
        except ffmpeg.Error as e:
            # ffmpeg writes error details to stderr — decode and show them
            stderr = e.stderr.decode(errors="replace") if e.stderr else str(e)
            print(f"\n❌  ffmpeg error:\n{stderr}")
            sys.exit(1)
        except Exception as e:
            print(f"\n❌  Unexpected trim error: {e}")
            sys.exit(1)

    print(f"\n✅  Done! Saved to: {output_path}\n")


if __name__ == "__main__":
    main()
