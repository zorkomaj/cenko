// The page itself, opened in a frame against tests/fixtures.

import {dayNumber, fileNumber, ljDate} from '../js/core.js';

const KEY = 'cenko.v1';
const PAGE = '../index.html?data=tests/fixtures';
const LONG = '../index.html?data=tests/fixtures/long';
const HOME_ANSWERS = [200000, 300000, 128000];

const manifest = await (await fetch('fixtures/manifest.json')).json();
const today = dayNumber(ljDate(), manifest.start);
const answer = HOME_ANSWERS[fileNumber(today, 3) - 1];
const plays = (home = {}, food = {}) => ({home, food, car: {}});
const WON = {g: [100000, answer], done: true, won: true, live: true};

async function until(check, what) {
  for (let i = 0; i < 150; i++) {
    if (check()) return;
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
  throw new Error(`waited too long for ${what}`);
}

// Moves the frame's clock to tomorrow and makes the page visible again.
function wakeTomorrow(frame) {
  const RealDate = frame.Date;
  frame.Date = class extends RealDate {
    constructor(...args) {
      super(...(args.length ? args : [RealDate.now() + 86400000]));
    }
  };
  frame.document.dispatchEvent(new frame.Event('visibilitychange'));
}

// Puts stand-ins in place of the share menu and the clipboard, and lists their calls.
function fakeShare(frame, {touch, share, copy = async () => {}}) {
  const calls = [];
  const set = (name, value) => Object.defineProperty(frame.navigator, name, {value});
  set('maxTouchPoints', touch ? 5 : 0);
  set('share', () => { calls.push('share'); return share(); });
  set('clipboard', {writeText: () => { calls.push('copy'); return copy(); }});
  return calls;
}

const pause = () => new Promise((resolve) => setTimeout(resolve, 50));
const FINISHED = {seenHelp: true, plays: plays({[today]: WON})};

function page(name, {saved = {seenHelp: true, plays: plays()}, url = PAGE, size = [390, 664]}, fn) {
  test(`page: ${name}`, async () => {
    const before = localStorage.getItem(KEY);
    if (saved) localStorage.setItem(KEY, JSON.stringify(saved));
    else localStorage.removeItem(KEY);
    const frame = document.createElement('iframe');
    frame.style.cssText = `width:${size[0]}px;height:${size[1]}px;border:0`;
    try {
      const open = async () => {
        await new Promise((resolve) => {
          frame.onload = resolve;
          frame.src = url;
          if (!frame.isConnected) document.body.append(frame);
        });
        await until(() => !frame.contentDocument.getElementById('note').hidden ||
          frame.contentDocument.getElementById('title').textContent, 'the puzzle');
      };
      await open();
      const $ = (selector) => frame.contentDocument.querySelector(selector);
      await fn({
        $, open, window: () => frame.contentWindow,
        shown: (selector) => $(selector).getClientRects().length > 0,
        row: (n) => [...$('#grid').children[n - 1].children].map((cell) => cell.textContent).join(' ').trim(),
        type: (keys) => [...String(keys)].forEach((key) => $(`[data-key="${key}"]`).click()),
        go: () => $('[data-key="go"]').click(),
        stored: () => JSON.parse(localStorage.getItem(KEY)),
      });
    } finally {
      frame.remove();
      if (before === null) localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, before);
    }
  });
}

page('an empty row is not a guess', {}, ({go, row, stored}) => {
  go();
  eq(row(1), 'vpiši ceno');
  eq(stored().plays.home, {});
});

page('a leading zero is not typed', {}, ({type, row}) => {
  type(0);
  eq(row(1), 'vpiši ceno');
});

page('a guess fills a row and is saved', {}, async ({type, go, row, stored, open}) => {
  type(90000);
  eq(row(1), '90.000 €');
  go();
  eq(row(1), '90.000 € ↑');
  eq(row(2), 'vpiši ceno');
  eq(stored().plays.home, {[today]: {g: [90000], done: false, won: false, live: true}});
  await open();
  eq(row(1), '90.000 € ↑');
});

page('digits past the limit are ignored', {}, ({type, row}) => {
  type(1234567891);
  eq(row(1), '12.345.678 €');
});

page('delete removes the last digit', {}, ({type, $, row}) => {
  type(123);
  $('[data-key="del"]').click();
  eq(row(1), '12 €');
});

page('groceries are typed in cents', {}, async ({$, type, row}) => {
  $('[data-tab="food"]').click();
  await until(() => $('#title').textContent.includes('mleko'), 'the food puzzle');
  type(1);
  eq(row(1), '0,01 €');
  type(19);
  eq(row(1), '1,19 €');
});

