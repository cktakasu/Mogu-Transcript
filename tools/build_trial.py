"""Build a source-only Windows test kit without user data, environments or models."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = (
    "Setup.ps1",
    "Speak-Test.ps1",
    "requirements-*.txt",
    "tools/*.py",
    "tools/preview.html",
    "tests/*.py",
    "fixtures/EN_*",
    "fixtures/business.tsv",
    "fixtures/translation-context.tsv",
    "windows/*.cmd",
    "windows/*.ps1",
    "windows/*.xaml",
    "windows/demo.json",
    "windows/README.md",
    "windows/fonts/*.ttf",
    "windows/fonts/*-OFL.txt",
    "README.md",
    "docs/*.md",
    "fixtures/SuperIntern_observations.csv",
)


def build(path):
    path.parent.mkdir(exist_ok=True, parents=True)
    with ZipFile(path, "x", ZIP_DEFLATED) as archive:
        for pattern in PATTERNS:
            files = sorted(ROOT.glob(pattern))
            if not files:
                raise FileNotFoundError(pattern)
            for f in files:
                if f.is_symlink() or not f.is_file():
                    raise ValueError(f)
                archive.write(f, f.relative_to(ROOT))


if __name__ == "__main__":
    build(ROOT / "outputs" / "Mogu-Transcript-Windows11-Trial.zip")
