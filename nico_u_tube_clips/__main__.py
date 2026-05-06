"""
nico_u_tube_clips — Download and clip YouTube videos via a GUI.

Run with: uv run python -m nico_u_tube_clips
"""

import os
import subprocess
import sys
import tempfile
import threading
import tkinter.filedialog
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
import ffmpeg
import yt_dlp

# ── Palette ───────────────────────────────────────────────────────────────────

BG            = "#0F0F1A"
INPUT_BG      = "#1A1B2E"
INPUT_BORDER  = "#2D2E48"
PRIMARY       = "#E8A020"
PRIMARY_HOVER = "#F5B535"
TEXT          = "#F0EBE0"
MUTED         = "#7A798A"
ERROR_CLR     = "#FF6B6B"
SUCCESS_CLR   = "#68CC88"


# ── Core helpers ──────────────────────────────────────────────────────────────

def hms_to_seconds(hms: str) -> int:
    h, m, s = hms.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def check_ffmpeg_installed():
    import shutil
    if shutil.which("ffmpeg") is None:
        sys.exit("ffmpeg not found — install it with: brew install ffmpeg")


def download_video(url: str, output_template: str, progress_hooks=None) -> str:
    ydl_opts = {
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
        "outtmpl": output_template + ".%(ext)s",
        "merge_output_format": "mp4",
        "writesubtitles": False,
        "writeautomaticsub": False,
    }
    if progress_hooks:
        ydl_opts["progress_hooks"] = progress_hooks

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        ext = info.get("ext", "mp4")

    candidate = f"{output_template}.{ext}"
    if not os.path.exists(candidate):
        candidate = f"{output_template}.mp4"
    if not os.path.exists(candidate):
        raise FileNotFoundError(f"Downloaded file not found. Expected: '{candidate}'")
    return candidate


def trim_clip(input_path: str, output_path: str, start: str, end: str):
    duration = hms_to_seconds(end) - hms_to_seconds(start)

    (
        ffmpeg
        .input(input_path, ss=start)
        .output(
            output_path,
            t=duration,
            vcodec="libx264",
            acodec="aac",
            video_bitrate="4000k",
            audio_bitrate="192k",
            movflags="faststart",
        )
        .overwrite_output()
        .run()
    )

    if os.path.getsize(output_path) == 0:
        os.remove(output_path)
        raise RuntimeError(
            f"ffmpeg produced an empty file — "
            f"start ({start}) or end ({end}) may be past the video's actual duration."
        )


# ── GUI ───────────────────────────────────────────────────────────────────────