page('a hit replaces the keys with the price', {}, ({$, type, go, row, shown}) => {
  eq(shown('#end'), false);
  type(answer);
  go();
  eq(row(1).endsWith('✓'), true);
  eq(shown('#pad'), false);
  eq($('#price').textContent.replace(/\D/g, ''), String(answer));
  eq($('#label').textContent, 'Prodano za');
  eq($('#next').textContent, 'Živila →');
  eq($('[data-tab="home"] i').className, 'won');
});

page('six misses end the game', {}, ({$, type, go, shown, stored}) => {
  for (let i = 0; i < 6; i++) {
    type(1000);
    go();
  }
  eq(shown('#pad'), false);
  eq(shown('#price'), true);
  eq($('[data-tab="home"] i').className, 'lost');
  eq(stored().plays.home[today].won, false);
});

page('the keyboard types and guesses', {}, ({$, window, row}) => {
  const key = (name) => $('body').dispatchEvent(new (window().KeyboardEvent)('keydown', {key: name, bubbles: true}));
  ['1', '2', 'Backspace', '0', 'Enter'].forEach(key);
  eq(row(1), '10 € ↑');
});

page('a tab without data says Kmalu', {}, ({$, shown}) => {
  $('[data-tab="car"]').click();
  eq($('#note').textContent, 'Kmalu');
  eq([shown('#main'), shown('#pad'), shown('#end')], [false, false, false]);
});

page('help opens on the first visit only', {saved: null}, async ({$, shown, open}) => {
  eq($('#sheet h2').textContent, 'Kako se igra');
  $('[data-close]').click();
  eq(shown('#sheet'), false);
  await open();
  eq(shown('#sheet'), false);
});

page('a missing folder gives a message and a retry', {url: '../index.html?data=tests/nope'}, async ({$, shown}) => {
  eq($('#note').textContent, 'Ni povezave. Poskusi znova.');
  eq(shown('#pad'), false);
  $('#note button').click();
  await until(() => shown('#note'), 'the message again');
});

page('a picture that fails leaves the game playable', {}, async ({$, type, row}) => {
  $('#media img').src = 'tests/nope.jpg';
  await until(() => $('#media .note'), 'the message');
  eq($('#media').textContent, 'Ni povezave. Poskusi znova.');
  type(5);
  eq(row(1), '5 €');
  $('#media button').click();
  await until(() => $('#media img')?.naturalWidth, 'the picture');
});

page('an archive game stays out of streak and statistics', {url: `${PAGE}&day=1`}, async ({$, type, go, shown, stored}) => {
  eq($('#past').textContent, 'Arhiv · 18. 12. 2026 Danes');
  type(HOME_ANSWERS[0]);
  go();
  eq(stored().plays.home[1].live, false);
  $('[data-open="stats"]').click();
  eq([...$('#sheet').querySelectorAll('.nums b')].map((b) => b.textContent), ['0', '0', '0', '0']);
  $('[data-close]').click();
  $('[data-today]').click();
  eq(shown('#past'), false);
});

page('a game finished from the archive no longer counts', {
  url: `${PAGE}&day=1`,
  saved: {seenHelp: true, plays: plays({1: {g: [1000], done: false, won: false, live: true}})},
}, ({type, go, stored}) => {
  type(HOME_ANSWERS[0]);
  go();
  eq(stored().plays.home[1], {g: [1000, HOME_ANSWERS[0]], done: true, won: true, live: false});
});

page('a day outside the calendar opens today', {url: `${PAGE}&day=99999`}, ({shown}) => {
  eq(shown('#past'), false);
});

page('the archive opens a past day', {saved: {seenHelp: true, plays: plays({[today]: WON})}}, async ({$, shown}) => {
  $('[data-open="archive"]').click();
  eq($(`[data-day="${today}"] i`).className, 'w');
  eq($(`[data-day="${today + 1}"]`), null);
  $('[data-day="2"]').click();
  eq(shown('#sheet'), false);
  eq($('#past-date').textContent, '19. 12. 2026');
});

