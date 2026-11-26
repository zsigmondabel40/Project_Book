'use strict';

/* Shelf Life: a bookshop page that reads data/books.db with sql.js.
   Every list on the page comes from a SQL query run in the browser. */

const DB_URL = 'data/books.db';
const SQL_JS_CDN = 'https://cdnjs.cloudflare.com/ajax/libs/sql.js/1.12.0/';
const PAGE_SIZE = 24;
const LIST_KEY = 'shelf-life:reading-list';

const $ = (selector) => document.querySelector(selector);

const state = {
  q: '',
  category: null,
  minRating: 0,
  maxPrice: null,     // null = any price
  inStock: false,
  sort: 'title',
  listOnly: false,
  shown: PAGE_SIZE,
};

let db = null;
let priceCeiling = 60;
let readingList = loadList();

/* ---------- Reading list (localStorage) ---------- */

function loadList() {
  try {
    const saved = JSON.parse(localStorage.getItem(LIST_KEY));
    return new Set(Array.isArray(saved) ? saved : []);
  } catch (err) {
    return new Set();
  }
}

function saveList() {
  try {
    localStorage.setItem(LIST_KEY, JSON.stringify([...readingList]));
  } catch (err) {
    // Storage blocked: the list still works until the page is closed.
  }
}

/* ---------- Database helpers ---------- */

async function openDatabase() {
  if (typeof initSqlJs !== 'function') {
    throw new Error('sql.js did not load. Check the internet connection.');
  }
  const SQL = await initSqlJs({ locateFile: (file) => SQL_JS_CDN + file });
  const response = await fetch(DB_URL);
  if (!response.ok) throw new Error(`books.db could not be downloaded (${response.status}).`);
  return new SQL.Database(new Uint8Array(await response.arrayBuffer()));
}

// Run a query with ? placeholders and return the rows as objects.
function rows(sql, params = []) {
  const statement = db.prepare(sql);
  try {
    statement.bind(params);
    const result = [];
    while (statement.step()) result.push(statement.getAsObject());
    return result;
  } finally {
    statement.free();
  }
}

/* ---------- Building the query from the filters ---------- */

const ORDER_BY = {
  title: 'b.title COLLATE NOCASE',
  price_asc: 'b.price_gbp, b.title COLLATE NOCASE',
  price_desc: 'b.price_gbp DESC, b.title COLLATE NOCASE',
  rating: 'b.rating DESC, b.price_gbp',
};

// Turn the current filters into a WHERE clause and its parameters.
function whereClause() {
  const conditions = [];
  const params = [];

  if (state.q.trim()) {
    // Escape LIKE wildcards so "%" or "_" in the search box are matched literally.
    const like = `%${state.q.trim().replace(/[\\%_]/g, '\\$&')}%`;
    conditions.push("(b.title LIKE ? ESCAPE '\\' OR b.description LIKE ? ESCAPE '\\')");
    params.push(like, like);
  }
  if (state.category) {
    conditions.push('c.name = ?');
    params.push(state.category);
  }
  if (state.minRating) {
    conditions.push('b.rating >= ?');
    params.push(state.minRating);
  }
  if (state.maxPrice !== null) {
    conditions.push('b.price_gbp <= ?');
    params.push(state.maxPrice);
  }
  if (state.inStock) conditions.push('b.stock > 0');
  if (state.listOnly) {
    const ids = [...readingList];
    conditions.push(ids.length ? `b.upc IN (${ids.map(() => '?').join(', ')})` : '0');
    params.push(...ids);
  }

  return {
    sql: conditions.length ? `WHERE ${conditions.join('\n  AND ')}` : '',
    params,
  };
}

