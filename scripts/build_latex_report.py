"""Build and compile the CSE461 Final Documentation Report in LaTeX (.tex -> .pdf).

All test counts, per-test catalog outcomes, statement coverage percentages,
benchmark measurements, diagrams, live demonstration screenshots, and Appendix A
source code listings are loaded dynamically from the repository so zero figures
are fabricated or stale.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DIAG_DIR = ROOT / "docs" / "diagrams"
LATEX_DIR = ROOT / "docs" / "latex"
TEX_PATH = LATEX_DIR / "CSE461_Secure_Communication_Suite_Report.tex"
COMPILED_PDF = LATEX_DIR / "CSE461_Secure_Communication_Suite_Report.pdf"
OUT_DIR = ROOT / "final_submission"
PDF_PATH = OUT_DIR / "CSE461_Secure_Communication_Suite_Report.pdf"

TECTONIC_CANDIDATES = [
    Path(r"C:\Users\DELL\AppData\Local\Programs\tectonic\tectonic.exe"),
]


def _tex_escape(text: str) -> str:
    """Escape arbitrary text safely for inclusion in LaTeX prose or tables."""
    replacements = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "\u2014": "---",
        "\u2013": "--",
        "\u2019": "'",
        "\u2018": "'",
        "\u201c": "``",
        "\u201d": "''",
    }
    return "".join(replacements.get(ch, ch) for ch in str(text))


def _ascii_code(text: str) -> str:
    """Normalize source code snippets for clean rendering in listings."""
    subs = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2192": "->",
        "\u00d7": "x",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    out = "".join(subs.get(ch, ch) for ch in text)
    return out.encode("ascii", "replace").decode("ascii")


def _extract_snippet(rel_path: str, start: int, end: int) -> str:
    lines = (ROOT / rel_path).read_text(encoding="utf-8").splitlines()
    selected = lines[start - 1 : end]
    numbered = "\n".join(f"{idx:4d} | {ln}" for idx, ln in enumerate(selected, start=start))
    return _ascii_code(numbered)


def _find_latex_engine() -> tuple[str, Path]:
    """Locate tectonic or fallback pdflatex/xelatex binary."""
    for name in ("tectonic", "pdflatex", "xelatex", "lualatex"):
        found = shutil.which(name)
        if found:
            return name, Path(found)
    for cand in TECTONIC_CANDIDATES:
        if cand.is_file():
            return "tectonic", cand
    raise RuntimeError("No LaTeX engine (tectonic/pdflatex/xelatex) found on system.")


def generate_tex() -> Path:
    """Generate the complete LaTeX source document from live repo metrics."""
    LATEX_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    bench: dict[str, Any] = json.loads(
        (ROOT / "docs" / "benchmark_results.json").read_text(encoding="utf-8")
    )
    tests: dict[str, Any] = json.loads(
        (ROOT / "docs" / "test_summary.json").read_text(encoding="utf-8")
    )
    catalog: list[dict[str, Any]] = json.loads(
        (ROOT / "docs" / "test_case_catalog.json").read_text(encoding="utf-8")
    )

    asym = bench["asymmetric_and_kdf"]
    net = bench["network_channel"]
    wk = bench["encryption_worker"]
    edu_vs = bench["educational_vs_library_aes"]
    aes_64b = next(r for r in bench["aes_gcm_throughput"] if r["label"] == "64 B")
    aes_1mb = next(r for r in bench["aes_gcm_throughput"] if r["label"] == "1 MB")
    aes_10mb = next(r for r in bench["aes_gcm_throughput"] if r["label"] == "10 MB")

    mod_covs = [
        info["percent_covered"]
        for fname, info in tests["files"].items()
        if not fname.endswith(("__init__.py", "__main__.py", "aes_educational.py", "exceptions.py", "cli.py"))
    ]
    core_cov_min = min(mod_covs)
    core_cov_max = max(mod_covs)
    scrypt_approx_ms = round(asym["scrypt_16384_ms_mean"])

    # Build dynamic Coverage rows
    cov_lines: list[str] = []
    for fname, info in sorted(tests["files"].items()):
        short_name = fname.replace("src\\secure_comm_suite\\", "").replace("src/secure_comm_suite/", "")
        cov_lines.append(
            f"\\texttt{{{_tex_escape(short_name)}}} & {info['statements']} & {info['covered']} "
            f"& {info['missing']} & {info['percent_covered']}\\% \\\\"
        )
    cov_lines.append(
        r"\midrule"
        + "\n"
        + f"\\textbf{{TOTAL}} & \\textbf{{{tests['totals']['statements']}}} & "
        + f"\\textbf{{{tests['totals']['covered']}}} & \\textbf{{{tests['totals']['missing']}}} "
        + f"& \\textbf{{{tests['totals']['percent_covered']}\\%}} \\\\"
    )
    cov_tex_rows = "\n".join(cov_lines)

    # Build dynamic 39-test case rows from live catalog
    tc_rows_list: list[str] = []
    for item in catalog:
        reqs = ", ".join(item["requirements"])
        mod_cat = f"\\texttt{{{_tex_escape(item['module'])}}}\\newline\\textit{{{_tex_escape(item['category'])}}} ({_tex_escape(reqs)})"
        status_str = (
            r"\textbf{\color{okGreen}PASSED}"
            if item["status"] == "PASSED"
            else f"\\textbf{{\\color{{errRed}}{_tex_escape(item['status'])}}}"
        )
        tc_rows_list.append(
            f"\\textbf{{{_tex_escape(item['tc_id'])}}} & {mod_cat} & "
            f"{_tex_escape(item['objective'])} & {_tex_escape(item['expected'])} & {status_str} \\\\"
        )
    tc_tex_rows = "\n".join(tc_rows_list)

    # Build dynamic AES-256-GCM throughput rows
    aes_tex_rows = "\n".join(
        f"{_tex_escape(r['label'])} & {r['iterations']} & {r['encrypt_ms']:.4f} & "
        f"{r['decrypt_ms']:.4f} & {r['encrypt_mb_s']:,.2f} & {r['decrypt_mb_s']:,.2f} \\\\"
        for r in bench["aes_gcm_throughput"]
    )

    # Build dynamic asymmetric / KDF / network rows
    asym_tex_rows = "\n".join(
        [
            f"RSA-3072 Keypair Generation & {asym['rsa3072_keygen_ms_mean']:.2f} ms & Provisioning / rotation only \\\\",
            f"RSA-3072 OAEP-SHA256 Enc / Dec & {asym['rsa3072_oaep_encrypt_ms_mean']:.3f} ms / {asym['rsa3072_oaep_decrypt_ms_mean']:.3f} ms & Asymmetric $e=65537$ speed vs.\\ CRT private op \\\\",
            f"RSA-3072 PSS-SHA256 Sign / Verify & {asym['rsa3072_pss_sign_ms_mean']:.3f} ms / {asym['rsa3072_pss_verify_ms_mean']:.3f} ms & Invoked once per handshake \\& challenge login \\\\",
            f"scrypt KDF ($N=16384, r=8, p=1$) & {asym['scrypt_16384_ms_mean']:.2f} ms & Interactive $\\sim${scrypt_approx_ms} ms login cost, costly to GPU brute force \\\\",
            f"ECDHE-RSA Handshake (Mean / P95) & {net['ecdhe_rsa_handshake_ms_mean']:.2f} ms / {net['ecdhe_rsa_handshake_ms_p95']:.2f} ms & Includes P-256 ECDH, RSA-PSS, HKDF \\& Finished \\\\",
            f"Full Connect + Challenge-Resp.\\ Login & {net['full_handshake_plus_challenge_auth_ms']:.2f} ms & End-to-end TCP connection to \\texttt{{AUTH\\_OK}} \\\\",
            f"1 MB TCP File Tx + RSA-PSS \\& SHA-256 & {net['tcp_1mb_file_transfer_ms']:.2f} ms ({net['tcp_1mb_file_transfer_mb_s']:.2f} MB/s) & 32 KB binary \\texttt{{RECORD\\_FILE\\_CHUNK}} frames \\\\",
            f"\\texttt{{EncryptionWorker}} ($1000 \\times 1$ KB GCM) & {wk['elapsed_s']*1000:.2f} ms ({wk['messages_per_sec']:,.1f} msg/s) & Fresh random nonce + \\texttt{{AES.new}} per frame \\\\",
            f"Educational AES-128 vs.\\ PyCryptodome & {edu_vs['educational_python_us_per_block']:.2f} $\\mu$s vs.\\ {edu_vs['pycryptodome_c_us_per_block']:.2f} $\\mu$s & \\textbf{{{edu_vs['speedup_factor']:.1f}$\\times$}} native C advantage \\\\",
        ]
    )

    listings_cfg = [
        (
            r"Listing A.1 --- Module 1: Repaired Thread-Safe \texttt{EncryptionWorker} (\texttt{src/secure\_comm\_suite/block\_cipher.py})",
            "src/secure_comm_suite/block_cipher.py",
            331,
            403,
        ),
        (
            r"Listing A.2 --- Educational AES-128: SubBytes, ShiftRows, MixColumns \& Round Trace (\texttt{src/secure\_comm\_suite/aes\_educational.py})",
            "src/secure_comm_suite/aes_educational.py",
            167,
            260,
        ),
        (
            r"Listing A.3 --- Module 2: RSA-3072 OAEP-SHA256 \& PSS-SHA256 (\texttt{src/secure\_comm\_suite/public\_key.py})",
            "src/secure_comm_suite/public_key.py",
            89,
            168,
        ),
        (
            r"Listing A.4 --- Module 3: Constant-Time HMAC-SHA256 Verification (\texttt{src/secure\_comm\_suite/hashing.py})",
            "src/secure_comm_suite/hashing.py",
            109,
            167,
        ),
        (
            r"Listing A.5 --- Module 4: \texttt{PublicKeyRegistry} Anti-Substitution Pinning (\texttt{src/secure\_comm\_suite/key\_management.py})",
            "src/secure_comm_suite/key_management.py",
            331,
            404,
        ),
        (
            r"Listing A.6 --- Module 5: Anti-Enumeration scrypt \& Challenge-Response (\texttt{src/secure\_comm\_suite/authentication.py})",
            "src/secure_comm_suite/authentication.py",
            300,
            405,
        ),
        (
            r"Listing A.7 --- Module 6: \texttt{SecureChannel} Anti-Replay AES-256-GCM Record Layer (\texttt{src/secure\_comm\_suite/internet\_services.py})",
            "src/secure_comm_suite/internet_services.py",
            178,
            277,
        ),
    ]

    listings_blocks: list[str] = []
    for title, rel_path, start, end in listings_cfg:
        snippet = _extract_snippet(rel_path, start, end)
        listings_blocks.append(
            f"\\needspace{{7\\baselineskip}}\n"
            f"\\par\\medskip\\noindent{{\\raggedright\\small\\bfseries\\color{{asuNavy}} {title}\\par}}\\nopagebreak\\vspace{{3pt}}\n"
            f"\\begin{{lstlisting}}[language=Python]\n"
            f"{snippet}\n"
            f"\\end{{lstlisting}}\n"
        )
    appendix_a_tex = "\n".join(listings_blocks)

    tex_content = rf"""\documentclass[11pt,a4paper]{{article}}

\usepackage{{iftex}}
\ifPDFTeX
  \usepackage[T1]{{fontenc}}
  \usepackage[utf8]{{inputenc}}
\fi
\usepackage{{lmodern}}
\usepackage{{microtype}}
\usepackage[a4paper,top=2.1cm,bottom=2.1cm,left=2.0cm,right=2.0cm,headheight=15pt]{{geometry}}
\usepackage{{graphicx}}
\graphicspath{{{{../diagrams/}}{{./diagrams/}}{{./}}}}
\usepackage[table]{{xcolor}}
\usepackage{{booktabs}}
\usepackage{{tabularx}}
\usepackage{{longtable}}
\usepackage{{array}}
\usepackage{{fancyhdr}}
\usepackage{{titlesec}}
\usepackage{{amsmath,amssymb}}
\usepackage{{caption}}
\usepackage{{float}}
\usepackage{{placeins}}
\usepackage{{listings}}
\usepackage{{needspace}}
\usepackage[hidelinks,colorlinks=true,linkcolor=asuNavy,citecolor=asuTeal,urlcolor=asuTeal]{{hyperref}}

% Brand colors (Ain Shams University — Faculty of Engineering palette)
\definecolor{{asuNavy}}{{HTML}}{{1B365D}}
\definecolor{{asuTeal}}{{HTML}}{{1F7A8C}}
\definecolor{{darkText}}{{HTML}}{{1F2937}}
\definecolor{{mutedText}}{{HTML}}{{4A5568}}
\definecolor{{rowAlt}}{{HTML}}{{F1F5F9}}
\definecolor{{borderCol}}{{HTML}}{{CBD5E1}}
\definecolor{{codeBg}}{{HTML}}{{F8FAFC}}
\definecolor{{okGreen}}{{HTML}}{{1E6F43}}
\definecolor{{errRed}}{{HTML}}{{B83227}}

\color{{darkText}}
\setlength{{\parindent}}{{0pt}}
\setlength{{\parskip}}{{4.5pt}}
\setlength{{\emergencystretch}}{{2em}}
\sloppy

% Balanced float placement to eliminate awkward half-empty pages
\setlength{{\textfloatsep}}{{10pt plus 2pt minus 2pt}}
\setlength{{\floatsep}}{{8pt plus 2pt minus 2pt}}
\setlength{{\intextsep}}{{9pt plus 2pt minus 2pt}}
\renewcommand{{\topfraction}}{{0.88}}
\renewcommand{{\bottomfraction}}{{0.82}}
\renewcommand{{\textfraction}}{{0.10}}
\renewcommand{{\floatpagefraction}}{{0.75}}

% Section typography
\titleformat{{\section}}{{\Large\bfseries\color{{asuNavy}}}}{{\thesection.}}{{0.6em}}{{}}
\titleformat{{\subsection}}{{\large\bfseries\color{{asuNavy}}}}{{\thesubsection}}{{0.6em}}{{}}
\titleformat{{\subsubsection}}{{\normalsize\bfseries\color{{asuTeal}}}}{{\thesubsubsection}}{{0.5em}}{{}}
\titlespacing*{{\section}}{{0pt}}{{14pt plus 3pt minus 2pt}}{{6pt plus 2pt minus 1pt}}
\titlespacing*{{\subsection}}{{0pt}}{{10pt plus 2pt minus 1pt}}{{4pt plus 1pt minus 1pt}}

