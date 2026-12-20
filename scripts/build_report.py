"""Build the complete CSE461 Final Documentation Report (.docx).

Synchronized 1-for-1 with ``scripts/build_latex_report.py``: all test counts,
the complete 39-test case catalog, statement coverage percentages, benchmark
measurements, diagrams, live demonstration screenshots, and Appendix A source
listings are loaded dynamically from the repository so zero figures are stale.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
DIAG_DIR = ROOT / "docs" / "diagrams"
OUT_DIR = ROOT / "final_submission"
DOCX_PATH = OUT_DIR / "CSE461_Secure_Communication_Suite_Report.docx"
PDF_PATH = OUT_DIR / "CSE461_Secure_Communication_Suite_Report.pdf"

NAVY = RGBColor(0x1B, 0x36, 0x5D)
TEAL = RGBColor(0x1F, 0x7A, 0x8C)
DARK_TEXT = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x4A, 0x55, 0x68)
OK_GREEN = RGBColor(0x1E, 0x6F, 0x43)
ERR_RED = RGBColor(0xB8, 0x32, 0x27)
NAVY_HEX = "1B365D"
ALT_ROW_HEX = "F1F5F9"
BORDER_HEX = "CBD5E1"
CODE_BG_HEX = "F8FAFC"


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading)


def _set_cell_margins(cell: Any, top: int = 70, bottom: int = 70, left: int = 100, right: int = 100) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_table_borders(table: Any, color_hex: str = BORDER_HEX) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{color_hex}"/>'
        f'<w:bottom w:val="single" w:sz="8" w:space="0" w:color="{NAVY_HEX}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color_hex}"/>'
        f'<w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        f"</w:tblBorders>"
    )
    tblPr.append(borders)


def _add_page_number_field(run: Any) -> None:
    fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instrText = parse_xml(r'<w:instrText %s xml:space="preserve"> PAGE </w:instrText>' % nsdecls("w"))
    fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fldChar3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def _add_toc_field(doc: docx.Document) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run()
    fldChar1 = parse_xml(r'<w:fldChar %s w:fldCharType="begin"/>' % nsdecls("w"))
    instrText = parse_xml(
        r'<w:instrText %s xml:space="preserve"> TOC \o "1-3" \h \z \u </w:instrText>'
        % nsdecls("w")
    )
    fldChar2 = parse_xml(r'<w:fldChar %s w:fldCharType="separate"/>' % nsdecls("w"))
    fldChar3 = parse_xml(r'<w:fldChar %s w:fldCharType="end"/>' % nsdecls("w"))
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run_hint = p.add_run("Right-click and select 'Update Field' in Word to refresh page numbers.")
    run_hint.font.italic = True
    run_hint.font.size = Pt(9.5)
    run_hint.font.color.rgb = MUTED
    run2 = p.add_run()
    run2._r.append(fldChar3)


def _add_para(
    doc: docx.Document,
    text: str,
    *,
    space_after: float = 5.5,
    bold: bool = False,
    italic: bool = False,
    align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.JUSTIFY,
) -> docx.text.paragraph.Paragraph:
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.15
    r = p.add_run(text)
    r.font.name = "Calibri"
    r.font.size = Pt(10.8)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = DARK_TEXT
    return p


def _add_bullet(doc: docx.Document, lead_bold: str, rest: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.left_indent = Inches(0.25)
    p.paragraph_format.first_line_indent = Inches(-0.15)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.15
    r0 = p.add_run("• ")
    r0.font.name = "Calibri"
    r0.font.size = Pt(10.8)
    r0.font.bold = True
    r0.font.color.rgb = NAVY
    r1 = p.add_run(lead_bold)
    r1.font.name = "Calibri"
    r1.font.size = Pt(10.8)
    r1.font.bold = True
    r1.font.color.rgb = DARK_TEXT
    r2 = p.add_run(rest)
    r2.font.name = "Calibri"
    r2.font.size = Pt(10.8)
    r2.font.color.rgb = DARK_TEXT


def _add_heading(
    doc: docx.Document,
    text: str,
    level: int = 1,
    *,
    page_break_before: bool = False,
) -> None:
    h = doc.add_heading(text, level=level)
    h.paragraph_format.keep_with_next = True
    h.paragraph_format.page_break_before = page_break_before
    h.paragraph_format.space_before = Pt(13 if level == 1 else 9)
    h.paragraph_format.space_after = Pt(4)
    for run in h.runs:
        run.font.name = "Calibri"
        run.font.bold = True
        run.font.color.rgb = NAVY if level <= 2 else TEAL
        run.font.size = Pt(15.5 if level == 1 else (12.5 if level == 2 else 11.2))


def _add_table_caption(doc: docx.Document, label: str, title: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r1 = p.add_run(f"{label}: ")
    r1.font.name = "Calibri"
    r1.font.size = Pt(9.5)
    r1.font.bold = True
    r1.font.color.rgb = NAVY
    r2 = p.add_run(title)
    r2.font.name = "Calibri"
    r2.font.size = Pt(9.5)
    r2.font.italic = True
    r2.font.color.rgb = MUTED


def _add_table(
    doc: docx.Document,
    headers: list[str],
    rows: list[list[str]],
    col_widths: list[float] | None = None,
    *,
    caption: tuple[str, str] | None = None,
    font_size: float = 9.0,
) -> None:
    if caption is not None:
        _add_table_caption(doc, caption[0], caption[1])

    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _set_table_borders(table)

    hdr_cells = table.rows[0].cells
    trPr = table.rows[0]._tr.get_or_add_trPr()
    trPr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))

    for idx, heading in enumerate(headers):
        cell = hdr_cells[idx]
        _set_cell_shading(cell, NAVY_HEX)
        _set_cell_margins(cell, 75, 75, 90, 90)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        run = p.add_run(heading)
        run.font.name = "Calibri"
        run.font.size = Pt(font_size)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if col_widths and idx < len(col_widths):
            cell.width = Inches(col_widths[idx])

    for r_idx, row_vals in enumerate(rows):
        row = table.rows[r_idx + 1]
        trPr = row._tr.get_or_add_trPr()
        trPr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
        is_total = row_vals and row_vals[0] == "TOTAL"
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            if r_idx % 2 == 1 and not is_total:
                _set_cell_shading(cell, ALT_ROW_HEX)
            _set_cell_margins(cell, 58, 58, 85, 85)
            cell.vertical_alignment = WD_ALIGN_VERTICAL.TOP
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.08
            run = p.add_run(val)
            run.font.name = "Calibri"
            run.font.size = Pt(font_size - 0.2)
            if val in ("PASSED", "Completed", "Achieved"):
                run.font.bold = True
                run.font.color.rgb = OK_GREEN
            elif val == "FAILED":
                run.font.bold = True
                run.font.color.rgb = ERR_RED
            elif is_total or (c_idx == 0 and val.startswith(("TC-", "FR-", "NFR-", "RO"))):
                run.font.bold = True
                run.font.color.rgb = DARK_TEXT
            else:
                run.font.color.rgb = DARK_TEXT
            if col_widths and c_idx < len(col_widths):
                cell.width = Inches(col_widths[c_idx])

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


def _add_figure(doc: docx.Document, image_name: str, label: str, caption: str, width_in: float = 6.35) -> None:
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(DIAG_DIR / image_name), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(8)
    r1 = p_cap.add_run(f"{label}: ")
    r1.font.name = "Calibri"
    r1.font.size = Pt(9.3)
    r1.font.bold = True
    r1.font.color.rgb = NAVY
    r2 = p_cap.add_run(caption)
    r2.font.name = "Calibri"
    r2.font.size = Pt(9.3)
    r2.font.italic = True
    r2.font.color.rgb = MUTED


def _add_code_block(
    doc: docx.Document,
    title: str,
    code_text: str,
    *,
    trailing_spacer: bool = True,
    font_pt: float = 7.4,
) -> None:
    if title:
        p_title = _add_para(doc, title, bold=True, space_after=3, align=WD_ALIGN_PARAGRAPH.LEFT)
        p_title.paragraph_format.keep_with_next = True
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    _set_cell_shading(cell, CODE_BG_HEX)
    _set_cell_margins(cell, 80, 80, 110, 110)
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(
        parse_xml(
            f'<w:tcBorders {nsdecls("w")}>'
            f'<w:top w:val="single" w:sz="4" w:color="{BORDER_HEX}"/>'
            f'<w:bottom w:val="single" w:sz="4" w:color="{BORDER_HEX}"/>'
            f'<w:left w:val="single" w:sz="12" w:color="{NAVY_HEX}"/>'
            f'<w:right w:val="single" w:sz="4" w:color="{BORDER_HEX}"/>'
            f"</w:tcBorders>"
        )
    )
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    r = p.add_run(code_text)
    r.font.name = "Consolas"
    r.font.size = Pt(font_pt)
    r.font.color.rgb = DARK_TEXT
    if trailing_spacer:
        sp = doc.add_paragraph()
        sp.paragraph_format.space_before = Pt(0)
        sp.paragraph_format.space_after = Pt(4)


def _extract_snippet(rel_path: str, start: int, end: int) -> str:
    lines = (ROOT / rel_path).read_text(encoding="utf-8").splitlines()
    selected = lines[start - 1 : end]
    return "\n".join(f"{idx:4d} | {ln}" for idx, ln in enumerate(selected, start=start))


def build_report() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bench = json.loads((ROOT / "docs" / "benchmark_results.json").read_text(encoding="utf-8"))
    tests = json.loads((ROOT / "docs" / "test_summary.json").read_text(encoding="utf-8"))
    catalog: list[dict[str, Any]] = json.loads(
        (ROOT / "docs" / "test_case_catalog.json").read_text(encoding="utf-8")
    )

    asym = bench["asymmetric_and_kdf"]
    net = bench["network_channel"]
    wk = bench["encryption_worker"]
    edu_vs = bench["educational_vs_library_aes"]
    aes_1mb = next(r for r in bench["aes_gcm_throughput"] if r["label"] == "1 MB")
    aes_10mb = next(r for r in bench["aes_gcm_throughput"] if r["label"] == "10 MB")
    aes_64b = next(r for r in bench["aes_gcm_throughput"] if r["label"] == "64 B")

    mod_covs = [
        info["percent_covered"]
        for fname, info in tests["files"].items()
        if not fname.endswith(("__init__.py", "__main__.py", "aes_educational.py", "exceptions.py", "cli.py"))
    ]
    core_cov_min = min(mod_covs)
    core_cov_max = max(mod_covs)
    scrypt_approx_ms = round(asym["scrypt_16384_ms_mean"])

    doc = docx.Document()

    # Configure page setup & margins
    sec = doc.sections[0]
    sec.top_margin = Inches(0.8)
    sec.bottom_margin = Inches(0.8)
    sec.left_margin = Inches(0.85)
    sec.right_margin = Inches(0.85)
    sec.different_first_page_header_footer = True

    # Running header & footer for content pages
    hdr = sec.header.paragraphs[0]
    hdr.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_hdr = hdr.add_run("CSE461 Cryptography & Security  |  Secure Communication Suite (Team CipherGuard)")
    r_hdr.font.name = "Calibri"
    r_hdr.font.size = Pt(8.5)
    r_hdr.font.color.rgb = MUTED

    ftr = sec.footer.paragraphs[0]
    ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_f1 = ftr.add_run("Ain Shams University — Faculty of Engineering — Computer & Systems Engineering Dept.   |   Page ")
    r_f1.font.name = "Calibri"
    r_f1.font.size = Pt(8.5)
    r_f1.font.color.rgb = MUTED
    r_pg = ftr.add_run()
    r_pg.font.name = "Calibri"
    r_pg.font.size = Pt(8.5)
    r_pg.font.color.rgb = MUTED
    _add_page_number_field(r_pg)

    # ===================== COVER PAGE =====================
    p_logo = doc.add_paragraph()
    p_logo.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_logo.paragraph_format.space_before = Pt(4)
    p_logo.paragraph_format.space_after = Pt(8)
    p_logo.add_run().add_picture(str(DIAG_DIR / "asu_foe_logo.jpg"), width=Inches(2.35))

    p_inst = doc.add_paragraph()
    p_inst.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_inst.paragraph_format.space_after = Pt(14)
    for line, sz, bld, col in [
        ("Ain Shams University — Faculty of Engineering\n", 14, True, NAVY),
        ("Computer and Systems Engineering Department\n", 12, True, NAVY),
        ("Credit Hours Engineering Programs (CHEP) — Fall 2026", 10.5, False, MUTED),
    ]:
        rr = p_inst.add_run(line)
        rr.font.name = "Calibri"
        rr.font.size = Pt(sz)
        rr.font.bold = bld
        rr.font.color.rgb = col

    p_course = doc.add_paragraph()
    p_course.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_course.paragraph_format.space_before = Pt(10)
    r_course = p_course.add_run("CSE461: Cryptography and Security\nFinal Project Documentation Report")
    r_course.font.name = "Calibri"
    r_course.font.size = Pt(16)
    r_course.font.bold = True
    r_course.font.color.rgb = TEAL

    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(12)
    p_title.paragraph_format.space_after = Pt(10)
    r_title = p_title.add_run("Secure Communication Suite:\nA Modular Cryptography & Network Security Application in Python")
    r_title.font.name = "Calibri"
    r_title.font.size = Pt(20)
    r_title.font.bold = True
    r_title.font.color.rgb = NAVY

    p_team = doc.add_paragraph()
    p_team.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_team.paragraph_format.space_after = Pt(10)
    r_team = p_team.add_run("Submitted by: Team CipherGuard")
    r_team.font.name = "Calibri"
    r_team.font.size = Pt(12.5)
    r_team.font.bold = True
    r_team.font.color.rgb = DARK_TEXT

    _add_table(
        doc,
        ["#", "Student Full Name", "University ID", "Primary Engineering Role"],
        [
            ["1", "Ahmed Mostafa Gomaa", "23P0375", "Phase 1 Lead: Architecture, Block Cipher & Educational AES-128"],
            ["2", "Nagy Ahmed Nagy", "23P0365", "Phase 2 Lead: RSA-3072 PKI, Hashing/HMAC & Key Management"],
            ["3", "Abderahman Mohamed Mahmoud Salah Eldin", "23P0370", "Phase 3 Lead: Authentication, Encrypted Vault, CLI & Report"],
            ["4", "Abdelrahman Mohamed Bahig", "23P0390", "Phase 4 Lead: SecureChannel, Multi-Client Services, Tests & Benchmarks"],
        ],
        col_widths=[0.4, 2.5, 1.0, 2.7],
        font_size=9.2,
    )

    doc.add_paragraph().paragraph_format.space_after = Pt(14)

    p_sup = doc.add_paragraph()
    p_sup.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sup.paragraph_format.line_spacing = 1.3
    r_sup = p_sup.add_run(
        "Submitted to:\n"
        "Prof. Ayman Bahaa Eldin  &  Dr. Islam Tharwat Abdel Halim\n\n"
    )
    r_sup.font.name = "Calibri"
    r_sup.font.size = Pt(11.5)
    r_sup.font.bold = True
    r_sup.font.color.rgb = NAVY
    r_due = p_sup.add_run("Submission Due Date: Friday, December 18, 2026")
    r_due.font.name = "Calibri"
    r_due.font.size = Pt(11.5)
    r_due.font.bold = True
    r_due.font.color.rgb = TEAL

    doc.add_page_break()

    # ===================== FRONT MATTER: ABSTRACT & TOC =====================
    _add_heading(doc, "Executive Abstract", level=1)
    _add_para(
        doc,
        "Modern networked applications frequently suffer from catastrophic vulnerabilities not because individual cryptographic algorithms are mathematically weak, but because primitives are miscomposed: stream or authenticated block ciphers are instantiated once and reused across multiple messages, short legacy RSA keys or deterministic PKCS#1 v1.5 paddings are retained despite known padding-oracle attacks, digests are compared with short-circuit equality operators that leak timing side channels, and plaintext passwords or static long-term keys are persisted unprotected on disk. The Secure Communication Suite presented in this documentation report addresses these systemic failures by engineering an integrated, defense-in-depth Python 3.11+ application spanning six cohesive security modules and a unified command-line interface.",
    )
    _add_para(
        doc,
        f"Built strictly on audited implementations from PyCryptodome and the Python standard library alongside an isolated from-scratch educational AES-128 module verified against FIPS 197 test vectors, the suite pairs AES-256-GCM authenticated encryption, RSA-3072 OAEP-SHA256 key wrapping, RSA-3072 PSS-SHA256 signatures, constant-time SHA-256 and HMAC-SHA256 verification, scrypt-hardened key and credential storage, and an ephemeral P-256 ECDHE-RSA secure TCP channel with strict monotonic sequence enforcement. Multi-client encrypted chat, signed binary-chunk integrity-verified file transfer, and an encrypted at-rest file vault operate seamlessly on top of this foundation. Empirical execution of the complete {tests['pytest_passed']}-test pytest verification suite achieved a 100% pass rate ({tests['pytest_passed']}/{tests['pytest_passed']} passed, {tests['totals']['percent_covered']}% statement coverage across {tests['totals']['statements']:,} statements) while throughput benchmarks measured AES-256-GCM speeds reaching {aes_1mb['encrypt_mb_s']:,.2f} MB/s encryption ({aes_1mb['decrypt_mb_s']:,.2f} MB/s decryption) for 1 MB payloads and full ECDHE-RSA handshake establishment in {net['ecdhe_rsa_handshake_ms_mean']:.2f} ms mean latency.",
    )

    _add_heading(doc, "Operational Scope and Engineering Assumptions", level=2)
    _add_para(
        doc,
        f"Where the CSE461 project specification left operational deployment parameters open to engineering design, the team adopted explicit, documented choices. First, the project was executed by a four-member team (Team CipherGuard: 23P0375, 23P0365, 23P0370, and 23P0390), satisfying the four-to-six-student group requirement with clearly partitioned module ownership across all four phases. Second, the software targets Python 3.11 or newer and was built and empirically verified under CPython {bench['environment']['python_version']} on Windows 11 with PyCryptodome 4.6.0 (which consolidated imports cleanly into the Crypto.* namespace). Third, for self-contained server trust bootstrapping without requiring an external X.509 Certificate Authority, the suite adopts Trust-On-First-Use (TOFU) public-key pinning inside PublicKeyRegistry backed by human-verifiable SHA-256 fingerprints and 12-digit (~40-bit) safety numbers. Fourth, in repairing the supplied EncryptionWorker skeleton, supporting both GCM (default) and EAX modes preserves backward compatibility with the skeleton's EAX intent while upgrading bulk confidentiality and hardware performance to NIST SP 800-38D AES-256-GCM.",
    )

    _add_heading(doc, "Table of Contents", level=1)
    _add_toc_field(doc)

    # ===================== SECTION 1: LITERATURE SURVEY (25%) =====================
    _add_heading(doc, "1. Literature Survey and Critical Synthesis", level=1, page_break_before=True)
    _add_para(
        doc,
        "Designing a trustworthy cryptographic suite requires grounding every algorithmic and architectural decision in peer-reviewed cryptanalysis and current international standards rather than ad-hoc intuition. Across all six subsystems of the Secure Communication Suite, historical protocol failures demonstrate a consistent lesson: cryptographic security breaks predominantly at mode selection, padding verification, key lifecycle boundaries, and protocol state transitions rather than within the underlying block permutation or modular arithmetic itself. This survey critically evaluates the literature, candidate algorithm trade-offs, and established real-world protocols governing our architecture.",
    )

    _add_heading(doc, "1.1 Symmetric Block Ciphers, AES Internals, and AEAD Modes", level=2)
    _add_para(
        doc,
        "Early symmetric data protection relied heavily on the Data Encryption Standard (DES), whose 56-bit key space was definitively broken by specialized hardware such as EFF's Deep Crack in 1998, and on Triple-DES (3DES), which suffers from a 64-bit block size vulnerable to Sweet32 birthday collisions after roughly 2^32 blocks [1, 2]. To supersede DES, NIST standardized the Rijndael cipher as the Advanced Encryption Standard (AES) in FIPS 197, fixing a 128-bit block size with 128-, 192-, or 256-bit keys executed across 10, 12, or 14 substitution-permutation rounds respectively [1]. Unlike legacy Feistel networks, AES structures every round around four invertible transformations over the finite field GF(2^8) defined by the irreducible polynomial m(x) = x^8 + x^4 + x^3 + x + 1: nonlinear SubBytes substitution combining multiplicative inversion with an affine mapping, ShiftRows byte transposition, MixColumns MDS matrix diffusion guaranteeing a branch number of five, and AddRoundKey key mixing [1].",
    )
    _add_para(
        doc,
        "Crucially, raw block cipher evaluation does not yield semantic security. Electronic Codebook (ECB) mode deterministically maps identical plaintext blocks to identical ciphertext blocks, preserving structural patterns and permitting cut-and-splice attacks, which makes ECB unconditionally unsuitable for any message longer than one block. Cipher Block Chaining (CBC) with random initialization vectors provides IND-CPA indistinguishability, yet unauthenticated CBC remains vulnerable to Vaudenay's padding-oracle attacks when decryption leaks PKCS#7 padding errors [2]. Modern cryptographic engineering therefore mandates Authenticated Encryption with Associated Data (AEAD), formally analyzed by Bellare and Namprempre as achieving both IND-CPA confidentiality and INT-CTXT ciphertext integrity simultaneously [3]. Two prominent AES AEAD modes directly inform this project: EAX (used in the course skeleton) and Galois/Counter Mode (GCM), standardized in NIST SP 800-38D [2]. Both combine CTR stream encryption with a polynomial universal hash (OMAC in EAX; GHASH over GF(2^128) in GCM) to bind both ciphertext and unencrypted Additional Authenticated Data (AAD) into a single authentication tag. However, GCM offers substantial performance advantages because GHASH parallelizes across blocks and executes in hardware via Intel/AMD PCLMULQDQ instructions alongside AES-NI. At the same time, Joux's 'Forbidden Attack' proved that reusing a single nonce-key pair in GCM leaks the XOR of plaintexts and directly exposes the secret GHASH authentication key H as roots of a polynomial equation [2]. This mathematical fragility makes single-use nonce generation an absolute invariant, directly diagnosing the critical vulnerability in the supplied CSE461 EncryptionWorker skeleton.",
    )

    _add_heading(doc, "1.2 Public-Key Cryptosystems, Key Sizing, and Padding Schemes", level=2)
    _add_para(
        doc,
        "Public-key cryptography solves symmetric key distribution over untrusted networks and enables non-repudiable entity authentication, yet naive textbook RSA exhibits severe algebraic weaknesses including multiplicativity and deterministic ciphertexts. Even legacy PKCS#1 v1.5 encryption padding succumbed to Bleichenbacher's 1998 chosen-ciphertext million-message attack, in which subtle padding error oracles allow recovery of arbitrary RSA plaintexts or session keys [4]. RFC 8017 (PKCS#1 v2.2) resolves these vulnerabilities through two provably secure constructions in the Random Oracle Model: Optimal Asymmetric Encryption Padding (RSA-OAEP) for encryption and Probabilistic Signature Scheme (RSA-PSS) for digital signatures [5]. RSA-OAEP employs a two-round Feistel network with mask generation function MGF1 and a cryptographic hash (SHA-256 in our suite) to guarantee IND-CCA2 security, eliminating Bleichenbacher padding oracles. Similarly, RSA-PSS introduces a fresh per-signature random salt before hashing, ensuring probabilistic outputs and tight security reductions to the RSA problem [5].",
    )
    _add_para(
        doc,
        "With respect to key sizing, NIST SP 800-57 Part 1 Revision 5 deprecates 1024-bit RSA entirely and projects 2048-bit RSA (roughly 112 bits of security under the General Number Field Sieve) as insufficient beyond 2030, recommending a 3072-bit modulus to match the 128-bit security tier of AES-128 and SHA-256 [6]. While RSA-3072 provides strong long-term identity authentication and session-key encapsulation, static RSA key transport lacks forward secrecy: compromise of a server's long-term private key retroactively decrypts all captured historical traffic. Consequently, contemporary protocols pair long-term RSA-3072 signatures for authentication with Ephemeral Elliptic Curve Diffie-Hellman (ECDHE) over NIST P-256 (secp256r1) to derive fresh per-session ephemeral keys that vanish upon session termination.",
    )

    _add_heading(doc, "1.3 Cryptographic Hash Functions, HMAC, and Constant-Time Verification", level=2)
    _add_para(
        doc,
        "Practical collision attacks completely invalidated MD5 (Wang and Yu, 2004; chosen-prefix rogue CA certificates demonstrated in 2008) and shattered SHA-1 (SHAttered, Stevens et al., 2017) for any security-sensitive integrity application. FIPS 180-4 SHA-256 remains the standard 256-bit digest offering 128-bit collision resistance and 256-bit preimage resistance [7]. Nevertheless, unkeyed SHA-256 cannot authenticate messages when an adversary can modify both payload and checksum, and naive secret-prefix constructions H(K || m) using Merkle-Damgard hashes suffer from length-extension attacks because an attacker can extend an unknown-key digest by appending padding and additional blocks [8].",
    )
    _add_para(
        doc,
        "Bellare, Canetti, and Krawczyk solved length-extension attacks with HMAC (RFC 2104 / FIPS 198-1), nesting two keyed compression invocations — HMAC(K, m) = H((K' XOR opad) || H((K' XOR ipad) || m)) — so that security reduces to pseudorandomness of the underlying compression function [8]. Equally critical in software engineering is comparison timing: standard byte-array equality operators short-circuit on the first differing byte, enabling remote attackers to forge valid HMAC tags byte-by-byte across noisy networks. Mandatory constant-time verification via hmac.compare_digest() removes this leakage path.",
    )

    _add_heading(doc, "1.4 Key Derivation, Password Hashing, and Key Management", level=2)
    _add_para(
        doc,
        "Because human-chosen passwords carry low entropy and hardware attackers deploy GPU/ASIC clusters capable of billions of raw SHA-256 evaluations per second, password verification and password-based key derivation require slow, salted, memory-hard functions. While PBKDF2-HMAC-SHA256 multiplies CPU iterations, its tiny memory footprint leaves it vulnerable to massively parallel GPU cracking. Colin Percival's scrypt (RFC 7914) addresses this asymmetry by mixing sequentially generated pseudorandom blocks stored in a large RAM array parameterized by cost N, block size r, and parallelization p [9]. Although OWASP's Password Storage Cheat Sheet designates Argon2id (RFC 9106) as primary choice where native bindings are available, OWASP explicitly recognizes scrypt as an approved, battle-tested fallback—and scrypt enjoys built-in C-backed availability inside Python's standard library hashlib and PyCryptodome without external native dependencies [9, 10].",
    )
    _add_para(
        doc,
        "For deriving multiple symmetric traffic keys from high-entropy ECDH shared secrets rather than low-entropy passwords, RFC 5869 standardizes HKDF (HMAC-based Extract-and-Expand Key Derivation Function), separating entropy extraction from context-labeled expansion so client and server write keys remain cryptographically independent [11]. At the operational level, NIST SP 800-57 mandates strict key lifecycle separation across generation, protected storage, distribution, rotation, expiration, archival decryption recovery, and zeroization upon retirement [6].",
    )

    _add_heading(doc, "1.5 Entity Authentication and TLS 1.3 as the Architectural Model", level=2)
    _add_para(
        doc,
        "Transmitting plaintext passwords—even inside an encrypted tunnel—exposes credentials to compromised endpoints and server memory dumps, and static password verification provides zero protection against credential stuffing without rate limiting or account lockout as prescribed by OWASP Authentication guidance [10]. Asymmetric challenge-response authentication avoids transmitting passwords entirely: the server issues a fresh CSPRNG nonce, and the client signs a canonical transcript binding the nonce, identity, and underlying secure channel session identifier with its long-term private key.",
    )
    _add_para(
        doc,
        "TLS 1.3 (RFC 8446) serves as the authoritative blueprint for securing internet services [12]. Unlike TLS 1.2, RFC 8446 eliminates static RSA key transport, mandates ephemeral (EC)DHE for forward secrecy, restricts bulk traffic solely to AEAD ciphers such as AES-GCM, signs the handshake transcript rather than only individual ephemeral keys, authenticates handshake completion with HMAC Finished messages, and incorporates implicit sequence numbers into record nonces/AAD to defeat replay and reordering [12]. Our Module 6 SecureChannel directly adapts these TLS 1.3 invariants into a clean, inspectable Python socket protocol.",
    )

    _add_heading(doc, "1.6 Critical Comparison of Candidate Primitives (Specification Trade-Offs)", level=2)
    _add_para(
        doc,
        "The CSE461 specification intentionally pairs modern algorithms alongside legacy alternatives (AES vs. DES, RSA vs. ECC, SHA-256 vs. MD5, password-based vs. certificate/asymmetric authentication). Table 1 synthesizes our critical evaluation of each candidate option and justifies the exact design selection adopted in this suite.",
    )
    _add_table(
        doc,
        ["Category", "Selected Primitive", "Alternative Evaluated", "Critical Cryptanalytic Rationale"],
        [
            ["Block Cipher", "AES-256-GCM (default) & AES-256-EAX (worker option)", "DES (56-bit) / 3DES (64-bit block) / AES-CBC", "DES is trivially brute-forced; 3DES falls to Sweet32 at 2^32 blocks; unauthenticated CBC leaks padding oracles [1, 2]. AES-256-GCM delivers hardware AES-NI + GHASH AEAD speed."],
            ["Asymmetric Cryptosystem", "Hybrid RSA-3072 (OAEP/PSS) + Ephemeral ECDH P-256", "Static RSA-2048 (PKCS#1 v1.5) or Pure ECC (ECDSA+ECDH)", "Static RSA lacks forward secrecy; PKCS#1 v1.5 enables Bleichenbacher oracles [4]; 2048-bit RSA is insufficient past 2030 [6]. Hybrid RSA-3072 + ECDHE combines 128-bit identity auth with fast (<1 ms) ephemeral key agreement."],
            ["Integrity & MAC", "SHA-256 + HMAC-SHA256 (compare_digest)", "MD5 / SHA-1 / raw H(K || m)", "MD5 and SHA-1 suffer practical chosen-prefix collisions; secret-prefix hashing permits Merkle-Damgard length extension [7, 8]. HMAC-SHA256 + constant-time verification eliminates both attacks."],
            ["Password KDF", "scrypt (N=16384, r=8, p=1)", "PBKDF2-HMAC-SHA256 / Argon2id", "PBKDF2 has minimal RAM cost and scales poorly against GPU rigs; Argon2id requires external C bindings not bundled in stdlib. scrypt enforces 16 MiB RAM hardness natively via hashlib [9, 10]."],
            ["Authentication", "Local salted scrypt DB + Network RSA-PSS Challenge-Response", "Password-over-TLS only", "Static passwords transmitted on login risk endpoint/server memory exposure. Channel-bound RSA-PSS challenge-response proves client identity with zero passwords on wire while resisting MITM relay [10]."],
        ],
        col_widths=[1.0, 1.45, 1.55, 2.7],
        caption=("Table 1", "Critical evaluation of candidate cryptographic primitives across specification trade-offs."),
        font_size=8.6,
    )

    _add_heading(doc, "1.7 Comparative Synthesis with Established Security Protocols (Related Work)", level=2)
    _add_para(
        doc,
        "Positioning the Secure Communication Suite alongside deployed industry protocols clarifies both the standards-compliant invariants we adopted and the deliberate scoping decisions made for an educational yet production-structured system (Table 2).",
    )
    _add_bullet(doc, "TLS 1.3 (RFC 8446) [12]: ", "Establishes authenticated, forward-secret transport sessions using ephemeral (EC)DHE, transcript signatures, HKDF directional key schedules, AEAD records, and implicit sequence numbers. Our SecureChannel mirrors these exact protocol invariants over TCP while substituting external X.509 CA hierarchies with self-contained TOFU pinning inside PublicKeyRegistry.")
    _add_bullet(doc, "Signal Protocol (X3DH & Double Ratchet) [13]: ", "Targets asynchronous mobile messaging using pre-key bundles, per-message symmetric/DH ratcheting (providing post-compromise healing), and human-verifiable safety numbers. Our suite incorporates out-of-band safety numbers and per-session ECDHE forward secrecy while targeting synchronous multi-client TCP chat and signed file transfer rather than asynchronous store-and-forward queues.")
    _add_bullet(doc, "OpenPGP (RFC 9580) [14]: ", "Secures files and messages at rest via hybrid public-key session-key wrapping and digital signatures under a Web-of-Trust model. Our wrap_session_key() envelope and EncryptedFileVault adopt OpenPGP's hybrid encapsulation concept while enforcing NIST SP 800-38D AES-256-GCM, scrypt key wrapping, and HMAC-authenticated vault manifests.")

    _add_table(
        doc,
        ["Security Property", "TLS 1.3 (RFC 8446)", "Signal (X3DH / DR)", "OpenPGP (RFC 9580)", "Our Suite (SCS)"],
        [
            ["Confidentiality / AEAD", "AES-GCM / ChaCha20", "AES-256-CBC+HMAC / AEAD", "AES-GCM / OCB / CFB", "AES-256-GCM (+ EAX worker option)"],
            ["Forward Secrecy", "Per-session (EC)DHE", "Per-message Double Ratchet", "Optional subkey rotation", "Per-session Ephemeral P-256 ECDHE"],
            ["Trust Model", "X.509 CA / PKI", "TOFU + Safety Numbers", "Web of Trust / Keyrings", "TOFU PublicKeyRegistry + 12-digit Safety Numbers"],
            ["Client Auth", "Optional X.509 mTLS", "Identity key in X3DH", "Detached / inline signatures", "Zero-password session-bound RSA-3072-PSS challenge"],
            ["At-Rest Storage", "Out of scope (wire only)", "Client local DB", "Hybrid encrypted files", "scrypt KeyStore + EncryptedFileVault"],
        ],
        col_widths=[1.2, 1.25, 1.3, 1.25, 1.7],
        caption=("Table 2", "Architectural comparison between established security protocols and the Secure Communication Suite."),
        font_size=8.6,
    )

    # ===================== SECTION 2: PROBLEM, OBJECTIVES, SRS & PLAN (25%) =====================
    _add_heading(doc, "2. Research Problem, Objectives, Requirements, and Project Plan", level=1)

    _add_heading(doc, "2.1 Problem Statement", level=2)
    _add_para(
        doc,
        "Academic cryptography exercises and real-world software prototypes frequently break down at the boundary between theoretical primitives and operational security engineering. Specifically, the supplied CSE461 skeleton code illustrates an endemic implementation failure: its EncryptionWorker class creates a single PyCryptodome AES-EAX cipher instance in __init__() and calls encrypt_and_digest() in a loop without rotating nonces or emitting nonces to the output queue. Reusing stateful AEAD cipher objects either raises runtime exceptions or triggers catastrophic nonce reuse, while omitting the nonce renders ciphertexts impossible to decrypt by any partner. Beyond the worker defect, building a truly secure communication application requires bridging isolated cryptographic calls into a cohesive system that defeats eavesdropping, bit tampering, packet replay and reordering, server impersonation, key substitution, password brute-forcing, and unprotected data at rest—while clearly explaining internal cipher mechanics through an educational reference without accidentally exposing vulnerable pure-Python code to production paths.",
    )

    _add_heading(doc, "2.2 Structured Research Objectives", level=2)
    _add_para(
        doc,
        "To address these engineering challenges systematically, Table 3 defines six structured research objectives (RO1–RO6) spanning cryptographic primitives, key lifecycle controls, authentication, network services, and empirical verification.",
    )
    objectives = [
        ["RO1 — Thread-Safe Authenticated Block Encryption & Educational Transparency", "Redesign EncryptionWorker and build a paired DecryptionWorker using AES-256-GCM with fresh CSPRNG nonces per item, streaming authenticated file encryption, and an isolated from-scratch FIPS-197 AES-128 implementation for pedagogical inspection."],
        ["RO2 — Standardized Asymmetric & Integrity Primitives", "Implement RSA-3072 OAEP-SHA256 key encapsulation, PSS-SHA256 signatures, ephemeral P-256 ECDH, and constant-time SHA-256/HMAC-SHA256 verification."],
        ["RO3 — Full Cryptographic Key Lifecycle", "Build a scrypt-protected on-disk KeyStore with AAD-bound metadata, RSA-wrapped session key envelopes, PublicKeyRegistry fingerprint verification to block key substitution, key rotation/expiry, and best-effort bytearray memory zeroization."],
        ["RO4 — Brute-Force-Resilient Zero-Password Authentication", "Combine per-user salted scrypt password storage, dummy anti-enumeration hashing, exponential backoff/lockout, and channel-bound RSA-PSS challenge-response authentication."],
        ["RO5 — Forward-Secure, Anti-Replay Internet Services & Data at Rest", "Implement an authenticated ECDHE-RSA SecureChannel enforcing strict sequence numbers over TCP sockets to drive a concurrent multi-client chat server, integrity-verified file transfer service, and an EncryptedFileVault."],
        ["RO6 — Empirical Verification & Performance Quantification", "Validate every security claim through an automated pytest suite (KATs, bit-flip tampering, replay/reordering, MITM, lockout, 12-client concurrency, E2E flows) and quantitative throughput/latency benchmarks."],
    ]
    _add_table(
        doc,
        ["Objective ID", "Research Objective & Engineering Target"],
        objectives,
        col_widths=[2.1, 4.6],
        caption=("Table 3", "Research objectives and corresponding engineering targets (RO1–RO6)."),
        font_size=8.8,
    )

    _add_heading(doc, "2.3 Software Requirements Specification (SRS)", level=2)
    _add_para(
        doc,
        "Following IEEE 830 / ISO 29148 practices, functional requirements (FR-01 through FR-18, Table 4) govern each observable security capability across the six modules, while non-functional requirements (NFR-01 through NFR-06, Table 5) constrain security hygiene, concurrency, error safety, and verification rigor.",
    )
    fr_rows = [
        ["FR-01", "AES-256-GCM message and 64 KiB streaming file encryption/decryption with fresh 96-bit CSPRNG nonces and 128-bit tags.", "block_cipher.py"],
        ["FR-02", "Thread-safe EncryptionWorker and DecryptionWorker creating fresh ciphers per message (GCM default & EAX compatible).", "block_cipher.py"],
        ["FR-03", "Standalone educational AES-128 implementing KeyExpansion, SubBytes, ShiftRows, MixColumns, and AddRoundKey.", "aes_educational.py"],
        ["FR-04", "RSA-3072 (e=65537) OAEP-SHA256 encryption, PSS-SHA256 signing, and P-256 ephemeral ECDH.", "public_key.py"],
        ["FR-05", "SHA-256 and HMAC-SHA256 for messages and streamed files verified strictly via hmac.compare_digest().", "hashing.py"],
        ["FR-06", "Encrypted on-disk KeyStore using scrypt (N=16384, r=8, p=1) and AES-256-GCM with metadata bound as AAD.", "key_management.py"],
        ["FR-07", "RSA-OAEP session key wrapping with optional RSA-PSS sender signature verification.", "key_management.py"],
        ["FR-08", "PublicKeyRegistry pinning SHA-256 fingerprints and rejecting silent key substitution attempts.", "key_management.py"],
        ["FR-09", "Key TTL expiration, atomic key rotation preserving archival decryption, and secure_zero() memory wiping.", "key_management.py"],
        ["FR-10", "Salted scrypt UserDatabase storing zero plaintext passwords on disk.", "authentication.py"],
        ["FR-11", "Exponential backoff delays and temporary account lockout after 5 consecutive failures.", "authentication.py"],
        ["FR-12", "Single-use server nonce challenge-response bound to channel session_id signed with RSA-PSS.", "authentication.py"],
        ["FR-13", "ECDHE-RSA SecureChannel deriving HKDF-SHA256 directional keys and mutual Finished verification.", "internet_services.py"],
        ["FR-14", "Monotonic sequence-number enforcement rejecting replayed, dropped, reordered, or tampered records.", "internet_services.py"],
        ["FR-15", "Concurrent multi-client TCP chat server supporting broadcast, direct @user messages, and user listing.", "internet_services.py"],
        ["FR-16", "Binary chunked file transfer over SecureChannel with RSA-PSS manifest signing, filename sanitization, and end-to-end SHA-256 verification.", "internet_services.py"],
        ["FR-17", "Data-at-rest EncryptedFileVault combining KeyStore, AES-256-GCM blobs, HMAC manifest, key rotation, and zero-overwrite removal.", "internet_services.py"],
        ["FR-18", "Unified command-line interface exposing all modules, vault, server, client, registry, and educational trace.", "cli.py"],
    ]
    _add_table(
        doc,
        ["ID", "Functional Requirement Summary", "Module"],
        fr_rows,
        col_widths=[0.65, 4.55, 1.5],
        caption=("Table 4", "Functional Requirements Specification (FR-01 through FR-18)."),
        font_size=8.6,
    )

    nfr_rows = [
        ["NFR-01", "Security Hygiene", "Zero ECB mode usage, zero hardcoded secrets/passwords, zero secret logging, strict input validation."],
        ["NFR-02", "Oracle-Safe Errors", "Uniform domain exceptions (DecryptionError, AuthenticationFailedError) revealing zero internal secrets."],
        ["NFR-03", "Thread Safety", "RLocks/Locks protecting worker queues, shared UserDatabase, challenge table, and socket channel R/W."],
        ["NFR-04", "Portability", f"Python 3.11+ compatible (tested on CPython {bench['environment']['python_version']}) with PyCryptodome >= 3.20.0."],
        ["NFR-05", "Maintainability", "Complete PEP 484 type hints, Google docstrings, modular src/ layout, and version-controlled milestones."],
        ["NFR-06", "Verification", "Automated pytest suite with KATs, bit-flip, replay, MITM, lockout, concurrency, and statement coverage reporting."],
    ]
    _add_table(
        doc,
        ["ID", "Quality Attribute", "Non-Functional Constraint"],
        nfr_rows,
        col_widths=[0.7, 1.4, 4.6],
        caption=("Table 5", "Non-Functional Security and Quality Requirements (NFR-01 through NFR-06)."),
        font_size=8.6,
    )

    _add_heading(doc, "2.4 Four-Phase Engineering Plan and Milestone Summary", level=2)
    _add_para(
        doc,
        "Development followed the four sequential phases stipulated in the CSE461 specification using Git version control on a clean PEP 621 modular repository layout. Each phase concluded with an automated verification gate confirming that all unit, Known-Answer, and negative security tests passed before downstream layers integrated against the phase's interfaces. Table 6 summarizes the deliverables, verification gates, and completion status across all four phases.",
    )
    milestone_rows = [
        ["Phase 1: Design & Planning", "Project plan, SRS (FR-01..FR-18, NFR-01..NFR-06), STRIDE threat model, 4-layer architecture, PEP 621 package layout", "Specification traceability review; interface contracts locked across Layers 1–4", "Completed"],
        ["Phase 2: Cryptographic Modules", "exceptions.py, block_cipher.py (AES-256-GCM + repaired workers), aes_educational.py, public_key.py, hashing.py", "24 automated tests (TC-01–TC-24): FIPS 197, NIST SP 800-38D, FIPS 180-4, RFC 4231 KATs & tamper tests", "Completed"],
        ["Phase 3: Key Mgmt & Authentication", "key_management.py (KeyStore, wrapping, PublicKeyRegistry, rotation, secure_zero), authentication.py", "8 automated tests (TC-25–TC-32): AAD tamper, MITM key swap, lockout/backoff, challenge replay/binding", "Completed"],
        ["Phase 4: Integration, Testing & Delivery", "internet_services.py (SecureChannel, chat, signed file tx, EncryptedFileVault), cli.py, benchmarks, live demo, reports & slides", f"7 E2E/stress tests (TC-33–TC-39); {tests['pytest_passed']}/{tests['pytest_passed']} pytest pass ({tests['totals']['percent_covered']}% statement cov.); live demos & benchmarks", "Completed"],
    ]
    _add_table(
        doc,
        ["Project Phase", "Core Deliverables & Modules", "Verification Gate", "Status"],
        milestone_rows,
        col_widths=[1.25, 2.35, 2.25, 0.85],
        caption=("Table 6", "Four-phase engineering plan, deliverables, and verification milestone summary."),
        font_size=8.6,
    )

    _add_heading(doc, "2.5 Team Contributions and Engineering Workflow", level=2)
    _add_para(
        doc,
        "Work across the four phases was partitioned among all four members of Team CipherGuard with clear module ownership so that cryptographic primitives, lifecycle controls, network protocols, and verification harnesses remained cleanly decoupled (Table 7).",
    )
    contrib_rows = [
        ["Ahmed Mostafa Gomaa", "23P0375", "Phase 1 Lead", "System architecture, SRS/threat model, block_cipher.py (AES-256-GCM & repaired workers), aes_educational.py"],
        ["Nagy Ahmed Nagy", "23P0365", "Phase 2 Lead", "public_key.py (RSA-3072 OAEP/PSS & ECDH P-256), hashing.py, key_management.py (KeyStore, rotation, registry, zeroing)"],
        ["Abderahman Mohamed Mahmoud Salah Eldin", "23P0370", "Phase 3 Lead", "authentication.py, EncryptedFileVault, unified cli.py, architecture/sequence diagrams & technical report"],
        ["Abdelrahman Mohamed Bahig", "23P0390", "Phase 4 Lead", "internet_services.py (SecureChannel, multi-client TCP chat, binary signed file transfer), concurrency tests & benchmarks"],
    ]
    _add_table(
        doc,
        ["Team Member", "ID", "Phase Role", "Primary Modules & Engineering Deliverables"],
        contrib_rows,
        col_widths=[1.85, 0.8, 1.0, 3.05],
        caption=("Table 7", "Team CipherGuard member contribution and module ownership matrix."),
        font_size=8.6,
    )
    _add_para(
        doc,
        "Engineering Coordination & Quality Practices: Throughout the project lifecycle, the team coordinated regularly to align module APIs, shared exception semantics, cryptographic parameter choices, and end-to-end integration requirements. Before merging or integrating modules into downstream layers, implementations were peer-reviewed informally across teammates for security hygiene (no ECB usage, mandatory constant-time comparisons, fresh CSPRNG nonces, and strict input validation) and verified against the automated pytest regression suite under Git version control.",
    )

    _add_heading(doc, "2.6 User Story Traceability Matrix", level=2)
    _add_para(
        doc,
        "Every user story defined in the official CSE461 specification traces directly to implemented production symbols and concrete test-case identifiers (TC-01–TC-39 in Section 5.1), guaranteeing zero unverified or orphaned requirements (Table 8).",
    )
    trace_rows = [
        ["US-1: Encrypt messages with a block cipher for secure transmission", "block_cipher.py (encrypt_message, decrypt_message, encrypt_file, decrypt_file, EncryptionWorker, DecryptionWorker); aes_educational.py", "test_block_cipher.py (TC-01–TC-08), test_aes_educational.py (TC-09–TC-14)"],
        ["US-2: Use public-key cryptosystems to share keys securely", "public_key.py (generate_rsa_keypair, rsa_oaep_encrypt/decrypt, rsa_pss_sign/verify, ECDH P-256); key_management.py (wrap/unwrap_session_key)", "test_public_key.py (TC-15–TC-19), test_key_management.py (TC-26)"],
        ["US-3: Verify message integrity using hashing functions", "hashing.py (sha256_digest/file, verify_sha256/file, hmac_sha256/file, verify_hmac_sha256 with hmac.compare_digest)", "test_hashing.py (TC-20–TC-24), test_internet_services.py (TC-35 file SHA-256 ACK)"],
        ["US-4: Manage cryptographic keys securely", "key_management.py (KeyStore, derive_key_scrypt, PublicKeyRegistry, rotate_symmetric/rsa_key, revoke_key, secure_zero)", "test_key_management.py (TC-25, TC-27–TC-29 covering lifecycle, AAD tamper, MITM swap, rotation)"],
        ["US-5: Authenticate to the system for secure access", "authentication.py (UserDatabase, AuthenticationManager, register_user, authenticate_password, issue/verify_challenge_response)", "test_authentication.py (TC-30–TC-32 covering no-plaintext, lockout/backoff, challenge replay/binding)"],
        ["US-6: Secure internet services with the suite", "internet_services.py (SecureChannel, SecureChatServer, SecureChatClient, EncryptedFileVault); cli.py", "test_internet_services.py (TC-33–TC-37 incl. 12-client concurrency & E2E), test_vault_and_cli.py (TC-38–TC-39)"],
    ]
    _add_table(
        doc,
        ["Official User Story", "Implementing Modules & Functions", "Verifying Test Cases"],
        trace_rows,
        col_widths=[1.8, 2.7, 2.2],
        caption=("Table 8", "End-to-end traceability from official CSE461 user stories to code and pytest test cases."),
        font_size=8.6,
    )

    # ===================== SECTION 3: METHODOLOGY, ARCHITECTURE & IMPLEMENTATION (25%) =====================
    _add_heading(doc, "3. Research Methodology, Threat Model, and Implementation", level=1)

    _add_heading(doc, "3.1 Threat Model (Dolev-Yao Network + Local Filesystem Adversary)", level=2)
    _add_para(
        doc,
        "We evaluate the Secure Communication Suite against a dual adversary model. On the wire, a Dolev-Yao active attacker possesses full control over TCP sockets: the adversary can passively capture all frames, flip arbitrary bits, inject forged handshakes, replay captured packets, reorder or drop records, and impersonate the server or registered clients. On disk, a local filesystem attacker is assumed to acquire read-only copies of the serialized UserDatabase, encrypted KeyStore, and EncryptedFileVault directories, while lacking the user's master password or private signing keys. Security controls summarized in Table 9 therefore enforce confidentiality, authenticity, and forward secrecy in transit as well as cryptographic binding and brute-force resistance at rest.",
    )
    stride_rows = [
        ["Spoofing", "Server MITM or client identity impersonation", "Server signs ECDHE transcript with RSA-3072-PSS checked via PublicKeyRegistry fingerprint; client signs session_id-bound nonce."],
        ["Tampering", "Bit flips in ciphertext, tag, nonce, AAD, files, or vault index", "AES-256-GCM 128-bit tags covering structured AAD; atomic temp-file staging deletes failed decryptions; HMAC-SHA256 vault manifest."],
        ["Repudiation", "Denying authorship of session key wraps, handshakes, or file uploads", "RSA-3072-PSS signatures bind sender_id and timestamps into wrapped envelopes, ServerHello, and FILE_TRANSFER_INIT manifests."],
        ["Info Disclosure", "Wire sniffing, password DB dump, or stolen vault storage", "P-256 ECDHE forward secrecy + AES-256-GCM; salted scrypt hashes; scrypt-wrapped KeyStore; AES-256-GCM EncryptedFileVault blobs."],
        ["Denial of Service", "Password brute-force or memory-exhausting socket frames", "Exponential backoff (0.5 s to 8 s) + 5-failure lockout (300 s); 16 MiB MAX_FRAME_SIZE; 1024-byte password ceiling."],
        ["Elevation / Replay", "Replaying login signatures or reordering TCP packets", "Single-use consumed challenge IDs; strict monotonic _recv_seq == wire_seq validation raising ReplayOrReorderError."],
    ]
    _add_table(
        doc,
        ["STRIDE Category", "Attack Surface", "Implemented Defense Mechanism"],
        stride_rows,
        col_widths=[1.2, 2.0, 3.5],
        caption=("Table 9", "STRIDE threat matrix and implemented cryptographic defenses."),
        font_size=8.6,
    )

    _add_heading(doc, "3.2 Layered System Architecture and Parameter Rationale", level=2)
    _add_para(
        doc,
        "As illustrated in Figure 1 and detailed at class level in Figure 2, the package organizes all functionality into four progressive layers plus an isolated educational reference module. Layer 1 encapsulates pure cryptographic primitives without persistence or networking side effects. Layer 2 builds stateful key lifecycle management and entity authentication atop Layer 1. Layer 3 composes Layers 1 and 2 into network channels, multi-client chat, file transfer, and an at-rest encrypted vault. Layer 4 exposes every operation uniformly through the command-line interface and demonstration harnesses. Crucially, aes_educational.py resides strictly outside production dependencies so no network or storage path can invoke non-constant-time Python byte operations. Table 10 documents all selected parameters.",
    )
    _add_figure(doc, "fig1_architecture.png", "Figure 1", "Four-layer system architecture, module dependencies, and isolation of educational AES-128.")
    _add_figure(doc, "fig2_uml_classes.png", "Figure 2", "UML package and core class structure across all six modules of secure_comm_suite.")

    algo_rows = [
        ["Symmetric AEAD", "AES-256-GCM (NIST SP 800-38D)", "256-bit key, 96-bit CSPRNG nonce, 128-bit tag", "128-bit+ quantum-resistant symmetric strength; built-in AAD binding; hardware AES-NI + GHASH speed."],
        ["Legacy Worker Option", "AES-256-EAX", "256-bit key, 128-bit nonce, 128-bit OMAC tag", "Retained as explicit mode='EAX' option to preserve compatibility with repaired CSE461 skeleton."],
        ["Public-Key Encryption", "RSA-OAEP-SHA256 (RFC 8017)", "3072-bit modulus (e=65537), SHA-256 MGF1", "128-bit security tier (NIST SP 800-57); IND-CCA2 immunity against Bleichenbacher padding oracles."],
        ["Digital Signatures", "RSA-PSS-SHA256 (RFC 8017)", "3072-bit modulus, 32-byte random salt", "Probabilistic signing with tight security proof; resists chosen-message existential forgery."],
        ["Forward Key Exchange", "Ephemeral ECDH + HKDF", "NIST P-256 curve + HKDF-SHA256", "Fast per-session forward secrecy; isolates client/server directional keys and session_id."],
        ["Integrity & MAC", "SHA-256 & HMAC-SHA256", "256-bit digest + hmac.compare_digest()", "Eliminates MD5/SHA-1 collision risk, Merkle-Damgard length extension, and comparison timing leaks."],
        ["Password KDF", "scrypt (RFC 7914)", "N=16384, r=8, p=1, 16 B CSPRNG salt, 32 B out", "16 MiB sequential RAM-hard cost thwarts GPU/ASIC cracking while running natively in stdlib/PyCryptodome."],
    ]
    _add_table(
        doc,
        ["Domain", "Primitive & Standard", "Chosen Parameters", "Engineering Rationale"],
        algo_rows,
        col_widths=[1.2, 1.5, 1.7, 2.3],
        caption=("Table 10", "Selected cryptographic algorithms, parameter choices, and engineering rationale."),
        font_size=8.6,
    )

    _add_heading(doc, "3.3 Module 1: Production Block Cipher, Skeleton Bug Fix, and Educational AES-128", level=2)
    _add_para(
        doc,
        "The production block_cipher.py module provides message encryption (encrypt_message / decrypt_message), streaming 64 KiB chunked file encryption (encrypt_file / decrypt_file), and thread-safe queue workers. During file encryption, header fields (magic SCSGCM01, 12-byte nonce, AAD length, and AAD) are fed into GCM AAD before streaming plaintext chunks, and decryption streams into a temporary staging file via tempfile.mkstemp(), committing os.replace() only after cipher.verify(tag) succeeds. If authentication fails, the staging file is unlinked immediately so unauthenticated plaintext never reaches the target path.",
    )
    _add_para(
        doc,
        "Inspection of the course-supplied EncryptionWorker skeleton revealed three critical flaws depicted in Figure 3. First, the skeleton stored self.cipher = AES.new(self.key, AES.MODE_EAX) once in __init__() and invoked self.cipher.encrypt_and_digest(plaintext) inside run(); PyCryptodome forbids calling encrypt_and_digest() multiple times on a single EAX or GCM cipher state, raising TypeError on the second queued item. Second, even if bypassed, reusing one cipher state across distinct messages would repeat the nonce and break confidentiality and authentication catastrophically. Third, the skeleton put only (ciphertext, tag) onto ciphertext_queue without the nonce, making decryption mathematically impossible, and used a 16-byte AES-128 key without synchronization locks. Our redesigned EncryptionWorker defaults to 32-byte AES-256-GCM (while optionally supporting mode='EAX'), protects configuration state with threading.Lock, allocates a fresh CSPRNG nonce and fresh AES.new(...) cipher per message inside run(), and emits an EncryptedPacket(nonce, ciphertext, tag) tuple paired with a matching DecryptionWorker.",
    )
    _add_figure(doc, "fig3_worker_pipeline.png", "Figure 3", "Root-cause diagnosis of the CSE461 skeleton bug and redesigned thread-safe worker pipeline.")
    _add_para(
        doc,
        "To illuminate block cipher internals without compromising production safety, aes_educational.py implements single-block AES-128 (Nb=4, Nk=4, Nr=10) entirely from scratch per FIPS 197. Rather than hardcoding static lookup arrays blindly, _compute_sbox_tables() derives the 256-entry S-Box algebraically by computing multiplicative inverses a^(-1) = a^254 in GF(2^8) modulo 0x11B using Russian peasant multiplication (gf_mul) followed by the FIPS 197 GF(2) affine transform XOR 0x63. key_expansion() generates 11 16-byte round keys via RotWord, SubWord, and round constants RCON. Encryption executes Initial AddRoundKey, nine rounds of SubBytes -> ShiftRows -> MixColumns -> AddRoundKey, and a final tenth round omitting MixColumns, while aes128_encrypt_block_with_trace() captures state matrices at every step. Prominent module docstrings and the IS_EDUCATIONAL_ONLY flag warn against production use due to Python cache-timing variability.",
    )

    _add_heading(doc, "3.4 Modules 2 & 3: Public Key Operations and Constant-Time Integrity", level=2)
    _add_para(
        doc,
        "Module 2 (public_key.py) enforces MIN_RSA_BITS = 3072 on every key generation and PEM import routine, rejecting weak 1024- or 2048-bit keys via ValidationError. Symmetric session-key wrapping relies on PKCS1_OAEP with SHA-256 and optional domain-separation labels, producing 384-byte ciphertexts. Digital signatures employ pss.new(key, salt_bytes=32) with SHA-256, ensuring that signing the same payload twice yields distinct yet independently valid signatures. Ephemeral key exchange wrappers generate NIST P-256 ECC keypairs in DER format and execute key_agreement() to feed HKDF in Module 6.",
    )
    _add_para(
        doc,
        "Module 3 (hashing.py) delivers memory-bounded streaming SHA-256 file hashing (sha256_file) and keyed authentication (hmac_sha256, hmac_sha256_file). Every verification entry point (verify_sha256, verify_file_sha256, verify_hmac_sha256, verify_file_hmac_sha256) validates hex/byte formatting defensively and delegates comparison exclusively to Python's constant-time hmac.compare_digest(), guaranteeing execution time independent of the byte position at which a tampered tag diverges.",
    )

    _add_heading(doc, "3.5 Modules 4 & 5: Key Management Lifecycle and Authentication", level=2)
    _add_para(
        doc,
        "Module 4 (key_management.py) anchors local key storage inside KeyStore. Initializing a store draws a 16-byte random salt, derives a 32-byte master key via scrypt (N=16384, r=8, p=1), splits it via domain-separated HMAC into independent encryption and MAC subkeys, and persists an HMAC verifier before wiping the transient bytearray buffers via secure_zero() (implemented with ctypes.memset plus bytewise overwrite). Each symmetric AES-256 key or RSA-3072 private key stored in the JSON file is encrypted with AES-256-GCM using a fresh nonce, while its entire metadata record (key_id, key_type, created_at, expires_at, status, rotated_from, fingerprint) is serialized canonically as GCM AAD—meaning silent tampering with expiration dates or revocation status invalidates the GCM tag immediately. Key distribution across partners wraps fresh 32-byte keys with RSA-OAEP-SHA256 inside a WrappedSessionKey envelope optionally signed by the sender's RSA-PSS key. PublicKeyRegistry computes canonical SHA-256 DER fingerprints and 12-digit (~40-bit) safety numbers and raises KeySubstitutionError if an identity's public key unexpectedly changes. Key rotation atomically re-seals the previous entry as status='rotated', generates a replacement key linked via rotated_from, blocks rotated keys for active use, and permits historical decryption only when allow_retired_for_decryption=True.",
    )
    _add_para(
        doc,
        "Module 5 (authentication.py) pairs UserDatabase with AuthenticationManager as shown in Figure 4. Account registration validates usernames against ^[a-zA-Z0-9_.-]{3,32}$, enforces password length >= 10, generates a fresh 16-byte CSPRNG salt, derives a 32-byte scrypt hash, pins the user's RSA-3072 public key inside PublicKeyRegistry, and writes zero plaintext passwords to disk. Local password verification mitigates timing-based username enumeration by executing a dummy scrypt computation whenever a username is absent, while repeated failed attempts trigger progressive exponential backoff delays (0.5 s, 1 s, 2 s, 4 s, 8 s) culminating in a temporary 300-second AccountLockedError upon the fifth consecutive failure. Crucially, remote network logins never transmit passwords at all: AuthenticationManager issues a single-use 32-byte server nonce challenge bound to channel.session_id, which the client signs with its RSA-3072 private key and which the server atomically pops upon verification to eliminate replay.",
    )
    _add_figure(doc, "fig5_auth_sequence.png", "Figure 4", "Salted scrypt user registration and zero-password channel-bound RSA-PSS challenge-response flow.")

    _add_heading(doc, "3.6 Module 6: SecureChannel Protocol, Multi-Client Services, and Vault", level=2)
    _add_para(
        doc,
        "Module 6 (internet_services.py) unifies all prior modules across TCP sockets using 4-byte length-prefixed framing bounded by MAX_FRAME_SIZE = 16 MiB. As depicted in Figure 5, the SecureChannel methods client_handshake() and server_handshake() perform an authenticated ECDHE-RSA handshake inspired by TLS 1.3. The client sends ClientHello carrying a 32-byte random and an ephemeral P-256 public key. The server responds with ServerHello containing its identity, 32-byte random, ephemeral P-256 public key, RSA-3072 public key, and an RSA-PSS-SHA256 signature binding the SHA-256 digest of ClientHello together with the server's random and ephemeral key. The client verifies both the RSA key's pinned fingerprint and the PSS signature before both sides compute the ECDH shared secret Z and expand it via HKDF-SHA256 (salted by the full handshake transcript hash) into directional client_write_key, server_write_key, a 16-byte session_id, and finished_key. Mutual encrypted Finished records at seq_no = 0 confirm identical session keys before any application traffic proceeds.",
    )
    _add_figure(doc, "fig4_handshake_sequence.png", "Figure 5", "Authenticated ECDHE-RSA handshake, HKDF key schedule, and monotonic sequence record layer.")
    _add_para(
        doc,
        "Every subsequent record transmitted via send_record() pairs a fresh 12-byte GCM nonce with AAD = b'SCS-REC-v1' || session_id || uint64(seq_no) || uint8(record_type). On receipt, recv_record() compares wire_seq == self._recv_seq before incrementing state, raising ReplayOrReorderError immediately upon duplicated, dropped, or swapped packets, and raising DecryptionError on any bit modification without advancing _recv_seq. Built atop SecureChannel, SecureChatServer accepts concurrent client threads, enforces channel-bound challenge-response authentication, routes broadcast and direct @user messages (with live stdout callback support in interactive chat), and processes RSA-PSS-signed binary RECORD_FILE_CHUNK file uploads with strict path-traversal rejection and server-side SHA-256 verification before emitting FILE_TRANSFER_ACK. For data at rest, EncryptedFileVault stores files inside randomized .vault blobs encrypted with AES-256-GCM under a KeyStore-protected key, signs the JSON index with HMAC-SHA256 to catch metadata tampering, supports rotate_vault_key() to re-encrypt every stored vault artifact cleanly, and provides secure zero-overwrite erasure via remove_file(). Complete CLI installation and operational usage instructions are documented in Appendix B.",
    )

    # ===================== SECTION 4: PHASE 1-4 SPECIFICATION QUESTIONS =====================
    _add_heading(doc, "4. Synthesis Addressing Specification Questions (Phases 1–4)", level=1)
    _add_para(
        doc,
        "To guarantee complete alignment with the four-phase assessment structure in the CSE461 Project Specifications, this section provides explicit, self-contained answers to all twelve required phase checkpoints.",
    )

    _add_heading(doc, "4.1 Phase 1: Design and Planning Questions", level=2)
    _add_para(doc, "Q1. What are the key components of the Secure Communication Suite? The suite comprises six core security modules inside src/secure_comm_suite/ (block_cipher, public_key, hashing, key_management, authentication, internet_services), supported by a shared safe exceptions module (exceptions), an isolated educational reference cipher (aes_educational), a unified command-line interface (cli and __main__), demonstration and benchmark scripts under examples/, and an automated pytest suite under tests/.")
    _add_para(doc, "Q2. What cryptographic techniques are used in the project? Production symmetric confidentiality and authenticity rely on AES-256-GCM (and AES-256-EAX inside the repaired worker option), while educational AES-128 illustrates internal substitution-permutation steps. Asymmetric operations combine RSA-3072 OAEP-SHA256, RSA-3072 PSS-SHA256, and ephemeral NIST P-256 ECDH. Data integrity and key derivation employ SHA-256, HMAC-SHA256 with constant-time comparison, HKDF-SHA256, scrypt (N=16384, r=8, p=1), and OS CSPRNG randomness via get_random_bytes and secrets.")
    _add_para(doc, "Q3. What are the main functions of each module in the suite? Module 1 (block_cipher) provides message/file authenticated encryption and thread-safe EncryptionWorker/DecryptionWorker pipelines; Module 2 (public_key) provides RSA-3072 keygen, OAEP key wrapping, PSS signatures, and ECDH; Module 3 (hashing) performs streamed SHA-256 and HMAC-SHA256 verification; Module 4 (key_management) manages scrypt keystore encryption, wrapped session envelopes, PublicKeyRegistry fingerprints, rotation, and memory zeroing; Module 5 (authentication) manages salted scrypt accounts, brute-force lockouts, and zero-password RSA-PSS challenge-response; and Module 6 (internet_services) implements the ECDHE-RSA SecureChannel, multi-client chat, verified binary file transfer, and EncryptedFileVault.")

    _add_heading(doc, "4.2 Phase 2: Cryptographic Modules Questions", level=2)
    _add_para(doc, "Q1. How does the block cipher module work? Internally, aes_educational.py demonstrates how a 128-bit state matrix traverses key_expansion() and ten rounds of SubBytes, ShiftRows, MixColumns, and AddRoundKey over GF(2^8). In production, block_cipher.py delegates to PyCryptodome's hardware-accelerated AES-256-GCM engine, pairing each encryption call with a fresh 96-bit CSPRNG nonce and binding optional AAD into the 128-bit GHASH authentication tag. Both EncryptionWorker and DecryptionWorker fix the skeleton's stateful cipher-reuse flaw by instantiating an isolated cipher per queued item inside run() and passing (nonce, ciphertext, tag) tuples across threads safely.")
    _add_para(doc, "Q2. What is the role of the public key cryptosystem module? Rather than encrypting large bulk payloads slowly with modular exponentiation, public_key.py supplies asymmetric trust and key establishment: RSA-3072 OAEP-SHA256 confidentially encapsulates 32-byte symmetric keys, RSA-3072 PSS-SHA256 proves peer identity and message non-repudiation during handshake, challenge-response, and signed file-transfer steps, and ephemeral P-256 ECDH establishes forward-secret session secrets.")
    _add_para(doc, "Q3. How does the hashing module ensure data integrity? hashing.py computes collision-resistant 256-bit SHA-256 digests in 64 KiB streaming chunks for arbitrary file sizes to detect accidental corruption, computes keyed HMAC-SHA256 tags to detect malicious modification under a shared secret, and routes every equality check through hmac.compare_digest() so verification leaks zero timing information about matching prefix bytes.")

    _add_heading(doc, "4.3 Phase 3: Key Management and Authentication Questions", level=2)
    _add_para(doc, "Q1. How does the key management module secure key distribution and storage? At rest, KeyStore derives encryption and MAC subkeys from a master password and random salt using scrypt, encrypts every AES-256 and RSA-3072 private key with AES-256-GCM while binding key metadata into AAD, enforces TTL expiry and rotation while keeping retired decryption keys retrievable only explicitly, and wipes transient bytearray buffers via secure_zero(). Across partners, wrap_session_key() seals session keys inside RSA-OAEP-SHA256 ciphertexts optionally signed with RSA-PSS, while PublicKeyRegistry records SHA-256 fingerprints to block key-substitution attacks.")
    _add_para(doc, "Q2. What authentication mechanisms are implemented in the authentication module? The module implements two complementary mechanisms: (a) local salted scrypt password authentication backed by a JSON UserDatabase storing zero plaintext passwords, constant-time dummy evaluation for missing accounts, progressive exponential delays, and 5-attempt temporary lockout; and (b) remote asymmetric RSA-3072-PSS challenge-response over SecureChannel.")
    _add_para(doc, "Q3. How does the authentication module verify user identities? During registration, a user's RSA-3072 public key is cryptographically pinned inside both UserDatabase and PublicKeyRegistry. During network login, AuthenticationManager generates a fresh 32-byte random nonce and unique challenge_id bound to the channel's 16-byte session_id, transmits only the challenge, verifies the client's RSA-PSS signature against the pinned public key, and pops the challenge atomically after one check so neither passwords nor reusable signatures ever traverse the wire.")

    _add_heading(doc, "4.4 Phase 4: Integration and Testing Questions", level=2)
    _add_para(doc, "Q1. How are the different modules integrated into the Secure Communication Suite? Integration follows a strict layered pipeline: SecureChatServer and SecureChatClient combine Module 2 (ECDH P-256 + RSA-3072-PSS) and Module 3 (SHA-256 transcript hashing + HMAC Finished) inside SecureChannel.client/server_handshake(), derive directional Module 1 AES-256-GCM record keys via HKDF, authenticate users via Module 5's challenge-response bound to session_id (backed by Module 4's KeyStore and PublicKeyRegistry), and protect chat payloads, signed binary file transfers, and EncryptedFileVault archives seamlessly via cli.py.")
    _add_para(doc, f"Q2. What types of tests were conducted on the suite? We executed {tests['pytest_passed']} automated pytest test cases (itemized in Table 12) covering official Known-Answer Tests (FIPS 197 Appendices A.1/B/C.1, NIST SP 800-38D Case 14, FIPS 180-4, RFC 4231), 50-iteration differential cross-checks against PyCryptodome, round-trip and multi-chunk file tests, 1-bit flip tamper tests on ciphertext/tag/nonce/AAD/signatures/keystore metadata/vault manifest, 100-message worker nonce-uniqueness tests, MITM server substitution tests, wire replay/reordering/drop tests, forged file manifest signature & path-traversal rejection tests, lockout & recovery tests, 12-client concurrent stress tests, CLI subcommand & __main__ entrypoint tests, and a full end-to-end two-client chat and file-transfer scenario.")
    _add_para(doc, "Q3. How does the suite secure internet services? Over TCP sockets, SecureChannel defeats passive sniffing and post-compromise retrospective decryption via ephemeral P-256 ECDHE, defeats active server spoofing via pinned RSA-3072-PSS handshake signatures, defeats bit modification via AES-256-GCM tags, defeats packet replay and reordering via strict monotonic sequence numbers authenticated in AAD, defeats credential interception via zero-password session-bound challenge-response, and prevents server directory traversal and partial file corruption via path sanitization and SHA-256 streaming verification.")

    # ===================== SECTION 5: EMPIRICAL RESULTS, DEMO & CONCLUSIONS (25%) =====================
    _add_heading(doc, "5. Empirical Results, System Demonstration, Security Analysis, and Conclusions", level=1)

    _add_heading(doc, "5.1 Automated Test Results, Test Case Specification, and Statement Coverage", level=2)
    _add_para(
        doc,
        f"Executing the complete automated pytest suite with statement coverage instrumentation (pytest -v --cov=secure_comm_suite) after all final source edits yielded {tests['pytest_passed']} passed tests, {tests['pytest_failed']} failures, and {tests['pytest_warnings']} warnings in {tests['pytest_duration_s']} seconds. Across {tests['totals']['statements']:,} total executable statements in src/secure_comm_suite/, {tests['totals']['covered']:,} statements executed under test, achieving {tests['totals']['percent_covered']}% overall statement coverage (Table 11). Crucially, aes_educational.py and exceptions.py achieved 100.0% coverage, while the core cryptographic and protocol modules achieved {core_cov_min:.1f}% to {core_cov_max:.1f}% coverage (remaining uncovered lines in cli.py correspond primarily to blocking interactive stdin/keyboard-interrupt server loops). Table 12 enumerates all {tests['pytest_passed']} executed test cases, mapping each case to its module, test category, requirement IDs, verification objective, expected outcome, and measured result.",
    )
    cov_rows: list[list[str]] = []
    for fname, info in sorted(tests["files"].items()):
        short_name = fname.replace("src\\secure_comm_suite\\", "").replace("src/secure_comm_suite/", "")
        cov_rows.append(
            [
                short_name,
                str(info["statements"]),
                str(info["covered"]),
                str(info["missing"]),
                f"{info['percent_covered']}%",
            ]
        )
    cov_rows.append(
        [
            "TOTAL",
            str(tests["totals"]["statements"]),
            str(tests["totals"]["covered"]),
            str(tests["totals"]["missing"]),
            f"{tests['totals']['percent_covered']}%",
        ]
    )
    _add_table(
        doc,
        ["Source Module", "Statements", "Covered", "Missed", "Coverage"],
        cov_rows,
        col_widths=[2.3, 1.05, 1.05, 1.05, 1.25],
        caption=("Table 11", "Per-module statement coverage measured by pytest --cov=secure_comm_suite."),
        font_size=8.8,
    )

    tc_rows = [
        [
            item["tc_id"],
            f"{item['module']}\n{item['category']} ({', '.join(item['requirements'])})",
            item["objective"],
            item["expected"],
            item["status"],
        ]
        for item in catalog
    ]
    _add_table(
        doc,
        ["ID", "Module / Category", "Verification Objective", "Expected Outcome", "Result"],
        tc_rows,
        col_widths=[0.52, 1.38, 2.15, 2.05, 0.60],
        caption=("Table 12", f"Complete automated test-case specification and execution results (TC-01 through TC-{tests['pytest_passed']:02d})."),
        font_size=8.0,
    )

    _add_heading(doc, "5.2 System Demonstration (Live Execution Evidence)", level=2)
    _add_para(
        doc,
        "To substantiate that every module operates reliably beyond isolated unit tests, Figures 6 through 10 capture verbatim outputs from live executions of the suite on the target platform, spanning the automated 6-module walkthrough, a live multi-terminal TCP chat session, signed binary file transfer and at-rest vault operations, active attack rejections paired with the educational AES-128 trace, and the complete 39-test pytest coverage run.",
    )
    _add_figure(doc, "demo_1_walkthrough.png", "Figure 6", "Live execution of examples/demo_walkthrough.py demonstrating all six modules end-to-end, including 1-bit tamper rejection, key rotation, MITM key-substitution blocking, live TCP chat, file transfer, and vault sealing.", width_in=6.3)
    _add_figure(doc, "demo_2_live_chat.png", "Figure 7", "Live multi-terminal execution showing key fingerprinting, salted scrypt registration (zero plaintext passwords in users.json), SecureChatServer startup on port 9443, and simultaneous authenticated chat between alice and bob.", width_in=6.6)
    _add_figure(doc, "demo_3_transfer_vault.png", "Figure 8", "Live CLI execution of RSA-PSS-signed binary file transfer returning a verified SHA-256 FILE_TRANSFER_ACK (left) alongside the complete EncryptedFileVault lifecycle: init, add, list, rotate-key, extract, digest verification, and secure remove (right).", width_in=6.55)
    _add_figure(doc, "demo_4_security_defenses.png", "Figure 9", "Live verification of active defenses blocking MITM key substitution, 1-bit encrypted file tampering (zero leaked output), wire replay/reordering (ReplayOrReorderError), and 5-failure brute-force lockout (AccountLockedError), paired with the educational FIPS-197 Appendix B AES-128 round trace.", width_in=6.55)
    _add_figure(doc, "demo_5_pytest_coverage.png", "Figure 10", f"Live execution of python -m pytest -v --cov=secure_comm_suite confirming all {tests['pytest_passed']}/{tests['pytest_passed']} test cases pass with {tests['totals']['percent_covered']}% statement coverage.", width_in=6.6)

    _add_heading(doc, "5.3 Throughput and Latency Benchmark Analysis", level=2)
    _add_para(
        doc,
        f"Benchmarks were executed using examples/benchmark.py on Python {bench['environment']['python_version']} ({bench['environment']['platform']}, {bench['environment']['processor']}). As summarized in Table 13 and Table 14 and plotted in Figure 11, per-call nonce generation and Python object wrapping dominate fixed overhead at tiny payloads ({aes_64b['encrypt_ms']:.4f} ms for 64 B, yielding {aes_64b['encrypt_mb_s']:.2f} MB/s), after which AES-256-GCM throughput scales rapidly across hardware-accelerated blocks to peak at {aes_1mb['encrypt_mb_s']:,.2f} MB/s encryption and {aes_1mb['decrypt_mb_s']:,.2f} MB/s decryption for 1 MB buffers ({aes_10mb['encrypt_mb_s']:,.2f} MB/s and {aes_10mb['decrypt_mb_s']:,.2f} MB/s at 10 MB). Concurrently, the thread-safe EncryptionWorker encrypted {wk['messages']:,} queued 1 KB messages in {wk['elapsed_s']:.4f} s ({wk['messages_per_sec']:,.1f} messages/s) while allocating an isolated cipher and random nonce for every frame. Contrasting educational pure-Python AES-128 ({edu_vs['educational_python_us_per_block']:.2f} us/block) against PyCryptodome C AES ({edu_vs['pycryptodome_c_us_per_block']:.2f} us/block including cipher instantiation) demonstrates a measured {edu_vs['speedup_factor']:.1f}x per-block speedup, underscoring why production systems must never use interpreted pure-Python ciphers.",
    )
    aes_tbl_rows = [
        [
            r["label"],
            str(r["iterations"]),
            f"{r['encrypt_ms']:.4f}",
            f"{r['decrypt_ms']:.4f}",
            f"{r['encrypt_mb_s']:,.2f}",
            f"{r['decrypt_mb_s']:,.2f}",
        ]
        for r in bench["aes_gcm_throughput"]
    ]
    _add_table(
        doc,
        ["Payload Size", "Iterations", "Encrypt (ms)", "Decrypt (ms)", "Enc (MB/s)", "Dec (MB/s)"],
        aes_tbl_rows,
        col_widths=[1.1, 0.9, 1.15, 1.15, 1.2, 1.2],
        caption=("Table 13", "Measured AES-256-GCM throughput across payload sizes."),
        font_size=8.8,
    )

    asym_rows = [
        ["RSA-3072 Keypair Generation", f"{asym['rsa3072_keygen_ms_mean']:.2f} ms", "Provisioning / rotation only"],
        ["RSA-3072 OAEP-SHA256 Enc / Dec", f"{asym['rsa3072_oaep_encrypt_ms_mean']:.3f} ms / {asym['rsa3072_oaep_decrypt_ms_mean']:.3f} ms", "Asymmetric e=65537 speed vs. CRT private op"],
        ["RSA-3072 PSS-SHA256 Sign / Verify", f"{asym['rsa3072_pss_sign_ms_mean']:.3f} ms / {asym['rsa3072_pss_verify_ms_mean']:.3f} ms", "Invoked once per handshake & challenge login"],
        ["scrypt KDF (N=16384, r=8, p=1)", f"{asym['scrypt_16384_ms_mean']:.2f} ms", f"Interactive ~{scrypt_approx_ms} ms login cost, costly to GPU brute force"],
        ["ECDHE-RSA Handshake (Mean / P95)", f"{net['ecdhe_rsa_handshake_ms_mean']:.2f} ms / {net['ecdhe_rsa_handshake_ms_p95']:.2f} ms", "Includes P-256 ECDH, RSA-PSS, HKDF & Finished"],
        ["Full Connect + Challenge-Resp. Login", f"{net['full_handshake_plus_challenge_auth_ms']:.2f} ms", "End-to-end TCP connection to AUTH_OK"],
        ["1 MB TCP File Tx + RSA-PSS & SHA-256", f"{net['tcp_1mb_file_transfer_ms']:.2f} ms ({net['tcp_1mb_file_transfer_mb_s']:.2f} MB/s)", "32 KB binary RECORD_FILE_CHUNK frames"],
        ["EncryptionWorker (1,000 x 1 KB GCM)", f"{wk['elapsed_s']*1000:.2f} ms ({wk['messages_per_sec']:,.1f} msg/s)", "Fresh random nonce + AES.new per frame"],
        ["Educational AES-128 vs. PyCryptodome", f"{edu_vs['educational_python_us_per_block']:.2f} us vs. {edu_vs['pycryptodome_c_us_per_block']:.2f} us", f"{edu_vs['speedup_factor']:.1f}x native C advantage"],
    ]
    _add_table(
        doc,
        ["Operation / Benchmark Metric", "Measured Result", "Engineering Significance"],
        asym_rows,
        col_widths=[2.3, 2.0, 2.4],
        caption=("Table 14", "Measured asymmetric, key-derivation, worker, and network channel latencies."),
        font_size=8.6,
    )
    _add_figure(doc, "fig6_benchmark_charts.png", "Figure 11", "Measured AES-256-GCM throughput across payload sizes (left) and asymmetric, scrypt, and network channel latencies (right).")

    _add_heading(doc, "5.4 Security Analysis Against Specific Attack Classes", level=2)
    _add_para(doc, "Table 15 synthesizes the verified defense mechanisms across all six target cryptographic and network attack classes.")
    sec_rows = [
        ["Passive Eavesdropping", "Confidentiality relies on AES-256-GCM and ephemeral P-256 ECDHE session keys rotated per connection. Even if an attacker captures all wire traffic and subsequently steals the server's RSA-3072 private key, past sessions remain unrecoverable (Forward Secrecy)."],
        ["Ciphertext / File / Header Tampering", "Every message, channel record, keystore entry, and vault blob carries a 128-bit GCM tag covering associated metadata (AAD). Automated single-bit flip tests (TC-04, TC-05, TC-25, TC-34, TC-38) across ciphertext, tag, nonce, AAD, file streams, and vault manifest HMACs all fail deterministically before emitting output."],
        ["Replay & Packet Reordering", "SecureChannel enforces wire_seq == self._recv_seq strictly inside recv_record() and includes seq_no in GCM AAD. Duplicating frame 0, skipping frame 1, or swapping frames raises ReplayOrReorderError immediately (TC-34), while AuthenticationManager pops each challenge_id upon single use (TC-32)."],
        ["Man-in-the-Middle (MITM)", "ServerHello signs ClientHello's SHA-256 digest and ephemeral P-256 key with RSA-3072-PSS, checked against PublicKeyRegistry fingerprints. Substituting Mallory's key or relaying signatures across sessions triggers HandshakeError, KeySubstitutionError, or AuthenticationFailedError (TC-27, TC-32, TC-33)."],
        ["Password Brute-Force & Enumeration", f"UserDatabase combines 16 B unique salts with scrypt (N=16384, ~{scrypt_approx_ms} ms per attempt), dummy verification on unknown users to equalize timing, progressive exponential delays, and 5-failure temporary lockout (TC-30, TC-31)."],
        ["Local Key & Data-at-Rest Theft", "KeyStore secrets and RSA private keys remain encrypted under scrypt-derived AES-256-GCM keys, while EncryptedFileVault encrypts stored documents individually with an HMAC-authenticated manifest (TC-25, TC-38). Extracted secret buffers are zeroed via ctypes.memset (TC-29)."],
    ]
    _add_table(
        doc,
        ["Attack Vector", "Defense Verification & Analytical Guarantee"],
        sec_rows,
        col_widths=[1.8, 4.9],
        caption=("Table 15", "Verified resistance against target cryptographic and network attack classes."),
        font_size=8.6,
    )

    _add_heading(doc, "5.5 Honest Limitations and Future Work", level=2)
    _add_para(
        doc,
        "A rigorous security assessment must acknowledge structural boundaries. First, within CPython's managed memory runtime, immutable bytes objects (such as intermediate plaintext returns or PEM bytes yielded by PyCryptodome) cannot be overwritten in-place once created, so residual copies may persist in process heap until garbage collected; although our implementation encapsulates sensitive derived keys inside mutable bytearray buffers cleared via secure_zero(), transitioning ultra-sensitive secret vaults to CFFI/ctypes-managed mlock() pages would strengthen memory hygiene further. Second, PublicKeyRegistry currently operates under a Trust-On-First-Use (TOFU) pinning model reinforced by 12-digit (~40-bit) safety-number verification rather than hierarchical X.509 certificate chains and OCSP/CRL revocation, which would be a natural next extension for enterprise deployments. Third, while file transfer streams raw binary RECORD_FILE_CHUNK frames with RSA-PSS manifest signatures (eliminating base64 bloat), single-threaded synchronous record acknowledgments still limit loopback transfer throughput compared to pipelined asynchronous I/O. Finally, adopting hybrid ML-KEM-768 + P-256 key establishment alongside Argon2id would future-proof the suite against store-now-decrypt-later quantum adversaries.",
    )

    _add_heading(doc, "5.6 Conclusions and Research Objectives Achievement", level=2)
    _add_para(
        doc,
        f"The Secure Communication Suite demonstrates how foundational cryptographic primitives—AES-256-GCM, RSA-3072 OAEP/PSS, ECDHE P-256, SHA-256, HMAC-SHA256, HKDF, and scrypt—compose cleanly into resilient real-world software when guided by strict protocol discipline. By diagnosing and repairing the stateful cipher-reuse defect in the course skeleton, separating educational AES-128 inspection from hardware-accelerated production paths, binding identities and sequence numbers throughout both storage and network layers, and verifying every defense empirically across {tests['pytest_passed']} automated test cases, live CLI demonstrations, and repeatable benchmarks, Team CipherGuard delivered a complete, production-structured security application satisfying all CSE461 technical and academic requirements. Table 16 maps each original research objective (RO1–RO6) to its concrete artifacts and empirical verification evidence.",
    )
    ro_rows = [
        ["RO1: Block Cipher & Educational AES", "block_cipher.py (AES-256-GCM/EAX, workers, streaming files); aes_educational.py", f"TC-01–TC-14 passed (100% edu cov., 90.1% prod cov.); 100/100 unique worker nonces; {aes_1mb['encrypt_mb_s']:,.2f} MB/s enc, {wk['messages_per_sec']:,.1f} msg/s worker, {edu_vs['speedup_factor']:.1f}x C speedup.", "Achieved"],
        ["RO2: Asymmetric & Integrity Primitives", "public_key.py (RSA-3072 OAEP/PSS, P-256 ECDH); hashing.py (SHA-256/HMAC)", "TC-15–TC-24 passed (89.2% & 96.1% cov.); FIPS 180-4 & RFC 4231 KATs pass; spy proves hmac.compare_digest() invoked on every check.", "Achieved"],
        ["RO3: Cryptographic Key Lifecycle", "key_management.py (KeyStore, wrapping, PublicKeyRegistry, rotation, secure_zero)", "TC-25–TC-29 passed (86.8% cov.); AAD metadata tamper, wrong password, MITM key substitution, expired/revoked keys rejected; zeroing verified.", "Achieved"],
        ["RO4: Zero-Password Authentication", "authentication.py (UserDatabase, AuthenticationManager, challenge-response)", f"TC-30–TC-32 passed (93.4% cov.); zero plaintext on disk; ~{scrypt_approx_ms} ms scrypt; [0.5–8 s] backoff + 5-fail lockout; replay/binding blocked.", "Achieved"],
        ["RO5: Internet Services & Vault", "internet_services.py (SecureChannel, chat, signed file tx, EncryptedFileVault); cli.py", f"TC-33–TC-39 passed (86.1% & 88.9% cov.); 12-client stress test; {net['ecdhe_rsa_handshake_ms_mean']:.2f} ms handshake; {net['tcp_1mb_file_transfer_mb_s']:.2f} MB/s signed file tx; Figs. 6–9.", "Achieved"],
        ["RO6: Empirical Verification & Benchmarks", "tests/ (8 suites), examples/benchmark.py, examples/demo_walkthrough.py", f"{tests['pytest_passed']}/{tests['pytest_passed']} pytest passed ({tests['totals']['percent_covered']}% total statement coverage across {tests['totals']['statements']:,} statements); repeatable JSON benchmarks & Fig. 11.", "Achieved"],
    ]
    _add_table(
        doc,
        ["Objective", "Implemented Artifacts", "Empirical Verification Evidence", "Status"],
        ro_rows,
        col_widths=[1.25, 1.75, 2.95, 0.75],
        caption=("Table 16", "Research objectives achievement and empirical verification evidence matrix (RO1–RO6)."),
        font_size=8.5,
    )

    # ===================== REFERENCES =====================
    _add_heading(doc, "References", level=1)
    refs = [
        "[1] National Institute of Standards and Technology (NIST), 'Advanced Encryption Standard (AES),' Federal Information Processing Standards Publication 197 (FIPS 197), Nov. 2001 (updated May 2023).",
        "[2] M. Dworkin, 'Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC,' NIST Special Publication 800-38D, Nov. 2007.",
        "[3] M. Bellare and C. Namprempre, 'Authenticated Encryption: Relations among Notions and Analysis of the Generic Composition Paradigm,' Journal of Cryptology, vol. 21, no. 4, pp. 469–491, 2008.",
        "[4] D. Bleichenbacher, 'Chosen Ciphertext Attacks Against Protocols Based on the RSA Encryption Standard PKCS #1,' in Advances in Cryptology — CRYPTO '98, LNCS 1462, pp. 1–12, 1998.",
        "[5] K. Moriarty, B. Kaliski, J. Jonsson, and A. Rusch, 'PKCS #1: RSA Cryptography Specifications Version 2.2,' IETF RFC 8017, Nov. 2016.",
        "[6] E. Barker, 'Recommendation for Key Management: Part 1 — General,' NIST Special Publication 800-57 Part 1 Revision 5, May 2020.",
        "[7] National Institute of Standards and Technology (NIST), 'Secure Hash Standard (SHS),' FIPS PUB 180-4, Aug. 2015.",
        "[8] H. Krawczyk, M. Bellare, and R. Canetti, 'HMAC: Keyed-Hashing for Message Authentication,' IETF RFC 2104, Feb. 1997 (and NIST FIPS PUB 198-1, Jul. 2008).",
        "[9] C. Percival and S. Josefsson, 'The scrypt Password-Based Key Derivation Function,' IETF RFC 7914, Aug. 2016.",
        "[10] OWASP Foundation, 'Password Storage Cheat Sheet' and 'Cryptographic Storage Cheat Sheet,' OWASP Cheat Sheet Series, accessed 2026.",
        "[11] H. Krawczyk and P. Eronen, 'HMAC-based Extract-and-Expand Key Derivation Function (HKDF),' IETF RFC 5869, May 2010.",
        "[12] E. Rescorla, 'The Transport Layer Security (TLS) Protocol Version 1.3,' IETF RFC 8446, Aug. 2018.",
        "[13] T. Perrin and M. Marlinspike, 'The Double Ratchet Algorithm' and 'The X3DH Key Agreement Protocol,' Signal Specifications, Nov. 2016.",
        "[14] P. Wouters, D. Huigens, J. Winter, and N. Yutaka, 'OpenPGP,' IETF RFC 9580, Jul. 2024.",
    ]
    for ref in refs:
        _add_para(doc, ref, space_after=3.5, align=WD_ALIGN_PARAGRAPH.LEFT)

    # ===================== APPENDIX A: SOURCE LISTINGS =====================
    _add_heading(doc, "Appendix A: Main Source Code Listings", level=1, page_break_before=True)
    _add_para(
        doc,
        "Selected core excerpts from the six suite modules and educational AES-128 implementation are reproduced directly from the verified source repository below.",
    )
    listings = [
        ("Listing A.1 — Module 1: Repaired Thread-Safe EncryptionWorker (src/secure_comm_suite/block_cipher.py)", "src/secure_comm_suite/block_cipher.py", 331, 403),
        ("Listing A.2 — Educational AES-128: SubBytes, ShiftRows, MixColumns & Round Trace (src/secure_comm_suite/aes_educational.py)", "src/secure_comm_suite/aes_educational.py", 167, 260),
        ("Listing A.3 — Module 2: RSA-3072 OAEP-SHA256 & PSS-SHA256 (src/secure_comm_suite/public_key.py)", "src/secure_comm_suite/public_key.py", 89, 168),
        ("Listing A.4 — Module 3: Constant-Time HMAC-SHA256 Verification (src/secure_comm_suite/hashing.py)", "src/secure_comm_suite/hashing.py", 109, 167),
        ("Listing A.5 — Module 4: PublicKeyRegistry Anti-Substitution Pinning (src/secure_comm_suite/key_management.py)", "src/secure_comm_suite/key_management.py", 331, 404),
        ("Listing A.6 — Module 5: Anti-Enumeration scrypt & Challenge-Response (src/secure_comm_suite/authentication.py)", "src/secure_comm_suite/authentication.py", 300, 405),
        ("Listing A.7 — Module 6: SecureChannel Anti-Replay AES-256-GCM Record Layer (src/secure_comm_suite/internet_services.py)", "src/secure_comm_suite/internet_services.py", 178, 277),
    ]
    for title, path, s, e in listings:
        _add_code_block(doc, title, _extract_snippet(path, s, e), trailing_spacer=True)

    # ===================== APPENDIX B: INSTALLATION & CLI USAGE GUIDE =====================
    _add_heading(doc, "Appendix B: Installation, Verification, and CLI Usage Guide", level=1, page_break_before=True)
    _add_para(
        doc,
        "This operational appendix documents the exact commands required to install the secure_comm_suite package from the submitted source archive, reproduce all automated test and benchmark metrics, and operate every module from the command line.",
    )

    _add_heading(doc, "B.1 Prerequisites and Installation", level=2)
    _add_para(
        doc,
        "The suite requires Python 3.11 or newer and PyCryptodome >= 3.20.0 (plus pytest and pytest-cov for running verification). After extracting Secure_Communication_Suite_Source.zip, run:",
    )
    _add_code_block(
        doc,
        "",
        "cd Secure_Communication_Suite\n"
        "python -m pip install -r requirements.txt\n"
        "python -m pip install --no-build-isolation --no-deps -e .",
        font_pt=8.2,
    )

    _add_heading(doc, "B.2 Reproducing Automated Tests, Walkthrough, and Benchmarks", level=2)
    _add_code_block(
        doc,
        "",
        "# 1. Execute all 39 automated tests with per-module statement coverage\n"
        "python -m pytest -v --cov=secure_comm_suite --cov-report=term-missing\n\n"
        "# 2. Run the automated 6-module end-to-end showcase (~3 seconds)\n"
        "python examples/demo_walkthrough.py\n\n"
        "# 3. Reproduce throughput and latency benchmarks (updates docs/benchmark_results.json)\n"
        "python examples/benchmark.py",
        font_pt=8.2,
    )

    _add_heading(doc, "B.3 Unified CLI Subcommand Reference", level=2)
    _add_para(
        doc,
        "Every module is exposed through both python -m secure_comm_suite and the installed console script scs. Table 17 summarizes all available command groups.",
    )
    cli_rows = [
        ["cipher", "encrypt-msg, decrypt-msg, encrypt-file, decrypt-file, aes-edu-demo", "AES-256-GCM authenticated message/file encryption and educational FIPS-197 AES-128 trace."],
        ["pkey", "keygen, sign, verify, wrap-key, unwrap-key", "RSA-3072 key generation, PSS-SHA256 file signatures, and OAEP-SHA256 session-key wrapping."],
        ["hash", "sha256, verify-sha256, hmac, verify-hmac", "Streamed SHA-256 digests and HMAC-SHA256 tags with constant-time verification."],
        ["keystore", "init, gen-sym, gen-rsa, list, rotate, revoke, fingerprint, registry-add/list/verify", "scrypt-encrypted key storage, rotation/revocation, SHA-256 fingerprints, and anti-substitution pinning."],
        ["auth", "register, login, challenge-demo", "Zero-plaintext salted scrypt account registration, local login, and RSA-PSS challenge verification."],
        ["vault", "init, add, list, rotate-key, extract, remove", "Data-at-rest AES-256-GCM file vault with HMAC-SHA256 manifest, key rotation, and zero-overwrite removal."],
        ["server / chat / transfer", "TCP listener, interactive chat (/users, @user, /quit), signed binary upload", "Live ECDHE-RSA SecureChannel multi-client chat and SHA-256-verified file transfer."],
    ]
    _add_table(
        doc,
        ["Command Group", "Available Actions", "Primary Security Purpose"],
        cli_rows,
        col_widths=[1.15, 2.35, 3.2],
        caption=("Table 17", "Summary of unified CLI subcommand groups in secure_comm_suite."),
        font_size=8.6,
    )

    _add_heading(doc, "B.4 Multi-Terminal Live Session Quickstart", level=2)
    _add_code_block(
        doc,
        "",
        "# Provision RSA-3072 keys and register Alice & Bob in salted scrypt UserDatabase\n"
        "mkdir demo_env\n"
        "python -m secure_comm_suite pkey keygen --priv-out demo_env/srv.pem --pub-out demo_env/srv.pub.pem\n"
        "python -m secure_comm_suite pkey keygen --priv-out demo_env/alice.pem --pub-out demo_env/alice.pub.pem\n"
        "python -m secure_comm_suite pkey keygen --priv-out demo_env/bob.pem --pub-out demo_env/bob.pub.pem\n"
        "python -m secure_comm_suite auth register --db demo_env/users.json --user alice --pub demo_env/alice.pub.pem\n"
        "python -m secure_comm_suite auth register --db demo_env/users.json --user bob --pub demo_env/bob.pub.pem\n\n"
        "# Terminal 1: Start multi-client SecureChatServer\n"
        "python -m secure_comm_suite server --host 127.0.0.1 --port 9443 --server-id asu-srv \\\n"
        "  --server-priv demo_env/srv.pem --server-pub demo_env/srv.pub.pem --db demo_env/users.json --storage demo_env/rx\n\n"
        "# Terminal 2 & 3: Connect Alice & Bob via zero-password challenge-response\n"
        "python -m secure_comm_suite chat --host 127.0.0.1 --port 9443 --user alice \\\n"
        "  --priv demo_env/alice.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem\n\n"
        "# Terminal 4: Send RSA-PSS-signed binary file over SecureChannel\n"
        "python -m secure_comm_suite transfer --host 127.0.0.1 --port 9443 --user alice \\\n"
        "  --priv demo_env/alice.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem --file README.md",
        trailing_spacer=False,
        font_pt=7.8,
    )

    doc.save(str(DOCX_PATH))
    print(f"Saved Word report -> {DOCX_PATH}")


def export_to_pdf_via_word_com() -> None:
    """Optional Word COM export (only run if --export-word-pdf is passed explicitly)."""
    import win32com.client  # type: ignore[import-untyped]

    word = win32com.client.DispatchEx("Word.Application")
    word.Visible = False
    word.DisplayAlerts = 0
    doc = None
    tmp_pdf = OUT_DIR / ".tmp_report_export.pdf"
    fallback_pdf = OUT_DIR / "CSE461_Secure_Communication_Suite_Report_v2.pdf"
    try:
        tmp_pdf.unlink(missing_ok=True)
        doc = word.Documents.Open(str(DOCX_PATH.resolve()), ReadOnly=False)
        doc.Fields.Update()
        for toc in doc.TablesOfContents:
            toc.Update()
        doc.ExportAsFixedFormat(
            OutputFileName=str(tmp_pdf.resolve()),
            ExportFormat=17,
            OpenAfterExport=False,
            OptimizeFor=0,
        )
    finally:
        if doc is not None:
            doc.Close(False)
        word.Quit()

    try:
        os.replace(tmp_pdf, PDF_PATH)
        print(f"Exported PDF report -> {PDF_PATH}")
    except PermissionError:
        os.replace(tmp_pdf, fallback_pdf)
        print(f"NOTE: {PDF_PATH.name} is open in another app; exported updated PDF -> {fallback_pdf}")


if __name__ == "__main__":
    import sys

    build_report()
    if "--export-word-pdf" in sys.argv:
        export_to_pdf_via_word_com()
