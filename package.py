"""Create an upload-ready ZIP with index.html at the archive root."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parent
target = root.parent / "手势风景_浏览器互动版.zip"
paths = [root / name for name in ("index.html", "app.js", "style.css", "config.json", "README.md")]
paths += [p for folder in ("assets", "vendor") for p in (root / folder).rglob("*") if p.is_file()]
with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=6) as archive:
    for path in paths:
        archive.write(path, path.relative_to(root))
print(f"Created {target} ({target.stat().st_size / 1024 / 1024:.1f} MiB, {len(paths)} files)")
