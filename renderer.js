const form = document.querySelector('form');
const origins = document.querySelector('#origins');
const start = document.querySelector('button[type=submit]');
const stop = document.querySelector('#stop');
const copy = document.querySelector('#copy');
const status = document.querySelector('#status');

function render({ phase, message }) {
  start.disabled = phase !== 'stopped';
  origins.disabled = phase !== 'stopped';
  stop.disabled = phase === 'stopped' || phase === 'stopping';
  copy.disabled = phase !== 'ready';
  status.textContent = message || '';
}

window.localService.onStatus(render);
window.localService.initial().then(state => {
  origins.value = state.origins.join('\n');
  render(state);
});

form.addEventListener('submit', async event => {
  event.preventDefault();
  try {
    await window.localService.start(origins.value);
  } catch (error) {
    render({ phase: 'stopped', message: error.message });
  }
});

stop.addEventListener('click', () => window.localService.stop());

copy.addEventListener('click', async () => {
  if (await window.localService.copyToken()) status.textContent = 'Đã sao chép token của máy này.';
});
