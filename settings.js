const { randomBytes } = require('node:crypto');

function normalizeOrigins(input) {
  const origins = [...new Set(input.split(/[\s,]+/u).filter(Boolean))];
  if (!origins.length) throw new Error('Nhập địa chỉ trang ProBox One.');
  return origins.map(value => {
    const url = new URL(value);
    const development = url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname);
    if (!(development || url.protocol === 'https:') || url.username || url.password
      || url.pathname !== '/' || url.search || url.hash || url.hostname.includes('*')) {
      throw new Error('Nhập origin HTTPS của ProBox One, ví dụ https://cong-ty.probox.one.');
    }
    return url.origin;
  });
}

function newToken() {
  return 'pbl_' + randomBytes(32).toString('hex');
}

module.exports = { normalizeOrigins, newToken };
