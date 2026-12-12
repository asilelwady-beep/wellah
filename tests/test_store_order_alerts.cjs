const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const {test} = require('node:test');
const {createContext, runInContext} = require('node:vm');

test('store alert uses the latest dashboard tone and plays once for each new batch', async () => {
  const html = readFileSync(join(__dirname, '../store.html'), 'utf8');
  const start = html.indexOf('async function refresh(force=false)');
  const end = html.indexOf('async function mutate(', start);
  const alert = {hidden: true};
  const played = [];
  const order = id => ({id, order_number: id + 1000, can_prepare: true});
  const context = createContext({
    sessionReady: true, sessionState: 'signed-in', sessionVersion: 1,
    loading: false, signingOut: false, nativeAlertsRunning: false, heardOrders: null,
    storeToneKeys: new Set(['clear', 'bell', 'pulse']),
    login: {}, dashboard: {}, byId: () => alert, render() {}, syncNativeStoreAlerts() {},
    message: error => { throw Error(error); },
  });
  context.request = async () => context.snapshot;
  context.playStoreTone = async () => played.push(context.storeTone);
  runInContext(html.slice(start, end), context);
  const refresh = async (tone, ...orders) => {
    context.snapshot = {notification_tone: tone, orders};
    await context.refresh();
  };

  await refresh('clear', order(1));
  await refresh('bell', order(1), order(2));
  assert.equal(alert.hidden, false);
  assert.match(alert.textContent, /1002/);
  await refresh('pulse', order(1), order(2));
  await refresh('pulse', order(1), order(2), order(3));
  assert.deepEqual(played, ['bell', 'pulse']);

  context.nativeAlertsRunning = true;
  await refresh('pulse', order(4));
  assert.deepEqual(played, ['bell', 'pulse']);
});
