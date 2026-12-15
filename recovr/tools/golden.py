"""Write golden.txt: payload<TAB>29 rows of the reference matrix as 8-hex-digit
words (bit c = column c). bench.lua checks the Lua encoder against it."""
import os
import mirror, qrv3, build
from test_encoder import cases

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden.txt"), "w") as f:
    for la, lo in cases(300):
        url = mirror.URL + mirror.fcoord(la) + "," + mirror.fcoord(lo)
        m = qrv3.matrix(url.encode(), build.MASK)
        f.write(url + "\t" + " ".join("%08x" % sum(b << c for c, b in enumerate(r)) for r in m) + "\n")
