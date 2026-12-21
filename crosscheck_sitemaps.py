"""Fail the run when the two sitemap generators disagree.

final_auto_post.py writes sitemap.xml from the scraper side, and gen_static_pages_fixed.py writes
sitemap-main.xml from the page side. They used to drift apart (one kept expired job posts, the other
did not), and whichever ran last won, which silently dropped 40 URLs from the sitemap. This compares
the two URL sets in the same run and stops the publish when they differ.
"""
import re
import sys


def locs(path):
    with open(path, encoding="utf-8") as f:
        return set(re.findall(r"<loc>([^<]+)</loc>", f.read()))


def main():
    scraper = locs("sitemap.xml")
    pages = locs("/tmp/sitecheck/sitemap-main.xml")
    if scraper != pages:
        print("::error title=Sitemap generators disagree::The scraper generator and the page generator "
              "produced different sitemap-main URL sets, so nothing was published. Fix the rules in both "
              "generators before the next run.")
        print("only in the scraper generator:", sorted(scraper - pages)[:20])
        print("only in the page generator:", sorted(pages - scraper)[:20])
        return 1
    print("Sitemap cross-check passed, both generators agree on", len(scraper), "urls")
    return 0


if __name__ == "__main__":
    sys.exit(main())
