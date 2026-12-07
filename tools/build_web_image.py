# build_web_image.py — one StickS3 image for the browser installer (AirPet's page), run by `just web-image`
# in a container (littlefs-python). It takes M5Stack's published UIFlow2 image for the StickS3,
# mounts its /flash filesystem (the "vfs" partition), adds what `just deploy-stick` copies, minus
# config.py (a family sets it up from the app), and writes the whole 8 MB back with a manifest
# for ESP Web Tools. Flashed from offset 0 it replaces everything, NVS included: a clean stick.
#
#   python build_web_image.py <uiflow.bin> <repo dir> <out dir> <version>

import ast
import io
import json
import os
import struct
import sys
import tokenize

from littlefs import LittleFS

BLOCK = 4096                 # MicroPython's LittleFS on the ESP32: 4 KB blocks, 32-byte reads and writes
STICK_FIRMWARE = ("stick_faces.py stick_input.py outing.py copycat.py shared.py reactions.py pulse.py "
                  "history.py walk.py facts.py settings.py setup.py").split()   # as the justfile's stick_firmware
IMAGE_NAME = "airpet-sticks3.bin"
MIN_FREE = 64 * 1024         # room left for its history, bag and logs once it's running


def strip_py(source):
    """The code without its comments and docstrings: the image is public, the notes in them
    are ours. A docstring becomes "" so a body that held only one stays valid."""
    docs = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                docs.add((first.lineno, first.col_offset))
    out = []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            tok = tok._replace(string="")
        elif tok.type == tokenize.STRING and tok.start in docs:
            tok = tok._replace(string='""')
        out.append(tok)
    stripped = "\n".join(line.rstrip() for line in tokenize.untokenize(out).split("\n"))
    ast.parse(stripped)          # still valid Python, or the build stops here
    return stripped


def partitions(image):
    """name -> (offset, size) from the partition table at 0x8000."""
    found = {}
    for i in range(0x8000, 0x8000 + 0xC00, 32):
        entry = image[i:i + 32]
        if entry[:2] != b"\xaa\x50":
            break
        offset, size = struct.unpack("<II", entry[4:12])
        found[entry[12:28].rstrip(b"\0").decode()] = (offset, size)
    return found


def put(fs, path, data):
    parts = path.strip("/").split("/")
    for i in range(1, len(parts)):
        d = "/" + "/".join(parts[:i])
        try:
            fs.mkdir(d)
        except FileExistsError:
            pass
    with fs.open(path, "wb") as f:
        f.write(data)


def build(uiflow_path, repo, out, version):
    image = bytearray(open(uiflow_path, "rb").read())
    if image[0] != 0xE9:
        sys.exit("%s isn't an ESP32 image (first byte %#x)" % (uiflow_path, image[0]))
    table = partitions(image)
    if "vfs" not in table:
        sys.exit("no vfs partition in %s: %s" % (uiflow_path, sorted(table)))
    offset, size = table["vfs"]
    if offset + size > len(image):
        sys.exit("the image stops before the end of vfs")
    region = bytearray(image[offset:offset + size])
    fs = LittleFS(block_size=BLOCK, block_count=size // BLOCK, read_size=32, prog_size=32,
                  lookahead_size=32, mount=False)
    fs.context.buffer = region
    fs.mount()

    # as deploy-stick: UIFlow2's boot.py kept aside, ours in its place, stick.py as main.py
    if "boot.py" in fs.listdir("/") and "boot_uiflow.py.bak" not in fs.listdir("/"):
        fs.rename("/boot.py", "/boot_uiflow.py.bak")
    files = [(name, name) for name in STICK_FIRMWARE + ["boot.py"]] + [("stick.py", "main.py")]
    files += [("sounds/" + n, "sounds/" + n) for n in sorted(os.listdir(os.path.join(repo, "sounds"))) if n.endswith(".wav")]
    files += [("sprites_stick/" + n, "sprites_stick/" + n)
              for n in sorted(os.listdir(os.path.join(repo, "sprites_stick"))) if n.endswith(".pack")]
    for src, dest in files:
        with open(os.path.join(repo, src), "rb") as f:
            data = f.read()
        if dest.endswith(".py"):
            data = strip_py(data.decode("utf-8")).encode("utf-8")   # the public image carries no notes
        put(fs, "/" + dest, data)
    put(fs, "/version.txt", version.encode())

    free = (fs.block_count - fs.used_block_count) * BLOCK
    fs.unmount()
    if free < MIN_FREE:
        sys.exit("only %d KB left on /flash: it needs %d KB to run" % (free // 1024, MIN_FREE // 1024))
    image[offset:offset + size] = region

    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, IMAGE_NAME), "wb") as f:
        f.write(image)
    manifest = {
        "name": "AirPet",
        "version": version,
        "new_install_prompt_erase": False,   # the image covers the whole flash, NVS included
        "new_install_improv_wait_time": 0,   # its firmware doesn't speak Improv: don't wait for it
        "builds": [{"chipFamily": "ESP32-S3", "parts": [{"path": IMAGE_NAME, "offset": 0}]}],
    }
    with open(os.path.join(out, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2)
    print("%s: %d files on /flash, %d KB free, %d bytes" % (IMAGE_NAME, len(files) + 1, free // 1024, len(image)))


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__ or "usage: build_web_image.py <uiflow.bin> <repo dir> <out dir> <version>")
    build(*sys.argv[1:])
