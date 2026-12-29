// The page: the only file that touches the DOM.

import * as core from './core.js';
import {load, save} from './store.js';

const GAMES = {
  home: {name: 'Nepremičnine', icon: '🏠'},
  food: {name: 'Živila', icon: '🛒'},
  car: {name: 'Avti', icon: '🚗'},
};
const TABS = Object.keys(GAMES);
const MONTHS = ['januar', 'februar', 'marec', 'april', 'maj', 'junij',
  'julij', 'avgust', 'september', 'oktober', 'november', 'december'];
const WEEKDAYS = ['P', 'T', 'S', 'Č', 'P', 'S', 'N'];
const BANDS = {far: 'Več kot 25 % stran.', near: 'Do 25 % stran.', hit: 'Do 5 % stran. Zadetek.'};
const FETCH_TIMEOUT_MS = 15000;

const query = new URLSearchParams(location.search);
// ?data= and ?seed= are for tests. They work only on this machine, so that a link
// to the public site can never overwrite somebody's saved games.
const testData = ['127.0.0.1', 'localhost'].includes(location.hostname) ? query.get('data') : null;
const DATA = testData || 'data';

const $ = (id) => document.getElementById(id);

if (testData && query.has('seed')) save(JSON.parse(atob(query.get('seed').replaceAll(' ', '+'))));

let state = load();
let manifest = null; // While it is unknown, so is the day: nothing is fetched or saved.
let today = null;
let day = /^\d+$/.test(query.get('day') ?? '') ? Number(query.get('day')) : null;
let tab = 'home';
let puzzle = null;
let view = 'loading'; // loading, ready, soon (no data yet) or failed
let entry = '';
let turn = 0; // Goes up with every load, so that a late answer can be recognised.
let statsTab = 'home';
let opener = null;
let sharing = false;
let toastTimer;

// Data

