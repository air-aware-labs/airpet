# pack_sprites.py — packs each folder of sprites_stick/ into one file, sprites_stick/<folder>.pack,
# because the stick's flash hands out 4 KB blocks: 143 small PNGs cost 904 KB of blocks for
# 574 KB of bytes (2 Nov 2026, with 16 KB left). A pack is "PACK", a 4-byte big-endian length,
# a JSON index {name: [offset, length]} and the PNGs end to end; stick_faces._load reads one
# slice at a time. Runs under the MicroPython container (`just stick-sprites` ends with it).
import json
import os
import sys

MAGIC = b"PACK"

def pack(root, folder):
    path = "%s/%s" % (root, folder)
    names = sorted(f for f in os.listdir(path) if f.endswith(".png"))
    blobs, index, at = [], {}, 0
    for f in names:
        with open("%s/%s" % (path, f), "rb") as fh:
            data = fh.read()
        index[f[:-4]] = [at, len(data)]
        blobs.append(data)
        at += len(data)
    head = json.dumps(index).encode()
    with open("%s/%s.pack" % (root, folder), "wb") as out:
        out.write(MAGIC)
        out.write(len(head).to_bytes(4, "big"))
        out.write(head)
        for b in blobs:
            out.write(b)
    return len(names), 4 + 4 + len(head) + at

def main(root):
    total = 0
    for folder in sorted(os.listdir(root)):
        if os.stat("%s/%s" % (root, folder))[0] & 0x4000:
            n, size = pack(root, folder)
            total += size
            print("%-12s %3d files -> %s.pack, %d KB" % (folder, n, folder, (size + 1023) // 1024))
    print("%d KB in packs, %d flash blocks" % ((total + 1023) // 1024, (total + 4095) // 4096))

main(sys.argv[1] if len(sys.argv) > 1 else "sprites_stick")
