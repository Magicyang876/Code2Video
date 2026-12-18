import asyncio
import hashlib
import json
import subprocess
from pathlib import Path


def prepare_narration(section, output_dir, voice=None):
    import edge_tts

    if not section.lecture_lines or any(not isinstance(line, str) or not line.strip() for line in section.lecture_lines):
        raise ValueError(f"{section.id}: narration requires non-empty lecture lines")
    voice = voice or "en-US-EmmaMultilingualNeural"
    folder = Path(output_dir) / f"{section.id}_narration"
    folder.mkdir(parents=True, exist_ok=True)
    manifest_path = folder / "timing.json"
    signature = hashlib.sha256(json.dumps([voice, section.lecture_lines], ensure_ascii=False).encode()).hexdigest()
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (manifest.get("signature") == signature and len(manifest.get("durations", [])) == len(section.lecture_lines)
                and all((folder / f"{i}.mp3").is_file() for i in range(len(section.lecture_lines)))):
            return manifest_path
    manifest_path.unlink(missing_ok=True)

    async def synthesize():
        for i, line in enumerate(section.lecture_lines):
            path = folder / f"{i}.mp3"
            await edge_tts.Communicate(line, voice).save(str(path))

    asyncio.run(synthesize())
    durations = []
    for i in range(len(section.lecture_lines)):
        result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(folder / f"{i}.mp3")], capture_output=True, text=True, check=True)
        duration = float(result.stdout.strip())
        if duration <= 0:
            raise ValueError(f"{section.id}: empty narration audio")
        durations.append(duration)
    manifest_path.write_text(json.dumps({"signature": signature, "durations": durations}), encoding="utf-8")
    return manifest_path


def add_narration(video, manifest_path):
    video, manifest_path = Path(video), Path(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    starts = manifest.get("starts", [])
    durations = manifest["durations"]
    if len(starts) != len(durations) or any(not isinstance(x, (int, float)) or x < 0 for x in starts) or any(b < a + d - 0.1 for a, b, d in zip(starts, starts[1:], durations)):
        raise ValueError(f"Invalid narration timeline: {manifest_path}")
    output = manifest_path.parent / "narrated.mp4"
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video)], text=True).strip())
    cmd = ["ffmpeg", "-y", "-i", str(video)]
    for i in range(len(starts)):
        cmd += ["-i", str(manifest_path.parent / f"{i}.mp3")]
    filters = [f"[{i+1}:a]adelay={round((start + 0.3) * 1000)}:all=1[a{i}]" for i, start in enumerate(starts)]
    filters.append("".join(f"[a{i}]" for i in range(len(starts))) + f"amix=inputs={len(starts)}:duration=longest:normalize=0,apad[aout]")
    cmd += ["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[aout]", "-vf", f"tpad=start_mode=clone:start_duration=0.3:stop_mode=clone:stop_duration=0.3,fade=t=in:st=0:d=0.3,fade=t=out:st={duration + 0.3}:d=0.3", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(output)]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    return str(output)