class ClipperApp:
    def __init__(self, root: ctk.CTk):
        self.root = root
        self._save_path = ""
        self._build_ui()

    # ── Layout ────────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.root.configure(fg_color=BG)

        frame = ctk.CTkFrame(self.root, fg_color=BG, corner_radius=0)
        frame.pack(fill="both", expand=True)

        PX = 28  # horizontal padding constant

        # Title
        ctk.CTkLabel(
            frame, text="clip.",
            font=ctk.CTkFont(size=22, weight="bold"),
            text_color=PRIMARY, anchor="w",
        ).pack(fill="x", padx=PX, pady=(24, 20))

        # URL
        self.url_entry = ctk.CTkEntry(
            frame,
            placeholder_text="youtube url",
            placeholder_text_color=MUTED,
            fg_color=INPUT_BG, border_color=INPUT_BORDER, border_width=1,
            text_color=TEXT, height=44, corner_radius=8,
            font=ctk.CTkFont(size=13),
        )
        self.url_entry.pack(fill="x", padx=PX, pady=(0, 16))

        # Start / end time rows
        self._time_row(frame, "start", PX)
        self._time_row(frame, "end",   PX)

        # Save As
        save_row = ctk.CTkFrame(frame, fg_color=BG)
        save_row.pack(fill="x", padx=PX, pady=(0, 8))

        ctk.CTkButton(
            save_row, text="save as...", command=self._on_save_as,
            fg_color=INPUT_BG, hover_color="#22243A",
            text_color=MUTED, border_color=INPUT_BORDER, border_width=1,
            height=34, corner_radius=8, font=ctk.CTkFont(size=12), width=110,
        ).pack(side="left")

        self.path_label = ctk.CTkLabel(
            save_row, text="no file selected",
            text_color=MUTED, font=ctk.CTkFont(size=11), anchor="w",
        )
        self.path_label.pack(side="left", padx=(10, 0))

        # Download button
        self.download_btn = ctk.CTkButton(
            frame, text="download clip", command=self._on_download,
            fg_color=PRIMARY, hover_color=PRIMARY_HOVER,
            text_color=BG, height=48, corner_radius=10,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        self.download_btn.pack(fill="x", padx=PX, pady=(10, 14))

        # Progress bar — not packed until work starts; inserted before status_label
        self.progress_bar = ctk.CTkProgressBar(
            frame,
            fg_color=INPUT_BG, progress_color=PRIMARY,
            corner_radius=4, height=6,
        )
        self.progress_bar.set(0)

        # Status
        self.status_label = ctk.CTkLabel(
            frame, text="",
            text_color=MUTED, font=ctk.CTkFont(size=12), anchor="w",
        )
        self.status_label.pack(fill="x", padx=PX, pady=(0, 2))

        # Error
        self.error_label = ctk.CTkLabel(
            frame, text="",
            text_color=ERROR_CLR, font=ctk.CTkFont(size=12),
            anchor="w", wraplength=364,
        )
        self.error_label.pack(fill="x", padx=PX, pady=(0, 20))

    def _time_row(self, parent, which: str, px: int):
        row = ctk.CTkFrame(parent, fg_color=BG)
        row.pack(fill="x", padx=px, pady=(0, 14))

        ctk.CTkLabel(
            row,
            text="start  " if which == "start" else "end    ",
            text_color=MUTED, font=ctk.CTkFont(size=12), width=42,
        ).pack(side="left")

        def field(ph):
            e = ctk.CTkEntry(
                row,
                placeholder_text=ph, placeholder_text_color=MUTED,
                fg_color=INPUT_BG, border_color=INPUT_BORDER, border_width=1,
                text_color=TEXT, height=40, width=56,
                corner_radius=8, font=ctk.CTkFont(size=13), justify="center",
            )
            e.pack(side="left")
            return e

        def colon():
            ctk.CTkLabel(
                row, text=":", text_color=MUTED,
                font=ctk.CTkFont(size=16), width=16,
            ).pack(side="left")

        h = field("h")
        colon()
        m = field("mm")
        colon()
        s = field("ss")

        setattr(self, f"{which}_h", h)
        setattr(self, f"{which}_m", m)
        setattr(self, f"{which}_s", s)

    # ── Save As ───────────────────────────────────────────────────────────────

    def _on_save_as(self):
        output_dir = Path.cwd() / "Output"
        output_dir.mkdir(exist_ok=True)
        date_str = datetime.now().strftime("%m-%d")

        path = tkinter.filedialog.asksaveasfilename(
            initialdir=str(output_dir),
            initialfile=f"clip_{date_str}.mp4",
            defaultextension=".mp4",
            filetypes=[("MP4 video", "*.mp4"), ("All files", "*.*")],
            title="Save clip as...",
        )
        if path:
            self._save_path = path
            display = path if len(path) <= 45 else "..." + path[-42:]
            self.path_label.configure(text=display, text_color=TEXT)

    # ── Validate ──────────────────────────────────────────────────────────────

    def _validate_inputs(self):
        url = self.url_entry.get().strip()
        if not url:
            raise ValueError("paste a youtube url first.")
        if "youtube.com" not in url and "youtu.be" not in url:
            raise ValueError("that doesn't look like a youtube url.")

        def read_hms(which):
            h_raw = getattr(self, f"{which}_h").get().strip() or "0"
            m_raw = getattr(self, f"{which}_m").get().strip() or "0"
            s_raw = getattr(self, f"{which}_s").get().strip() or "0"
            try:
                h, m, s = int(h_raw), int(m_raw), int(s_raw)
            except ValueError:
                raise ValueError(f"{which} time fields must be whole numbers.")
            if not (0 <= m <= 59 and 0 <= s <= 59):
                raise ValueError(f"{which} time: minutes and seconds must be 0–59.")
            return f"{h:02d}:{m:02d}:{s:02d}"

        start_hms = read_hms("start")
        end_hms   = read_hms("end")

        if hms_to_seconds(end_hms) <= hms_to_seconds(start_hms):
            raise ValueError("end time must be after start time.")
        if not self._save_path:
            raise ValueError("choose an output file with 'save as...' first.")

        return url, start_hms, end_hms, self._save_path

    # ── Download ──────────────────────────────────────────────────────────────

    def _on_download(self):
        self._set_error("")
        self._set_status("")

        try:
            url, start_hms, end_hms, save_path = self._validate_inputs()
        except ValueError as e:
            self._set_error(str(e))
            return

        self.download_btn.configure(state="disabled")
        self.progress_bar.configure(mode="determinate")
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", padx=28, pady=(0, 8), before=self.status_label)

        threading.Thread(
            target=self._worker,
            args=(url, start_hms, end_hms, save_path),
            daemon=True,
        ).start()

    # ── Worker (background thread) ────────────────────────────────────────────

    def _worker(self, url, start_hms, end_hms, save_path):
        self.root.after(0, lambda: self._set_status("downloading..."))

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_base = os.path.join(tmpdir, "source_video")

                downloaded_file = download_video(
                    url, tmp_base, progress_hooks=[self._on_progress]
                )

                self.root.after(0, lambda: self._set_status("trimming clip..."))
                self.root.after(0, self._switch_indeterminate)

                trim_clip(downloaded_file, save_path, start_hms, end_hms)

        except yt_dlp.utils.DownloadError as e:
            msg = f"download failed: {str(e)[:200]}"
            self.root.after(0, lambda m=msg: self._finish_error(m))
            return
        except RuntimeError as e:
            self.root.after(0, lambda m=str(e): self._finish_error(m))
            return
        except ffmpeg.Error as e:
            stderr = e.stderr.decode(errors="replace") if e.stderr else str(e)
            self.root.after(0, lambda m=f"ffmpeg error: {stderr[:300]}": self._finish_error(m))
            return
        except Exception as e:
            self.root.after(0, lambda m=f"unexpected error: {e}": self._finish_error(m))
            return

        folder = str(Path(save_path).parent)
        self.root.after(0, lambda: self._on_success(folder))

    # ── Progress hook (fires on download thread → schedules to main) ──────────

    def _on_progress(self, d):
        if d.get("status") == "downloading":
            total      = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes", 0)
            if total > 0:
                pct = downloaded / total
                self.root.after(0, lambda p=pct: self.progress_bar.set(p))
        elif d.get("status") == "finished":
            self.root.after(0, lambda: self.progress_bar.set(1.0))

    # ── UI state helpers (all called on main thread) ──────────────────────────

    def _switch_indeterminate(self):
        self.progress_bar.configure(mode="indeterminate")
        self.progress_bar.start()

    def _stop_progress(self):
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate")

    def _set_status(self, msg):
        self.status_label.configure(text=msg, text_color=MUTED)

    def _set_error(self, msg):
        self.error_label.configure(text=msg)

    def _on_success(self, folder):
        self._stop_progress()
        self.progress_bar.set(1.0)
        self.status_label.configure(text="done — clip saved.", text_color=SUCCESS_CLR)
        self.download_btn.configure(state="normal")
        subprocess.run(["open", folder])

    def _finish_error(self, msg):
        self._stop_progress()
        self.progress_bar.pack_forget()
        self._set_status("")
        self._set_error(msg)
        self.download_btn.configure(state="normal")


# ── Entry Point ───────────────────────────────────────────────────────────────

def main():
    check_ffmpeg_installed()
    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    root.title("clip.")
    root.geometry("420x500")
    root.resizable(False, False)
    ClipperApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