page('share copies the text', {saved: {seenHelp: true, plays: plays({[today]: WON}, {[today]: {...WON, g: [2], won: true}})}}, async ({$, window}) => {
  let copied = '';
  Object.defineProperty(window().navigator, 'clipboard', {value: {writeText: async (text) => { copied = text; }}});
  Object.defineProperty(window().navigator, 'maxTouchPoints', {value: 0});
  $('[data-share="one"]').click();
  await until(() => copied, 'the copy');
  eq(copied, `Cenko ${today} 🏠 2/6\n${100000 / answer < 0.75 ? '⬜' : '🟧'}🟩\nhttps://example.org/cenko/`);
  await until(() => $('#toast').textContent === 'Kopirano', 'the toast');
  copied = '';
  $('[data-share="all"]').click();
  await until(() => copied, 'the second copy');
  eq(copied.split('\n').length, 4);
  eq(copied.split('\n')[2], '🛒 🟩');
  eq(/^\d\d:\d\d:\d\d$/.test($('#count').textContent), true);
});

page('a cancelled share does nothing', {saved: FINISHED}, async ({$, window, shown}) => {
  const calls = fakeShare(window(), {touch: true, share: async () => { throw new DOMException('', 'AbortError'); }});
  $('[data-share="one"]').click();
  await until(() => calls.length, 'the share');
  await pause();
  eq(calls, ['share']);
  eq($('#toast').textContent, '');
  eq(shown('#sheet'), false);
});

page('a failed share copies instead', {saved: FINISHED}, async ({$, window}) => {
  const calls = fakeShare(window(), {touch: true, share: async () => { throw new DOMException('', 'NotAllowedError'); }});
  $('[data-share="one"]').click();
  await until(() => $('#toast').textContent === 'Kopirano', 'the toast');
  eq(calls, ['share', 'copy']);
});

page('taps are ignored while a share is pending', {saved: FINISHED}, async ({$, window}) => {
  let close;
  const calls = fakeShare(window(), {touch: true, share: () => new Promise((resolve) => { close = resolve; })});
  $('[data-share="one"]').click();
  await until(() => close, 'the share');
  $('[data-share="one"]').click();
  $('[data-share="all"]').click();
  await pause();
  eq(calls, ['share']);
  close();
  await pause();
  $('[data-share="one"]').click();
  await until(() => calls.length === 2, 'a new share');
});

page('text that cannot be copied is shown', {saved: {seenHelp: true, plays: plays({[today]: WON})}}, async ({$, window, shown}) => {
  const nav = window().navigator;
  Object.defineProperty(nav, 'maxTouchPoints', {value: 0});
  Object.defineProperty(nav, 'clipboard', {value: {writeText: async () => { throw new Error('denied'); }}});
  $('[data-share="one"]').click();
  await until(() => shown('#sheet'), 'the sheet');
  eq($('#sheet pre').textContent.startsWith(`Cenko ${today} 🏠 2/6`), true);
});

page('a later date brings the new day', {saved: {seenHelp: true, plays: plays({[today]: WON})}}, async ({$, window, shown}) => {
  eq(shown('#end'), true);
  wakeTomorrow(window());
  await until(() => shown('#pad') && $('.cur'), 'the new puzzle');
  eq(shown('#past'), false);
  $('[data-open="archive"]').click();
  eq($('.today').dataset.day, String(today + 1));
});

page('nothing is requested from another host', {}, ({$, window}) => {
  const other = window().performance.getEntriesByType('resource')
    .filter(({name}) => new URL(name).origin !== location.origin);
  eq(other.map(({name}) => name), []);
  eq($('#title').textContent.startsWith('Primer:'), true);
});

page('a tab tapped after the new day failed to load opens that tab', {}, async ({$, window, shown, type, go, stored}) => {
  const frame = window();
  const realFetch = frame.fetch;
  const asked = [];
  frame.fetch = async (url) => { asked.push(url); throw new Error('offline'); };
  wakeTomorrow(frame);
  await until(() => shown('#note'), 'the message');
  type(5);
  go();
  eq(stored().plays.home, {});
  frame.fetch = (url, options) => { asked.push(url); return realFetch.call(frame, url, options); };
  $('[data-tab="food"]').click();
  await until(() => $('#title').textContent.includes('mleko'), 'the food puzzle');
  eq(asked, ['manifest', 'manifest', 'food/1'].map((name) => `tests/fixtures/${name}.json`));
});

page('a tab tapped while the new day loads opens that tab', {}, async ({$, window}) => {
  const frame = window();
  const realFetch = frame.fetch;
  const asked = [];
  frame.fetch = (url, options) => { asked.push(url); return realFetch.call(frame, url, options); };
  wakeTomorrow(frame);
  $('[data-tab="food"]').click();
  await until(() => $('#title').textContent.includes('mleko'), 'the food puzzle');
  eq(asked.filter((url) => !url.endsWith('manifest.json')), ['tests/fixtures/food/1.json']);
});

