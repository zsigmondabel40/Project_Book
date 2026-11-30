# Shelf Life (Project_Book)

Every book from [Books to Scrape](https://books.toscrape.com/), collected by a
Python scraper, stored in a SQLite database, and searched in a bookshop-style
web page that runs SQL on that database right in the browser.

**Live page:** https://zsigmondabel40.github.io/Project_Book/

![Shelf Life](docs/screenshot.png)

---

## Purpose

The assignment: collect book data, store it in a database, and present it
through an interface. I wanted all three steps to run without anyone having to
install anything:

- **Collect:** a Python scraper reads all 1,000 books from the 50 categories.
- **Store:** it writes them into a SQLite file, `data/books.db`.
- **Present:** *Shelf Life*, a bookshop page that opens `books.db` with
  [sql.js](https://sql.js.org) (SQLite compiled to WebAssembly) and answers
  every search, filter and recommendation with a real SQL query.

Besides browsing, the page helps you find something to read:

- **The category bookshelf:** the 50 categories drawn as book spines along
  the header. A taller spine means more books. Click one to browse it.
- **Today's pick:** one five-star book, a different one each day.
- **Recommended for you:** six books based on your reading list (the same
  categories, four stars or more, close to the prices you usually pick).
  With an empty list it shows five-star books from six different categories.
- **Blind date with a book:** three books wrapped in brown paper. You see only
  the blurb, category, price and rating, and unwrap the one you like.
- **You might also like:** four similar books in every book's details.

The scraper runs on GitHub's computers through GitHub Actions, and the page is
served by GitHub Pages.

## Data collection

Source: **books.toscrape.com**, a sandbox bookshop built for scraping practice.
Its prices and ratings are random. The site has no `robots.txt`; the scraper
still sends an identifying User-Agent and fetches only four pages at a time.

`scraper/scrape.py` uses only the Python standard library (`urllib`,
`html.parser`, `sqlite3`):

1. Reads the 50 categories from the sidebar of the home page.
2. Opens each category and follows its "next" links, collecting book links
   (each book keeps the category it was found under).
3. Opens all 1,000 book pages for title, price, star rating, stock count,
   description, UPC and cover image URL.
4. Saves everything to the database.

**When it runs:** `.github/workflows/scrape.yml` runs the tests and then the
scraper whenever the scraper changes, or on demand from the **Actions** tab
(**Scrape books → Run workflow**). It commits the new `books.db` as
`github-actions[bot]`.

**Safety guard:** if fewer than 900 books are found (the site is down or its
HTML changed), the scraper stops without touching the database, so the page
never shows a half-empty shop.

## Data persistence

**Where:** `data/books.db`, a SQLite file committed to this repository.

```sql
categories (id, name, url)
books      (upc PRIMARY KEY, title, category_id -> categories.id,
            price_gbp, rating 1-5, stock, description, url, image_url)
scrape_runs(id, started_at, finished_at, source, categories, books)
```

**Why SQLite:** it is a full SQL database in a single file. That means no
server to run, GitHub can store and serve it like any other file, and sql.js
can open it in the browser. Indexes on category and price keep filtering fast.

**How it is updated:** each run replaces the books and categories inside one
transaction (all or nothing) and adds a row to `scrape_runs`, so the database
keeps a history of when it was collected. The page shows the date of the
latest run.

**On the visitor's device:** the reading list is stored in the browser's
`localStorage` (`shelf-life:reading-list`), so it stays between visits. The
recommendations are recalculated from it with SQL every time it changes:

```sql
WITH saved AS (SELECT upc, title, category_id, price_gbp FROM books WHERE upc IN (...)),
taste AS (SELECT category_id, COUNT(*) AS saved_here, AVG(price_gbp) AS usual_price,
                 MIN(title) AS example
          FROM saved GROUP BY category_id)
SELECT b.*, t.example AS because
FROM books AS b JOIN taste AS t ON t.category_id = b.category_id
WHERE b.upc NOT IN (SELECT upc FROM saved) AND b.rating >= 4 AND b.stock > 0
ORDER BY t.saved_here DESC, b.rating DESC, ABS(b.price_gbp - t.usual_price)
LIMIT 6
```

## User interaction

Open the live page, then:

- **Click a spine** on the header bookshelf to jump to that category (click
  it again to go back to all books), or open **Today's pick**.
- **Recommended for you** changes as you add books to your reading list.
  **How these were picked** shows the SQL behind it.
- **Blind date with a book:** read a blurb, press **Unwrap**, then **See the
  book** or **Wrap it back**. **Wrap three new books** deals a fresh set.
- **Search** titles and descriptions from the box at the top.
- **Filter** by rating, maximum price, in-stock only, and category (with book
  counts) in the left column. **Clear all filters** resets them.
- **Sort** by title, price or rating. **Show more books** loads 24 more.
- Click a cover or title for the **book details**: description, stock, UPC,
  a link to the original page, and four similar books.
- Use the **bookmark** on any book to add it to your **reading list**. The
  Reading list button shows only those books, with their total price.
- Open **See the SQL behind this list** to see the exact query that produced
  what is on screen.

## Setup

**To use it:** nothing to install. Open the live page linked at the top.

**To refresh the data:** on GitHub, open **Actions → Scrape books → Run
workflow**. It takes about 3 minutes, and the page updates a minute later.

**To run it on your own computer** (Python 3.9 or newer, no packages needed):

```bash
python -m unittest discover -s tests -v   # tests, using saved pages, no internet
python scraper/scrape.py                  # scrape into data/books.db (about 5 minutes)
python -m http.server                     # then open http://localhost:8000
```

The page has to be opened through a web server (GitHub Pages or the command
above). If you double-click `index.html`, the browser blocks it from reading
`books.db` and the page explains this.

**To publish your own copy:** fork the repository, run the workflow once from
the Actions tab, then turn on **Settings → Pages → Deploy from a branch →
main / root**.

```
index.html, style.css, app.js     the Shelf Life page
data/books.db                     the database (written by the scraper)
scraper/scrape.py                 the scraper
tests/test_scraper.py             tests for the scraper
tests/fixtures/site/              a small saved copy of the site for the tests
.github/workflows/scrape.yml      runs the tests and the scraper on GitHub
docs/screenshot.png               screenshot for this README
```

## Learning

This was the first project where I really learned to use GitHub: I worked
step by step, kept the first working version on its own branch, built the new
features on a separate branch and merged them with a pull request, so every
version can still be checked. I also learned that GitHub can do more than
store code, because a GitHub Actions workflow runs my scraper on GitHub's
computers and saves the results to the database, so I didn't need to install
Python. Working with AI let me add creative features like today's pick,
recommendations and a "blind date with a book", which made the project much
more fun to build.

## Limitations and assistance

**Limitations**

- The data only changes when the workflow runs. It is not live.
- Covers load from books.toscrape.com. If that site is down, the page shows
  the title on a plain cover instead.
- The whole database (about 2 MB) is downloaded when the page opens. That is
  fine for 1,000 books but would not scale to millions.
- The reading list lives in one browser and does not sync between devices.
- Recommendations are simple rules (category, rating, price), not machine
  learning, and the shop's ratings are random, so treat them as playful.
- Opening `index.html` directly from disk does not work (see Setup).

**Assistance**

- Built with help from Claude (Anthropic), an AI assistant, which wrote most
  of the code from my brief and tested it: the scraper against a saved copy of
  the site, and the page in a headless browser.
- [sql.js](https://github.com/sql-js/sql.js) 1.12.0 (MIT licence), loaded from
  cdnjs.
- Fonts: [Literata](https://fonts.google.com/specimen/Literata) and
  [Instrument Sans](https://fonts.google.com/specimen/Instrument+Sans) from
  Google Fonts.
- Data: [books.toscrape.com](https://books.toscrape.com/), a public
  scraping sandbox.
