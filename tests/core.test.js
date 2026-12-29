import {
  MAX_GUESSES, judge, ljDate, dayNumber, dateOfDay, fileNumber, secondsToMidnight,
  parseEntry, formatPrice, newPlay, applyGuess, squares, shareOne, shareAll, streak, stats,
} from '../js/core.js';

const START = '2026-12-29';

test('judge: bands and direction', () => {
  eq(judge(100, 100), {band: 'hit', up: false});
  eq(judge(95, 100).band, 'hit');
  eq(judge(105, 100).band, 'hit');
  eq(judge(94.9, 100).band, 'near');
  eq(judge(75, 100), {band: 'near', up: true});
  eq(judge(125, 100), {band: 'near', up: false});
  eq(judge(126, 100).band, 'far');
  eq(judge(74, 100).band, 'far');
  eq(judge(1.24, 1.19).band, 'hit');
  eq(judge(1.25, 1.19).band, 'near');
});

test('judge: exact limits in cents are not lost to rounding', () => {
  eq(judge(2.10, 2.00).band, 'hit');
  eq(judge(1.50, 1.20).band, 'near');
});

test('ljDate: Ljubljana calendar date', () => {
  eq(ljDate(new Date('2026-12-29T22:59:00Z')), '2026-12-29');
  eq(ljDate(new Date('2026-12-29T23:00:00Z')), '2026-12-30'); // CET is UTC+1
  eq(ljDate(new Date('2027-06-30T22:00:00Z')), '2027-07-01'); // CEST is UTC+2
});

test('dayNumber: counts from 1, never below', () => {
  eq(dayNumber('2026-12-29', START), 1);
  eq(dayNumber('2027-01-01', START), 4);
  eq(dayNumber('2027-03-29', START), 91); // across the March clock change
  eq(dayNumber('2026-12-01', START), 1);
});

test('dateOfDay', () => {
  eq(dateOfDay(1, START), START);
  eq(dateOfDay(4, START), '2027-01-01');
  eq(dateOfDay(91, START), '2027-03-29');
});

test('fileNumber: recycles past the list, null when empty', () => {
  eq(fileNumber(5, 400), 5);
  eq(fileNumber(400, 400), 400);
  eq(fileNumber(401, 400), 1);
  eq(fileNumber(3, 0), null);
});

test('secondsToMidnight', () => {
  eq(secondsToMidnight(new Date('2026-12-29T22:59:30Z')), 30);
  eq(secondsToMidnight(new Date('2026-12-29T22:59:30.500Z')), 30);
  eq(secondsToMidnight(new Date('2026-12-29T23:00:00Z')), 86400);
});

test('secondsToMidnight: clock-change days are 23 and 25 hours', () => {
  eq(secondsToMidnight(new Date('2027-03-27T23:00:00Z')), 23 * 3600);
  eq(secondsToMidnight(new Date('2027-10-30T22:00:00Z')), 25 * 3600);
});

test('parseEntry', () => {
  eq(parseEntry('', 0), 0);
  eq(parseEntry('128000', 0), 128000);
  eq(parseEntry('119', 2), 1.19);
  eq(parseEntry('5', 2), 0.05);
});

test('formatPrice', () => {
  eq(formatPrice(128000, 0), '128.000 €');
  eq(formatPrice(6000, 0), '6.000 €');
  eq(formatPrice(950, 0), '950 €');
  eq(formatPrice(1.19, 2), '1,19 €');
  eq(formatPrice(1234.5, 2), '1.234,50 €');
  eq(formatPrice(1250000, 0), '1.250.000 €');
});

test('newPlay and applyGuess: miss, empty entry, hit, finished', () => {
  eq(newPlay(false), {g: [], done: false, won: false, live: false});
  let p = newPlay(true);
  p = applyGuess(p, 60000, 128000);
  eq(p, {g: [60000], done: false, won: false, live: true});
  p = applyGuess(p, 0, 128000);
  eq(p.g.length, 1);
  p = applyGuess(p, 125000, 128000);
  eq([p.done, p.won], [true, true]);
  eq(applyGuess(p, 1, 128000), p);
});

