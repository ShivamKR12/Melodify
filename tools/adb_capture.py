"""Capture an Android screenshot as raw binary PNG.

PowerShell's ``>`` redirection converts binary stdout to UTF-16 text on
Windows, corrupting ``adb exec-out screencap -p`` output. Use this helper from
the device-pass script instead: it writes the bytes verbatim and fails loudly
if ADB returns help/error text instead of a PNG.
"""
import subprocess
import sys


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: adb_capture.py <output.png> [device_serial]", file=sys.stderr)
        return 2
    out_path = sys.argv[1]
    cmd = ["adb"]
    if len(sys.argv) > 2 and sys.argv[2]:
        cmd += ["-s", sys.argv[2]]
    cmd += ["exec-out", "screencap", "-p"]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    data = result.stdout
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        print(
            "adb screencap did not return a PNG ({} bytes): {}".format(
                len(data), data[:80].decode("utf-8", "replace")
            ),
            file=sys.stderr,
        )
        return 1
    with open(out_path, "wb") as fh:
        fh.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
