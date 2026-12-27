"""Optional interoperability check with an unmodified checkout of Agent Sprite Forge.
python -X utf8 rma/test/forge_roundtrip.py <path-to-upstream-checkout>
"""

import io
import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tsukuru.sprite_art import PRESETS, render
from tsukuru.sprite_forge import export_pack, normalize, source, report


def verify(repo):
    scripts = repo / "skills/generate2dsprite/scripts"
    with TemporaryDirectory() as folder:
        root = Path(folder)
        sheet = render(PRESETS["courier"], 48, 48)
        with ZipFile(io.BytesIO(export_pack(sheet))) as pack:
            pack.extractall(root)
        built = root / "built"
        exported = root / "exported"
        manifest = built / "animation-clips.json"
        subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(scripts / "build_animation_clips.py"),
                "--manifest",
                str(root / "clips.json"),
                "--output-dir",
                str(built),
                "--no-reviews",
            ],
            check=True,
        )
        subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(scripts / "export_engine.py"),
                "--clips",
                str(manifest),
                "--target",
                "aseprite-json",
                "--output-dir",
                str(exported),
            ],
            check=True,
        )
        for f in (
            root / "clips.json",
            manifest,
            next((exported / "aseprite").glob("*.json")),
        ):
            back = normalize(source(f), 48, 48, align=False)
            assert back.tobytes() == sheet.tobytes(), f.name
            print(f.name, report(back)["sha256"])


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
