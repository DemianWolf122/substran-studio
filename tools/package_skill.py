#!/usr/bin/env python3
"""Build dist/substran-studio.zip, ready to upload to a skill marketplace."""
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "substran-studio"
SRC = os.path.join(ROOT, "skills", NAME)
OUT = os.path.join(ROOT, "dist", NAME + ".zip")


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    files = []
    for folder, dirs, names in os.walk(SRC):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(names):
            if name.endswith((".pyc", ".DS_Store")):
                continue
            path = os.path.join(folder, name)
            files.append((path, os.path.join(NAME, os.path.relpath(path, SRC))))
    files.append((os.path.join(ROOT, "LICENSE"), os.path.join(NAME, "LICENSE")))
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, arc in files:
            info = zipfile.ZipInfo.from_file(path, arc.replace(os.sep, "/"))
            mode = 0o755 if arc.endswith(".py") else 0o644
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(path, "rb") as fh:
                zf.writestr(info, fh.read())
    print("%s (%d files, %.1f KB)" % (OUT, len(files), os.path.getsize(OUT) / 1024.0))


if __name__ == "__main__":
    main()
