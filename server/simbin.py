"""The native simulator binary (sim/sim.cpp): the panel's own renderer, run on the Mac for the preview's PNG frames and the
setup page's QR codes."""
import subprocess
import threading

import config

SIM = config.ROOT / "sim"
_lock = threading.Lock()


def ensure_sim():
    """Compile the simulator if it is missing or older than any renderer source. Returns its path."""
    binary = SIM / "out" / "sim"
    lib = config.ROOT / "firmware" / "lib"
    sources = [SIM / "sim.cpp", SIM / "build.sh", *lib.rglob("*.cpp"), *lib.rglob("*.c"), *lib.rglob("*.h")]
    newest = max(p.stat().st_mtime for p in sources)
    with _lock:
        if not binary.exists() or binary.stat().st_mtime < newest:
            subprocess.run([str(SIM / "build.sh"), "system:find", str(SIM / "out" / "_build.png")],
                           check=True, capture_output=True)
    return binary
