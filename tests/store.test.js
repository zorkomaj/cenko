import {load, save} from '../js/store.js';

const KEY = 'cenko.v1';
const empty = () => ({seenHelp: false, plays: {home: {}, food: {}, car: {}}});

// Puts back whatever was saved before, so opening the test page never wipes a game.
function withStorage(fn) {
  return () => {
    const before = localStorage.getItem(KEY);
    localStorage.removeItem(KEY);
    try {
      fn();
    } finally {
      if (before === null) localStorage.removeItem(KEY);
      else localStorage.setItem(KEY, before);
    }
  };
}

// Methods are swapped on the prototype: assigning to localStorage itself only stores an item.
function withBroken(method, fn) {
  const original = Storage.prototype[method];
  let calls = 0;
  Storage.prototype[method] = () => {
    calls++;
    throw new Error('broken');
  };
  try {
    fn();
  } finally {
    Storage.prototype[method] = original;
  }
  eq(calls > 0, true);
}

test('load: empty storage', withStorage(() => {
  eq(load(), empty());
}));

test('save then load round-trips', withStorage(() => {
  const state = empty();
  state.seenHelp = true;
  state.plays.home['12'] = {g: [60000], done: false, won: false, live: true};
  state.plays.food['11'] = {g: [1.19], done: true, won: true, live: false};
  save(state);
  eq(load(), state);
  eq(JSON.parse(localStorage.getItem(KEY)), state);
}));

test('load: broken JSON', withStorage(() => {
  localStorage.setItem(KEY, '{broken');
  eq(load(), empty());
}));

test('load: valid JSON of the wrong shape', withStorage(() => {
  for (const text of ['null', '5', '"x"', '[]', '{}', '{"plays":null}', '{"plays":{"home":7,"food":[1]}}']) {
    localStorage.setItem(KEY, text);
    eq(load(), empty());
  }
}));

test('load: a damaged play is dropped, the others are kept', withStorage(() => {
  const good = {g: [1], done: true, won: false, live: true};
  localStorage.setItem(KEY, JSON.stringify({plays: {home: {1: null, 2: {done: true}, 3: good}}}));
  eq(load().plays.home, {3: good});
}));

test('load: unreadable storage', withStorage(() => {
  withBroken('getItem', () => eq(load(), empty()));
}));

test('save: a full storage does not throw', withStorage(() => {
  withBroken('setItem', () => save(empty()));
}));

test('load: plays that could not have been played are dropped', withStorage(() => {
  const good = {g: [1, 2, 3, 4, 5, 6], done: true, won: false, live: true};
  const bad = {
    // finished without a single guess
    1: {g: [], done: true, won: true, live: true},
    // more guesses than rows
    2: {g: [1, 1, 1, 1, 1, 1, 1], done: false, won: false, live: true},
    3: {g: [1, 1, 1, 1, 1, 1, 1, 1, 1], done: true, won: true, live: true},
    // guesses that are not positive numbers
    4: {g: ['x', null], done: false, won: false, live: true},
    5: {g: [0], done: false, won: false, live: true},
    6: {g: [-5], done: false, won: false, live: true},
    // flags that are missing or not booleans
    7: {g: [1], won: false, live: true},
    8: {g: [1], done: true, won: 'yes', live: true},
    9: {g: [1], done: true, won: true, live: 1},
  };
  localStorage.setItem(KEY, JSON.stringify({plays: {home: {...bad, 10: good}}}));
  eq(load().plays.home, {10: good});
}));
