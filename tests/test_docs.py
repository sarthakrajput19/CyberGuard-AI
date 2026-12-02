"""The README and the interactive guide are part of the product, so they are tested like code.

These checks need no network and no browser: every picture they use must exist, every in-page link
must land somewhere, no placeholder may be left behind, and the facts they state about the project
(version, number of pictures, settings) must match the project itself.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from backend import __version__

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
GUIDE = ROOT / "docs" / "guide.html"
SCREENS = ROOT / "docs" / "images" / "screens"
DIAGRAMS = ROOT / "docs" / "images" / "diagrams"
PAGES = ["overview", "live", "traffic-explore", "traffic-data", "detection", "threats", "reports", "settings"]


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def slug(heading: str) -> str:
    """GitHub's rule for heading anchors: lower case, drop punctuation, spaces become hyphens."""
    heading = re.sub(r"<[^>]+>", "", heading).strip().lower()
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", heading))


def readme_images() -> set[str]:
    source = text(README)
    found = set(re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", source))
    found |= set(re.findall(r'(?:src|srcset)="([^"]+)"', source))
    return found


def test_the_documentation_files_exist():
    assert README.is_file() and GUIDE.is_file()
    assert (ROOT / "docs" / "images" / "hero.png").is_file()


def test_every_picture_the_readme_uses_exists():
    images = readme_images()
    assert len(images) >= 27, "the README is expected to embed the hero, 16 screenshots and 10 diagrams"
    missing = sorted(i for i in images if not i.startswith("http") and not (ROOT / i).is_file())
    assert not missing, missing


def test_every_screenshot_and_diagram_is_used_by_the_readme_and_the_guide():
    readme, guide = text(README), text(GUIDE)
    for page in PAGES:
        for mode in ("dark", "light"):
            name = f"{page}-{mode}.png"
            assert (SCREENS / name).is_file(), name
            assert f"docs/images/screens/{name}" in readme, f"README does not show {name}"
        assert f'["{page}",' in guide, f"the guide gallery does not list {page}"
    for svg in sorted(DIAGRAMS.glob("*.svg")):
        assert f"docs/images/diagrams/{svg.name}" in readme, f"README does not show {svg.name}"
        assert f'["{svg.stem}",' in guide, f"the guide does not list {svg.name}"


def guide_names(block: str) -> list[str]:
    """The first string of each row in one of the guide's picture lists (SHOTS or DIAGRAMS)."""
    guide = text(GUIDE)
    start = guide.index(f"var {block} = [")
    return re.findall(r'^\s*\["([a-z-]+)", "', guide[start : guide.index("];", start)], flags=re.MULTILINE)


def test_the_guide_refers_only_to_pictures_that_exist():
    assert guide_names("SHOTS") == PAGES
    assert sorted(guide_names("DIAGRAMS")) == sorted(p.stem for p in DIAGRAMS.glob("*.svg"))
    for page in guide_names("SHOTS"):
        assert all((SCREENS / f"{page}-{m}.png").is_file() for m in ("dark", "light")), page
    for direct in re.findall(r'src="(images/[^"]+)"', text(GUIDE)):
        assert (ROOT / "docs" / direct).is_file(), direct


def test_the_picture_counts_in_the_text_match_the_folders():
    readme = text(README)
    screens, diagrams = len(list(SCREENS.glob("*.png"))), len(list(DIAGRAMS.glob("*.svg")))
    assert (screens, diagrams) == (16, 10)
    assert "16 screenshots" in readme and "10 diagrams" in readme
    assert "16 screenshots" in text(GUIDE) and "10 diagrams" in text(GUIDE)


@pytest.mark.parametrize("path", sorted(DIAGRAMS.glob("*.svg")), ids=lambda p: p.name)
def test_each_diagram_is_valid_xml_without_scripts_or_external_files(path):
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    assert root.tag.endswith("svg")
    source = path.read_text(encoding="utf-8").lower()
    assert "<script" not in source and "href=\"http" not in source and "xlink:href" not in source


def test_every_in_page_link_in_the_readme_lands_on_a_heading():
    source = text(README)
    headings = {slug(h) for h in re.findall(r"^#{1,6}\s+(.+)$", source, flags=re.MULTILINE)}
    links = set(re.findall(r"\]\(#([^)]+)\)", source)) | set(re.findall(r'href="#([^"]+)"', source))
    assert len(links) >= 12
    broken = sorted(link for link in links if link not in headings)
    assert not broken, broken


def test_no_placeholder_is_left_in_the_documentation():
    for path in (README, GUIDE):
        assert "@@" not in text(path), f"{path.name} still has an unfilled placeholder"


def test_the_readme_states_the_current_version():
    assert __version__ == "3.3.1"
    assert f"Version {__version__}" in text(README)
    assert f"v{__version__}" in text(GUIDE)


def test_every_setting_the_code_reads_is_documented_in_both_places() -> None:
    used: set[str] = set()
    for folder in ("backend", "frontend"):
        for path in (ROOT / folder).rglob("*.py"):
            used |= set(re.findall(r"CYBERGUARD_[A-Z_]+", text(path)))
    assert used, "no settings found, the scan is broken"
    for variable in sorted(used):
        assert variable in text(README), f"README does not document {variable}"
        assert variable in text(GUIDE), f"the guide does not document {variable}"


def test_the_guide_is_one_self_contained_file():
    guide = text(GUIDE)
    assert not re.search(r"<script[^>]+src=", guide), "the guide must not load scripts"
    assert not re.search(r'<link[^>]+href="http', guide), "the guide must not load stylesheets"
    assert not re.search(r"""(?:src|href)=["']//""", guide)
    assert "@import" not in guide and "url(http" not in guide
    for link in re.findall(r'<a [^>]*target="_blank"[^>]*>', guide):
        assert "noopener" in link, link


def test_the_readme_does_not_claim_a_browser_check_it_did_not_run():
    readme = text(README).lower()
    # The honest wording must stay: screenshots are previews, and the real Streamlit page was not seen.
    assert "previews" in readme and "not captures of a running app" in readme
    assert "not executed" in readme and "real streamlit page" in readme
