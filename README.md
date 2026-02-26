# nico_u_tube_clips

A terminal tool for downloading and clipping YouTube videos to MP4.

## Prerequisites

```bash
brew install ffmpeg
```

## Setup

```bash
git clone https://github.com/nickgcamp/Nico_U_Tube_Clips.git
cd Nico_U_Tube_Clips
```

## Usage

```bash
uv run python -m nico_u_tube_clips
```

You'll be prompted for:

1. **YouTube URL** — any standard `youtube.com` or `youtu.be` link
2. **Start time** — use period separators (e.g. `1.23.45` = 1h 23m 45s)
3. **End time** — same format
4. **Label** — used in the output filename (e.g. `goalhorn`)

Output is saved to `Output/label_MM-DD.mp4` in your current directory.

### Time format examples

| Input | Means |
|-------|-------|
| `45` | 45 seconds |
| `5.30` | 5 min 30 sec |
| `1.23.45` | 1 hr 23 min 45 sec |

## How it works

- **yt-dlp** downloads the best available video+audio from YouTube
- **ffmpeg** cuts the clip and re-encodes to H.264/AAC for universal compatibility

## Dependencies

Managed with [uv](https://github.com/astral-sh/uv). See `pyproject.toml`.
