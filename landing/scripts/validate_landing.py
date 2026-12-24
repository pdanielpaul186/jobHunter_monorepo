#!/usr/bin/env python3
"""CI checks for static landing pages: internal links and install doc keywords."""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LANDING = REPO_ROOT / "landing"

HREF_RE = re.compile(r"""href=["']([^"'#]+)""")

REQUIRED_INSTALL_TERMS = (
    "JOBHUNTER_IMAGE_TAG",
    "ADMIN_EMAIL",
    "ADMIN_PASSWORD",
    "docker compose pull backend worker frontend",
)

DOC_PATH_RE = re.compile(r"""data-jh-doc-path=["']([^"']+)""")


def main() -> int:
    errors: list[str] = []
    html_pages = sorted(LANDING.glob("*.html"))
    if not html_pages:
        errors.append("no landing/*.html pages found")

    for required in (
        "robots.txt",
        "sitemap.xml",
        "assets/favicon.svg",
        "assets/og-preview.png",
        "assets/apple-touch-icon.png",
        "js/docs.js",
        "js/preview-tabs.js",
    ):
        if not (LANDING / required).is_file():
            errors.append(f"missing landing/{required}")

    for page in html_pages:
        text = page.read_text(encoding="utf-8")
        for match in HREF_RE.finditer(text):
            href = match.group(1).strip()
            if href.startswith(("http://", "https://", "mailto:")):
                continue
            if href.startswith("javascript:"):
                errors.append(f"{page.name}: forbidden href {href!r}")
                continue
            target = (LANDING / href).resolve()
            try:
                target.relative_to(LANDING.resolve())
            except ValueError:
                errors.append(f"{page.name}: href escapes landing/: {href!r}")
                continue
            if not target.is_file():
                errors.append(f"{page.name}: missing target for href={href!r}")

        for match in DOC_PATH_RE.finditer(text):
            rel = match.group(1).strip()
            if ".." in rel or rel.startswith("/"):
                errors.append(f"{page.name}: unsafe data-jh-doc-path={rel!r}")
                continue
            if not (REPO_ROOT / rel).is_file():
                errors.append(f"{page.name}: doc path not in repo: {rel!r}")

    install = LANDING / "installation.html"
    if install.is_file():
        body = install.read_text(encoding="utf-8")
        for term in REQUIRED_INSTALL_TERMS:
            if term not in body:
                errors.append(f"installation.html missing expected term: {term!r}")

    env_example = REPO_ROOT / ".env.example"
    if env_example.is_file():
        env_text = env_example.read_text(encoding="utf-8")
        for key in ("JOBHUNTER_IMAGE_TAG", "ADMIN_EMAIL", "ADMIN_PASSWORD"):
            if key not in env_text:
                errors.append(f".env.example missing {key} referenced in install docs")

    if errors:
        for err in errors:
            print(err, file=sys.stderr)
        return 1

    print(f"landing validation OK ({len(html_pages)} page(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())