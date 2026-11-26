"""Scrape books.toscrape.com into a SQLite database.

Uses only the Python standard library, so there is nothing to install.

    python scraper/scrape.py                     # writes data/books.db
    python scraper/scrape.py --db other.db       # somewhere else
    python scraper/scrape.py --base-url http://localhost:8000/   # a local copy (tests)

How it works:
  1. Read the 50 categories from the sidebar of the home page.
  2. Open each category and follow its "next" pages to collect book links.
  3. Open every book page for the details (UPC, stock count, description...).
  4. Replace the books in the database in one transaction and log the run.

books.toscrape.com is a sandbox made for scraping practice (it has no
robots.txt). The scraper still identifies itself and keeps to a few
requests at a time.
"""

import argparse
import concurrent.futures
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.parse import urljoin

BASE_URL = "https://books.toscrape.com/"
USER_AGENT = "Project_Book course scraper (+https://github.com/zsigmondabel40/Project_Book)"
WORKERS = 4          # book pages fetched at the same time
MIN_BOOKS = 900      # safety guard: fewer than this means something broke
RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE,
    url   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS books (
    upc          TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    category_id  INTEGER NOT NULL REFERENCES categories(id),
    price_gbp    REAL NOT NULL,
    rating       INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    stock        INTEGER NOT NULL,
    description  TEXT,
    url          TEXT NOT NULL,
    image_url    TEXT
);

CREATE INDEX IF NOT EXISTS books_by_category ON books(category_id);
CREATE INDEX IF NOT EXISTS books_by_price ON books(price_gbp);

CREATE TABLE IF NOT EXISTS scrape_runs (
    id           INTEGER PRIMARY KEY,
    started_at   TEXT NOT NULL,
    finished_at  TEXT NOT NULL,
    source       TEXT NOT NULL,
    categories   INTEGER NOT NULL,
    books        INTEGER NOT NULL
);
"""


# ---------------------------------------------------------------------------
# A very small HTML tree, built with the standard library's HTMLParser
# ---------------------------------------------------------------------------

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
             "link", "meta", "source", "track", "wbr"}


class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag = tag
        self.attrs = dict(attrs)
        self.parent = parent
        self.children = []   # child elements only
        self.content = []    # child elements and text, in document order

    @property
    def classes(self):
        return (self.attrs.get("class") or "").split()

    def text(self):
        """All text inside this element, with whitespace collapsed."""
        parts = []

        def gather(node):
            for item in node.content:
                if isinstance(item, str):
                    parts.append(item)
                else:
                    gather(item)

        gather(self)
        return " ".join(" ".join(parts).split())

    def find_all(self, tag=None, cls=None, id=None):
        found = []
        for child in self.children:
            if ((tag is None or child.tag == tag)
                    and (cls is None or cls in child.classes)
                    and (id is None or child.attrs.get("id") == id)):
                found.append(child)
            found.extend(child.find_all(tag, cls, id))
        return found

    def find(self, tag=None, cls=None, id=None):
        results = self.find_all(tag, cls, id)
        return results[0] if results else None


class TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document", [])
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.current)
        self.current.children.append(node)
        self.current.content.append(node)
        if tag not in VOID_TAGS:
            self.current = node

    def handle_endtag(self, tag):
        # Walk up to the matching open tag (tolerates unclosed elements).
        node = self.current
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.current = node.parent

    def handle_data(self, data):
        self.current.content.append(data)


def parse_html(html):
    builder = TreeBuilder()
    builder.feed(html)
    return builder.root


# ---------------------------------------------------------------------------
# Page parsers (pure functions: HTML text in, Python data out)
# ---------------------------------------------------------------------------

def parse_price(text):
    """'£51.77' -> 51.77"""
    match = re.search(r"(\d+(?:\.\d+)?)", text or "")
    if not match:
        raise ValueError(f"No price in {text!r}")
    return float(match.group(1))


def parse_rating(node):
    """<p class="star-rating Three"> -> 3"""
    for cls in node.classes:
        if cls in RATING_WORDS:
            return RATING_WORDS[cls]
    raise ValueError(f"No rating in classes {node.classes}")


def parse_stock(text):
    """'In stock (22 available)' -> 22, 'Out of stock' -> 0"""
    match = re.search(r"\((\d+) available\)", text or "")
    if match:
        return int(match.group(1))
    return 0 if "out of stock" in (text or "").lower() else 1


def parse_categories(html, page_url):
    """Home page sidebar -> [(name, absolute url), ...] without the 'Books' root."""
    tree = parse_html(html)
    sidebar = tree.find("div", cls="side_categories")
    if sidebar is None:
        raise ValueError("Category sidebar not found")
    nested = sidebar.find("ul").find("ul")
    return [(a.text(), urljoin(page_url, a.attrs["href"]))
            for a in nested.find_all("a")]


def parse_listing(html, page_url):
    """Category page -> (book urls on this page, next page url or None)."""
    tree = parse_html(html)
    links = []
    for pod in tree.find_all("article", cls="product_pod"):
        link = pod.find("h3").find("a")
        links.append(urljoin(page_url, link.attrs["href"]))
    next_item = tree.find("li", cls="next")
    next_url = urljoin(page_url, next_item.find("a").attrs["href"]) if next_item else None
    return links, next_url


def parse_book(html, page_url):
    """Book page -> dict with every field the database stores."""
    tree = parse_html(html)
    main = tree.find("div", cls="product_main")
    if main is None:
        raise ValueError(f"Not a book page: {page_url}")

    table = {}
    for row in tree.find("table", cls="table-striped").find_all("tr"):
        table[row.find("th").text()] = row.find("td").text()

    crumbs = tree.find("ul", cls="breadcrumb").find_all("li")
    description = None
    heading = tree.find("div", id="product_description")
    if heading is not None:
        siblings = heading.parent.children
        after = siblings[siblings.index(heading) + 1:]
        paragraph = next((n for n in after if n.tag == "p"), None)
        description = paragraph.text() if paragraph else None
        if description:
            # The shop cuts long descriptions with a trailing "...more".
            description = re.sub(r"\s*\.\.\.more$", "", description)

    image = tree.find("div", id="product_gallery")
    image = image.find("img") if image else None

    return {
        "upc": table["UPC"],
        "title": main.find("h1").text(),
        "category": crumbs[2].text(),
        "price_gbp": parse_price(main.find("p", cls="price_color").text()),
        "rating": parse_rating(main.find("p", cls="star-rating")),
        "stock": parse_stock(table.get("Availability", "")),
        "description": description,
        "url": page_url,
        "image_url": urljoin(page_url, image.attrs["src"]) if image else None,
    }


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------

def fetch(url, attempts=3):
    """Download a page as text, retrying a couple of times on network errors."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == attempts:
                raise RuntimeError(f"Could not fetch {url}: {error}") from error
            time.sleep(2 * attempt)