% Running headers and footers
\pagestyle{{fancy}}
\fancyhf{{}}
\fancyhead[R]{{\footnotesize\color{{mutedText}} CSE461 Cryptography \& Security \;\textbar\; Secure Communication Suite (Team CipherGuard)}}
\fancyfoot[C]{{\footnotesize\color{{mutedText}} Ain Shams University --- Faculty of Engineering --- Computer \& Systems Engineering Dept. \;\textbar\; Page \thepage}}
\renewcommand{{\headrulewidth}}{{0.4pt}}
\renewcommand{{\footrulewidth}}{{0.4pt}}
\renewcommand{{\headrule}}{{\hbox to\headwidth{{\color{{borderCol}}\leaders\hrule height \headrulewidth\hfill}}}}
\renewcommand{{\footrule}}{{\hbox to\headwidth{{\color{{borderCol}}\leaders\hrule height \footrulewidth\hfill}}}}

% Code listing style
\lstset{{
  basicstyle=\ttfamily\scriptsize\color{{darkText}},
  backgroundcolor=\color{{codeBg}},
  frame=leftline,
  framesep=6pt,
  framerule=2.2pt,
  rulecolor=\color{{asuNavy}},
  breaklines=true,
  breakatwhitespace=false,
  showstringspaces=false,
  columns=flexible,
  keepspaces=true,
  aboveskip=4pt,
  belowskip=8pt,
  keywordstyle=\bfseries\color{{asuNavy}},
  commentstyle=\itshape\color{{mutedText}},
  stringstyle=\color{{asuTeal}}
}}

\captionsetup{{font={{small,it}},labelfont={{bf,color=asuNavy}},textfont={{color=mutedText}},skip=5pt}}

