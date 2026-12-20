"""Package the final CSE461 submission deliverables safely into final_submission/.

Builds:
- ``final_submission/Secure_Communication_Suite_Source.zip`` containing the
  complete source repository (including multi-phase Git history) while strictly
  excluding virtual environments, caches, runtime keys/keystores/vaults,
  ``final_submission/`` itself, and the raw specification PDF.
- ``final_submission/README.md`` summarizing deliverables and exact run commands.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "final_submission"
ZIP_PATH = OUT_DIR / "Secure_Communication_Suite_Source.zip"
README_PATH = OUT_DIR / "README.md"

_EXCLUDED_TOP_DIRS = {
    "final_submission",
    ".venv",
    "venv",
    "env",
    "build",
    "dist",
    ".pytest_cache",
    "htmlcov",
}
_EXCLUDED_DIR_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
_EXCLUDED_SUFFIXES = {
    ".pyc",
    ".pyo",
    ".key",
    ".pem",
    ".keystore",
    ".vault",
    ".enc",
    ".aux",
    ".log",
    ".out",
    ".toc",
    ".bbl",
    ".blg",
    ".fls",
    ".fdb_latexmk",
}
_EXCLUDED_FILES = {".coverage", "coverage.json", "CSE461 Project Specification.pdf"}


def _should_exclude(rel_path: Path) -> bool:
    parts = rel_path.parts
    if not parts:
        return True
    if parts[0] in _EXCLUDED_TOP_DIRS:
        return True
    if len(parts) >= 3 and parts[0] == "docs" and parts[1] == "latex" and rel_path.suffix.lower() == ".pdf":
        return True
    if any(part in _EXCLUDED_DIR_NAMES for part in parts):
        return True
    if rel_path.name in _EXCLUDED_FILES:
        return True
    if rel_path.suffix.lower() in _EXCLUDED_SUFFIXES:
        return True
    if rel_path.name.endswith(".egg-info") or any(p.endswith(".egg-info") for p in parts):
        return True
    return False


def build_zip() -> list[str]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    included: list[str] = []
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(ROOT.rglob("*")):
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(ROOT)
            if _should_exclude(rel):
                continue
            arcname = f"Secure_Communication_Suite/{rel.as_posix()}"
            zf.write(file_path, arcname=arcname)
            included.append(arcname)

    # Verification pass on zip contents
    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        names = zf.namelist()
        bad = [
            n
            for n in names
            if "__pycache__" in n
            or ".pytest_cache" in n
            or n.endswith((".pyc", ".pem", ".key", ".keystore", ".vault", ".coverage"))
            or "final_submission/" in n
        ]
        if bad:
            raise RuntimeError(f"Excluded sensitive/cache entries leaked into zip: {bad}")
    return included


def write_submission_readme() -> None:
    content = """# CSE461 Final Submission — Secure Communication Suite

**Course:** CSE461: Cryptography and Security (Fall 2026)  
**Institution:** Ain Shams University, Faculty of Engineering, Computer & Systems Engineering Dept.  
**Team:** Team CipherGuard (`23P0375`, `23P0365`, `23P0370`, `23P0390`)  
**Supervisors:** Prof. Ayman Bahaa Eldin & Dr. Islam Tharwat Abdel Halim  
**Due Date:** Friday, December 18, 2026

---

## Included Deliverables

1. `CSE461_Secure_Communication_Suite_Report.docx` — Final Project Documentation Report (Word).
2. `CSE461_Secure_Communication_Suite_Report.pdf` — Final Project Documentation Report (LaTeX-compiled from `docs/latex/CSE461_Secure_Communication_Suite_Report.tex`).
3. `CSE461_Secure_Communication_Suite_Presentation.pptx` — 16-Slide Defense Presentation with live demonstration capture and speaker notes.
4. `Secure_Communication_Suite_Source.zip` — Complete project repository (`src/`, `tests/`, `docs/`, `docs/latex/`, `examples/`, `scripts/`, `.git/`, `pyproject.toml`, `requirements.txt`, `README.md`) excluding virtual environments, caches, and runtime secret artifacts.
5. `README.md` — This submission guide.

---

## Quick Verification Commands (After Unzipping Source)

```bash
cd Secure_Communication_Suite
python -m pip install -r requirements.txt
python -m pip install --no-build-isolation --no-deps -e .

# 1. Run full automated pytest suite (39 tests) with statement coverage
python -m pytest -v --cov=secure_comm_suite --cov-report=term-missing

# 2. Run the full 6-module end-to-end showcase demo
python examples/demo_walkthrough.py

# 3. Run real throughput & handshake benchmarks
python examples/benchmark.py
```

For multi-terminal live classroom demonstration commands (chat server, clients, file transfer, and vault), see `docs/LIVE_DEMO_SCRIPT.md` inside the source archive or Appendix B of the final report.
"""
    README_PATH.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    entries = build_zip()
    write_submission_readme()
    print(f"Created clean source zip ({len(entries)} files) -> {ZIP_PATH}")
    print(f"Created submission guide -> {README_PATH}")