test('applyGuess: does not change the play passed in', () => {
  const p = newPlay(true);
  applyGuess(p, 60000, 128000);
  eq(p.g, []);
});

test('applyGuess: six misses end the game as a loss', () => {
  eq(MAX_GUESSES, 6);
  let p = newPlay(true);
  for (let i = 1; i <= 5; i++) p = applyGuess(p, i, 128000);
  eq([p.done, p.won], [false, false]);
  p = applyGuess(p, 6, 128000);
  eq([p.done, p.won], [true, false]);
  eq(applyGuess(p, 128000, 128000), p);
});

test('squares', () => {
  eq(squares([60000, 150000, 125000], 128000), '⬜🟧🟩');
  eq(squares([], 128000), '');
});

test('shareOne', () => {
  eq(shareOne({day: 12, icon: '🏠', guesses: [60000, 150000, 125000], answer: 128000, url: 'U'}),
    'Cenko 12 🏠 3/6\n⬜🟧🟩\nU');
  eq(shareOne({day: 12, icon: '🏠', guesses: [1, 2, 3, 4, 5, 6], answer: 128000, url: 'U'}),
    'Cenko 12 🏠 X/6\n⬜⬜⬜⬜⬜⬜\nU');
});

test('shareAll', () => {
  eq(shareAll({day: 12, url: 'U', games: [
    {icon: '🏠', guesses: [125000], answer: 128000},
    {icon: '🛒', guesses: [1.5, 1.2], answer: 1.19},
  ]}), 'Cenko 12\n🏠 🟩\n🛒 ⬜🟩\nU');
});

const done = (won = true, n = 1, live = true) =>
  ({g: Array(n).fill(1), done: true, won, live});
const plays = (home = {}, food = {}, car = {}) => ({home, food, car});

test('streak: days finished in any game', () => {
  const p = plays({10: done()}, {11: done(false, 6)}, {12: done()});
  eq(streak(p, 12), {current: 3, longest: 3});
  eq(streak(p, 13), {current: 3, longest: 3});
  eq(streak(p, 14), {current: 0, longest: 3});
});

test('streak: nothing played', () => {
  eq(streak(plays(), 5), {current: 0, longest: 0});
});

test('streak: archive and unfinished plays do not count', () => {
  const unfinished = {g: [1], done: false, won: false, live: true};
  eq(streak(plays({12: done(true, 1, false)}), 12), {current: 0, longest: 0});
  eq(streak(plays({12: unfinished}), 12), {current: 0, longest: 0});
  eq(streak(plays({11: done(), 12: unfinished}), 12), {current: 1, longest: 1});
});

test('streak: longest run', () => {
  const home = {};
  for (const d of [1, 2, 5, 6, 7, 8, 9]) home[d] = done();
  eq(streak(plays(home), 20), {current: 0, longest: 5});
});

test('stats', () => {
  eq(stats({1: done(true, 3), 2: done(true, 3), 3: done(false, 6)}),
    {played: 3, hitPct: 67, dist: [0, 0, 2, 0, 0, 0, 1]});
});

test('stats: a hit on the sixth guess is not a loss', () => {
  eq(stats({1: done(true, 6)}), {played: 1, hitPct: 100, dist: [0, 0, 0, 0, 0, 1, 0]});
});

test('stats: archive and unfinished plays are ignored', () => {
  eq(stats({1: done(true, 2, false), 2: {g: [1], done: false, won: false, live: true}}),
    {played: 0, hitPct: 0, dist: [0, 0, 0, 0, 0, 0, 0]});
});

test('applyGuess: a guess that is not a finite number uses no row', () => {
  const p = newPlay(true);
  eq(applyGuess(p, Infinity, 128000), p);
  eq(applyGuess(p, NaN, 128000), p);
  eq(applyGuess(p, parseEntry('9'.repeat(400), 0), 128000), p);
});
