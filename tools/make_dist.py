"""Builds dist/asg-<version>.zip: UF2, sources, LinuxCNC integration, Service Studio, installer, docs."""
import pathlib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
VERSION = "0.1.0"
INCLUDE = ["README.md", "docs", "firmware/CMakeLists.txt", "firmware/build.ps1", "firmware/pico_sdk_import.cmake",
           "firmware/src", "python/asg", "python/tests", "linuxcnc", "installer", "tools", "backup"]
SKIP = {"__pycache__", ".pytest_cache"}


def main():
    uf2 = ROOT / "firmware" / "build" / "asg.uf2"
    if not uf2.exists():
        raise SystemExit("build firmware first: firmware\\build.ps1")
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    target = out / f"asg-{VERSION}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(uf2, "firmware/asg.uf2")
        for item in INCLUDE:
            p = ROOT / item
            files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()]
            for f in files:
                if SKIP.intersection(f.parts):
                    continue
                z.write(f, f.relative_to(ROOT).as_posix())
    print(target, target.stat().st_size)


if __name__ == "__main__":
    main()
