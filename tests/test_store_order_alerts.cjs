const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {createContext, runInContext} = require('node:vm');

test('a new store order plays four chimes two seconds apart and then stops', async () => {
  const html = readFileSync(join(__dirname, '../store.html'), 'utf8');
  const start = html.indexOf('async function refresh(force=false)');
  const end = html.indexOf('async function mutate(', start);
  const alert = {hidden: true};
  const played = [];
  const timers = new Map();
  let nextTimer = 0;
  function tick() {
    assert.equal(timers.size, 1);
    const [[id, timer]] = timers;
    timers.delete(id);
    assert.equal(timer.delay, 2000);
    timer.handler();
  }
  const order = id => ({id, order_number: id + 1000, can_prepare: true});
  const context = createContext({
    sessionReady: true, sessionState: 'signed-in', sessionVersion: 1,
    loading: false, signingOut: false, nativeAlertsRunning: false, heardOrders: null,
    storeToneKeys: new Set(['clear', 'bell', 'pulse']),
    login: {}, dashboard: {}, byId: () => alert, render() {}, syncNativeStoreAlerts() {},
    STORE_CHIMES_PER_ALERT: 4, STORE_CHIME_INTERVAL_MS: 2000,
    remainingStoreChimes: 0, storeChimeTimer: null, storeAudio: null,
    setTimeout(handler, delay) { timers.set(++nextTimer, {handler, delay}); return nextTimer; },
    clearTimeout(id) { timers.delete(id); },
    message: error => { throw Error(error); },
  });
  context.request = async () => context.snapshot;
  context.playStoreTone = async () => played.push(context.storeTone);
  const chimeStart = html.indexOf('function playNextStoreChime()');
  const chimeEnd = html.indexOf("byId('sound').onclick", chimeStart);
  runInContext(html.slice(chimeStart, chimeEnd) + html.slice(start, end), context);
  const refresh = async (tone, ...orders) => {
    context.snapshot = {notification_tone: tone, orders};
    await context.refresh();
  };

  await refresh('clear', order(1));
  assert.deepEqual(played, []);
  await refresh('bell', order(1), order(2));
  assert.equal(alert.hidden, false);
  assert.match(alert.textContent, /1002/);
  assert.deepEqual(played, ['bell']);
  await refresh('pulse', order(1), order(2));
  tick();
  tick();
  tick();
  tick();
  assert.deepEqual(played, ['bell', 'pulse', 'pulse', 'pulse']);
  assert.equal(timers.size, 0);
  await refresh('pulse', order(1), order(2));
  assert.equal(timers.size, 0);

  await refresh('pulse', order(1), order(2), order(3));
  assert.equal(played.length, 5);
  context.stopStoreChimes();
  assert.equal(timers.size, 0);

  context.nativeAlertsRunning = true;
  await refresh('pulse', order(4));
  assert.equal(played.length, 5);
  assert.equal(timers.size, 0);
});
