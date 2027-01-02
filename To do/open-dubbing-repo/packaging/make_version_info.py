"""Write build/version_info.txt (the Windows 'Details' tab of OpenDubbing.exe) from open_dubbing.__version__."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from open_dubbing import APP_NAME, APP_SLUG, __version__  # noqa: E402

TEMPLATE = """# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                    subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{name} contributors'),
      StringStruct('FileDescription', '{name} - fill the gaps in a dubbed video with the original audio'),
      StringStruct('FileVersion', '{v}'),
      StringStruct('InternalName', '{name}'),
      StringStruct('LegalCopyright', 'MIT License. Includes FFmpeg (LGPL) and Qt (LGPL).'),
      StringStruct('OriginalFilename', '{slug}.exe'),
      StringStruct('ProductName', '{name}'),
      StringStruct('ProductVersion', '{v}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


def main() -> Path:
    nums = [int(x) for x in __version__.split("+")[0].split("-")[0].split(".")[:4]]
    nums += [0] * (4 - len(nums))
    out = ROOT / "build" / "version_info.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(TEMPLATE.format(t=tuple(nums), v=__version__, name=APP_NAME, slug=APP_SLUG), encoding="utf-8")
    print(f"wrote {out}")
    return out


if __name__ == "__main__":
    main()