const box = ($, selector) => $(selector).getBoundingClientRect();
const scrolls = ($) => $('html').scrollHeight > $('html').clientHeight;

for (const size of [[360, 640], [375, 600]]) {
  page(`long texts fit on an archive day at ${size.join('x')}`, {url: `${LONG}&day=1`, size}, ({$, shown}) => {
    eq(shown('#past'), true);
    eq(box($, '.row:last-child').bottom < box($, '.key').top, true);
    eq(scrolls($), false);
  });

  page(`the page scrolls when nothing else helps at ${size.join('x')}`, {url: `${LONG}&day=1`, size}, ({$}) => {
    const before = box($, '.row').height;
    $('#title').textContent = 'Zelo dolg naslov '.repeat(20);
    eq(scrolls($), true);
    const parts = ['.top', '#tabs', '#past', '#media', '#credit', '.clue', '#grid', '#pad'];
    const gaps = parts.slice(1).map((part, i) => box($, part).top - box($, parts[i]).bottom);
    eq(gaps.every((gap) => gap >= -0.5), true);
    eq(box($, '.row').height, before);
  });
}

for (const size of [[390, 780], [390, 664], [360, 640], [375, 600]]) {
  page(`the circle is whole at ${size.join('x')}`, {url: LONG, size}, async ({$}) => {
    const inside = () => {
      const [circle, media] = [box($, '#media circle'), box($, '#media')];
      return circle.top >= media.top + 1 && circle.bottom <= media.bottom - 1;
    };
    await until(inside, 'the circle to be inside the picture');
  });
}

page('nothing half-filled shows while a finished game loads', {
  saved: {seenHelp: true, plays: plays({}, {[today]: {...WON, g: [2]}})},
}, async ({$, window}) => {
  const frame = window();
  const realFetch = frame.fetch;
  let answer;
  frame.fetch = (...args) => new Promise((resolve) => { answer = () => resolve(realFetch.apply(frame, args)); });
  $('[data-tab="food"]').click();
  eq(frame.getComputedStyle($('#next')).visibility, 'hidden');
  eq(frame.getComputedStyle($('#deli')).visibility, 'hidden');
  answer();
  await until(() => frame.getComputedStyle($('#deli')).visibility === 'visible', 'the end block');
  eq($('#price').textContent, '2,00 €');
});

page('rows are described in words', {url: `${PAGE}&day=1`}, ({$, type, go}) => {
  const label = (n) => $('#grid').children[n - 1].getAttribute('aria-label');
  for (const price of [60000, 180000, 240000, 200000]) {
    type(price);
    go();
  }
  eq([1, 2, 3, 4, 5].map(label), [
    '60.000 €. Več kot 25 % stran. Prava cena je višja.',
    '180.000 €. Do 25 % stran. Prava cena je višja.',
    '240.000 €. Do 25 % stran. Prava cena je nižja.',
    '200.000 €. Do 5 % stran. Zadetek.',
    null,
  ]);
  eq($('#grid').getAttribute('aria-live'), 'polite');
  $('[data-open="stats"]').click();
  eq($('[data-stats="home"]').getAttribute('aria-current'), 'true');
  eq($('[data-stats="food"]').getAttribute('aria-current'), 'false');
});

page('typing leaves the finished rows alone', {}, ({$, type, go}) => {
  type(1000);
  go();
  const first = $('.row');
  type(12);
  eq(first === $('.row'), true);
});

page('the last guess from the keyboard moves the focus to Deli', {}, ({$, window, type}) => {
  type(answer);
  const enter = new (window().KeyboardEvent)('keydown', {key: 'Enter', bubbles: true, cancelable: true});
  $('body').dispatchEvent(enter);
  eq($('#deli').ownerDocument.activeElement.id, 'deli');
  eq(enter.defaultPrevented, true);
});

page('a page restored by Back takes over what was saved meanwhile', {}, ({$, window, row, type, go, stored}) => {
  const frame = window();
  // Leaves only pageshow to bring the news.
  frame.addEventListener('storage', (event) => event.stopImmediatePropagation(), true);
  localStorage.setItem(KEY, JSON.stringify({seenHelp: true, plays: plays({[today]: {g: [1000], done: false, won: false, live: true}})}));
  frame.dispatchEvent(new frame.PageTransitionEvent('pageshow', {persisted: true}));
  eq(row(1), '1.000 € ↑');
  type(2000);
  go();
  eq(stored().plays.home[today].g, [1000, 2000]);
});