function buildQueries() {
  const where = whereClause();
  const from = 'FROM books AS b\nJOIN categories AS c ON c.id = b.category_id';
  return {
    list: {
      sql: `SELECT b.upc, b.title, b.price_gbp, b.rating, b.stock, b.image_url, c.name AS category\n` +
           `${from}\n${where.sql}${where.sql ? '\n' : ''}` +
           `ORDER BY ${ORDER_BY[state.sort]}\nLIMIT ?`,
      params: [...where.params, state.shown],
    },
    summary: {
      sql: `SELECT COUNT(*) AS n, ROUND(SUM(b.price_gbp), 2) AS total\n${from}\n${where.sql}`,
      params: where.params,
    },
  };
}

// Show the query with its parameters filled in, for the "See the SQL" panel.
function readableSql(sql, params) {
  let i = 0;
  return sql.replace(/\?/g, () => {
    const value = params[i++];
    return typeof value === 'number' ? String(value) : `'${String(value).replace(/'/g, "''")}'`;
  });
}

/* ---------- Rendering ---------- */

const STAR = 'M8 1.3l2 4.2 4.6.6-3.3 3.2.8 4.6L8 11.7 3.9 13.9l.8-4.6L1.4 6.1 6 5.5z';
const BOOKMARK = 'M5 2.5h10a.5.5 0 0 1 .5.5v14.2l-5.5-3.7-5.5 3.7V3a.5.5 0 0 1 .5-.5z';

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function svg(viewBox, path, className = '') {
  const ns = 'http://www.w3.org/2000/svg';
  const icon = document.createElementNS(ns, 'svg');
  icon.setAttribute('viewBox', viewBox);
  icon.setAttribute('aria-hidden', 'true');
  if (className) icon.setAttribute('class', className);
  const p = document.createElementNS(ns, 'path');
  p.setAttribute('d', path);
  icon.append(p);
  return icon;
}

function stars(rating) {
  const box = el('span', 'stars');
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', `${rating} out of 5 stars`);
  for (let i = 1; i <= 5; i += 1) box.append(svg('0 0 16 16', STAR, i <= rating ? '' : 'off'));
  return box;
}

const money = (value) => `£${Number(value).toFixed(2)}`;

function saveButton(upc, title) {
  const button = el('button', 'save');
  button.type = 'button';
  button.dataset.upc = upc;
  const saved = readingList.has(upc);
  button.setAttribute('aria-pressed', String(saved));
  button.setAttribute('aria-label', saved ? `Remove ${title} from your reading list` : `Add ${title} to your reading list`);
  button.append(svg('0 0 20 20', BOOKMARK));
  return button;
}

function render() {
  const queries = buildQueries();
  const books = rows(queries.list.sql, queries.list.params);
  const [{ n, total }] = rows(queries.summary.sql, queries.summary.params);

  const shelf = $('#shelf');
  shelf.replaceChildren();
  for (const book of books) {
    const item = el('li', 'book-item');

    const cover = el('button', 'cover-btn');
    cover.type = 'button';
    cover.dataset.open = book.upc;
    cover.setAttribute('aria-label', `Open ${book.title}`);
    if (book.image_url) {
      const img = el('img');
      img.src = book.image_url;
      img.alt = '';
      img.loading = 'lazy';
      img.addEventListener('error', () => img.replaceWith(el('span', 'no-cover', book.title)), { once: true });
      cover.append(img);
    } else {
      cover.append(el('span', 'no-cover', book.title));
    }

    const info = el('div', 'book-info');
    const name = el('h3', 'book-name');
    const nameButton = el('button', '', book.title);
    nameButton.type = 'button';
    nameButton.dataset.open = book.upc;
    name.append(nameButton);
    const meta = el('div', 'book-meta');
    meta.append(el('span', 'price', money(book.price_gbp)), stars(book.rating));
    info.append(name, meta);

    item.append(cover, info, saveButton(book.upc, book.title));
    shelf.append(item);
  }

  // Count line and the "show more" button
  const count = $('#count');
  count.replaceChildren();
  if (state.listOnly) {
    count.append('Your reading list: ', el('strong', '', `${n} ${n === 1 ? 'book' : 'books'}`),
      n ? `, ${money(total)} in total` : '');
  } else {
    count.append(el('strong', '', `${n.toLocaleString('en-GB')} ${n === 1 ? 'book' : 'books'}`),
      n > books.length ? `, showing ${books.length}` : '');
  }
  $('#more').hidden = books.length >= n;

  const empty = $('#empty');
  empty.hidden = n > 0;
  empty.textContent = state.listOnly
    ? 'Your reading list is empty. Use the bookmark on any book to add it.'
    : 'No books match these filters. Try a broader search or clear the filters.';

  $('#sql').textContent = readableSql(queries.list.sql, queries.list.params);
  renderFilters();
}