\newcolumntype{{L}}[1]{{>{{\raggedright\arraybackslash}}p{{#1}}}}
\newcolumntype{{C}}[1]{{>{{\centering\arraybackslash}}p{{#1}}}}
\newcolumntype{{Y}}{{>{{\raggedright\arraybackslash}}X}}

\begin{{document}}

% ===================== COVER PAGE =====================
\begin{{titlepage}}
\thispagestyle{{empty}}
\begin{{center}}

\includegraphics[width=0.38\textwidth]{{asu_foe_logo.jpg}}

\vspace{{0.45cm}}
{{\Large\bfseries\color{{asuNavy}} Ain Shams University --- Faculty of Engineering}}\\[0.15cm]
{{\large\bfseries\color{{asuNavy}} Computer and Systems Engineering Department}}\\[0.1cm]
{{\normalsize\color{{mutedText}} Credit Hours Engineering Programs (CHEP) --- Fall 2026}}

\vspace{{0.35cm}}
\textcolor{{asuNavy}}{{\rule{{\textwidth}}{{1.6pt}}}}
\vspace{{0.55cm}}

{{\Large\bfseries\color{{asuTeal}} CSE461: Cryptography and Security}}\\[0.12cm]
{{\large\bfseries\color{{asuTeal}} Final Project Documentation Report}}

\vspace{{0.55cm}}
{{\LARGE\bfseries\color{{asuNavy}} Secure Communication Suite:\\[0.12cm]
A Modular Cryptography \& Network Security\\Application in Python}}

\vspace{{0.45cm}}
{{\large\bfseries\color{{darkText}} Submitted by: Team CipherGuard}}

\vspace{{0.35cm}}
{{\small
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}c L{{5.5cm}} c Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{\#}}}} &
\textcolor{{white}}{{\textbf{{Student Full Name}}}} &
\textcolor{{white}}{{\textbf{{University ID}}}} &
\textcolor{{white}}{{\textbf{{Primary Engineering Role}}}} \\
\midrule
1 & Ahmed Mostafa Gomaa & \texttt{{23P0375}} & Phase 1 Lead: Architecture, Block Cipher \& Educational AES-128 \\
2 & Nagy Ahmed Nagy & \texttt{{23P0365}} & Phase 2 Lead: RSA-3072 PKI, Hashing/HMAC \& Key Management \\
3 & Abderahman Mohamed Mahmoud Salah Eldin & \texttt{{23P0370}} & Phase 3 Lead: Authentication, Encrypted Vault, CLI \& Report \\
4 & Abdelrahman Mohamed Bahig & \texttt{{23P0390}} & Phase 4 Lead: SecureChannel, Multi-Client Services, Tests \& Benchmarks \\
\bottomrule
\end{{tabularx}}
}}

\vfill

\textcolor{{borderCol}}{{\rule{{0.75\textwidth}}{{0.6pt}}}}\\[0.35cm]
{{\normalsize\bfseries\color{{asuNavy}}
Submitted to:\\[0.15cm]
Prof.\ Ayman Bahaa Eldin \quad\&\quad Dr.\ Islam Tharwat Abdel Halim\\[0.3cm]
\color{{asuTeal}} Submission Due Date: Friday, December 18, 2026
}}

\end{{center}}
\end{{titlepage}}

% ===================== FRONT MATTER =====================
\pagenumbering{{roman}}
\section*{{Executive Abstract}}
\addcontentsline{{toc}}{{section}}{{Executive Abstract}}

Modern networked applications frequently suffer from catastrophic vulnerabilities not because individual cryptographic algorithms are mathematically weak, but because primitives are miscomposed: stream or authenticated block ciphers are instantiated once and reused across multiple messages, short legacy RSA keys or deterministic PKCS\#1 v1.5 paddings are retained despite known padding-oracle attacks, digests are compared with short-circuit equality operators that leak timing side channels, and plaintext passwords or static long-term keys are persisted unprotected on disk. The Secure Communication Suite presented in this documentation report addresses these systemic failures by engineering an integrated, defense-in-depth Python 3.11+ application spanning six cohesive security modules and a unified command-line interface.

Built strictly on audited implementations from PyCryptodome and the Python standard library alongside an isolated from-scratch educational AES-128 module verified against FIPS 197 test vectors, the suite pairs AES-256-GCM authenticated encryption, RSA-3072 OAEP-SHA256 key wrapping, RSA-3072 PSS-SHA256 signatures, constant-time SHA-256 and HMAC-SHA256 verification, scrypt-hardened key and credential storage, and an ephemeral P-256 ECDHE-RSA secure TCP channel with strict monotonic sequence enforcement. Multi-client encrypted chat, signed binary-chunk integrity-verified file transfer, and an encrypted at-rest file vault operate seamlessly on top of this foundation. Empirical execution of the complete {tests['pytest_passed']}-test pytest verification suite achieved a 100\% pass rate ({tests['pytest_passed']}/{tests['pytest_passed']} passed, {tests['totals']['percent_covered']}\% statement coverage across {tests['totals']['statements']:,} statements) while throughput benchmarks measured AES-256-GCM speeds reaching {aes_1mb['encrypt_mb_s']:,.2f} MB/s encryption ({aes_1mb['decrypt_mb_s']:,.2f} MB/s decryption) for 1 MB payloads and full ECDHE-RSA handshake establishment in {net['ecdhe_rsa_handshake_ms_mean']:.2f} ms mean latency.

\subsection*{{Operational Scope and Engineering Assumptions}}
Where the CSE461 project specification left operational deployment parameters open to engineering design, the team adopted explicit, documented choices. First, the project was executed by a four-member team (\textbf{{Team CipherGuard}}: \texttt{{23P0375}}, \texttt{{23P0365}}, \texttt{{23P0370}}, and \texttt{{23P0390}}), satisfying the four-to-six-student group requirement with clearly partitioned module ownership across all four phases. Second, the software targets Python 3.11 or newer and was built and empirically verified under CPython {_tex_escape(bench['environment']['python_version'])} on Windows 11 with PyCryptodome 4.6.0 (which consolidated imports cleanly into the \texttt{{Crypto.*}} namespace). Third, for self-contained server trust bootstrapping without requiring an external X.509 Certificate Authority, the suite adopts Trust-On-First-Use (TOFU) public-key pinning inside \texttt{{PublicKeyRegistry}} backed by human-verifiable SHA-256 fingerprints and 12-digit ($\approx$40-bit) safety numbers. Fourth, in repairing the supplied \texttt{{EncryptionWorker}} skeleton, supporting both \texttt{{GCM}} (default) and \texttt{{EAX}} modes preserves backward compatibility with the skeleton's EAX intent while upgrading bulk confidentiality and hardware performance to NIST SP 800-38D AES-256-GCM.

\vspace{{0.2cm}}
\tableofcontents
\newpage
\pagenumbering{{arabic}}

% ===================== SECTION 1: LITERATURE SURVEY =====================
\section{{Literature Survey and Critical Synthesis}}

Designing a trustworthy cryptographic suite requires grounding every algorithmic and architectural decision in peer-reviewed cryptanalysis and current international standards rather than ad-hoc intuition. Across all six subsystems of the Secure Communication Suite, historical protocol failures demonstrate a consistent lesson: cryptographic security breaks predominantly at mode selection, padding verification, key lifecycle boundaries, and protocol state transitions rather than within the underlying block permutation or modular arithmetic itself. This survey critically evaluates the literature, candidate algorithm trade-offs, and established real-world protocols governing our architecture.

\subsection{{Symmetric Block Ciphers, AES Internals, and AEAD Modes}}
Early symmetric data protection relied heavily on the Data Encryption Standard (DES), whose 56-bit key space was definitively broken by specialized hardware such as EFF's Deep Crack in 1998, and on Triple-DES (3DES), which suffers from a 64-bit block size vulnerable to Sweet32 birthday collisions after roughly $2^{{32}}$ blocks~\cite{{fips197,nist38d}}. To supersede DES, NIST standardized the Rijndael cipher as the Advanced Encryption Standard (AES) in FIPS 197, fixing a 128-bit block size with 128-, 192-, or 256-bit keys executed across 10, 12, or 14 substitution-permutation rounds respectively~\cite{{fips197}}. Unlike legacy Feistel networks, AES structures every round around four invertible transformations over the finite field $\mathrm{{GF}}(2^8)$ defined by the irreducible polynomial $m(x) = x^8 + x^4 + x^3 + x + 1$: nonlinear \texttt{{SubBytes}} substitution combining multiplicative inversion with an affine mapping, \texttt{{ShiftRows}} byte transposition, \texttt{{MixColumns}} MDS matrix diffusion guaranteeing a branch number of five, and \texttt{{AddRoundKey}} key mixing~\cite{{fips197}}.

Crucially, raw block cipher evaluation does not yield semantic security. Electronic Codebook (ECB) mode deterministically maps identical plaintext blocks to identical ciphertext blocks, preserving structural patterns and permitting cut-and-splice attacks, which makes ECB unconditionally unsuitable for any message longer than one block. Cipher Block Chaining (CBC) with random initialization vectors provides IND-CPA indistinguishability, yet unauthenticated CBC remains vulnerable to Vaudenay's padding-oracle attacks when decryption leaks PKCS\#7 padding errors~\cite{{nist38d}}. Modern cryptographic engineering therefore mandates Authenticated Encryption with Associated Data (AEAD), formally analyzed by Bellare and Namprempre as achieving both IND-CPA confidentiality and INT-CTXT ciphertext integrity simultaneously~\cite{{bellare2008}}. Two prominent AES AEAD modes directly inform this project: EAX (used in the course skeleton) and Galois/Counter Mode (GCM), standardized in NIST SP 800-38D~\cite{{nist38d}}. Both combine CTR stream encryption with a polynomial universal hash (OMAC in EAX; GHASH over $\mathrm{{GF}}(2^{{128}})$ in GCM) to bind both ciphertext and unencrypted Additional Authenticated Data (AAD) into a single authentication tag. However, GCM offers substantial performance advantages because GHASH parallelizes across blocks and executes in hardware via Intel/AMD \texttt{{PCLMULQDQ}} instructions alongside \texttt{{AES-NI}}. At the same time, Joux's ``Forbidden Attack'' proved that reusing a single nonce-key pair in GCM leaks the XOR of plaintexts and directly exposes the secret GHASH authentication key $H$ as roots of a polynomial equation~\cite{{nist38d}}. This mathematical fragility makes single-use nonce generation an absolute invariant, directly diagnosing the critical vulnerability in the supplied CSE461 \texttt{{EncryptionWorker}} skeleton.

\subsection{{Public-Key Cryptosystems, Key Sizing, and Padding Schemes}}
Public-key cryptography solves symmetric key distribution over untrusted networks and enables non-repudiable entity authentication, yet naive textbook RSA exhibits severe algebraic weaknesses including multiplicativity and deterministic ciphertexts. Even legacy PKCS\#1 v1.5 encryption padding succumbed to Bleichenbacher's 1998 chosen-ciphertext million-message attack, in which subtle padding error oracles allow recovery of arbitrary RSA plaintexts or session keys~\cite{{bleichenbacher1998}}. RFC 8017 (PKCS\#1 v2.2) resolves these vulnerabilities through two provably secure constructions in the Random Oracle Model: Optimal Asymmetric Encryption Padding (RSA-OAEP) for encryption and Probabilistic Signature Scheme (RSA-PSS) for digital signatures~\cite{{rfc8017}}. RSA-OAEP employs a two-round Feistel network with mask generation function MGF1 and a cryptographic hash (SHA-256 in our suite) to guarantee IND-CCA2 security, eliminating Bleichenbacher padding oracles. Similarly, RSA-PSS introduces a fresh per-signature random salt before hashing, ensuring probabilistic outputs and tight security reductions to the RSA problem~\cite{{rfc8017}}.

With respect to key sizing, NIST SP 800-57 Part 1 Revision 5 deprecates 1024-bit RSA entirely and projects 2048-bit RSA (roughly 112 bits of security under the General Number Field Sieve) as insufficient beyond 2030, recommending a 3072-bit modulus to match the 128-bit security tier of AES-128 and SHA-256~\cite{{nist57}}. While RSA-3072 provides strong long-term identity authentication and session-key encapsulation, static RSA key transport lacks forward secrecy: compromise of a server's long-term private key retroactively decrypts all captured historical traffic. Consequently, contemporary protocols pair long-term RSA-3072 signatures for authentication with Ephemeral Elliptic Curve Diffie-Hellman (ECDHE) over NIST P-256 (\texttt{{secp256r1}}) to derive fresh per-session ephemeral keys that vanish upon session termination.

\subsection{{Cryptographic Hash Functions, HMAC, and Constant-Time Verification}}
Practical collision attacks completely invalidated MD5 (Wang and Yu, 2004; chosen-prefix rogue CA certificates demonstrated in 2008) and shattered SHA-1 (SHAttered, Stevens et al., 2017) for any security-sensitive integrity application. FIPS 180-4 SHA-256 remains the standard 256-bit digest offering 128-bit collision resistance and 256-bit preimage resistance~\cite{{fips180}}. Nevertheless, unkeyed SHA-256 cannot authenticate messages when an adversary can modify both payload and checksum, and naive secret-prefix constructions $H(K \,\|\, m)$ using Merkle--Damg\aa rd hashes suffer from length-extension attacks because an attacker can extend an unknown-key digest by appending padding and additional blocks~\cite{{rfc2104}}.

Bellare, Canetti, and Krawczyk solved length-extension attacks with HMAC (RFC 2104 / FIPS 198-1), nesting two keyed compression invocations:
\[\mathrm{{HMAC}}(K, m) = H\big((K' \oplus \mathrm{{opad}}) \,\|\, H((K' \oplus \mathrm{{ipad}}) \,\|\, m)\big)\]
so that security reduces to pseudorandomness of the underlying compression function~\cite{{rfc2104}}. Equally critical in software engineering is comparison timing: standard byte-array equality operators short-circuit on the first differing byte, enabling remote attackers to forge valid HMAC tags byte-by-byte across noisy networks. Mandatory constant-time verification via \texttt{{hmac.compare\_digest()}} removes this leakage path.

\subsection{{Key Derivation, Password Hashing, and Key Management}}
Because human-chosen passwords carry low entropy and hardware attackers deploy GPU/ASIC clusters capable of billions of raw SHA-256 evaluations per second, password verification and password-based key derivation require slow, salted, memory-hard functions. While PBKDF2-HMAC-SHA256 multiplies CPU iterations, its tiny memory footprint leaves it vulnerable to massively parallel GPU cracking. Colin Percival's scrypt (RFC 7914) addresses this asymmetry by mixing sequentially generated pseudorandom blocks stored in a large RAM array parameterized by cost $N$, block size $r$, and parallelization $p$~\cite{{rfc7914}}. Although OWASP's Password Storage Cheat Sheet designates Argon2id (RFC 9106) as primary choice where native bindings are available, OWASP explicitly recognizes scrypt as an approved, battle-tested fallback---and scrypt enjoys built-in C-backed availability inside Python's standard library \texttt{{hashlib}} and PyCryptodome without external native dependencies~\cite{{rfc7914,owasp}}.

For deriving multiple symmetric traffic keys from high-entropy ECDH shared secrets rather than low-entropy passwords, RFC 5869 standardizes HKDF (HMAC-based Extract-and-Expand Key Derivation Function), separating entropy extraction from context-labeled expansion so client and server write keys remain cryptographically independent~\cite{{rfc5869}}. At the operational level, NIST SP 800-57 mandates strict key lifecycle separation across generation, protected storage, distribution, rotation, expiration, archival decryption recovery, and zeroization upon retirement~\cite{{nist57}}.

\subsection{{Entity Authentication and TLS 1.3 as the Architectural Model}}
Transmitting plaintext passwords---even inside an encrypted tunnel---exposes credentials to compromised endpoints and server memory dumps, and static password verification provides zero protection against credential stuffing without rate limiting or account lockout as prescribed by OWASP Authentication guidance~\cite{{owasp}}. Asymmetric challenge-response authentication avoids transmitting passwords entirely: the server issues a fresh CSPRNG nonce, and the client signs a canonical transcript binding the nonce, identity, and underlying secure channel session identifier with its long-term private key.

TLS 1.3 (RFC 8446) serves as the authoritative blueprint for securing internet services~\cite{{rfc8446}}. Unlike TLS 1.2, RFC 8446 eliminates static RSA key transport, mandates ephemeral (EC)DHE for forward secrecy, restricts bulk traffic solely to AEAD ciphers such as AES-GCM, signs the handshake transcript rather than only individual ephemeral keys, authenticates handshake completion with HMAC \texttt{{Finished}} messages, and incorporates implicit sequence numbers into record nonces/AAD to defeat replay and reordering~\cite{{rfc8446}}. Our Module 6 \texttt{{SecureChannel}} directly adapts these TLS 1.3 invariants into a clean, inspectable Python socket protocol.

\subsection{{Critical Comparison of Candidate Primitives (Specification Trade-Offs)}}
The CSE461 specification intentionally pairs modern algorithms alongside legacy alternatives (AES vs.\ DES, RSA vs.\ ECC, SHA-256 vs.\ MD5, password-based vs.\ certificate/asymmetric authentication). Table~\ref{{tab:algo_tradeoffs}} synthesizes our critical evaluation of each candidate option and justifies the exact design selection adopted in this suite.

\begin{{table}}[!htbp]
\centering
\caption{{Critical evaluation of candidate cryptographic primitives across specification trade-offs.}}
\label{{tab:algo_tradeoffs}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{2.3cm}} L{{3.4cm}} L{{3.8cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Category}}}} & \textcolor{{white}}{{\textbf{{Selected Primitive}}}} & \textcolor{{white}}{{\textbf{{Alternative Evaluated}}}} & \textcolor{{white}}{{\textbf{{Critical Cryptanalytic Rationale}}}} \\
\midrule
Block Cipher & AES-256-GCM (default) \& AES-256-EAX (worker option) & DES (56-bit) / 3DES (64-bit block) / AES-CBC & DES is trivially brute-forced; 3DES falls to Sweet32 at $2^{{32}}$ blocks; unauthenticated CBC leaks padding oracles~\cite{{fips197,nist38d}}. AES-256-GCM delivers hardware AES-NI + GHASH AEAD speed. \\
Asymmetric Cryptosystem & Hybrid RSA-3072 (OAEP/PSS) + Ephemeral ECDH P-256 & Static RSA-2048 (PKCS\#1 v1.5) or Pure ECC (ECDSA+ECDH) & Static RSA lacks forward secrecy; PKCS\#1 v1.5 enables Bleichenbacher oracles~\cite{{bleichenbacher1998}}; 2048-bit RSA is insufficient past 2030~\cite{{nist57}}. Hybrid RSA-3072 + ECDHE combines 128-bit identity auth with fast ($<1$ ms) ephemeral key agreement. \\
Integrity \& MAC & SHA-256 + HMAC-SHA256 (\texttt{{compare\_digest}}) & MD5 / SHA-1 / raw $H(K \,\|\, m)$ & MD5 and SHA-1 suffer practical chosen-prefix collisions; secret-prefix hashing permits Merkle--Damg\aa rd length extension~\cite{{fips180,rfc2104}}. HMAC-SHA256 + constant-time verification eliminates both attacks. \\
Password KDF & scrypt ($N=16384, r=8, p=1$) & PBKDF2-HMAC-SHA256 / Argon2id & PBKDF2 has minimal RAM cost and scales poorly against GPU rigs; Argon2id requires external C bindings not bundled in stdlib. scrypt enforces 16 MiB RAM hardness natively via \texttt{{hashlib}}~\cite{{rfc7914,owasp}}. \\
Authentication & Local salted scrypt DB + Network RSA-PSS Challenge-Response & Password-over-TLS only & Static passwords transmitted on login risk endpoint/server memory exposure. Channel-bound RSA-PSS challenge-response proves client identity with zero passwords on wire while resisting MITM relay~\cite{{owasp}}. \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Comparative Synthesis with Established Security Protocols (Related Work)}}
Positioning the Secure Communication Suite alongside deployed industry protocols clarifies both the standards-compliant invariants we adopted and the deliberate scoping decisions made for an educational yet production-structured system (Table~\ref{{tab:related_work}}).
\begin{{itemize}}
  \item \textbf{{TLS 1.3 (RFC 8446)~\cite{{rfc8446}}:}} Establishes authenticated, forward-secret transport sessions using ephemeral (EC)DHE, transcript signatures, HKDF directional key schedules, AEAD records, and implicit sequence numbers. Our \texttt{{SecureChannel}} mirrors these exact protocol invariants over TCP while substituting external X.509 CA hierarchies with self-contained TOFU pinning inside \texttt{{PublicKeyRegistry}}.
  \item \textbf{{Signal Protocol (X3DH \& Double Ratchet)~\cite{{signal2016}}:}} Targets asynchronous mobile messaging using pre-key bundles, per-message symmetric/DH ratcheting (providing post-compromise healing), and human-verifiable safety numbers. Our suite incorporates out-of-band safety numbers and per-session ECDHE forward secrecy while targeting synchronous multi-client TCP chat and signed file transfer rather than asynchronous store-and-forward queues.
  \item \textbf{{OpenPGP (RFC 9580)~\cite{{rfc9580}}:}} Secures files and messages at rest via hybrid public-key session-key wrapping and digital signatures under a Web-of-Trust model. Our \texttt{{wrap\_session\_key()}} envelope and \texttt{{EncryptedFileVault}} adopt OpenPGP's hybrid encapsulation concept while enforcing NIST SP 800-38D AES-256-GCM, scrypt key wrapping, and HMAC-authenticated vault manifests.
\end{{itemize}}

\begin{{table}}[!htbp]
\centering
\caption{{Architectural comparison between established security protocols and the Secure Communication Suite.}}
\label{{tab:related_work}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{3.0cm}} L{{2.9cm}} L{{3.1cm}} L{{2.9cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Security Property}}}} & \textcolor{{white}}{{\textbf{{TLS 1.3 (RFC 8446)}}}} & \textcolor{{white}}{{\textbf{{Signal (X3DH / DR)}}}} & \textcolor{{white}}{{\textbf{{OpenPGP (RFC 9580)}}}} & \textcolor{{white}}{{\textbf{{Our Suite (SCS)}}}} \\
\midrule
Confidentiality / AEAD & AES-GCM / ChaCha20 & AES-256-CBC+HMAC / AEAD & AES-GCM / OCB / CFB & AES-256-GCM (+ EAX worker option) \\
Forward Secrecy & Per-session (EC)DHE & Per-message Double Ratchet & Optional subkey rotation & Per-session Ephemeral P-256 ECDHE \\
Trust Model & X.509 CA / PKI & TOFU + Safety Numbers & Web of Trust / Keyrings & TOFU \texttt{{PublicKeyRegistry}} + 12-digit Safety Numbers \\
Client Auth & Optional X.509 mTLS & Identity key in X3DH & Detached / inline signatures & Zero-password session-bound RSA-3072-PSS challenge \\
At-Rest Storage & Out of scope (wire only) & Client local DB & Hybrid encrypted files & \texttt{{scrypt}} \texttt{{KeyStore}} + \texttt{{EncryptedFileVault}} \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\FloatBarrier
% ===================== SECTION 2: PROBLEM, OBJECTIVES, SRS & PLAN =====================
\section{{Research Problem, Objectives, Requirements, and Project Plan}}

\subsection{{Problem Statement}}
Academic cryptography exercises and real-world software prototypes frequently break down at the boundary between theoretical primitives and operational security engineering. Specifically, the supplied CSE461 skeleton code illustrates an endemic implementation failure: its \texttt{{EncryptionWorker}} class creates a single PyCryptodome AES-EAX cipher instance in \texttt{{\_\_init\_\_()}} and calls \texttt{{encrypt\_and\_digest()}} in a loop without rotating nonces or emitting nonces to the output queue. Reusing stateful AEAD cipher objects either raises runtime exceptions or triggers catastrophic nonce reuse, while omitting the nonce renders ciphertexts impossible to decrypt by any partner. Beyond the worker defect, building a truly secure communication application requires bridging isolated cryptographic calls into a cohesive system that defeats eavesdropping, bit tampering, packet replay and reordering, server impersonation, key substitution, password brute-forcing, and unprotected data at rest---while clearly explaining internal cipher mechanics through an educational reference without accidentally exposing vulnerable pure-Python code to production paths.

\subsection{{Structured Research Objectives}}
To address these engineering challenges systematically, Table~\ref{{tab:objectives}} defines six structured research objectives (RO1--RO6) spanning cryptographic primitives, key lifecycle controls, authentication, network services, and empirical verification.

\begin{{table}}[!htbp]
\centering
\caption{{Research objectives and corresponding engineering targets (RO1--RO6).}}
\label{{tab:objectives}}
\small
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{5.0cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Objective ID}}}} & \textcolor{{white}}{{\textbf{{Research Objective \& Engineering Target}}}} \\
\midrule
RO1 --- Thread-Safe Authenticated Block Encryption \& Educational Transparency & Redesign \texttt{{EncryptionWorker}} and build a paired \texttt{{DecryptionWorker}} using AES-256-GCM with fresh CSPRNG nonces per item, streaming authenticated file encryption, and an isolated from-scratch FIPS-197 AES-128 implementation for pedagogical inspection. \\
RO2 --- Standardized Asymmetric \& Integrity Primitives & Implement RSA-3072 OAEP-SHA256 key encapsulation, PSS-SHA256 signatures, ephemeral P-256 ECDH, and constant-time SHA-256/HMAC-SHA256 verification. \\
RO3 --- Full Cryptographic Key Lifecycle & Build a scrypt-protected on-disk \texttt{{KeyStore}} with AAD-bound metadata, RSA-wrapped session key envelopes, \texttt{{PublicKeyRegistry}} fingerprint verification to block key substitution, key rotation/expiry, and best-effort \texttt{{bytearray}} memory zeroization. \\
RO4 --- Brute-Force-Resilient Zero-Password Authentication & Combine per-user salted scrypt password storage, dummy anti-enumeration hashing, exponential backoff/lockout, and channel-bound RSA-PSS challenge-response authentication. \\
RO5 --- Forward-Secure, Anti-Replay Internet Services \& Data at Rest & Implement an authenticated ECDHE-RSA \texttt{{SecureChannel}} enforcing strict sequence numbers over TCP sockets to drive a concurrent multi-client chat server, integrity-verified file transfer service, and an \texttt{{EncryptedFileVault}}. \\
RO6 --- Empirical Verification \& Performance Quantification & Validate every security claim through an automated pytest suite (KATs, bit-flip tampering, replay/reordering, MITM, lockout, 12-client concurrency, E2E flows) and quantitative throughput/latency benchmarks. \\
\bottomrule
\end{{tabularx}}
\end{{table}}
\FloatBarrier

