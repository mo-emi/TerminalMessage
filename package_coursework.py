"""Build a clean course-project ZIP from the current folder (standard library only)."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT.parent / "channel-lab-coursework-2026-12-06.zip"
ROOT_FILES = (
    ".gitignore", ".gitattributes", "pyproject.toml", "channel_lab.py", "README.md",
    "БЫСТРЫЙ_СТАРТ.md", "CONCEPT.md", "TECHNICAL_SPEC.md", "PASSPORT.md",
    "COURSEWORK_PLAN.md", "PLAN.md", "DEFENSE.md", "VERIFICATION.md",
    "build_report.py", "build_idea.py", "МДКП_ИДЕЯ_заполнено.pdf",
    "experiment.py", "random_experiment.py", "throughput_experiment.py",
    "package_coursework.py", "Пояснительная_записка_тема_21.pdf",
)
FOLDERS = {
    "docs": {".md"},
    "diagrams": {".md", ".dot", ".svg", ".png", ".puml", ".bpmn"},
    "results": {".csv"},
    "tests": {".py"},
    "presentation": {".pptx"},
    "dist": {".whl"},
}


def included_files():
    for filename in ROOT_FILES:
        path = ROOT / filename
        if not path.is_file():
            raise FileNotFoundError(f"Required coursework file is missing: {path}")
        yield path
    for folder, suffixes in FOLDERS.items():
        for path in sorted((ROOT / folder).iterdir()):
            if path.is_file() and path.suffix in suffixes:
                if folder == "dist" and not path.name.startswith(
                        "channel_lab-0.3.4-"):
                    continue
                if folder == "presentation" and path.name != "Защита_МДКП_тема_21_v5_чёрно-белая.pptx":
                    continue
                yield path


def main():
    files = sorted(set(included_files()))
    with ZipFile(ARCHIVE, "w", compression=ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, arcname=str(Path(ROOT.name) / path.relative_to(ROOT)))
    print(f"Created {ARCHIVE} with {len(files)} files")


if __name__ == "__main__":
    main()