function renderFilters() {
  for (const button of document.querySelectorAll('.category')) {
    button.setAttribute('aria-pressed', String(button.dataset.name === (state.category || '')));
  }
  for (const button of document.querySelectorAll('.rating-option')) {
    button.setAttribute('aria-pressed', String(Number(button.dataset.rating) === state.minRating));
  }
  $('#price-label').textContent = state.maxPrice === null ? 'Any price' : `Up to ${money(state.maxPrice)}`;
  const toggle = $('#list-toggle');
  toggle.setAttribute('aria-pressed', String(state.listOnly));
  toggle.replaceChildren('Reading list', el('span', 'badge', String(readingList.size)));
}

function buildFilterControls() {
  // Categories with how many books each has
  const list = $('#categories');
  const total = rows('SELECT COUNT(*) AS n FROM books')[0].n;
  const categories = rows(
    `SELECT c.name, COUNT(b.upc) AS n
     FROM categories AS c LEFT JOIN books AS b ON b.category_id = c.id
     GROUP BY c.id ORDER BY c.name COLLATE NOCASE`);
  for (const [name, n] of [['', total], ...categories.map((c) => [c.name, c.n])]) {
    const item = el('li');
    const button = el('button', 'category');
    button.type = 'button';
    button.dataset.name = name;
    button.append(el('span', '', name || 'All categories'), el('span', 'n', String(n)));
    item.append(button);
    list.append(item);
  }

  // Rating: any, or at least 2 to 5 stars
  const ratings = $('#rating-filter');
  for (const value of [0, 5, 4, 3, 2]) {
    const button = el('button', 'rating-option');
    button.type = 'button';
    button.dataset.rating = value;
    if (value === 0) button.textContent = 'Any rating';
    else button.append(stars(value), value === 5 ? ' only' : ' & up');
    ratings.append(button);
  }

  // Price slider from the cheapest to the most expensive book
  // CAST(... AS INTEGER) rounds down; core SQLite has no FLOOR/CEIL in every build.
  const [{ lo, hi }] = rows(
    'SELECT CAST(MIN(price_gbp) AS INTEGER) AS lo, CAST(MAX(price_gbp) AS INTEGER) + 1 AS hi FROM books');
  priceCeiling = hi;
  const slider = $('#max-price');
  slider.min = lo;
  slider.max = hi;
  slider.value = hi;
}

function renderFacts() {
  const [stats] = rows(
    `SELECT (SELECT COUNT(*) FROM books) AS books,
            (SELECT COUNT(*) FROM categories) AS categories,
            (SELECT finished_at FROM scrape_runs ORDER BY id DESC LIMIT 1) AS scraped`);
  const when = stats.scraped
    ? new Date(stats.scraped).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })
    : 'an unknown date';
  $('#facts').textContent =
    `${stats.books.toLocaleString('en-GB')} books in ${stats.categories} categories, scraped on ${when}.`;
  $('#search').placeholder = `Search ${stats.books.toLocaleString('en-GB')} titles and descriptions`;
}

/* ---------- Book details ---------- */

let openUpc = null;