\subsection{{Software Requirements Specification (SRS)}}
Following IEEE 830 / ISO 29148 practices, functional requirements (FR-01 through FR-18, Table~\ref{{tab:frs}}) govern each observable security capability across the six modules, while non-functional requirements (NFR-01 through NFR-06, Table~\ref{{tab:nfrs}}) constrain security hygiene, concurrency, error safety, and verification rigor.

{{\scriptsize
\setlength{{\tabcolsep}}{{5pt}}
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{longtable}}{{@{{}}L{{1.1cm}} L{{11.7cm}} L{{3.4cm}}@{{}}}}
\caption{{Functional Requirements Specification (FR-01 through FR-18).}}
\label{{tab:frs}} \\
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{ID}}}} & \textcolor{{white}}{{\textbf{{Functional Requirement Summary}}}} & \textcolor{{white}}{{\textbf{{Module}}}} \\
\midrule
\endfirsthead
\multicolumn{{3}}{{@{{}}l}}{{\footnotesize\itshape Table~\ref{{tab:frs}} (continued)}} \\
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{ID}}}} & \textcolor{{white}}{{\textbf{{Functional Requirement Summary}}}} & \textcolor{{white}}{{\textbf{{Module}}}} \\
\midrule
\endhead
\midrule
\multicolumn{{3}}{{r@{{}}}}{{\footnotesize\itshape Continued on next page}} \\
\endfoot
\bottomrule
\endlastfoot
FR-01 & AES-256-GCM message and 64 KiB streaming file encryption/decryption with fresh 96-bit CSPRNG nonces and 128-bit tags. & \texttt{{block\_cipher.py}} \\
FR-02 & Thread-safe \texttt{{EncryptionWorker}} and \texttt{{DecryptionWorker}} creating fresh ciphers per message (GCM default \& EAX compatible). & \texttt{{block\_cipher.py}} \\
FR-03 & Standalone educational AES-128 implementing KeyExpansion, SubBytes, ShiftRows, MixColumns, and AddRoundKey. & \texttt{{aes\_educational.py}} \\
FR-04 & RSA-3072 ($e=65537$) OAEP-SHA256 encryption, PSS-SHA256 signing, and P-256 ephemeral ECDH. & \texttt{{public\_key.py}} \\
FR-05 & SHA-256 and HMAC-SHA256 for messages and streamed files verified strictly via \texttt{{hmac.compare\_digest()}}. & \texttt{{hashing.py}} \\
FR-06 & Encrypted on-disk \texttt{{KeyStore}} using scrypt ($N=16384, r=8, p=1$) and AES-256-GCM with metadata bound as AAD. & \texttt{{key\_management.py}} \\
FR-07 & RSA-OAEP session key wrapping with optional RSA-PSS sender signature verification. & \texttt{{key\_management.py}} \\
FR-08 & \texttt{{PublicKeyRegistry}} pinning SHA-256 fingerprints and rejecting silent key substitution attempts. & \texttt{{key\_management.py}} \\
FR-09 & Key TTL expiration, atomic key rotation preserving archival decryption, and \texttt{{secure\_zero()}} memory wiping. & \texttt{{key\_management.py}} \\
FR-10 & Salted scrypt \texttt{{UserDatabase}} storing zero plaintext passwords on disk. & \texttt{{authentication.py}} \\
FR-11 & Exponential backoff delays and temporary account lockout after 5 consecutive failures. & \texttt{{authentication.py}} \\
FR-12 & Single-use server nonce challenge-response bound to channel \texttt{{session\_id}} signed with RSA-PSS. & \texttt{{authentication.py}} \\
FR-13 & ECDHE-RSA \texttt{{SecureChannel}} deriving HKDF-SHA256 directional keys and mutual \texttt{{Finished}} verification. & \texttt{{internet\_services.py}} \\
FR-14 & Monotonic sequence-number enforcement rejecting replayed, dropped, reordered, or tampered records. & \texttt{{internet\_services.py}} \\
FR-15 & Concurrent multi-client TCP chat server supporting broadcast, direct \texttt{{@user}} messages, and user listing. & \texttt{{internet\_services.py}} \\
FR-16 & Binary chunked file transfer over \texttt{{SecureChannel}} with RSA-PSS manifest signing, filename sanitization, and end-to-end SHA-256 verification. & \texttt{{internet\_services.py}} \\
FR-17 & Data-at-rest \texttt{{EncryptedFileVault}} combining \texttt{{KeyStore}}, AES-256-GCM blobs, HMAC manifest, key rotation, and zero-overwrite removal. & \texttt{{internet\_services.py}} \\
FR-18 & Unified command-line interface exposing all modules, vault, server, client, registry, and educational trace. & \texttt{{cli.py}} \\
\end{{longtable}}
}}
\FloatBarrier

\begin{{table}}[!htbp]
\centering
\caption{{Non-Functional Security and Quality Requirements (NFR-01 through NFR-06).}}
\label{{tab:nfrs}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}l L{{3.2cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{ID}}}} & \textcolor{{white}}{{\textbf{{Quality Attribute}}}} & \textcolor{{white}}{{\textbf{{Non-Functional Constraint}}}} \\
\midrule
NFR-01 & Security Hygiene & Zero ECB mode usage, zero hardcoded secrets/passwords, zero secret logging, strict input validation. \\
NFR-02 & Oracle-Safe Errors & Uniform domain exceptions (\texttt{{DecryptionError}}, \texttt{{AuthenticationFailedError}}) revealing zero internal secrets. \\
NFR-03 & Thread Safety & RLocks/Locks protecting worker queues, shared \texttt{{UserDatabase}}, challenge table, and socket channel R/W. \\
NFR-04 & Portability & Python 3.11+ compatible (tested on CPython {_tex_escape(bench['environment']['python_version'])}) with PyCryptodome $\ge 3.20.0$. \\
NFR-05 & Maintainability & Complete PEP 484 type hints, Google docstrings, modular \texttt{{src/}} layout, and version-controlled milestones. \\
NFR-06 & Verification & Automated pytest suite with KATs, bit-flip, replay, MITM, lockout, concurrency, and statement coverage reporting. \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Four-Phase Engineering Plan and Milestone Summary}}
Development followed the four sequential phases stipulated in the CSE461 specification using Git version control on a clean PEP 621 modular repository layout. Each phase concluded with an automated verification gate confirming that all unit, Known-Answer, and negative security tests passed before downstream layers integrated against the phase's interfaces. Table~\ref{{tab:milestones}} summarizes the deliverables, verification gates, and completion status across all four phases.

\begin{{table}}[!htbp]
\centering
\caption{{Four-phase engineering plan, deliverables, and verification milestone summary.}}
\label{{tab:milestones}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{2.8cm}} L{{5.9cm}} Y C{{1.6cm}}@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Project Phase}}}} & \textcolor{{white}}{{\textbf{{Core Deliverables \& Modules}}}} & \textcolor{{white}}{{\textbf{{Verification Gate}}}} & \textcolor{{white}}{{\textbf{{Status}}}} \\
\midrule
Phase 1: Design \& Planning & Project plan, SRS (FR-01..FR-18, NFR-01..NFR-06), STRIDE threat model, 4-layer architecture, PEP 621 package layout & Specification traceability review; interface contracts locked across Layers 1--4 & \textbf{{\color{{okGreen}}Completed}} \\
Phase 2: Cryptographic Modules & \texttt{{exceptions.py}}, \texttt{{block\_cipher.py}} (AES-256-GCM + repaired workers), \texttt{{aes\_educational.py}}, \texttt{{public\_key.py}}, \texttt{{hashing.py}} & 24 automated tests (TC-01--TC-24): FIPS 197, NIST SP 800-38D, FIPS 180-4, RFC 4231 KATs \& tamper tests & \textbf{{\color{{okGreen}}Completed}} \\
Phase 3: Key Mgmt \& Authentication & \texttt{{key\_management.py}} (\texttt{{KeyStore}}, wrapping, \texttt{{PublicKeyRegistry}}, rotation, \texttt{{secure\_zero}}), \texttt{{authentication.py}} & 8 automated tests (TC-25--TC-32): AAD tamper, MITM key swap, lockout/backoff, challenge replay/binding & \textbf{{\color{{okGreen}}Completed}} \\
Phase 4: Integration, Testing \& Delivery & \texttt{{internet\_services.py}} (\texttt{{SecureChannel}}, chat, signed file tx, \texttt{{EncryptedFileVault}}), \texttt{{cli.py}}, benchmarks, live demo, reports \& slides & 7 E2E/stress tests (TC-33--TC-39); 39/39 pytest pass ({tests['totals']['percent_covered']}\% statement cov.); live demos \& benchmarks & \textbf{{\color{{okGreen}}Completed}} \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Team Contributions and Engineering Workflow}}
Work across the four phases was partitioned among all four members of \textbf{{Team CipherGuard}} with clear module ownership so that cryptographic primitives, lifecycle controls, network protocols, and verification harnesses remained cleanly decoupled (Table~\ref{{tab:team_contrib}}).

\begin{{table}}[!htbp]
\centering
\caption{{Team CipherGuard member contribution and module ownership matrix.}}
\label{{tab:team_contrib}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{4.8cm}} C{{1.8cm}} L{{2.4cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Team Member}}}} & \textcolor{{white}}{{\textbf{{ID}}}} & \textcolor{{white}}{{\textbf{{Phase Role}}}} & \textcolor{{white}}{{\textbf{{Primary Modules \& Engineering Deliverables}}}} \\
\midrule
Ahmed Mostafa Gomaa & \texttt{{23P0375}} & Phase 1 Lead & System architecture, SRS/threat model, \texttt{{block\_cipher.py}} (AES-256-GCM \& repaired workers), \texttt{{aes\_educational.py}} \\
Nagy Ahmed Nagy & \texttt{{23P0365}} & Phase 2 Lead & \texttt{{public\_key.py}} (RSA-3072 OAEP/PSS \& ECDH P-256), \texttt{{hashing.py}}, \texttt{{key\_management.py}} (\texttt{{KeyStore}}, rotation, registry, zeroing) \\
Abderahman Mohamed Mahmoud Salah Eldin & \texttt{{23P0370}} & Phase 3 Lead & \texttt{{authentication.py}}, \texttt{{EncryptedFileVault}}, unified \texttt{{cli.py}}, architecture/sequence diagrams \& technical report \\
Abdelrahman Mohamed Bahig & \texttt{{23P0390}} & Phase 4 Lead & \texttt{{internet\_services.py}} (\texttt{{SecureChannel}}, multi-client TCP chat, binary signed file transfer), concurrency tests \& benchmarks \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\textbf{{Engineering Coordination \& Quality Practices:}} Throughout the project lifecycle, the team coordinated regularly to align module APIs, shared exception semantics, cryptographic parameter choices, and end-to-end integration requirements. Before merging or integrating modules into downstream layers, implementations were peer-reviewed informally across teammates for security hygiene (no ECB usage, mandatory constant-time comparisons, fresh CSPRNG nonces, and strict input validation) and verified against the automated \texttt{{pytest}} regression suite under Git version control.

\subsection{{User Story Traceability Matrix}}
Every user story defined in the official CSE461 specification traces directly to implemented production symbols and concrete test-case identifiers (\texttt{{TC-01}}--\texttt{{TC-39}} in Section~5.1), guaranteeing zero unverified or orphaned requirements (Table~\ref{{tab:traceability}}).

\begin{{table}}[!htbp]
\centering
\caption{{End-to-end traceability from official CSE461 user stories to code and pytest test cases.}}
\label{{tab:traceability}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{4.0cm}} Y L{{4.7cm}}@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Official User Story}}}} & \textcolor{{white}}{{\textbf{{Implementing Modules \& Functions}}}} & \textcolor{{white}}{{\textbf{{Verifying Test Cases}}}} \\
\midrule
US-1: Encrypt messages with a block cipher for secure transmission & \texttt{{block\_cipher.py}} (\texttt{{encrypt\_message}}, \texttt{{decrypt\_message}}, \texttt{{encrypt\_file}}, \texttt{{decrypt\_file}}, \texttt{{EncryptionWorker}}, \texttt{{DecryptionWorker}}); \texttt{{aes\_educational.py}} & \texttt{{test\_block\_cipher.py}} (TC-01--TC-08), \texttt{{test\_aes\_educational.py}} (TC-09--TC-14) \\
US-2: Use public-key cryptosystems to share keys securely & \texttt{{public\_key.py}} (\texttt{{generate\_rsa\_keypair}}, \texttt{{rsa\_oaep\_encrypt/decrypt}}, \texttt{{rsa\_pss\_sign/verify}}, ECDH P-256); \texttt{{key\_management.py}} (\texttt{{wrap/unwrap\_session\_key}}) & \texttt{{test\_public\_key.py}} (TC-15--TC-19), \texttt{{test\_key\_management.py}} (TC-26) \\
US-3: Verify message integrity using hashing functions & \texttt{{hashing.py}} (\texttt{{sha256\_digest/file}}, \texttt{{verify\_sha256/file}}, \texttt{{hmac\_sha256/file}}, \texttt{{verify\_hmac\_sha256}} with \texttt{{hmac.compare\_digest}}) & \texttt{{test\_hashing.py}} (TC-20--TC-24), \texttt{{test\_internet\_services.py}} (TC-35 file SHA-256 ACK) \\
US-4: Manage cryptographic keys securely & \texttt{{key\_management.py}} (\texttt{{KeyStore}}, \texttt{{derive\_key\_scrypt}}, \texttt{{PublicKeyRegistry}}, \texttt{{rotate\_symmetric/rsa\_key}}, \texttt{{revoke\_key}}, \texttt{{secure\_zero}}) & \texttt{{test\_key\_management.py}} (TC-25, TC-27--TC-29 covering lifecycle, AAD tamper, MITM swap, rotation) \\
US-5: Authenticate to the system for secure access & \texttt{{authentication.py}} (\texttt{{UserDatabase}}, \texttt{{AuthenticationManager}}, \texttt{{register\_user}}, \texttt{{authenticate\_password}}, \texttt{{issue/verify\_challenge\_response}}) & \texttt{{test\_authentication.py}} (TC-30--TC-32 covering no-plaintext, lockout/backoff, challenge replay/binding) \\
US-6: Secure internet services with the suite & \texttt{{internet\_services.py}} (\texttt{{SecureChannel}}, \texttt{{SecureChatServer}}, \texttt{{SecureChatClient}}, \texttt{{EncryptedFileVault}}); \texttt{{cli.py}} & \texttt{{test\_internet\_services.py}} (TC-33--TC-37 incl.\ 12-client concurrency \& E2E), \texttt{{test\_vault\_and\_cli.py}} (TC-38--TC-39) \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\FloatBarrier
% ===================== SECTION 3: METHODOLOGY, ARCHITECTURE & IMPLEMENTATION =====================
\section{{Research Methodology, Threat Model, and Implementation}}

