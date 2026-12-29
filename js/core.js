// Game rules: pure functions, no DOM, no storage, no network.

export const MAX_GUESSES = 6;

const ZONE = 'Europe/Ljubljana';
const DAY_MS = 86400000;
const SQUARES = {far: '⬜', near: '🟧', hit: '🟩'};

export function judge(guess, answer) {
  const off = Math.abs(guess - answer) / answer;
  // The slack keeps exact limits inside their band: 2.10 against 2.00 is 5%.
  const within = (limit) => off <= limit + 1e-9;
  return {band: within(0.05) ? 'hit' : within(0.25) ? 'near' : 'far', up: answer > guess};
}

// The wall clock in Ljubljana at the given moment, written as if it were UTC.
function wallClock(time) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: ZONE, hourCycle: 'h23',
    year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit',
  }).formatToParts(time);
  const p = Object.fromEntries(parts.map(({type, value}) => [type, Number(value)]));
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
}

const isoDate = (utc) => new Date(utc).toISOString().slice(0, 10);
const utcOf = (dateStr) => Date.parse(`${dateStr}T00:00:00Z`);

export function ljDate(now = new Date()) {
  return isoDate(wallClock(now));
}

export function dayNumber(dateStr, startStr) {
  return Math.max(1, Math.round((utcOf(dateStr) - utcOf(startStr)) / DAY_MS) + 1);
}

export function dateOfDay(n, startStr) {
  return isoDate(utcOf(startStr) + (n - 1) * DAY_MS);
}

export function fileNumber(n, days) {
  if (!days) return null;
  return ((n - 1) % days) + 1;
}

export function secondsToMidnight(now = new Date()) {
  const midnight = utcOf(ljDate(now)) + DAY_MS;
  const offset = (time) => wallClock(time) - time;
  // Take the offset at the midnight itself, which may differ from the offset now.
  let at = midnight - offset(midnight);
  at = midnight - offset(at);
  return Math.ceil((at - now.getTime()) / 1000);
}

export function parseEntry(buf, decimals) {
  return Number(buf) / 10 ** decimals;
}

export function formatPrice(n, decimals) {
  const [whole, fraction] = n.toFixed(decimals).split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+$)/g, '.');
  return `${grouped}${fraction ? `,${fraction}` : ''} €`;
}

export function newPlay(live) {
  return {g: [], done: false, won: false, live};
}

export function applyGuess(play, guess, answer) {
  if (play.done || !Number.isFinite(guess) || guess <= 0) return play;
  const g = [...play.g, guess];
  const won = judge(guess, answer).band === 'hit';
  return {...play, g, won, done: won || g.length >= MAX_GUESSES};
}

export function squares(guesses, answer) {
  return guesses.map((guess) => SQUARES[judge(guess, answer).band]).join('');
}

export function shareOne({day, icon, guesses, answer, url}) {
  const won = guesses.some((guess) => judge(guess, answer).band === 'hit');
  const score = won ? guesses.length : 'X';
  return `Cenko ${day} ${icon} ${score}/${MAX_GUESSES}\n${squares(guesses, answer)}\n${url}`;
}

export function shareAll({day, url, games}) {
  const lines = games.map(({icon, guesses, answer}) => `${icon} ${squares(guesses, answer)}`);
  return [`Cenko ${day}`, ...lines, url].join('\n');
}

// Only games finished on their own day count towards streak and statistics.
const counts = (play) => play.done && play.live;

export function streak(plays, today) {
  const days = new Set();
  for (const game of Object.values(plays)) {
    for (const [day, play] of Object.entries(game)) {
      if (counts(play)) days.add(Number(day));
    }
  }

  let longest = 0;
  let run = 0;
  let previous;
  for (const day of [...days].sort((a, b) => a - b)) {
    run = day === previous + 1 ? run + 1 : 1;
    longest = Math.max(longest, run);
    previous = day;
  }

  // A streak stays alive until the end of a day that has not been played yet.
  let current = 0;
  for (let day = days.has(today) ? today : today - 1; days.has(day); day--) current++;

  return {current, longest};
}

export function stats(gamePlays) {
  const dist = Array(MAX_GUESSES + 1).fill(0);
  let played = 0;
  let hits = 0;
  for (const play of Object.values(gamePlays).filter(counts)) {
    played++;
    if (play.won) hits++;
    dist[play.won ? play.g.length - 1 : MAX_GUESSES]++;
  }
  return {played, hitPct: played ? Math.round((100 * hits) / played) : 0, dist};
}
