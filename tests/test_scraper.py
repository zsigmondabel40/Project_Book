"""Tests for the scraper, using a small saved copy of the site in tests/fixtures/site.

Run from the repository root:

    python -m unittest discover -s tests -v

No internet is needed: the crawl test serves the saved pages from a local web
server on a random port.
"""

import functools
import http.server
import os
import sqlite3
import sys
import tempfile
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "fixtures", "site")
sys.path.insert(0, os.path.join(HERE, "..", "scraper"))

import scrape  # noqa: E402


def read(path):
    with open(os.path.join(SITE, path), encoding="utf-8") as f:
        return f.read()


class ParserTests(unittest.TestCase):
    base = "https://books.toscrape.com/"

    def test_price(self):
        self.assertEqual(scrape.parse_price("£51.77"), 51.77)

    def test_stock(self):
        self.assertEqual(scrape.parse_stock("In stock (22 available)"), 22)
        self.assertEqual(scrape.parse_stock("Out of stock"), 0)

    def test_categories_skip_the_books_root(self):
        cats = scrape.parse_categories(read("index.html"), self.base)
        self.assertEqual([name for name, _ in cats], ["Travel", "Poetry"])
        self.assertEqual(cats[1][1],
                         self.base + "catalogue/category/books/poetry_23/index.html")

    def test_listing_links_and_next_page(self):
        url = self.base + "catalogue/category/books/poetry_23/index.html"
        links, next_url = scrape.parse_listing(
            read("catalogue/category/books/poetry_23/index.html"), url)
        self.assertEqual(links[0], self.base + "catalogue/a-light-in-the-attic_1000/index.html")
        self.assertEqual(len(links), 2)
        self.assertEqual(next_url, self.base + "catalogue/category/books/poetry_23/page-2.html")

    def test_last_listing_page_has_no_next(self):
        _, next_url = scrape.parse_listing(
            read("catalogue/category/books/poetry_23/page-2.html"), self.base)
        self.assertIsNone(next_url)

    def test_book_page(self):
        url = self.base + "catalogue/a-light-in-the-attic_1000/index.html"
        book = scrape.parse_book(read("catalogue/a-light-in-the-attic_1000/index.html"), url)
        self.assertEqual(book["upc"], "a897fe39b1053632")
        self.assertEqual(book["title"], "A Light in the Attic")
        self.assertEqual(book["category"], "Poetry")
        self.assertEqual(book["price_gbp"], 51.77)
        self.assertEqual(book["rating"], 3)
        self.assertEqual(book["stock"], 22)
        self.assertTrue(book["description"].startswith("It's hard to imagine"))
        self.assertIn("poetry & drawings", book["description"])  # entities decoded
        self.assertTrue(book["description"].endswith("anniversary."))  # "...more" removed
        self.assertEqual(book["image_url"], self.base + "media/cache/fe/72/attic.jpg")

    def test_book_without_description_and_out_of_stock(self):
        book = scrape.parse_book(read("catalogue/olio_984/index.html"), self.base)
        self.assertIsNone(book["description"])
        self.assertEqual(book["stock"], 0)
        self.assertEqual(book["rating"], 1)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class CrawlTests(unittest.TestCase):
    """Run the whole scraper against the saved pages served locally."""

    @classmethod
    def setUpClass(cls):
        handler = functools.partial(QuietHandler, directory=SITE)
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "data", "books.db")

    def tearDown(self):
        self.tmp.cleanup()

    def run_scraper(self, min_books):
        return scrape.main(["--db", self.db, "--base-url", self.url,
                            "--min-books", str(min_books)])

    def test_full_crawl_writes_the_database(self):
        self.assertEqual(self.run_scraper(min_books=4), 0)
        db = sqlite3.connect(self.db)
        rows = db.execute("""SELECT c.name, COUNT(*) FROM books b
                             JOIN categories c ON c.id = b.category_id
                             GROUP BY c.name ORDER BY c.name""").fetchall()
        self.assertEqual(rows, [("Poetry", 3), ("Travel", 1)])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM scrape_runs").fetchone()[0], 1)
        db.close()

    def test_running_twice_replaces_books_and_keeps_run_history(self):
        self.run_scraper(min_books=4)
        self.run_scraper(min_books=4)
        db = sqlite3.connect(self.db)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM books").fetchone()[0], 4)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM scrape_runs").fetchone()[0], 2)
        db.close()

    def test_safety_guard_leaves_database_untouched(self):
        self.assertEqual(self.run_scraper(min_books=900), 1)
        self.assertFalse(os.path.exists(self.db))


if __name__ == "__main__":
    unittest.main()
