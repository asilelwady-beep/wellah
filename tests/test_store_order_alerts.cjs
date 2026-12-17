const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {createContext, runInContext} = require('node:vm');

test('a new store order plays four chimes two seconds apart and then stops', async () => {
  const html = readFileSync(join(__dirname, '../store.html'), 'utf8');
  const start = html.indexOf('async function refresh(force=false)');
  const end = html.indexOf('async function mutate(', start);
  const alert = {hidden: true, dataset: {}};
  const played = [];
  const timers = new Map();
  let nextTimer = 0;
  function tick(delay=2000) {
    assert.equal(timers.size, 1);
    const [[id, timer]] = timers;
    timers.delete(id);
    assert.equal(timer.delay, delay);
    timer.handler();
  }
  const order = id => ({id, order_number: id + 1000, can_prepare: true});
  const context = createContext({
    sessionReady: true, sessionState: 'signed-in', sessionVersion: 1,
    loading: false, signingOut: false, nativeAlertsRunning: false, heardOrders: null,
    storeToneKeys: new Set(['clear', 'bell', 'pulse']),
    login: {}, dashboard: {}, byId: () => alert, render() {}, syncNativeStoreAlerts() {},
    storeChimesPerAlert: 4, storeChimeIntervalMs: 2000,
    remainingStoreChimes: 0, storeChimeTimer: null, storeAudio: null,
    setTimeout(handler, delay) { timers.set(++nextTimer, {handler, delay}); return nextTimer; },
    clearTimeout(id) { timers.delete(id); },
    message: error => { throw Error(error); },
  });
  context.request = async path => {
    assert.equal(path, 'store/orders?view=current');
    return context.snapshot;
  };
  context.playStoreTone = async () => played.push(context.storeTone);
  const chimeStart = html.indexOf('function playNextStoreChime()');
  const chimeEnd = html.indexOf("byId('sound').onclick", chimeStart);
  runInContext(html.slice(chimeStart, chimeEnd) + html.slice(start, end), context);
  let repeat;
  const refresh = async (tone, ...orders) => {
    context.snapshot = {notification_tone: tone, notification_repeat: repeat, orders};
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

  repeat = {count: 3, interval_seconds: 5};
  await refresh('pulse', order(1), order(2), order(3));
  tick(5000);
  tick(5000);
  tick(5000);
  assert.equal(played.length, 7);
  assert.equal(timers.size, 0);

  await refresh('pulse', order(1), order(2), order(3), order(4));
  assert.equal(played.length, 8);
  context.stopStoreChimes();
  assert.equal(timers.size, 0);

  context.nativeAlertsRunning = true;
  await refresh('pulse', order(5));
  assert.equal(played.length, 8);
  assert.equal(timers.size, 0);
});

test('driver offer and customer confirmation respect the configured count and interval', () => {
  const html = readFileSync(join(__dirname, '../index.html'), 'utf8');
  const driverStart = html.indexOf('let driverOfferReminder=null;');
  const driverEnd = html.indexOf('async function setDriverBreak', driverStart);
  const customerStart = html.indexOf('const messageToneTimers=new Map();');
  const customerEnd = html.indexOf('function drawChatNotifications', customerStart);
  const timers = new Map();
  const played = [];
  let id = 0;
  let offers = [{id: 1, offer_until: 50}];
  const context = createContext({
    state: {user: {id: 1}, notification_tone: 'bell', notification_repeat: {count: 3, interval_seconds: 5}},
    token: 'demo', tab: 'driver', window: {}, messageAudio: {}, activeNotificationTones: new Map(),
    localStorage: {getItem: () => null}, driverOfferAccount: 1,
    heardDriverOffers: new Set(), offeredNow: () => offers, notifyNewOrder() {},
    playDriverAlarm() { played.push('driver'); return true; },
    playNotificationTone(audio, tone) { played.push(tone); return true; },
    setTimeout(callback, delay) { assert.equal(delay, 5000); timers.set(++id, callback); return id; },
    clearTimeout(key) { timers.delete(key); },
  });
  function tick() {
    assert.equal(timers.size, 1);
    const [[key, callback]] = timers;
    timers.delete(key);
    callback();
  }
  runInContext(html.slice(driverStart, driverEnd) + html.slice(customerStart, customerEnd), context);
  context.checkDriverOffers();
  context.checkDriverOffers();
  tick();
  tick();
  assert.deepEqual(played, ['driver', 'driver', 'driver']);
  assert.equal(timers.size, 0);

  context.state.notification_repeat.count = 0;
  offers = [{id: 2, offer_until: 50}];
  context.checkDriverOffers();
  tick();
  offers = [];
  context.checkDriverOffers();
  assert.equal(timers.size, 0);

  context.tab = 'customer';
  context.state.notification_repeat.count = 2;
  context.playOrderConfirmationTone(7);
  context.playOrderConfirmationTone(7);
  tick();
  assert.deepEqual(played.slice(-2), ['bell', 'bell']);
  assert.equal(timers.size, 0);
});