async function fetchJson(url, options) {
  const abort = new AbortController();
  const timer = setTimeout(() => abort.abort(), FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(url, {...options, signal: abort.signal});
    if (!response.ok) throw new Error(`${url}: ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

const daysOf = (game) => manifest.games[game]?.days ?? 0;
const playOf = (game, n = day) => state.plays[game][n];
const currentDay = () => core.dayNumber(core.ljDate(), manifest.start);

const puzzles = new Map();
async function loadPuzzle(game) {
  const url = `${DATA}/${game}/${core.fileNumber(day, daysOf(game))}.json`;
  if (!puzzles.has(url)) puzzles.set(url, await fetchJson(url));
  return puzzles.get(url);
}

// Loads the manifest, then opens `day`, or today when `day` is not a day of the game.
async function start() {
  const mine = ++turn;
  puzzle = null;
  entry = '';
  view = 'loading';
  renderAll();
  try {
    const fresh = await fetchJson(`${DATA}/manifest.json`, {cache: 'no-cache'});
    if (mine !== turn) return;
    manifest = fresh;
  } catch {
    if (mine !== turn) return;
    view = 'failed';
    renderAll();
    return;
  }
  today = currentDay();
  if (!(day >= 1 && day <= today)) day = today;
  openPuzzle();
}

async function openPuzzle() {
  const mine = ++turn;
  puzzle = null;
  entry = '';
  view = daysOf(tab) ? 'loading' : 'soon';
  renderAll();
  if (view === 'soon') return;
  try {
    const loaded = await loadPuzzle(tab);
    if (mine !== turn) return;
    puzzle = loaded;
    view = 'ready';
  } catch {
    if (mine !== turn) return;
    view = 'failed';
  }
  renderAll();
}

function openTab(game) {
  tab = game;
  if (manifest) openPuzzle();
  else start();
}

function openDay(n) {
  day = n;
  closeSheet();
  openPuzzle();
}

function moveToNewDay() {
  if (manifest && currentDay() === today) return;
  if (!manifest && view !== 'failed') return;
  manifest = null;
  today = null;
  day = null;
  closeSheet();
  start();
}

// Drawing

const showDate = (iso) => {
  const [y, m, d] = iso.split('-').map(Number);
  return `${d}. ${m}. ${y}`;
};

function failure(what) {
  const button = document.createElement('button');
  button.dataset.retry = what;
  button.textContent = 'Poskusi znova';
  return ['Ni povezave. ', button, '.'];
}

function renderAll() {
  const blocked = view === 'soon' || view === 'failed';
  $('main').hidden = blocked;
  $('note').hidden = !blocked;
  $('note').replaceChildren(...(view === 'failed' ? failure('puzzle') : ['Kmalu']));

  const past = day !== null && today !== null && day !== today;
  $('past').hidden = !past;
  if (past) $('past-date').textContent = showDate(core.dateOfDay(day, manifest.start));

  $('title').textContent = puzzle?.title ?? '';
  $('sub').textContent = puzzle?.sub ?? '';
  renderCredit();
  renderPicture();
  renderGame();
}

function renderCredit() {
  if (!puzzle?.creditUrl) {
    $('credit').textContent = puzzle?.credit ?? '';
    return;
  }
  const link = document.createElement('a');
  link.href = puzzle.creditUrl;
  link.target = '_blank';
  link.rel = 'noopener';
  link.textContent = puzzle.credit;
  $('credit').replaceChildren(link);
}

function renderPicture() {
  $('media').replaceChildren();
  if (!puzzle) return;

  const picture = document.createElement('div');
  picture.className = 'pic';
  const img = document.createElement('img');
  img.alt = '';
  img.onerror = () => {
    if (!img.isConnected) return;
    const note = document.createElement('p');
    note.className = 'note';
    note.append(...failure('picture'));
    $('media').replaceChildren(note);
  };
  picture.append(img);

  if (puzzle.circle) {
    const {x, y, r} = puzzle.circle;
    const at = `cx="${x * 720}" cy="${y * 300}" r="${r * 720}" stroke-width="3"`;
    // White between the dark dashes keeps the circle visible on a dark photo.
    picture.insertAdjacentHTML('beforeend', `<svg viewBox="0 0 720 300">
      <circle ${at} fill="none" stroke="#fff"/>
      <circle ${at} fill="#121212" fill-opacity=".08" stroke="#121212" stroke-dasharray="8 8"/></svg>`);
  }
  $('media').append(picture);
  placePicture();
  img.src = puzzle.img;
}

// A map fills the width and loses some top and bottom when space is short. When that
// would cut the circle, the whole picture is shown smaller, like any other picture.
function placePicture() {
  const picture = $('media').querySelector('.pic');
  if (!picture || !puzzle?.circle) return;
  const {clientWidth: width, clientHeight: space} = $('media');
  const height = width * 5 / 12;
  const middle = puzzle.circle.y * height;
  const reach = puzzle.circle.r * width + 5;
  const top = Math.max(0, middle - reach);
  const bottom = Math.min(height, middle + reach);
  const fits = bottom - top <= space;
  const shift = Math.min(Math.max((top + bottom - space) / 2, 0), Math.max(height - space, 0));
  picture.style.cssText = fits ? `height:${height}px;top:${-shift}px` : '';
}

const row = (kind, price, sign, label) =>
  `<div class="row ${kind}"${label ? ` role="img" aria-label="${label}"` : ''}><div class="cell">${price}</div><div class="cell">${sign}</div></div>`;

let drawnRows = [];
function renderRows() {
  const guesses = puzzle ? playOf(tab)?.g ?? [] : [];
  const rows = guesses.map((guess) => {
    const {band, up} = core.judge(guess, puzzle.answer);
    const sign = band === 'hit' ? '✓' : up ? '↑' : '↓';
    const price = core.formatPrice(guess, puzzle.decimals);
    const way = band === 'hit' ? '' : ` Prava cena je ${up ? 'višja' : 'nižja'}.`;
    return row(band, price, sign, `${price}. ${BANDS[band]}${way}`);
  });
  if (puzzle && !playOf(tab)?.done) {
    const typed = core.formatPrice(core.parseEntry(entry, puzzle.decimals), puzzle.decimals);
    rows.push(entry
      ? row('cur', typed, '')
      : '<div class="row cur"><div class="cell ph">vpiši ceno</div><div class="cell"></div></div>');
  }
  while (rows.length < core.MAX_GUESSES) rows.push(row('', '', ''));
  // Only rows that changed are replaced, so that a screen reader reads out only those.
  rows.forEach((html, i) => {
    if (drawnRows[i] === html) return;
    const box = document.createElement('div');
    box.innerHTML = html;
    if ($('grid').children[i]) $('grid').children[i].replaceWith(box.firstChild);
    else $('grid').append(box.firstChild);
  });
  drawnRows = rows;
}

function renderGame() {
  for (const button of $('tabs').children) {
    const game = button.dataset.tab;
    const play = playOf(game);
    button.classList.toggle('on', game === tab);
    button.setAttribute('aria-current', game === tab);
    button.querySelector('i').className = play?.done ? (play.won ? 'won' : 'lost') : '';
  }

  renderRows();

  const playing = view === 'loading' || view === 'ready';
  const done = playOf(tab)?.done === true;
  $('pad').hidden = !playing || done;
  $('end').hidden = !playing || !done;
  // The block keeps its place while the file loads, but shows nothing half-filled.
  $('end').classList.toggle('blank', view !== 'ready');
  if (view === 'ready' && done) renderEnd();
}

const finished = () => TABS.filter((game) => daysOf(game) && playOf(game)?.done);

function renderEnd() {
  $('label').textContent = puzzle.label;
  $('price').textContent = core.formatPrice(puzzle.answer, puzzle.decimals);

  const next = TABS.find((game) => daysOf(game) && !playOf(game)?.done);
  $('next').hidden = !next;
  $('wait').hidden = Boolean(next);
  if (next) {
    $('next').dataset.tab = next;
    $('next').textContent = `${GAMES[next].name} →`;
  }
  tick();

  // Fetched ahead: a browser opens its share menu only right after the tap.
  for (const game of finished()) loadPuzzle(game).catch(() => {});
}

function tick() {
  if (view !== 'ready' || $('end').hidden || $('wait').hidden) return;
  if (day === today) moveToNewDay();
  const s = core.secondsToMidnight();
  $('count').textContent = [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60]
    .map((part) => String(part).padStart(2, '0')).join(':');
}

// Playing

function press(key, byKeyboard) {
  if (view !== 'ready' || playOf(tab)?.done) return;
  if (key === 'go') {
    guess();
    if (byKeyboard && playOf(tab)?.done) $('deli').focus();
    return;
  }
  if (key === 'del') entry = entry.slice(0, -1);
  else if (key === '0' && !entry) return;
  else if (entry.length < (puzzle.decimals ? 5 : 8)) entry += key;
  renderRows();
}

function guess() {
  const value = core.parseEntry(entry, puzzle.decimals);
  if (!(value > 0)) {
    const current = $('grid').querySelector('.cur');
    current.classList.add('shake');
    setTimeout(() => current.classList.remove('shake'), 260);
    return;
  }
  const before = playOf(tab) ?? core.newPlay(true);
  // Every guess has to fall on the puzzle's own day for the game to count.
  const live = before.live && day === currentDay();
  state.plays[tab][day] = {...core.applyGuess(before, value, puzzle.answer), live};
  save(state);
  entry = '';
  renderGame();
}

// Sharing

async function share(all) {
  if (sharing) return;
  sharing = true;
  try {
    await shareGames(all);
  } finally {
    sharing = false;
  }
}

async function shareGames(all) {
  const common = {day, url: manifest.url};
  let games;
  try {
    games = await Promise.all((all ? finished() : [tab]).map(async (game) => ({
      icon: GAMES[game].icon,
      guesses: playOf(game).g,
      answer: (await loadPuzzle(game)).answer,
    })));
  } catch {
    toast('Ni povezave. Poskusi znova.');
    return;
  }
  const text = all ? core.shareAll({...common, games}) : core.shareOne({...common, ...games[0]});

  if (navigator.share && navigator.maxTouchPoints > 0) {
    try {
      await navigator.share({text});
      return;
    } catch (error) {
      if (error.name === 'AbortError') return;
    }
  }
  if (!await copy(text)) openSheet('share', text);
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    return false;
  }
  toast('Kopirano');
  return true;
}

function toast(text) {
  $('toast').textContent = text;
  $('toast').classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('toast').classList.remove('on'), 1500);
}

// Sheets

const CLOSE = `<button class="ico" data-close aria-label="Zapri"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg></button>`;
const heading = (title) => `<header><h2 id="sheet-title">${title}</h2>${CLOSE}</header>`;

const SHEETS = {
  help: () => heading('Kako se igra') + $('help').innerHTML,
  stats: statsSheet,
  archive: archiveSheet,
  share: () => `${heading('Deli')}<pre></pre><button class="btn" data-copy>Kopiraj</button>`,
};

function statsSheet() {
  const {current, longest} = core.streak(state.plays, today);
  const {played, hitPct, dist} = core.stats(state.plays[statsTab]);
  const numbers = [[current, 'dni zapored'], [longest, 'najdaljši niz'], [played, 'odigrano'], [hitPct, '% zadetkov']];
  const play = playOf(statsTab, today);
  const mine = play?.done && play.live ? (play.won ? play.g.length - 1 : core.MAX_GUESSES) : -1;
  const most = Math.max(1, ...dist);

  return `${heading('Statistika')}
    <div class="nums">${numbers.map(([n, text]) => `<div><b>${n}</b><span>${text}</span></div>`).join('')}</div>
    <div class="seg">${TABS.map((game) =>
      `<button class="tab${game === statsTab ? ' on' : ''}" aria-current="${game === statsTab}" data-stats="${game}">${GAMES[game].name}</button>`).join('')}</div>
    <div class="dist">${dist.map((n, i) =>
      `<div class="${i === mine ? 'me' : ''}"><b>${i < core.MAX_GUESSES ? i + 1 : 'X'}</b><span style="width:${Math.max(7, n / most * 100)}%">${n}</span></div>`).join('')}</div>`;
}

function archiveSheet() {
  const [firstYear, firstMonth] = manifest.start.split('-').map(Number);
  let [year, month] = core.dateOfDay(today, manifest.start).split('-').map(Number);
  let html = '';
  while (year > firstYear || (year === firstYear && month >= firstMonth)) {
    const title = `${MONTHS[month - 1]} ${year}`;
    html += (html ? `<h2>${title}</h2>` : heading(title)) + calendar(year, month);
    month--;
    if (!month) {
      month = 12;
      year--;
    }
  }
  return html;
}

function calendar(year, month) {
  const cells = WEEKDAYS.map((name) => `<span class="h">${name}</span>`);
  const mondayFirst = (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;
  for (let i = 0; i < mondayFirst; i++) cells.push('<span></span>');

  const length = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const firstDay = Date.parse(`${manifest.start}T00:00:00Z`);
  for (let date = 1; date <= length; date++) {
    const n = Math.round((Date.UTC(year, month - 1, date) - firstDay) / 86400000) + 1;
    if (n < 1 || n > today) {
      cells.push(`<span class="x">${date}</span>`);
      continue;
    }
    const dots = TABS.map((game) => {
      const play = playOf(game, n);
      return `<i class="${play?.done ? (play.won ? 'w' : 'l') : ''}"></i>`;
    }).join('');
    cells.push(`<button class="${n === today ? 'today' : ''}" data-day="${n}">${date}<span class="d">${dots}</span></button>`);
  }
  return `<div class="cal">${cells.join('')}</div>`;
}

function openSheet(kind, text) {
  $('sheet').innerHTML = SHEETS[kind]();
  if (text) $('sheet').querySelector('pre').textContent = text;
  $('scrim').hidden = false;
  $('app').inert = true;
  $('sheet').scrollTop = 0;
  $('sheet').focus();
}

function closeSheet() {
  if ($('scrim').hidden) return;
  $('scrim').hidden = true;
  $('app').inert = false;
  opener?.focus();
  opener = null;
}

// Input

document.addEventListener('click', async (event) => {
  if (event.target === $('scrim')) {
    closeSheet();
    return;
  }
  const button = event.target.closest('button');
  if (!button) return;
  const byKeyboard = event.detail === 0;
  // Otherwise Enter would press the button that was tapped last.
  if (!byKeyboard) button.blur();

  const {key, tab: game, open, share: what, stats, day: n, retry} = button.dataset;
  if (key) press(key, byKeyboard);
  else if (game) openTab(game);
  else if (open) {
    if (open !== 'help' && !manifest) return;
    opener = byKeyboard ? button : null;
    statsTab = tab;
    openSheet(open);
  } else if (what) share(what === 'all');
  else if (stats) {
    statsTab = stats;
    openSheet('stats');
  } else if (n) openDay(Number(n));
  else if ('today' in button.dataset) openDay(today);
  else if (retry === 'puzzle') start();
  else if (retry === 'picture') renderPicture();
  else if ('close' in button.dataset) closeSheet();
  else if ('copy' in button.dataset && await copy($('sheet').querySelector('pre').textContent)) closeSheet();
});

document.addEventListener('keydown', (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey) return;
  if (!$('scrim').hidden) {
    if (event.key === 'Escape') closeSheet();
    return;
  }
  if (event.key === 'Enter' && event.repeat) {
    event.preventDefault();
    return;
  }
  if (/^\d$/.test(event.key)) press(event.key);
  else if (event.key === 'Backspace') press('del');
  else if (event.key === 'Enter' && !event.target.closest('button, a')) {
    // Without this the same Enter would also press Deli, which gets the focus at the end.
    event.preventDefault();
    press('go', true);
  }
});

document.addEventListener('visibilitychange', () => {
  if (document.visibilityState === 'visible') moveToNewDay();
});

// Another tab of the browser may have saved a guess.
function reload() {
  state = load();
  if (manifest) renderGame();
}
window.addEventListener('storage', reload);
window.addEventListener('pageshow', (event) => {
  if (event.persisted) reload();
});

new ResizeObserver(placePicture).observe($('media'));

setInterval(tick, 1000);
start();
if (!state.seenHelp) {
  state.seenHelp = true;
  save(state);
  openSheet('help');
}
