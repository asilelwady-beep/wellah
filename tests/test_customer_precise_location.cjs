const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const test = require('node:test');

function fixture() {
  const source = fs.readFileSync('maps.js', 'utf8');
  const callbacks = {};
  const cleared = [];
  const context = vm.createContext({
    navigator: {geolocation: {
      watchPosition(success, failure, options) {
        Object.assign(callbacks, {success, failure, options});
        return 7;
      },
      clearWatch(id) { cleared.push(id); },
    }},
    setTimeout(callback) { callbacks.timeout = callback; return 1; },
    clearTimeout() {},
  });
  vm.runInContext('let pendingAndroidCustomerGps;', context);
  for (const [start, end] of [['validMapPoint', 'parseMapCoordinates'],
                              ['getAndroidCustomerGps', 'clearMaps']]) {
    vm.runInContext(source.slice(source.indexOf('function ' + start), source.indexOf('function ' + end)), context);
  }
  return {getLocation: context.getPreciseCustomerLocation, callbacks, cleared, context};
}

function fix(accuracy, age = 0) {
  return {coords: {latitude: 29.85, longitude: 31.27, accuracy}, timestamp: Date.now() - age};
}

test('waits for a recent and precise location before accepting coordinates', async () => {
  const {getLocation, callbacks, cleared} = fixture();
  const pending = getLocation();
  assert.equal(callbacks.options.enableHighAccuracy, true);
  assert.equal(callbacks.options.maximumAge, 0);
  callbacks.success(fix(1200));
  callbacks.success(fix(15, 120000));
  assert.deepEqual(cleared, []);
  const precise = fix(19);
  callbacks.success(precise);
  assert.equal(await pending, precise);
  assert.deepEqual(cleared, [7]);
});

test('times out and clears the watch when Android only supplies approximate location', async () => {
  const {getLocation, callbacks, cleared} = fixture();
  const pending = getLocation();
  callbacks.success(fix(1000));
  callbacks.timeout();
  await assert.rejects(pending, /الموقع الدقيق/);
  assert.deepEqual(cleared, [7]);
});


test('uses Android satellite GPS and shares a pending native request', async () => {
  const {getLocation, callbacks, context} = fixture();
  const calls = [];
  const bridge = {postMessage(message) { calls.push(message); }};
  context.WallahaCustomerGps = bridge;
  const pending = getLocation();
  assert.equal(getLocation(), pending);
  assert.deepEqual(calls, ['locate']);
  assert.equal(callbacks.success, undefined);
  bridge.onmessage({data: JSON.stringify(fix(8).coords)});
  assert.equal((await pending).satelliteGps, true);
  assert.equal(bridge.onmessage, null);

  const denied = getLocation();
  bridge.onmessage({data: '{"error":"permission"}'});
  await assert.rejects(denied, /الموقع الدقيق/);
});
