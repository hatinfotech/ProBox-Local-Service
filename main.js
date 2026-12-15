const { app, BrowserWindow, clipboard, ipcMain } = require('electron');
const { spawn } = require('node:child_process');
const { openSync, closeSync } = require('node:fs');
const fs = require('node:fs/promises');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { setTimeout: delay } = require('node:timers/promises');
const { newToken, normalizeOrigins } = require('./settings');

const page = path.join(__dirname, 'index.html');
const address = 'http://127.0.0.1:3002';
let window;
let config;
let child;
let task;
let status = 'stopped';
let quitting = false;
let stopRequested = false;

const statePath = (...parts) => path.join(app.getPath('userData'), ...parts);
const resourcePath = (...parts) => path.join(app.isPackaged ? process.resourcesPath : __dirname, ...parts);

function update(phase, message = '') {
  status = phase;
  if (window && !window.isDestroyed()) window.webContents.send('status', { phase, message });
}

async function readConfig() {
  try {
    return JSON.parse(await fs.readFile(statePath('settings.json'), 'utf8'));
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    return { origins: [], token: newToken() };
  }
}

async function writeConfig(saved) {
  const temporary = statePath('settings.tmp');
  await fs.writeFile(temporary, JSON.stringify(saved), { mode: 0o600 });
  await fs.rename(temporary, statePath('settings.json'));
}

function execute(binary, args, options) {
  const file = openSync(statePath('service.log'), 'a', 0o600);
  let processHandle;
  try {
    processHandle = spawn(binary, args, { ...options, stdio: ['ignore', file, file], windowsHide: true });
  } finally {
    closeSync(file);
  }
  child = processHandle;
  const completed = new Promise((resolve, reject) => {
    processHandle.once('error', reject);
    processHandle.once('exit', (code, signal) => {
      if (signal) reject(new Error('Tiến trình đã dừng.'));
      else if (code !== 0) reject(new Error('Tiến trình kết thúc với mã ' + code + '.'));
      else resolve();
    });
  }).finally(() => {
    if (child === processHandle) child = undefined;
  });
  return completed;
}

async function readLocal(pathname, token) {
  try {
    return await fetch(address + pathname, {
      redirect: 'error',
      headers: token ? { Authorization: 'Bearer ' + token } : undefined,
      signal: AbortSignal.timeout(2000),
    });
  } catch {
    return undefined;
  }
}

async function start(originsText) {
  const origins = normalizeOrigins(originsText);
  const engine = resourcePath('engine');
  const venv = statePath('runtime');
  const program = path.join(venv, process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  const uv = resourcePath(app.isPackaged ? 'bin' : 'vendor', process.platform === 'win32' ? 'uv.exe' : 'uv');
  if (await readLocal('/health')) throw new Error('Cổng 3002 đã có dịch vụ. Dừng dịch vụ đang dùng cổng trước khi thử lại.');
  if (quitting || stopRequested) return;
  const next = { ...config, origins };
  await writeConfig(next);
  config = next;
  const env = {
    ...process.env,
    UV_PROJECT_ENVIRONMENT: venv,
    UV_PYTHON_INSTALL_DIR: statePath('python'),
    UV_CACHE_DIR: statePath('cache', 'uv'),
    HF_HOME: statePath('cache', 'model'),
    HF_HUB_DISABLE_PROGRESS_BARS: '1',
    PYTHONNOUSERSITE: '1',
  };

  update('installing', 'Đang chuẩn bị Python và các thư viện AI. Lần đầu cần tải qua Internet.');
  await execute(uv, ['sync', '--frozen', '--no-dev', '--managed-python', '--python', '3.12', '--project', engine], {
    cwd: app.getPath('userData'), env,
  });
  if (quitting || stopRequested) return;
  update('loading', 'Đang tải và nạp BGE-M3. Lần đầu model tải khoảng 2,3 GB.');
  const finished = execute(program, ['-I', path.join(engine, 'server.py')], {
    cwd: app.getPath('userData'),
    env: { ...env, PROBOX_LOCAL_TOKEN: config.token, PROBOX_LOCAL_ORIGINS: JSON.stringify(config.origins) },
  });

  // Attach immediately so a startup error cannot be lost while the health probe is waiting.
  const exited = finished.then(() => true, () => true);
  const engineProcess = child;
  while (child === engineProcess && !quitting && !stopRequested) {
    const result = await Promise.race([readLocal('/v1/info', config.token), exited]);
    if (result?.ok && (await result.json()).model === 'BAAI/bge-m3') {
      update('ready', 'BGE-M3 đã sẵn sàng tại ' + address);
      await finished;
      return;
    }
    if (result === true) break;
    await Promise.race([delay(1500), exited]);
  }
  await finished;
}

function run(origins) {
  if (task) return;
  stopRequested = false;
  task = start(origins).then(() => update('stopped')).catch(error => {
    update('stopped', stopRequested ? '' : error.message + ' Nhật ký: ' + statePath('service.log'));
  }).finally(() => { task = undefined; });
}

function senderIsLocal(event) {
  if (event.sender !== window?.webContents || event.senderFrame?.url !== pathToFileURL(page).href) {
    throw new Error('Invalid IPC sender');
  }
}

function createWindow() {
  window = new BrowserWindow({
    width: 650, height: 540, minWidth: 440, minHeight: 490,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true },
  });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', event => event.preventDefault());
  window.loadFile(page);
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (window?.isMinimized()) window.restore();
    window?.focus();
  });
  app.on('before-quit', () => {
    quitting = true;
    child?.kill();
  });
  app.on('window-all-closed', () => app.quit());
  app.whenReady().then(async () => {
    await fs.mkdir(app.getPath('userData'), { recursive: true, mode: 0o700 });
    let configError = '';
    try {
      config = await readConfig();
      config.origins = config.origins.length ? normalizeOrigins(config.origins.join('\n')) : [];
      if (!/^pbl_[a-f0-9]{64}$/u.test(config.token)) throw new Error('Token cục bộ không hợp lệ.');
    } catch (error) {
      config = { origins: [], token: newToken() };
      configError = error.message;
    }
    ipcMain.handle('initial', event => {
      senderIsLocal(event);
      return { origins: config.origins, phase: status, message: configError };
    });
    ipcMain.handle('start', (event, origins) => {
      senderIsLocal(event);
      if (typeof origins !== 'string' || origins.length > 4096) throw new Error('Danh sách origin không hợp lệ.');
      if (task) return;
      update('starting', 'Đang kiểm tra dịch vụ…');
      run(origins);
    });
    ipcMain.handle('stop', event => {
      senderIsLocal(event);
      if (!task) return;
      stopRequested = true;
      update('stopping', 'Đang dừng dịch vụ…');
      child?.kill();
    });
    ipcMain.handle('copy-token', event => {
      senderIsLocal(event);
      if (status !== 'ready') return false;
      clipboard.writeText(config.token);
      return true;
    });
    createWindow();
    if (config.origins.length) {
      window.webContents.once('did-finish-load', () => run(config.origins.join('\n')));
    }
  }).catch(error => {
    console.error(error.message);
    app.exit(1);
  });
}
