"""Stream every application layer from docker save, including superseded files."""
import gzip
import json
import shutil
import sys
import tarfile

base = sys.argv[1]
with tarfile.open(fileobj=sys.stdin.buffer) as image:
    manifest, = json.load(image.extractfile("manifest.json"))
    config = json.load(image.extractfile(manifest["Config"]))
    inherited = json.loads(base)
    layers = manifest["Layers"]
    hashes = config["rootfs"]["diff_ids"]
    if (not inherited or hashes[:len(inherited)] != inherited
            or len(layers) != len(hashes) or len(layers) <= len(inherited)):
        raise ValueError("Cannot establish application layer boundary")
    for number, path in enumerate(layers[len(inherited):], 1):
        print(f"Checking application layer {number}", file=sys.stderr)
        with image.extractfile(path) as stream:
            magic = stream.read(4)
            stream.seek(0)
            if magic == b"\x28\xb5\x2f\xfd":
                raise ValueError("Unsupported zstd layer")
            content = gzip.GzipFile(fileobj=stream) if magic.startswith(b"\x1f\x8b") else stream
            # Verify this is a tar stream before scanning it without extraction.
            tarfile.TarInfo.frombuf(content.read(512), "utf-8", "surrogateescape")
            content.seek(0)
            shutil.copyfileobj(content, sys.stdout.buffer)