def collect(base_url, log=print):
    """Crawl the whole site. Returns (categories, books)."""
    home = fetch(base_url)
    categories = parse_categories(home, base_url)
    log(f"Found {len(categories)} categories")

    # Book page url -> the category it was listed under.
    category_of = {}
    for name, url in categories:
        page = url
        while page:
            links, page = parse_listing(fetch(page), page)
            for link in links:
                category_of.setdefault(link, name)
    log(f"Found {len(category_of)} book pages")

    def read_book(url):
        book = parse_book(fetch(url), url)
        book["category"] = category_of[url]
        return book

    books = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for count, book in enumerate(pool.map(read_book, category_of), start=1):
            books.append(book)
            if count % 100 == 0:
                log(f"  {count} books read")
    return categories, books


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def save(db_path, categories, books, source, started_at):
    """Replace the books in one transaction and log the run."""
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    connection = sqlite3.connect(db_path)
    try:
        connection.executescript(SCHEMA)
        with connection:  # one transaction: all of it is saved, or none of it
            connection.execute("DELETE FROM books")
            connection.execute("DELETE FROM categories")
            connection.executemany(
                "INSERT INTO categories (name, url) VALUES (?, ?)", categories)
            ids = dict(connection.execute("SELECT name, id FROM categories"))
            connection.executemany(
                """INSERT INTO books (upc, title, category_id, price_gbp, rating,
                                      stock, description, url, image_url)
                   VALUES (:upc, :title, :category_id, :price_gbp, :rating,
                           :stock, :description, :url, :image_url)""",
                [{**book, "category_id": ids[book["category"]]} for book in books])
            connection.execute(
                """INSERT INTO scrape_runs (started_at, finished_at, source, categories, books)
                   VALUES (?, ?, ?, ?, ?)""",
                (started_at, now(), source, len(categories), len(books)))
        connection.execute("VACUUM")  # keep the file small for the website
    finally:
        connection.close()


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--db", default="data/books.db", help="SQLite file to write")
    parser.add_argument("--base-url", default=BASE_URL, help="site to scrape")
    parser.add_argument("--min-books", type=int, default=MIN_BOOKS,
                        help="refuse to save if fewer books than this were found")
    args = parser.parse_args(argv)

    started_at = now()
    categories, books = collect(args.base_url)

    if len(books) < args.min_books:
        print(f"Only {len(books)} books found (expected at least {args.min_books}). "
              "The database was left unchanged.", file=sys.stderr)
        return 1

    save(args.db, categories, books, args.base_url, started_at)
    print(f"Saved {len(books)} books in {len(categories)} categories to {args.db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
