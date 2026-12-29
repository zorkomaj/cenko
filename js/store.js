// The saved game in localStorage. Storage may be missing, full or damaged; the game goes on.

import {MAX_GUESSES} from './core.js';

const KEY = 'cenko.v1';
const GAMES = ['home', 'food', 'car'];

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);

function isPlay(play) {
  if (!isObject(play) || !Array.isArray(play.g) || play.g.length > MAX_GUESSES) return false;
  if (!play.g.every((guess) => Number.isFinite(guess) && guess > 0)) return false;
  if (![play.done, play.won, play.live].every((flag) => typeof flag === 'boolean')) return false;
  // Nothing is finished or won without a guess.
  return play.g.length > 0 || (!play.done && !play.won);
}

export function load() {
  let saved;
  try {
    saved = JSON.parse(localStorage.getItem(KEY));
  } catch {
    saved = null;
  }

  const plays = {};
  for (const game of GAMES) {
    const stored = saved?.plays?.[game];
    plays[game] = Object.fromEntries(
      Object.entries(isObject(stored) ? stored : {}).filter(([, play]) => isPlay(play)),
    );
  }
  return {seenHelp: saved?.seenHelp === true, plays};
}

export function save(state) {
  try {
    localStorage.setItem(KEY, JSON.stringify(state));
  } catch {
    // Progress is then kept only while the page is open.
  }
}