function openBook(upc) {
  const [book] = rows(
    `SELECT b.*, c.name AS category
     FROM books AS b JOIN categories AS c ON c.id = b.category_id
     WHERE b.upc = ?`, [upc]);
  if (!book) return;
  openUpc = upc;

  const cover = $('#book-cover');
  cover.hidden = !book.image_url;
  if (book.image_url) cover.src = book.image_url;
  $('#book-category').textContent = book.category;
  $('#book-title').textContent = book.title;
  $('#book-price').textContent = money(book.price_gbp);
  $('#book-stars').replaceWith(Object.assign(stars(book.rating), { id: 'book-stars' }));
  $('#book-stock').textContent = book.stock > 0 ? `${book.stock} in stock` : 'Out of stock';
  $('#book-desc').textContent = book.description || 'The shop has no description for this book.';
  $('#book-upc').textContent = book.upc;
  $('#book-link').href = book.url;
  renderSaveInDialog();
  $('#book').showModal();
}

function renderSaveInDialog() {
  $('#book-save').textContent = readingList.has(openUpc) ? 'Remove from reading list' : 'Add to reading list';
}

function toggleSaved(upc) {
  if (readingList.has(upc)) readingList.delete(upc);
  else readingList.add(upc);
  saveList();
  render();
}

/* ---------- Events ---------- */

function resetPaging() {
  state.shown = PAGE_SIZE;
}

function bindEvents() {
  let typing;
  $('#search').addEventListener('input', (event) => {
    clearTimeout(typing);
    typing = setTimeout(() => {
      state.q = event.target.value;
      resetPaging();
      render();
    }, 150);
  });

  $('#categories').addEventListener('click', (event) => {
    const button = event.target.closest('.category');
    if (!button) return;
    state.category = button.dataset.name || null;
    resetPaging();
    render();
  });

  $('#rating-filter').addEventListener('click', (event) => {
    const button = event.target.closest('.rating-option');
    if (!button) return;
    state.minRating = Number(button.dataset.rating);
    resetPaging();
    render();
  });

  $('#max-price').addEventListener('input', (event) => {
    const value = Number(event.target.value);
    state.maxPrice = value >= priceCeiling ? null : value;
    resetPaging();
    render();
  });

  $('#in-stock').addEventListener('change', (event) => {
    state.inStock = event.target.checked;
    resetPaging();
    render();
  });

  $('#sort').addEventListener('change', (event) => {
    state.sort = event.target.value;
    render();
  });

  $('#list-toggle').addEventListener('click', () => {
    state.listOnly = !state.listOnly;
    resetPaging();
    render();
  });

  $('#more').addEventListener('click', () => {
    state.shown += PAGE_SIZE;
    render();
  });

  $('#clear').addEventListener('click', () => {
    Object.assign(state, { q: '', category: null, minRating: 0, maxPrice: null, inStock: false, listOnly: false });
    $('#search').value = '';
    $('#in-stock').checked = false;
    $('#max-price').value = priceCeiling;
    resetPaging();
    render();
  });

  $('#shelf').addEventListener('click', (event) => {
    const save = event.target.closest('.save');
    if (save) {
      toggleSaved(save.dataset.upc);
      return;
    }
    const opener = event.target.closest('[data-open]');
    if (opener) openBook(opener.dataset.open);
  });

  $('#book-save').addEventListener('click', () => {
    toggleSaved(openUpc);
    renderSaveInDialog();
  });

  // On small screens, start with the filters folded away.
  if (window.matchMedia('(max-width: 820px)').matches) $('#filters-box').open = false;
}

function showError(error) {
  console.error(error);
  const fromDisk = location.protocol === 'file:';
  $('#facts').textContent = 'The database could not be opened.';
  const notice = $('#notice');
  notice.hidden = false;
  notice.replaceChildren(el('p', '', fromDisk
    ? 'Browsers do not let a page read books.db when it is opened straight from your computer. ' +
      'Open the GitHub Pages link from the README, or run "python -m http.server" in this folder and visit http://localhost:8000.'
    : `${error.message} Reload the page to try again.`));
}

async function init() {
  try {
    db = await openDatabase();
  } catch (error) {
    showError(error);
    return;
  }
  renderFacts();
  buildFilterControls();
  bindEvents();
  render();
}

init();
