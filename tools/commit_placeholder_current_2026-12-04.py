#!/usr/bin/env python3
"""One-time catch-up for the three pages whose current version the court
dates 01/01/0001 AFTER a closed dated history (JT ruling 2026-12-04):

    ndrct/6-5          RULE 6.5 [REPEALED]            prior text obsolete 03/01/2005
    ndrprocr/17        SECTION 17. TITLE AND CITATION  prior text obsolete 08/01/1998
    ndrlocalctpr/15    SECTION 15. TITLE AND CITATION  prior text obsolete 08/01/1998

Until 2026-12-04 the extractor dropped the placeholder row, so the mirror file
for each is the OBSOLETE text (it begins "**Obsolete Date:**"). The extractor
now returns the placeholder row as the current version with an INFERRED date
(the prior version's Obsolete Date). The weekly update would commit Proc. R. 17
and Local Ct. P.R. 15 by itself, but would file Rule 6.5 as a "silent
correction" because the court dates its old text effective AND obsolete on the
same day; this commits all three the same way, once.

Gates per page, before anything is written:
  * the page's last version is current, placeholder-dated and date_inferred;
  * the mirror file at HEAD is word-for-word the page's last DATED version
    (so no version between them is missing);
  * the current page's text differs from it.

Dry run by default; --apply commits to the combined mirror.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from src.git.git_version_manager import GitVersionManager, INFERRED_SUBJECT  # noqa: E402
from src.orchestrator.update_orchestrator import UpdateOrchestrator  # noqa: E402

BASE = "https://www.ndcourts.gov/legal-resources/rules/"
PAGES = ("ndrct/6-5", "ndrprocr/17", "ndrlocalctpr/15")


def words(s: str) -> list[str]:
    return re.findall(r"\w+", (s or "").lower())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    orch = UpdateOrchestrator(str(ROOT / "config.yaml"))
    plan = []
    for slug in PAGES:
        cat = slug.split("/")[0]
        url = BASE + slug
        r = orch.session.get(url, timeout=30)
        r.raise_for_status()
        vh = orch.version_extractor.extract_version_history(r.text, url)
        cur, prior = vh.versions[-1], vh.versions[-2]
        assert cur.is_current and cur.date_inferred and not cur.date_unpublished, slug
        assert not prior.date_inferred and prior.obsolete_date == cur.effective_date, slug
        gm = GitVersionManager(repo_dir=orch.git_base_dir, author_name=orch.git_author_name,
                               author_email=orch.git_author_email, logger=None, category_prefix=cat)
        local = gm.get_current_file_content(vh.rule_number)
        assert local is not None and "**Obsolete Date:**" in local, slug
        time.sleep(1.0)
        prior_c = orch.version_fetcher.fetch_version(prior, vh)
        time.sleep(1.0)
        cur_c = orch.version_fetcher.fetch_version(cur, vh)
        assert prior_c and cur_c, slug
        assert words(local) == words(prior_c.markdown), f"{slug}: mirror HEAD is not the page's last dated version"
        assert words(cur_c.markdown) != words(local), f"{slug}: current page equals the mirror"
        assert cur_c.date_inferred, slug
        plan.append((slug, gm, vh, prior, cur, cur_c))
        print(f"\n{slug}  rule {vh.rule_number}  ->  Rule {vh.rule_number}: Update effective "
              f"{cur.effective_date:%B %d, %Y} {INFERRED_SUBJECT}")
        print(f"  prior version: {prior.effective_date} – {prior.obsolete_date}  (mirror HEAD matches it word for word)")
        print(f"  local date now: {gm.get_rule_effective_date(vh.rule_number)}")
        print("  new file:")
        for ln in cur_c.markdown.strip().splitlines():
            print("    | " + ln[:150])
    if not a.apply:
        print("\ndry run; --apply to commit")
        return 0
    for slug, gm, vh, prior, cur, cur_c in plan:
        ok = gm.commit_rule_version(rule_number=vh.rule_number, markdown_content=cur_c.markdown,
                                    effective_date=cur.effective_date, rule_title=cur_c.rule_title,
                                    commit_body="", url=cur_c.url, is_current=True, date_inferred=True)
        assert ok, slug
        assert gm.get_rule_effective_date(vh.rule_number) == cur.effective_date, slug
        assert gm.get_current_file_content(vh.rule_number) == cur_c.markdown, slug
        print(f"committed {slug}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
