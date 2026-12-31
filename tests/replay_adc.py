"""Process the two stored 1024-point records per batch using PB2 C code."""
from pathlib import Path
import hashlib
import struct
import subprocess
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
test_data = bytearray()
unique = set()
reference = []
with zipfile.ZipFile(root/"measurements/2026-12-25/raw.zip") as files:
    for item in sorted(x for x in files.namelist() if x.endswith("/header.bin")):
        prefix = item[:-10]
        header = files.read(item)
        v = files.read(prefix+"v.bin")
        i = files.read(prefix+"i.bin")
        assert len(header) == 672 and len(v) == len(i) == 2048
        digest = hashlib.sha256(header + v + i).digest()
        if digest in unique:
            continue
        unique.add(digest)
        count = struct.unpack_from("<I", header, 32)[0]
        n = struct.unpack_from("<I", header, 80)[0]
        assert 1 <= count <= 12 and n in (64,128)
        test_data += struct.pack("<H", n) + v + i
        last = struct.unpack_from("<10i2I",header,96+(count-1)*48)
        reference.append((prefix, last[:10], last[-1]))

result = subprocess.run([sys.argv[1]], input=test_data, stdout=subprocess.PIPE, check=True)
values = result.stdout.decode().splitlines()
assert len(values) == len(reference) == 159
peak = 0
different = 0
for (name, ref, flags), line in zip(reference, values):
    new = list(map(int, line.split()))
    assert len(new) == 11
    delta = max(abs(a-b) for a,b in zip(new[:10], ref))
    different += int(delta != 0)
    peak = max(peak, delta)
    # Float contraction can move the last microvolt across a rounding boundary.
    assert delta <= 2, (name, ref, new)
    assert new[-1] == flags, (name, flags, new[-1])
print(f"PB2 demodulation: {len(values)} unique final frames, {len(values)*1024} ADC pairs, "
      f"all flags agree, {different} rounded differently, max delta {peak} uV")
