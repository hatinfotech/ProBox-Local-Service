const { deepEqual, match, notEqual, throws } = require('node:assert/strict');
const { test } = require('node:test');
const { normalizeOrigins, newToken } = require('../settings');

test('accepts the tenant HTTPS origin and loopback developer origin', () => {
  deepEqual(normalizeOrigins('https://tenant.example/\nhttp://localhost:4200'), [
    'https://tenant.example', 'http://localhost:4200',
  ]);
});

test('rejects patterns, paths and non-loopback HTTP', () => {
  for (const origin of ['https://*.example', 'https://example/path', 'http://example', 'https://user@example', '']) {
    throws(() => normalizeOrigins(origin));
  }
});

test('generates independent local tokens', () => {
  match(newToken(), /^pbl_[a-f0-9]{64}$/);
  notEqual(newToken(), newToken());
});
