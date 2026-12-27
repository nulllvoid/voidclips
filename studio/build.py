"""Identify the code loaded at session start, including unpacked installations."""
from hashlib import sha256
from pathlib import Path


def fingerprint():
    root = Path(__file__).resolve().parent
    files = [*root.glob("*.py"), *root.glob("static/*")]
    digest = sha256()
    for file in sorted(files):
        if file.suffix in (".py", ".js", ".css", ".html"):
            digest.update(file.relative_to(root).as_posix().encode())
            digest.update(b"\0")
            digest.update(file.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:10]


BUILD = fingerprint()
RENDERER = 3
