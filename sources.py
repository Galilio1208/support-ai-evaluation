"""Extract the selected answer paragraphs, or audit the live agency pages.

Network access is opt-in. A difference never overwrites a benchmark input.
"""
import csv
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
CORPUS = ROOT / "data/sources.csv"


class AgencyPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.field = None
        self.paragraphs = []
        self.title = ""
        self.date = ""

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.inside = True
        if not self.inside:
            return
        if tag in ("p", "h1"):
            self.field, self.chunks = tag, []
        if tag == "time" and not self.date:
            self.date = dict(attrs).get("datetime", "")

    def handle_data(self, value):
        if self.inside and self.field:
            self.chunks.append(value)

    def handle_endtag(self, tag):
        if tag == "main":
            self.inside = False
        if tag == self.field:
            text = " ".join("".join(self.chunks).split())
            if tag == "p":
                self.paragraphs.append(text)
            else:
                self.title = text
            self.field = None


def extract(html, count):
    parser = AgencyPage()
    parser.feed(html)
    if not parser.title or not parser.date or len(parser.paragraphs) < count:
        raise ValueError("Unexpected article structure")
    return parser.title, parser.date, " ".join(parser.paragraphs[:count])


def documents():
    with CORPUS.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


if __name__ == "__main__":
    changes = []
    for doc in documents():
        if not doc["url"].startswith("https://www.consumerfinance.gov/ask-cfpb/"):
            raise ValueError("Unexpected source")
        with urlopen(doc["url"], timeout=15) as response:
            now = extract(response.read().decode(), int(doc["paragraphs"]))
            if now != (doc["title"], doc["reviewed"], doc["excerpt"]) or response.geturl() != doc["url"]:
                changes.append(doc["doc_id"])
    if changes:
        raise SystemExit("Recheck articles " + ", ".join(changes))
    print("All pinned excerpts agree with the agency pages.")
