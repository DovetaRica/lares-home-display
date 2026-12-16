"""Export a public source tree without reading any local secret/runtime file."""
from pathlib import Path
import re
import tomllib
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = ("README.md","LICENSE","pyproject.toml","MANIFEST.in",".env.example",
              ".gitignore",".dockerignore","Dockerfile","compose.example.yaml","render_preview.py")
CONFIG_FILES = ("entities.example.yaml","display.yaml","refresh.yaml","insight.yaml")
DOC_FILES = ("ARCHITECTURE.md","HARDWARE.md","DEPLOYMENT.md","NOTICE.md","ACCEPTANCE.md")
SCRIPT_FILES = ("render_demo.py","render_preview.py","export_public.py")
PRIVATE_IP = re.compile(r"\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")


def public_files():
    paths = [ROOT/name for name in ROOT_FILES]
    paths += [ROOT/"config"/name for name in CONFIG_FILES]
    paths += [ROOT/"docs"/name for name in DOC_FILES]
    paths += [ROOT/"scripts"/name for name in SCRIPT_FILES]
    paths += [ROOT/"docs/images"/(name+".png") for name in ("normal","alert","offline")]
    paths += list((ROOT/"src/lares_display").rglob("*.py"))
    paths += list((ROOT/"src/lares_display/defaults").glob("*.yaml"))
    paths += list((ROOT/"tests").glob("*.py"))
    for path in sorted(set(paths)):
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError("Public export contains a missing file or unsafe path")
        if path.suffix in (".py",".yaml",".md",".toml",".in") or path.name == ".env.example":
            value = path.read_text(encoding="utf-8")
            if PRIVATE_IP.search(value) or ("-----BEGIN " + "PRIVATE KEY-----") in value:
                raise ValueError(f"Private-looking content in {path.relative_to(ROOT)}; export stopped")
        yield path


def main():
    paths = list(public_files())  # Verify every input before creating the archive.
    version = tomllib.loads((ROOT/"pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    target = ROOT/"dist"/f"lares-home-display-v{version}-source.zip"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target,"w",compression=ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path,arcname="lares-home-display/"+path.relative_to(ROOT).as_posix())
    print(f"Public source: {target.name} ({len(paths)} files)")


if __name__ == "__main__":
    main()