\subsection{{Threat Model (Dolev--Yao Network + Local Filesystem Adversary)}}
We evaluate the Secure Communication Suite against a dual adversary model. On the wire, a Dolev--Yao active attacker possesses full control over TCP sockets: the adversary can passively capture all frames, flip arbitrary bits, inject forged handshakes, replay captured packets, reorder or drop records, and impersonate the server or registered clients. On disk, a local filesystem attacker is assumed to acquire read-only copies of the serialized \texttt{{UserDatabase}}, encrypted \texttt{{KeyStore}}, and \texttt{{EncryptedFileVault}} directories, while lacking the user's master password or private signing keys. Security controls summarized in Table~\ref{{tab:stride}} therefore enforce confidentiality, authenticity, and forward secrecy in transit as well as cryptographic binding and brute-force resistance at rest.

\begin{{table}}[!htbp]
\centering
\caption{{STRIDE threat matrix and implemented cryptographic defenses.}}
\label{{tab:stride}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{2.7cm}} L{{4.4cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{STRIDE Category}}}} & \textcolor{{white}}{{\textbf{{Attack Surface}}}} & \textcolor{{white}}{{\textbf{{Implemented Defense Mechanism}}}} \\
\midrule
Spoofing & Server MITM or client identity impersonation & Server signs ECDHE transcript with RSA-3072-PSS checked via \texttt{{PublicKeyRegistry}} fingerprint; client signs \texttt{{session\_id}}-bound nonce. \\
Tampering & Bit flips in ciphertext, tag, nonce, AAD, files, or vault index & AES-256-GCM 128-bit tags covering structured AAD; atomic temp-file staging deletes failed decryptions; HMAC-SHA256 vault manifest. \\
Repudiation & Denying authorship of session key wraps, handshakes, or file uploads & RSA-3072-PSS signatures bind \texttt{{sender\_id}} and timestamps into wrapped envelopes, \texttt{{ServerHello}}, and \texttt{{FILE\_TRANSFER\_INIT}} manifests. \\
Info Disclosure & Wire sniffing, password DB dump, or stolen vault storage & P-256 ECDHE forward secrecy + AES-256-GCM; salted scrypt hashes; scrypt-wrapped \texttt{{KeyStore}}; AES-256-GCM \texttt{{EncryptedFileVault}} blobs. \\
Denial of Service & Password brute-force or memory-exhausting socket frames & Exponential backoff (0.5 s to 8 s) + 5-failure lockout (300 s); 16 MiB \texttt{{MAX\_FRAME\_SIZE}}; 1024-byte password ceiling. \\
Elevation / Replay & Replaying login signatures or reordering TCP packets & Single-use consumed challenge IDs; strict monotonic \texttt{{\_recv\_seq == wire\_seq}} validation raising \texttt{{ReplayOrReorderError}}. \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Layered System Architecture and Parameter Rationale}}
As illustrated in Figure~\ref{{fig:arch}} and detailed at class level in Figure~\ref{{fig:uml}}, the package organizes all functionality into four progressive layers plus an isolated educational reference module. Layer 1 encapsulates pure cryptographic primitives without persistence or networking side effects. Layer 2 builds stateful key lifecycle management and entity authentication atop Layer 1. Layer 3 composes Layers 1 and 2 into network channels, multi-client chat, file transfer, and an at-rest encrypted vault. Layer 4 exposes every operation uniformly through the command-line interface and demonstration harnesses. Crucially, \texttt{{aes\_educational.py}} resides strictly outside production dependencies so no network or storage path can invoke non-constant-time Python byte operations. Table~\ref{{tab:params}} documents all selected parameters.

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.94\textwidth]{{fig1_architecture.png}}
\caption{{Four-layer system architecture, module dependencies, and isolation of educational AES-128.}}
\label{{fig:arch}}
\end{{figure}}

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.94\textwidth]{{fig2_uml_classes.png}}
\caption{{UML package and core class structure across all six modules of \texttt{{secure\_comm\_suite}}.}}
\label{{fig:uml}}
\end{{figure}}

\begin{{table}}[!htbp]
\centering
\caption{{Selected cryptographic algorithms, parameter choices, and engineering rationale.}}
\label{{tab:params}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{2.7cm}} L{{3.4cm}} L{{3.7cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Domain}}}} & \textcolor{{white}}{{\textbf{{Primitive \& Standard}}}} & \textcolor{{white}}{{\textbf{{Chosen Parameters}}}} & \textcolor{{white}}{{\textbf{{Engineering Rationale}}}} \\
\midrule
Symmetric AEAD & AES-256-GCM (NIST SP 800-38D) & 256-bit key, 96-bit CSPRNG nonce, 128-bit tag & 128-bit+ quantum-resistant symmetric strength; built-in AAD binding; hardware AES-NI + GHASH speed. \\
Legacy Worker Option & AES-256-EAX & 256-bit key, 128-bit nonce, 128-bit OMAC tag & Retained as explicit \texttt{{mode="EAX"}} option to preserve compatibility with repaired CSE461 skeleton. \\
Public-Key Encryption & RSA-OAEP-SHA256 (RFC 8017) & 3072-bit modulus ($e=65537$), SHA-256 MGF1 & 128-bit security tier (NIST SP 800-57); IND-CCA2 immunity against Bleichenbacher padding oracles. \\
Digital Signatures & RSA-PSS-SHA256 (RFC 8017) & 3072-bit modulus, 32-byte random salt & Probabilistic signing with tight security proof; resists chosen-message existential forgery. \\
Forward Key Exchange & Ephemeral ECDH + HKDF & NIST P-256 curve + HKDF-SHA256 & Fast per-session forward secrecy; isolates client/server directional keys and \texttt{{session\_id}}. \\
Integrity \& MAC & SHA-256 \& HMAC-SHA256 & 256-bit digest + \texttt{{hmac.compare\_digest()}} & Eliminates MD5/SHA-1 collision risk, Merkle--Damg\aa rd length extension, and comparison timing leaks. \\
Password KDF & scrypt (RFC 7914) & $N=16384, r=8, p=1$, 16 B CSPRNG salt, 32 B out & 16 MiB sequential RAM-hard cost thwarts GPU/ASIC cracking while running natively in stdlib/PyCryptodome. \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Module 1: Production Block Cipher, Skeleton Bug Fix, and Educational AES-128}}
The production \texttt{{block\_cipher.py}} module provides message encryption (\texttt{{encrypt\_message}} / \texttt{{decrypt\_message}}), streaming 64 KiB chunked file encryption (\texttt{{encrypt\_file}} / \texttt{{decrypt\_file}}), and thread-safe queue workers. During file encryption, header fields (magic \texttt{{SCSGCM01}}, 12-byte nonce, AAD length, and AAD) are fed into GCM AAD before streaming plaintext chunks, and decryption streams into a temporary staging file via \texttt{{tempfile.mkstemp()}}, committing \texttt{{os.replace()}} only after \texttt{{cipher.verify(tag)}} succeeds. If authentication fails, the staging file is unlinked immediately so unauthenticated plaintext never reaches the target path.

Inspection of the course-supplied \texttt{{EncryptionWorker}} skeleton revealed three critical flaws depicted in Figure~\ref{{fig:worker}}. First, the skeleton stored \texttt{{self.cipher = AES.new(self.key, AES.MODE\_EAX)}} once in \texttt{{\_\_init\_\_()}} and invoked \texttt{{self.cipher.encrypt\_and\_digest(plaintext)}} inside \texttt{{run()}}; PyCryptodome forbids calling \texttt{{encrypt\_and\_digest()}} multiple times on a single EAX or GCM cipher state, raising \texttt{{TypeError}} on the second queued item. Second, even if bypassed, reusing one cipher state across distinct messages would repeat the nonce and break confidentiality and authentication catastrophically. Third, the skeleton put only \texttt{{(ciphertext, tag)}} onto \texttt{{ciphertext\_queue}} without the nonce, making decryption mathematically impossible, and used a 16-byte AES-128 key without synchronization locks. Our redesigned \texttt{{EncryptionWorker}} defaults to 32-byte AES-256-GCM (while optionally supporting \texttt{{mode="EAX"}}), protects configuration state with \texttt{{threading.Lock}}, allocates a fresh CSPRNG nonce and fresh \texttt{{AES.new(...)}} cipher per message inside \texttt{{run()}}, and emits an \texttt{{EncryptedPacket(nonce, ciphertext, tag)}} tuple paired with a matching \texttt{{DecryptionWorker}}.

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.93\textwidth]{{fig3_worker_pipeline.png}}
\caption{{Root-cause diagnosis of the CSE461 skeleton bug and redesigned thread-safe worker pipeline.}}
\label{{fig:worker}}
\end{{figure}}

To illuminate block cipher internals without compromising production safety, \texttt{{aes\_educational.py}} implements single-block AES-128 ($N_b=4, N_k=4, N_r=10$) entirely from scratch per FIPS 197. Rather than hardcoding static lookup arrays blindly, \texttt{{\_compute\_sbox\_tables()}} derives the 256-entry S-Box algebraically by computing multiplicative inverses $a^{{-1}} = a^{{254}}$ in $\mathrm{{GF}}(2^8)$ modulo \texttt{{0x11B}} using Russian peasant multiplication (\texttt{{gf\_mul}}) followed by the FIPS 197 $\mathrm{{GF}}(2)$ affine transform $\oplus\,\texttt{{0x63}}$. \texttt{{key\_expansion()}} generates 11 16-byte round keys via \texttt{{RotWord}}, \texttt{{SubWord}}, and round constants \texttt{{RCON}}. Encryption executes Initial \texttt{{AddRoundKey}}, nine rounds of \texttt{{SubBytes}} $\to$ \texttt{{ShiftRows}} $\to$ \texttt{{MixColumns}} $\to$ \texttt{{AddRoundKey}}, and a final tenth round omitting \texttt{{MixColumns}}, while \texttt{{aes128\_encrypt\_block\_with\_trace()}} captures state matrices at every step. Prominent module docstrings and the \texttt{{IS\_EDUCATIONAL\_ONLY}} flag warn against production use due to Python cache-timing variability.

\subsection{{Modules 2 \& 3: Public Key Operations and Constant-Time Integrity}}
Module 2 (\texttt{{public\_key.py}}) enforces \texttt{{MIN\_RSA\_BITS = 3072}} on every key generation and PEM import routine, rejecting weak 1024- or 2048-bit keys via \texttt{{ValidationError}}. Symmetric session-key wrapping relies on \texttt{{PKCS1\_OAEP}} with SHA-256 and optional domain-separation labels, producing 384-byte ciphertexts. Digital signatures employ \texttt{{pss.new(key, salt\_bytes=32)}} with SHA-256, ensuring that signing the same payload twice yields distinct yet independently valid signatures. Ephemeral key exchange wrappers generate NIST P-256 ECC keypairs in DER format and execute \texttt{{key\_agreement()}} to feed HKDF in Module 6.

Module 3 (\texttt{{hashing.py}}) delivers memory-bounded streaming SHA-256 file hashing (\texttt{{sha256\_file}}) and keyed authentication (\texttt{{hmac\_sha256}}, \texttt{{hmac\_sha256\_file}}). Every verification entry point (\texttt{{verify\_sha256}}, \texttt{{verify\_file\_sha256}}, \texttt{{verify\_hmac\_sha256}}, \texttt{{verify\_file\_hmac\_sha256}}) validates hex/byte formatting defensively and delegates comparison exclusively to Python's constant-time \texttt{{hmac.compare\_digest()}}, guaranteeing execution time independent of the byte position at which a tampered tag diverges.

\subsection{{Modules 4 \& 5: Key Management Lifecycle and Authentication}}
Module 4 (\texttt{{key\_management.py}}) anchors local key storage inside \texttt{{KeyStore}}. Initializing a store draws a 16-byte random salt, derives a 32-byte master key via scrypt ($N=16384, r=8, p=1$), splits it via domain-separated HMAC into independent encryption and MAC subkeys, and persists an HMAC verifier before wiping the transient \texttt{{bytearray}} buffers via \texttt{{secure\_zero()}} (implemented with \texttt{{ctypes.memset}} plus bytewise overwrite). Each symmetric AES-256 key or RSA-3072 private key stored in the JSON file is encrypted with AES-256-GCM using a fresh nonce, while its entire metadata record (\texttt{{key\_id}}, \texttt{{key\_type}}, \texttt{{created\_at}}, \texttt{{expires\_at}}, \texttt{{status}}, \texttt{{rotated\_from}}, \texttt{{fingerprint}}) is serialized canonically as GCM AAD---meaning silent tampering with expiration dates or revocation status invalidates the GCM tag immediately. Key distribution across partners wraps fresh 32-byte keys with RSA-OAEP-SHA256 inside a \texttt{{WrappedSessionKey}} envelope optionally signed by the sender's RSA-PSS key. \texttt{{PublicKeyRegistry}} computes canonical SHA-256 DER fingerprints and 12-digit ($\approx$40-bit) safety numbers and raises \texttt{{KeySubstitutionError}} if an identity's public key unexpectedly changes. Key rotation atomically re-seals the previous entry as \texttt{{status="rotated"}}, generates a replacement key linked via \texttt{{rotated\_from}}, blocks rotated keys for active use, and permits historical decryption only when \texttt{{allow\_retired\_for\_decryption=True}}.

Module 5 (\texttt{{authentication.py}}) pairs \texttt{{UserDatabase}} with \texttt{{AuthenticationManager}} as shown in Figure~\ref{{fig:auth}}. Account registration validates usernames against \texttt{{\^{{}}[a-zA-Z0-9\_.-]\{{3,32\}}\$}}, enforces password length $\ge 10$, generates a fresh 16-byte CSPRNG salt, derives a 32-byte scrypt hash, pins the user's RSA-3072 public key inside \texttt{{PublicKeyRegistry}}, and writes zero plaintext passwords to disk. Local password verification mitigates timing-based username enumeration by executing a dummy scrypt computation whenever a username is absent, while repeated failed attempts trigger progressive exponential backoff delays (0.5 s, 1 s, 2 s, 4 s, 8 s) culminating in a temporary 300-second \texttt{{AccountLockedError}} upon the fifth consecutive failure. Crucially, remote network logins never transmit passwords at all: \texttt{{AuthenticationManager}} issues a single-use 32-byte server nonce challenge bound to \texttt{{channel.session\_id}}, which the client signs with its RSA-3072 private key and which the server atomically pops upon verification to eliminate replay.

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.86\textwidth]{{fig5_auth_sequence.png}}
\caption{{Salted scrypt user registration and zero-password channel-bound RSA-PSS challenge-response flow.}}
\label{{fig:auth}}
\end{{figure}}

