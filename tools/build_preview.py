"""Build the offline demo and the Windows preview archive."""
from base64 import b64encode
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parents[1]
source = root / "windows"
out = root / "outputs"
(out / "ux").mkdir(parents=True, exist_ok=True)
page = Path(__file__).with_name("preview.html").read_text(encoding="utf8")
for name in ("googlesans", "notosansjp"):
    font = source / "fonts" / name
    data = b64encode(font.with_suffix(".ttf").read_bytes()).decode("ascii")
    page = page.replace(f"../fonts/{name}.ttf", "data:font/ttf;base64," + data)
    license_text = font.with_name(name + "-OFL.txt").read_text(encoding="utf8")
    page = page.replace("<style>", f"<!--\n{license_text}\n-->\n<style>")
records = (source / "demo.json").read_text(encoding="utf8").replace("<", r"\u003c")
(out / "ux" / "Mogu-UX.html").write_text(page.replace("DATA_HERE", records), encoding="utf8")
with ZipFile(out / "Mogu-Transcript-Windows11-Preview.zip", "w", ZIP_DEFLATED) as archive:
    for item in [*source.glob("*"), *source.glob("fonts/*")]:
        if item.is_file() and not item.name.startswith("."):
            archive.write(item, item.relative_to(source))
