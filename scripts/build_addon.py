"""Package the Anki entry point and the vendored runtime in dist/."""

from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = ROOT / "src" / "mecab_controller"
SUPPORT_FILES = (
    "LICENSE", "LICENSE.MECAB-IPADIC",
    "mecab.exe", "libmecab.dll", "mecab.lin", "libmecab.so.1",
    "mecab.mac", "libmecab.2.dylib",
    "char.bin", "dicrc", "itaijidict", "kanwadict", "matrix.bin",
    "mecabrc", "sys.dic", "unk.dic", "user_dic.dic",
)


def build() -> Path:
    output = ROOT / "dist" / "ankiDiffSorter.ankiaddon"
    output.parent.mkdir(exist_ok=True)
    files = [
        ROOT / "__init__.py", ROOT / "config.json", ROOT / "manifest.json",
        ROOT / "stories.csv",
        *sorted((ROOT / "src").glob("*.py")),
        *sorted(CONTROLLER.glob("*.py")),
        CONTROLLER / "LICENSE", CONTROLLER / "README.md",
        *(CONTROLLER / "support" / name for name in SUPPORT_FILES),
    ]
    with NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
    try:
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(ROOT))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


if __name__ == "__main__":
    print(build())