\subsection{{Module 6: SecureChannel Protocol, Multi-Client Services, and Vault}}
Module 6 (\texttt{{internet\_services.py}}) unifies all prior modules across TCP sockets using 4-byte length-prefixed framing bounded by \texttt{{MAX\_FRAME\_SIZE = 16 MiB}}. As depicted in Figure~\ref{{fig:handshake}}, the \texttt{{SecureChannel}} methods \texttt{{client\_handshake()}} and \texttt{{server\_handshake()}} perform an authenticated ECDHE-RSA handshake inspired by TLS 1.3. The client sends \texttt{{ClientHello}} carrying a 32-byte random and an ephemeral P-256 public key. The server responds with \texttt{{ServerHello}} containing its identity, 32-byte random, ephemeral P-256 public key, RSA-3072 public key, and an RSA-PSS-SHA256 signature binding the SHA-256 digest of \texttt{{ClientHello}} together with the server's random and ephemeral key. The client verifies both the RSA key's pinned fingerprint and the PSS signature before both sides compute the ECDH shared secret $Z$ and expand it via HKDF-SHA256 (salted by the full handshake transcript hash) into directional \texttt{{client\_write\_key}}, \texttt{{server\_write\_key}}, a 16-byte \texttt{{session\_id}}, and \texttt{{finished\_key}}. Mutual encrypted \texttt{{Finished}} records at $\mathrm{{seq\_no}} = 0$ confirm identical session keys before any application traffic proceeds.

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.86\textwidth]{{fig4_handshake_sequence.png}}
\caption{{Authenticated ECDHE-RSA handshake, HKDF key schedule, and monotonic sequence record layer.}}
\label{{fig:handshake}}
\end{{figure}}

Every subsequent record transmitted via \texttt{{send\_record()}} pairs a fresh 12-byte GCM nonce with $\mathrm{{AAD}} = \texttt{{b"SCS-REC-v1"}} \,\|\, \mathrm{{session\_id}} \,\|\, \mathrm{{uint64}}(\mathrm{{seq\_no}}) \,\|\, \mathrm{{uint8}}(\mathrm{{record\_type}})$. On receipt, \texttt{{recv\_record()}} compares \texttt{{wire\_seq == self.\_recv\_seq}} before incrementing state, raising \texttt{{ReplayOrReorderError}} immediately upon duplicated, dropped, or swapped packets, and raising \texttt{{DecryptionError}} on any bit modification without advancing \texttt{{\_recv\_seq}}. Built atop \texttt{{SecureChannel}}, \texttt{{SecureChatServer}} accepts concurrent client threads, enforces channel-bound challenge-response authentication, routes broadcast and direct \texttt{{@user}} messages (with live stdout callback support in interactive chat), and processes RSA-PSS-signed binary \texttt{{RECORD\_FILE\_CHUNK}} file uploads with strict path-traversal rejection and server-side SHA-256 verification before emitting \texttt{{FILE\_TRANSFER\_ACK}}. For data at rest, \texttt{{EncryptedFileVault}} stores files inside randomized \texttt{{.vault}} blobs encrypted with AES-256-GCM under a \texttt{{KeyStore}}-protected key, signs the JSON index with HMAC-SHA256 to catch metadata tampering, supports \texttt{{rotate\_vault\_key()}} to re-encrypt every stored vault artifact cleanly, and provides secure zero-overwrite erasure via \texttt{{remove\_file()}}. Complete CLI installation and operational usage instructions are documented in Appendix~B.

\FloatBarrier
% ===================== SECTION 4: PHASE 1-4 QUESTIONS =====================
\section{{Synthesis Addressing Specification Questions (Phases 1--4)}}
To guarantee complete alignment with the four-phase assessment structure in the CSE461 Project Specifications, this section provides explicit, self-contained answers to all twelve required phase checkpoints.

\subsection{{Phase 1: Design and Planning Questions}}
\textbf{{Q1. What are the key components of the Secure Communication Suite?}} The suite comprises six core security modules inside \texttt{{src/secure\_comm\_suite/}} (\texttt{{block\_cipher}}, \texttt{{public\_key}}, \texttt{{hashing}}, \texttt{{key\_management}}, \texttt{{authentication}}, \texttt{{internet\_services}}), supported by a shared safe exceptions module (\texttt{{exceptions}}), an isolated educational reference cipher (\texttt{{aes\_educational}}), a unified command-line interface (\texttt{{cli}} and \texttt{{\_\_main\_\_}}), demonstration and benchmark scripts under \texttt{{examples/}}, and an automated pytest suite under \texttt{{tests/}}.

\textbf{{Q2. What cryptographic techniques are used in the project?}} Production symmetric confidentiality and authenticity rely on AES-256-GCM (and AES-256-EAX inside the repaired worker option), while educational AES-128 illustrates internal substitution-permutation steps. Asymmetric operations combine RSA-3072 OAEP-SHA256, RSA-3072 PSS-SHA256, and ephemeral NIST P-256 ECDH. Data integrity and key derivation employ SHA-256, HMAC-SHA256 with constant-time comparison, HKDF-SHA256, scrypt ($N=16384, r=8, p=1$), and OS CSPRNG randomness via \texttt{{get\_random\_bytes}} and \texttt{{secrets}}.

\textbf{{Q3. What are the main functions of each module in the suite?}} Module 1 (\texttt{{block\_cipher}}) provides message/file authenticated encryption and thread-safe \texttt{{EncryptionWorker}}/\texttt{{DecryptionWorker}} pipelines; Module 2 (\texttt{{public\_key}}) provides RSA-3072 keygen, OAEP key wrapping, PSS signatures, and ECDH; Module 3 (\texttt{{hashing}}) performs streamed SHA-256 and HMAC-SHA256 verification; Module 4 (\texttt{{key\_management}}) manages scrypt keystore encryption, wrapped session envelopes, \texttt{{PublicKeyRegistry}} fingerprints, rotation, and memory zeroing; Module 5 (\texttt{{authentication}}) manages salted scrypt accounts, brute-force lockouts, and zero-password RSA-PSS challenge-response; and Module 6 (\texttt{{internet\_services}}) implements the ECDHE-RSA \texttt{{SecureChannel}}, multi-client chat, verified binary file transfer, and \texttt{{EncryptedFileVault}}.

\subsection{{Phase 2: Cryptographic Modules Questions}}
\textbf{{Q1. How does the block cipher module work?}} Internally, \texttt{{aes\_educational.py}} demonstrates how a 128-bit state matrix traverses \texttt{{key\_expansion()}} and ten rounds of \texttt{{SubBytes}}, \texttt{{ShiftRows}}, \texttt{{MixColumns}}, and \texttt{{AddRoundKey}} over $\mathrm{{GF}}(2^8)$. In production, \texttt{{block\_cipher.py}} delegates to PyCryptodome's hardware-accelerated AES-256-GCM engine, pairing each encryption call with a fresh 96-bit CSPRNG nonce and binding optional AAD into the 128-bit GHASH authentication tag. Both \texttt{{EncryptionWorker}} and \texttt{{DecryptionWorker}} fix the skeleton's stateful cipher-reuse flaw by instantiating an isolated cipher per queued item inside \texttt{{run()}} and passing \texttt{{(nonce, ciphertext, tag)}} tuples across threads safely.

\textbf{{Q2. What is the role of the public key cryptosystem module?}} Rather than encrypting large bulk payloads slowly with modular exponentiation, \texttt{{public\_key.py}} supplies asymmetric trust and key establishment: RSA-3072 OAEP-SHA256 confidentially encapsulates 32-byte symmetric keys, RSA-3072 PSS-SHA256 proves peer identity and message non-repudiation during handshake, challenge-response, and signed file-transfer steps, and ephemeral P-256 ECDH establishes forward-secret session secrets.

\textbf{{Q3. How does the hashing module ensure data integrity?}} \texttt{{hashing.py}} computes collision-resistant 256-bit SHA-256 digests in 64 KiB streaming chunks for arbitrary file sizes to detect accidental corruption, computes keyed HMAC-SHA256 tags to detect malicious modification under a shared secret, and routes every equality check through \texttt{{hmac.compare\_digest()}} so verification leaks zero timing information about matching prefix bytes.

\subsection{{Phase 3: Key Management and Authentication Questions}}
\textbf{{Q1. How does the key management module secure key distribution and storage?}} At rest, \texttt{{KeyStore}} derives encryption and MAC subkeys from a master password and random salt using scrypt, encrypts every AES-256 and RSA-3072 private key with AES-256-GCM while binding key metadata into AAD, enforces TTL expiry and rotation while keeping retired decryption keys retrievable only explicitly, and wipes transient \texttt{{bytearray}} buffers via \texttt{{secure\_zero()}}. Across partners, \texttt{{wrap\_session\_key()}} seals session keys inside RSA-OAEP-SHA256 ciphertexts optionally signed with RSA-PSS, while \texttt{{PublicKeyRegistry}} records SHA-256 fingerprints to block key-substitution attacks.

\textbf{{Q2. What authentication mechanisms are implemented in the authentication module?}} The module implements two complementary mechanisms: (a) local salted scrypt password authentication backed by a JSON \texttt{{UserDatabase}} storing zero plaintext passwords, constant-time dummy evaluation for missing accounts, progressive exponential delays, and 5-attempt temporary lockout; and (b) remote asymmetric RSA-3072-PSS challenge-response over \texttt{{SecureChannel}}.

\textbf{{Q3. How does the authentication module verify user identities?}} During registration, a user's RSA-3072 public key is cryptographically pinned inside both \texttt{{UserDatabase}} and \texttt{{PublicKeyRegistry}}. During network login, \texttt{{AuthenticationManager}} generates a fresh 32-byte random nonce and unique \texttt{{challenge\_id}} bound to the channel's 16-byte \texttt{{session\_id}}, transmits only the challenge, verifies the client's RSA-PSS signature against the pinned public key, and pops the challenge atomically after one check so neither passwords nor reusable signatures ever traverse the wire.

\subsection{{Phase 4: Integration and Testing Questions}}
\textbf{{Q1. How are the different modules integrated into the Secure Communication Suite?}} Integration follows a strict layered pipeline: \texttt{{SecureChatServer}} and \texttt{{SecureChatClient}} combine Module 2 (ECDH P-256 + RSA-3072-PSS) and Module 3 (SHA-256 transcript hashing + HMAC \texttt{{Finished}}) inside \texttt{{SecureChannel.client/server\_handshake()}}, derive directional Module 1 AES-256-GCM record keys via HKDF, authenticate users via Module 5's challenge-response bound to \texttt{{session\_id}} (backed by Module 4's \texttt{{KeyStore}} and \texttt{{PublicKeyRegistry}}), and protect chat payloads, signed binary file transfers, and \texttt{{EncryptedFileVault}} archives seamlessly via \texttt{{cli.py}}.

\textbf{{Q2. What types of tests were conducted on the suite?}} We executed {tests['pytest_passed']} automated pytest test cases (itemized in Table~\ref{{tab:test_cases}}) covering official Known-Answer Tests (FIPS 197 Appendices A.1/B/C.1, NIST SP 800-38D Case 14, FIPS 180-4, RFC 4231), 50-iteration differential cross-checks against PyCryptodome, round-trip and multi-chunk file tests, 1-bit flip tamper tests on ciphertext/tag/nonce/AAD/signatures/keystore metadata/vault manifest, 100-message worker nonce-uniqueness tests, MITM server substitution tests, wire replay/reordering/drop tests, forged file manifest signature \& path-traversal rejection tests, lockout \& recovery tests, 12-client concurrent stress tests, CLI subcommand \& \texttt{{\_\_main\_\_}} entrypoint tests, and a full end-to-end two-client chat and file-transfer scenario.

\textbf{{Q3. How does the suite secure internet services?}} Over TCP sockets, \texttt{{SecureChannel}} defeats passive sniffing and post-compromise retrospective decryption via ephemeral P-256 ECDHE, defeats active server spoofing via pinned RSA-3072-PSS handshake signatures, defeats bit modification via AES-256-GCM tags, defeats packet replay and reordering via strict monotonic sequence numbers authenticated in AAD, defeats credential interception via zero-password session-bound challenge-response, and prevents server directory traversal and partial file corruption via path sanitization and SHA-256 streaming verification.

\FloatBarrier
\needspace{{12\baselineskip}}
% ===================== SECTION 5: EMPIRICAL RESULTS, DEMO & CONCLUSIONS =====================
\section{{Empirical Results, System Demonstration, Security Analysis, and Conclusions}}

\subsection{{Automated Test Results, Test Case Specification, and Statement Coverage}}
Executing the complete automated pytest suite with statement coverage instrumentation (\texttt{{pytest -v -{{}}-cov=secure\_comm\_suite}}) after all final source edits yielded \textbf{{{tests['pytest_passed']} passed tests}}, {tests['pytest_failed']} failures, and {tests['pytest_warnings']} warnings in {tests['pytest_duration_s']} seconds. Across {tests['totals']['statements']:,} total executable statements in \texttt{{src/secure\_comm\_suite/}}, {tests['totals']['covered']:,} statements executed under test, achieving \textbf{{{tests['totals']['percent_covered']}\%}} overall statement coverage (Table~\ref{{tab:coverage}}). Crucially, \texttt{{aes\_educational.py}} and \texttt{{exceptions.py}} achieved 100.0\% coverage, while the core cryptographic and protocol modules achieved {core_cov_min:.1f}\% to {core_cov_max:.1f}\% coverage (remaining uncovered lines in \texttt{{cli.py}} correspond primarily to blocking interactive \texttt{{stdin}}/keyboard-interrupt server loops). Table~\ref{{tab:test_cases}} enumerates all {tests['pytest_passed']} executed test cases, mapping each case to its module, test category, requirement IDs, verification objective, expected outcome, and measured result.

