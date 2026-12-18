import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prompts.base_class import base_class
from narration import add_narration, prepare_narration


def test_narration():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        manifest = root / "timing.json"
        manifest.write_text(json.dumps({"durations": [1.0, 0.5]}), encoding="utf-8")
        for i, duration in enumerate([1.0, 0.5]):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", str(root / f"{i}.mp3")], check=True)
        scene = base_class.replace("narration_path = None", f"narration_path = {str(manifest)!r}")
        (root / "scene.py").write_text("from manim import *\n" + scene + "\nclass TestScene(TeachingScene):\n    def construct(self):\n        self.setup_layout('Test', ['First', 'Second'])\n        self.narrate(0)\n        self.wait(0.2)\n        self.narrate(1)\n        self.wait(1.2)\n", encoding="utf-8")
        subprocess.run([sys.executable, "-m", "manim", "-ql", "scene.py", "TestScene"], cwd=root, check=True, capture_output=True, text=True)
        starts = json.loads(manifest.read_text(encoding="utf-8"))["starts"]
        assert len(starts) == 2 and starts[1] >= starts[0] + 0.95, starts
        video = next((root / "media" / "videos").rglob("TestScene.mp4"))
        output = add_narration(video, manifest)
        streams = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", output], text=True)
        assert "video" in streams and "audio" in streams
        def duration(path):
            return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)], text=True))
        assert 0.5 <= duration(output) - duration(video) <= 0.8
        manifest.write_text(json.dumps({"durations": [1.0, 0.5], "starts": [0, 0.1]}), encoding="utf-8")
        try:
            add_narration(video, manifest)
            raise AssertionError("Overlapping narration should fail")
        except ValueError:
            pass
        print("Narration timing and mux OK")


if __name__ == "__main__":
    test_narration()
    if "--online" in sys.argv:
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as temp:
            path = prepare_narration(SimpleNamespace(id="test", lecture_lines=["Testing automatic narration."]), temp)
            assert json.loads(path.read_text(encoding="utf-8"))["durations"][0] > 0
            print("Online Edge TTS OK")
