"""Produce a clean standalone runtime ZIP or a separately distributable map pack."""
import argparse
from pathlib import Path
import stat
import zipfile


def safe_file(path):
    if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
        raise ValueError(f"Links are not distributable: {path}")
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing or empty: {path}")
    return path


def files_under(root):
    if not root.is_dir() or root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise ValueError(f"Expected an ordinary directory: {root}")
    for child in sorted(root.iterdir()):
        if child.is_dir():
            yield from files_under(child)
        elif child.is_symlink() or not child.is_file():
            raise ValueError(f"Unexpected file: {child}")
        else:
            yield child


def package(output, app=None, tiles=None):
    files = {}
    if app is not None:
        exe = "CommunityGIS.exe" if (app / "CommunityGIS.exe").exists() else "CommunityGIS"
        files[exe] = safe_file(app / exe)
        files["开始使用.txt"] = safe_file(app / "开始使用.txt")
        safe_file(app / "wwwroot/index.html")
        for path in files_under(app / "wwwroot"):
            name = path.relative_to(app)
            if (path.suffix.lower() in {".db", ".sqlite", ".map", ".zip"} or
                    path.name.lower() in {"appsettings.json", "map-providers.local.json", ".env"} or
                    any(part.lower() in {"photos", "data", "backup", "tiles"} for part in name.parts)):
                raise ValueError(f"Unexpected file in web output: {name}")
            files[name.as_posix()] = path
    else:
        for path in files_under(tiles):
            parts = list(path.relative_to(tiles).parts)
            ext = path.suffix.lower()
            if ext in {".jpg", ".jpeg", ".png", ".webp", ".pbf", ".mvt", ".avif"}:
                if len(parts) < 4 or not all(x.isdecimal() for x in (parts[-3], parts[-2], path.stem)):
                    continue
                if parts[0] == "jlyh":
                    parts[0] = "satellite"
            elif ext not in {".pmtiles", ".pbtiles"}:
                continue
            name = "tiles/" + "/".join(parts)
            if name in files:
                raise ValueError(f"Duplicate map tile: {name}")
            files[name] = safe_file(path)
        if not files:
            raise ValueError("No XYZ tiles or PMTiles archives found")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for name, path in files.items():
            archive.write(path, "CommunityGIS/" + name)
        if app is not None:
            # Create the default drop locations without copying any local tiles.
            for folder in ("satellite", "labels"):
                archive.writestr(f"CommunityGIS/tiles/{folder}/", b"")
            archive.writestr("CommunityGIS/appsettings.json", '{"port":5180,"listen":["127.0.0.1"]}')
            if exe.endswith(".exe"):
                archive.writestr("CommunityGIS/启动社区管理.cmd", '@echo off\r\ncd /d "%~dp0"\r\nCommunityGIS.exe\r\nif errorlevel 1 pause\r\n')
            else:
                archive.getinfo("CommunityGIS/" + exe).external_attr = (stat.S_IFREG | 0o755) << 16
    print(f"{output} ({output.stat().st_size:,} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--app", type=Path, help="Clean runtime staging directory")
    source.add_argument("--tiles", type=Path, help="Build a standalone map pack from this tiles directory")
    parser.add_argument("--output", type=Path, required=True)
    package(**vars(parser.parse_args()))