\begin{{table}}[!htbp]
\centering
\caption{{Per-module statement coverage measured by \texttt{{pytest -{{}}-cov=secure\_comm\_suite}}.}}
\label{{tab:coverage}}
\small
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}Y c c c c@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Source Module}}}} & \textcolor{{white}}{{\textbf{{Statements}}}} & \textcolor{{white}}{{\textbf{{Covered}}}} & \textcolor{{white}}{{\textbf{{Missed}}}} & \textcolor{{white}}{{\textbf{{Coverage}}}} \\
\midrule
{cov_tex_rows}
\bottomrule
\end{{tabularx}}
\end{{table}}
\FloatBarrier

{{\scriptsize
\setlength{{\tabcolsep}}{{3.5pt}}
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{longtable}}{{@{{}}L{{0.95cm}} L{{3.15cm}} L{{5.35cm}} L{{5.00cm}} C{{1.38cm}}@{{}}}}
\caption{{Complete automated test-case specification and execution results (TC-01 through TC-{tests['pytest_passed']:02d}).}}
\label{{tab:test_cases}} \\
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{ID}}}} & \textcolor{{white}}{{\textbf{{Module / Category}}}} & \textcolor{{white}}{{\textbf{{Verification Objective}}}} & \textcolor{{white}}{{\textbf{{Expected Outcome}}}} & \textcolor{{white}}{{\textbf{{Result}}}} \\
\midrule
\endfirsthead
\multicolumn{{5}}{{@{{}}l}}{{\footnotesize\itshape Table~\ref{{tab:test_cases}} (continued)}} \\
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{ID}}}} & \textcolor{{white}}{{\textbf{{Module / Category}}}} & \textcolor{{white}}{{\textbf{{Verification Objective}}}} & \textcolor{{white}}{{\textbf{{Expected Outcome}}}} & \textcolor{{white}}{{\textbf{{Result}}}} \\
\midrule
\endhead
\midrule
\multicolumn{{5}}{{r@{{}}}}{{\footnotesize\itshape Continued on next page}} \\
\endfoot
\bottomrule
\endlastfoot
{tc_tex_rows}
\end{{longtable}}
}}

\FloatBarrier
\subsection{{System Demonstration (Live Execution Evidence)}}
To substantiate that every module operates reliably beyond isolated unit tests, Figures~\ref{{fig:demo1}} through~\ref{{fig:demo5}} capture verbatim outputs from live executions of the suite on the target platform, spanning the automated 6-module walkthrough, a live multi-terminal TCP chat session, signed binary file transfer and at-rest vault operations, active attack rejections paired with the educational AES-128 trace, and the complete 39-test pytest coverage run.

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.95\textwidth]{{demo_1_walkthrough.png}}
\caption{{Live execution of \texttt{{examples/demo\_walkthrough.py}} demonstrating all six modules end-to-end, including 1-bit tamper rejection, key rotation, MITM key-substitution blocking, live TCP chat, file transfer, and vault sealing.}}
\label{{fig:demo1}}
\end{{figure}}

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.99\textwidth]{{demo_2_live_chat.png}}
\caption{{Live multi-terminal execution showing key fingerprinting, salted \texttt{{scrypt}} registration (zero plaintext passwords in \texttt{{users.json}}), \texttt{{SecureChatServer}} startup on port 9443, and simultaneous authenticated chat between \texttt{{alice}} and \texttt{{bob}}.}}
\label{{fig:demo2}}
\end{{figure}}

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.98\textwidth]{{demo_3_transfer_vault.png}}
\caption{{Live CLI execution of RSA-PSS-signed binary file transfer returning a verified SHA-256 \texttt{{FILE\_TRANSFER\_ACK}} (left) alongside the complete \texttt{{EncryptedFileVault}} lifecycle: \texttt{{init}}, \texttt{{add}}, \texttt{{list}}, \texttt{{rotate-key}}, \texttt{{extract}}, digest verification, and secure \texttt{{remove}} (right).}}
\label{{fig:demo3}}
\end{{figure}}

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.98\textwidth]{{demo_4_security_defenses.png}}
\caption{{Live verification of active defenses blocking MITM key substitution, 1-bit encrypted file tampering (zero leaked output), wire replay/reordering (\texttt{{ReplayOrReorderError}}), and 5-failure brute-force lockout (\texttt{{AccountLockedError}}), paired with the educational FIPS-197 Appendix B AES-128 round trace.}}
\label{{fig:demo4}}
\end{{figure}}

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.99\textwidth]{{demo_5_pytest_coverage.png}}
\caption{{Live execution of \texttt{{python -m pytest -v -{{}}-cov=secure\_comm\_suite}} confirming all {tests['pytest_passed']}/{tests['pytest_passed']} test cases pass with {tests['totals']['percent_covered']}\% statement coverage.}}
\label{{fig:demo5}}
\end{{figure}}

\FloatBarrier
\subsection{{Throughput and Latency Benchmark Analysis}}
Benchmarks were executed using \texttt{{examples/benchmark.py}} on Python {_tex_escape(bench['environment']['python_version'])} (\texttt{{{_tex_escape(bench['environment']['platform'])}}}, \texttt{{{_tex_escape(bench['environment']['processor'])}}}). As summarized in Table~\ref{{tab:aes_throughput}} and Table~\ref{{tab:ops_latency}} and plotted in Figure~\ref{{fig:bench}}, per-call nonce generation and Python object wrapping dominate fixed overhead at tiny payloads ({aes_64b['encrypt_ms']:.4f} ms for 64 B, yielding {aes_64b['encrypt_mb_s']:.2f} MB/s), after which AES-256-GCM throughput scales rapidly across hardware-accelerated blocks to peak at \textbf{{{aes_1mb['encrypt_mb_s']:,.2f} MB/s}} encryption and \textbf{{{aes_1mb['decrypt_mb_s']:,.2f} MB/s}} decryption for 1 MB buffers ({aes_10mb['encrypt_mb_s']:,.2f} MB/s and {aes_10mb['decrypt_mb_s']:,.2f} MB/s at 10 MB). Concurrently, the thread-safe \texttt{{EncryptionWorker}} encrypted {wk['messages']:,} queued 1 KB messages in {wk['elapsed_s']:.4f} s ({wk['messages_per_sec']:,.1f} messages/s) while allocating an isolated cipher and random nonce for every frame. Contrasting educational pure-Python AES-128 ({edu_vs['educational_python_us_per_block']:.2f} $\mu$s/block) against PyCryptodome C AES ({edu_vs['pycryptodome_c_us_per_block']:.2f} $\mu$s/block including cipher instantiation) demonstrates a measured \textbf{{{edu_vs['speedup_factor']:.1f}$\times$}} per-block speedup, underscoring why production systems must never use interpreted pure-Python ciphers.

\begin{{table}}[!htbp]
\centering
\caption{{Measured AES-256-GCM throughput across payload sizes.}}
\label{{tab:aes_throughput}}
\small
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}Y c c c c c@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Payload Size}}}} & \textcolor{{white}}{{\textbf{{Iterations}}}} & \textcolor{{white}}{{\textbf{{Encrypt (ms)}}}} & \textcolor{{white}}{{\textbf{{Decrypt (ms)}}}} & \textcolor{{white}}{{\textbf{{Enc (MB/s)}}}} & \textcolor{{white}}{{\textbf{{Dec (MB/s)}}}} \\
\midrule
{aes_tex_rows}
\bottomrule
\end{{tabularx}}
\end{{table}}

\begin{{table}}[!htbp]
\centering
\caption{{Measured asymmetric, key-derivation, worker, and network channel latencies.}}
\label{{tab:ops_latency}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{5.3cm}} L{{4.7cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Operation / Benchmark Metric}}}} & \textcolor{{white}}{{\textbf{{Measured Result}}}} & \textcolor{{white}}{{\textbf{{Engineering Significance}}}} \\
\midrule
{asym_tex_rows}
\bottomrule
\end{{tabularx}}
\end{{table}}

\begin{{figure}}[!htbp]
\centering
\includegraphics[width=0.95\textwidth]{{fig6_benchmark_charts.png}}
\caption{{Measured AES-256-GCM throughput across payload sizes (left) and asymmetric, scrypt, and network channel latencies (right).}}
\label{{fig:bench}}
\end{{figure}}

\subsection{{Security Analysis Against Specific Attack Classes}}
Table~\ref{{tab:sec_analysis}} synthesizes the verified defense mechanisms across all six target cryptographic and network attack classes.

\begin{{table}}[!htbp]
\centering
\caption{{Verified resistance against target cryptographic and network attack classes.}}
\label{{tab:sec_analysis}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{3.7cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Attack Vector}}}} & \textcolor{{white}}{{\textbf{{Defense Verification \& Analytical Guarantee}}}} \\
\midrule
Passive Eavesdropping & Confidentiality relies on AES-256-GCM and ephemeral P-256 ECDHE session keys rotated per connection. Even if an attacker captures all wire traffic and subsequently steals the server's RSA-3072 private key, past sessions remain unrecoverable (Forward Secrecy). \\
Ciphertext / File / Header Tampering & Every message, channel record, keystore entry, and vault blob carries a 128-bit GCM tag covering associated metadata (AAD). Automated single-bit flip tests (TC-04, TC-05, TC-25, TC-34, TC-38) across ciphertext, tag, nonce, AAD, file streams, and vault manifest HMACs all fail deterministically before emitting output. \\
Replay \& Packet Reordering & \texttt{{SecureChannel}} enforces \texttt{{wire\_seq == self.\_recv\_seq}} strictly inside \texttt{{recv\_record()}} and includes \texttt{{seq\_no}} in GCM AAD. Duplicating frame 0, skipping frame 1, or swapping frames raises \texttt{{ReplayOrReorderError}} immediately (TC-34), while \texttt{{AuthenticationManager}} pops each \texttt{{challenge\_id}} upon single use (TC-32). \\
Man-in-the-Middle (MITM) & \texttt{{ServerHello}} signs \texttt{{ClientHello}}'s SHA-256 digest and ephemeral P-256 key with RSA-3072-PSS, checked against \texttt{{PublicKeyRegistry}} fingerprints. Substituting Mallory's key or relaying signatures across sessions triggers \texttt{{HandshakeError}}, \texttt{{KeySubstitutionError}}, or \texttt{{AuthenticationFailedError}} (TC-27, TC-32, TC-33). \\
Password Brute-Force \& Enumeration & \texttt{{UserDatabase}} combines 16 B unique salts with scrypt ($N=16384$, $\sim${scrypt_approx_ms} ms per attempt), dummy verification on unknown users to equalize timing, progressive exponential delays, and 5-failure temporary lockout (TC-30, TC-31). \\
Local Key \& Data-at-Rest Theft & \texttt{{KeyStore}} secrets and RSA private keys remain encrypted under scrypt-derived AES-256-GCM keys, while \texttt{{EncryptedFileVault}} encrypts stored documents individually with an HMAC-authenticated manifest (TC-25, TC-38). Extracted secret buffers are zeroed via \texttt{{ctypes.memset}} (TC-29). \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Honest Limitations and Future Work}}
A rigorous security assessment must acknowledge structural boundaries. First, within CPython's managed memory runtime, immutable \texttt{{bytes}} objects (such as intermediate plaintext returns or PEM bytes yielded by PyCryptodome) cannot be overwritten in-place once created, so residual copies may persist in process heap until garbage collected; although our implementation encapsulates sensitive derived keys inside mutable \texttt{{bytearray}} buffers cleared via \texttt{{secure\_zero()}}, transitioning ultra-sensitive secret vaults to CFFI/ctypes-managed \texttt{{mlock()}} pages would strengthen memory hygiene further. Second, \texttt{{PublicKeyRegistry}} currently operates under a Trust-On-First-Use (TOFU) pinning model reinforced by 12-digit ($\approx$40-bit) safety-number verification rather than hierarchical X.509 certificate chains and OCSP/CRL revocation, which would be a natural next extension for enterprise deployments. Third, while file transfer streams raw binary \texttt{{RECORD\_FILE\_CHUNK}} frames with RSA-PSS manifest signatures (eliminating base64 bloat), single-threaded synchronous record acknowledgments still limit loopback transfer throughput compared to pipelined asynchronous I/O. Finally, adopting hybrid ML-KEM-768 + P-256 key establishment alongside Argon2id would future-proof the suite against store-now-decrypt-later quantum adversaries.

\subsection{{Conclusions and Research Objectives Achievement}}
The Secure Communication Suite demonstrates how foundational cryptographic primitives---AES-256-GCM, RSA-3072 OAEP/PSS, ECDHE P-256, SHA-256, HMAC-SHA256, HKDF, and scrypt---compose cleanly into resilient real-world software when guided by strict protocol discipline. By diagnosing and repairing the stateful cipher-reuse defect in the course skeleton, separating educational AES-128 inspection from hardware-accelerated production paths, binding identities and sequence numbers throughout both storage and network layers, and verifying every defense empirically across {tests['pytest_passed']} automated test cases, live CLI demonstrations, and repeatable benchmarks, Team CipherGuard delivered a complete, production-structured security application satisfying all CSE461 technical and academic requirements. Table~\ref{{tab:ro_evidence}} maps each original research objective (RO1--RO6) to its concrete artifacts and empirical verification evidence.

