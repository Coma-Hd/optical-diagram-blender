"""Set print density on a freshly generated Blender PNG, without decoding any pixels."""
from pathlib import Path
import struct
import zlib

def set_density(path, ppi):
    path = Path(path)
    if not 1 <= float(ppi) <= 10000:
        raise ValueError("Specify a print density between 1 and 10000 ppi")
    ppm = round(float(ppi) / 0.0254)
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Expected a PNG render")
    pieces = [data[:8]]
    pos = 8
    found_end = False
    while pos+12 <= len(data):
        n, tag = struct.unpack_from(">I4s", data, pos)
        end = pos + n + 12
        if end > len(data):
            raise ValueError("Incomplete PNG chunk")
        # Blender writes a second 72 ppi value in EXIF. Keep one density source.
        if tag not in (b"pHYs", b"eXIf"):
            pieces.append(data[pos:end])
        if tag == b"IHDR":
            chunk = b"pHYs" + struct.pack(">IIB", ppm, ppm, 1)
            pieces.append(struct.pack(">I", 9) + chunk + struct.pack(">I", zlib.crc32(chunk)))
        if tag == b"IEND":
            found_end = True
            break
        pos = end
    if not found_end:
        raise ValueError("Missing PNG end marker")
    pending = path.with_suffix(".ppi.tmp")
    with pending.open("xb") as stream:
        stream.writelines(pieces)
    pending.replace(path)