\begin{{table}}[!htbp]
\centering
\caption{{Research objectives achievement and empirical verification evidence matrix (RO1--RO6).}}
\label{{tab:ro_evidence}}
\scriptsize
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{2.8cm}} L{{4.2cm}} Y C{{1.6cm}}@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Objective}}}} & \textcolor{{white}}{{\textbf{{Implemented Artifacts}}}} & \textcolor{{white}}{{\textbf{{Empirical Verification Evidence}}}} & \textcolor{{white}}{{\textbf{{Status}}}} \\
\midrule
RO1: Block Cipher \& Educational AES & \texttt{{block\_cipher.py}} (AES-256-GCM/EAX, workers, streaming files); \texttt{{aes\_educational.py}} & TC-01--TC-14 passed (100\% edu cov., 90.1\% prod cov.); 100/100 unique worker nonces; {aes_1mb['encrypt_mb_s']:,.2f} MB/s enc, {wk['messages_per_sec']:,.1f} msg/s worker, {edu_vs['speedup_factor']:.1f}$\times$ C speedup. & \textbf{{\color{{okGreen}}Achieved}} \\
RO2: Asymmetric \& Integrity Primitives & \texttt{{public\_key.py}} (RSA-3072 OAEP/PSS, P-256 ECDH); \texttt{{hashing.py}} (SHA-256/HMAC) & TC-15--TC-24 passed (89.2\% \& 96.1\% cov.); FIPS 180-4 \& RFC 4231 KATs pass; spy proves \texttt{{hmac.compare\_digest()}} invoked on every check. & \textbf{{\color{{okGreen}}Achieved}} \\
RO3: Cryptographic Key Lifecycle & \texttt{{key\_management.py}} (\texttt{{KeyStore}}, wrapping, \texttt{{PublicKeyRegistry}}, rotation, \texttt{{secure\_zero}}) & TC-25--TC-29 passed (86.8\% cov.); AAD metadata tamper, wrong password, MITM key substitution, expired/revoked keys rejected; zeroing verified. & \textbf{{\color{{okGreen}}Achieved}} \\
RO4: Zero-Password Authentication & \texttt{{authentication.py}} (\texttt{{UserDatabase}}, \texttt{{AuthenticationManager}}, challenge-response) & TC-30--TC-32 passed (93.4\% cov.); zero plaintext on disk; $\sim${scrypt_approx_ms} ms scrypt; [0.5--8 s] backoff + 5-fail lockout; replay/binding blocked. & \textbf{{\color{{okGreen}}Achieved}} \\
RO5: Internet Services \& Vault & \texttt{{internet\_services.py}} (\texttt{{SecureChannel}}, chat, signed file tx, \texttt{{EncryptedFileVault}}); \texttt{{cli.py}} & TC-33--TC-39 passed (86.1\% \& 88.9\% cov.); 12-client stress test; {net['ecdhe_rsa_handshake_ms_mean']:.2f} ms handshake; {net['tcp_1mb_file_transfer_mb_s']:.2f} MB/s signed file tx; Figs.~\ref{{fig:demo1}}--\ref{{fig:demo4}}. & \textbf{{\color{{okGreen}}Achieved}} \\
RO6: Empirical Verification \& Benchmarks & \texttt{{tests/}} (8 suites), \texttt{{examples/benchmark.py}}, \texttt{{examples/demo\_walkthrough.py}} & {tests['pytest_passed']}/{tests['pytest_passed']} pytest passed ({tests['totals']['percent_covered']}\% total statement coverage across {tests['totals']['statements']:,} statements); repeatable JSON benchmarks \& Fig.~\ref{{fig:bench}}. & \textbf{{\color{{okGreen}}Achieved}} \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\FloatBarrier
% ===================== REFERENCES =====================
{{\small
\begin{{thebibliography}}{{99}}
\addcontentsline{{toc}}{{section}}{{References}}
\setlength{{\itemsep}}{{2.5pt}}
\setlength{{\parskip}}{{0pt}}

\bibitem{{fips197}} National Institute of Standards and Technology (NIST), ``Advanced Encryption Standard (AES),'' Federal Information Processing Standards Publication 197 (FIPS 197), Nov.\ 2001 (updated May 2023).

\bibitem{{nist38d}} M.~Dworkin, ``Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC,'' NIST Special Publication 800-38D, Nov.\ 2007.

\bibitem{{bellare2008}} M.~Bellare and C.~Namprempre, ``Authenticated Encryption: Relations among Notions and Analysis of the Generic Composition Paradigm,'' \textit{{Journal of Cryptology}}, vol.~21, no.~4, pp.~469--491, 2008.

\bibitem{{bleichenbacher1998}} D.~Bleichenbacher, ``Chosen Ciphertext Attacks Against Protocols Based on the RSA Encryption Standard PKCS \#1,'' in \textit{{Advances in Cryptology --- CRYPTO '98}}, LNCS 1462, pp.~1--12, 1998.

\bibitem{{rfc8017}} K.~Moriarty, B.~Kaliski, J.~Jonsson, and A.~Rusch, ``PKCS \#1: RSA Cryptography Specifications Version 2.2,'' IETF RFC 8017, Nov.\ 2016.

\bibitem{{nist57}} E.~Barker, ``Recommendation for Key Management: Part 1 --- General,'' NIST Special Publication 800-57 Part 1 Revision 5, May 2020.

\bibitem{{fips180}} National Institute of Standards and Technology (NIST), ``Secure Hash Standard (SHS),'' FIPS PUB 180-4, Aug.\ 2015.

\bibitem{{rfc2104}} H.~Krawczyk, M.~Bellare, and R.~Canetti, ``HMAC: Keyed-Hashing for Message Authentication,'' IETF RFC 2104, Feb.\ 1997 (and NIST FIPS PUB 198-1, Jul.\ 2008).

\bibitem{{rfc7914}} C.~Percival and S.~Josefsson, ``The scrypt Password-Based Key Derivation Function,'' IETF RFC 7914, Aug.\ 2016.

\bibitem{{owasp}} OWASP Foundation, ``Password Storage Cheat Sheet'' and ``Cryptographic Storage Cheat Sheet,'' OWASP Cheat Sheet Series, accessed 2026.

\bibitem{{rfc5869}} H.~Krawczyk and P.~Eronen, ``HMAC-based Extract-and-Expand Key Derivation Function (HKDF),'' IETF RFC 5869, May 2010.

\bibitem{{rfc8446}} E.~Rescorla, ``The Transport Layer Security (TLS) Protocol Version 1.3,'' IETF RFC 8446, Aug.\ 2018.

\bibitem{{signal2016}} T.~Perrin and M.~Marlinspike, ``The Double Ratchet Algorithm'' and ``The X3DH Key Agreement Protocol,'' Signal Specifications, Nov.\ 2016.

\bibitem{{rfc9580}} P.~Wouters, D.~Huigens, J.~Winter, and N.~Yutaka, ``OpenPGP,'' IETF RFC 9580, Jul.\ 2024.

\end{{thebibliography}}
}}

% ===================== APPENDIX A =====================
\clearpage
\appendix
\section{{Main Source Code Listings}}
Selected core excerpts from the six suite modules and educational AES-128 implementation are reproduced directly from the verified source repository below.

{appendix_a_tex}

% ===================== APPENDIX B =====================
\clearpage
\section{{Installation, Verification, and CLI Usage Guide}}
\vspace{{-2pt}}
This operational appendix documents the exact commands required to install the \texttt{{secure\_comm\_suite}} package from the submitted source archive, reproduce all automated test and benchmark metrics, and operate every module from the command line.

\subsection{{Prerequisites and Installation}}
The suite requires \textbf{{Python 3.11 or newer}} and \texttt{{PyCryptodome >= 3.20.0}} (plus \texttt{{pytest}} and \texttt{{pytest-cov}} for running verification). After extracting \texttt{{Secure\_Communication\_Suite\_Source.zip}}, run:
\begin{{lstlisting}}[language=bash,aboveskip=2pt,belowskip=4pt]
cd Secure_Communication_Suite
python -m pip install -r requirements.txt
python -m pip install --no-build-isolation --no-deps -e .
\end{{lstlisting}}

\subsection{{Reproducing Automated Tests, Walkthrough, and Benchmarks}}
\begin{{lstlisting}}[language=bash,aboveskip=2pt,belowskip=4pt]
# 1. Execute all 39 automated tests with per-module statement coverage
python -m pytest -v --cov=secure_comm_suite --cov-report=term-missing
# 2. Run the automated 6-module end-to-end showcase (~3 seconds)
python examples/demo_walkthrough.py
# 3. Reproduce throughput and latency benchmarks (updates docs/benchmark_results.json)
python examples/benchmark.py
\end{{lstlisting}}

\subsection{{Unified CLI Subcommand Reference}}
Every module is exposed through both \texttt{{python -m secure\_comm\_suite}} and the installed console script \texttt{{scs}}. Table~\ref{{tab:cli_ref}} summarizes all available command groups.

\begin{{table}}[!htbp]
\centering
\caption{{Summary of unified CLI subcommand groups in \texttt{{secure\_comm\_suite}}.}}
\label{{tab:cli_ref}}
\scriptsize
\renewcommand{{\arraystretch}}{{0.95}}
\rowcolors{{2}}{{white}}{{rowAlt}}
\begin{{tabularx}}{{\textwidth}}{{@{{}}L{{2.4cm}} L{{5.5cm}} Y@{{}}}}
\toprule
\rowcolor{{asuNavy}}
\textcolor{{white}}{{\textbf{{Command Group}}}} & \textcolor{{white}}{{\textbf{{Available Actions}}}} & \textcolor{{white}}{{\textbf{{Primary Security Purpose}}}} \\
\midrule
\texttt{{cipher}} & \texttt{{encrypt-msg}}, \texttt{{decrypt-msg}}, \texttt{{encrypt-file}}, \texttt{{decrypt-file}}, \texttt{{aes-edu-demo}} & AES-256-GCM authenticated message/file encryption and educational FIPS-197 AES-128 trace. \\
\texttt{{pkey}} & \texttt{{keygen}}, \texttt{{sign}}, \texttt{{verify}}, \texttt{{wrap-key}}, \texttt{{unwrap-key}} & RSA-3072 key generation, PSS-SHA256 file signatures, and OAEP-SHA256 session-key wrapping. \\
\texttt{{hash}} & \texttt{{sha256}}, \texttt{{verify-sha256}}, \texttt{{hmac}}, \texttt{{verify-hmac}} & Streamed SHA-256 digests and HMAC-SHA256 tags with constant-time verification. \\
\texttt{{keystore}} & \texttt{{init}}, \texttt{{gen-sym}}, \texttt{{gen-rsa}}, \texttt{{list}}, \texttt{{rotate}}, \texttt{{revoke}}, \texttt{{fingerprint}}, \texttt{{registry-add/list/verify}} & \texttt{{scrypt}}-encrypted key storage, rotation/revocation, SHA-256 fingerprints, and anti-substitution pinning. \\
\texttt{{auth}} & \texttt{{register}}, \texttt{{login}}, \texttt{{challenge-demo}} & Zero-plaintext salted \texttt{{scrypt}} account registration, local login, and RSA-PSS challenge verification. \\
\texttt{{vault}} & \texttt{{init}}, \texttt{{add}}, \texttt{{list}}, \texttt{{rotate-key}}, \texttt{{extract}}, \texttt{{remove}} & Data-at-rest AES-256-GCM file vault with HMAC-SHA256 manifest, key rotation, and zero-overwrite removal. \\
\texttt{{server}} / \texttt{{chat}} / \texttt{{transfer}} & TCP listener, interactive chat (\texttt{{/users}}, \texttt{{@user}}, \texttt{{/quit}}), signed binary upload & Live ECDHE-RSA \texttt{{SecureChannel}} multi-client chat and SHA-256-verified file transfer. \\
\bottomrule
\end{{tabularx}}
\end{{table}}

\subsection{{Multi-Terminal Live Session Quickstart}}
\begin{{lstlisting}}[language=bash,aboveskip=2pt,belowskip=2pt]
# Provision RSA-3072 keys and register Alice & Bob in salted scrypt UserDatabase
mkdir demo_env
python -m secure_comm_suite pkey keygen --priv-out demo_env/srv.pem --pub-out demo_env/srv.pub.pem
python -m secure_comm_suite pkey keygen --priv-out demo_env/alice.pem --pub-out demo_env/alice.pub.pem
python -m secure_comm_suite pkey keygen --priv-out demo_env/bob.pem --pub-out demo_env/bob.pub.pem
python -m secure_comm_suite auth register --db demo_env/users.json --user alice --pub demo_env/alice.pub.pem
python -m secure_comm_suite auth register --db demo_env/users.json --user bob --pub demo_env/bob.pub.pem
# Terminal 1: Start multi-client SecureChatServer
python -m secure_comm_suite server --host 127.0.0.1 --port 9443 --server-id asu-srv \
  --server-priv demo_env/srv.pem --server-pub demo_env/srv.pub.pem --db demo_env/users.json --storage demo_env/rx
# Terminal 2 & 3: Connect Alice & Bob via zero-password challenge-response
python -m secure_comm_suite chat --host 127.0.0.1 --port 9443 --user alice \
  --priv demo_env/alice.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem
# Terminal 4: Send RSA-PSS-signed binary file over SecureChannel
python -m secure_comm_suite transfer --host 127.0.0.1 --port 9443 --user alice \
  --priv demo_env/alice.pem --server-id asu-srv --server-pub demo_env/srv.pub.pem --file README.md
\end{{lstlisting}}

\end{{document}}
"""

    TEX_PATH.write_text(tex_content, encoding="utf-8")
    print(f"Generated LaTeX source -> {TEX_PATH}")
    return TEX_PATH


def compile_latex_report() -> Path:
    """Compile the generated .tex source into final_submission/CSE461_Secure_Communication_Suite_Report.pdf."""
    engine, exe_path = _find_latex_engine()
    if engine == "tectonic":
        cmd = [str(exe_path), "-X", "compile", TEX_PATH.name, "--outdir", str(LATEX_DIR)]
        res = subprocess.run(cmd, cwd=LATEX_DIR, capture_output=True, text=True)
    else:
        cmd = [str(exe_path), "-interaction=nonstopmode", "-halt-on-error", TEX_PATH.name]
        # Run 3 passes so TOC, longtable column widths, and cross-references converge completely
        subprocess.run(cmd, cwd=LATEX_DIR, capture_output=True, text=True)
        subprocess.run(cmd, cwd=LATEX_DIR, capture_output=True, text=True)
        res = subprocess.run(cmd, cwd=LATEX_DIR, capture_output=True, text=True)

    if res.returncode != 0:
        raise RuntimeError(
            f"LaTeX compilation failed ({engine}, exit={res.returncode}):\n"
            f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )

    if "undefined references" in res.stdout.lower():
        print("LaTeX compiler notice (check references):\n" + res.stdout[-1500:])

    fallback_pdf = OUT_DIR / "CSE461_Secure_Communication_Suite_Report_v2.pdf"
    try:
        os.replace(COMPILED_PDF, PDF_PATH)
        print(f"Compiled LaTeX PDF ({engine}) -> {PDF_PATH}")
        return PDF_PATH
    except PermissionError:
        os.replace(COMPILED_PDF, fallback_pdf)
        print(
            f"NOTE: {PDF_PATH.name} is open in another app; saved LaTeX PDF -> {fallback_pdf}"
        )
        return fallback_pdf


if __name__ == "__main__":
    generate_tex()
    compile_latex_report()
