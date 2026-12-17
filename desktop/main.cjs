const { app, BrowserWindow, dialog, shell } = require('electron');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

// Portable Electron extracts to a per-run Temp folder whose Windows ACL does
// not grant AppContainer access. The app only loads its own localhost server;
// Node integration remains disabled and context isolation remains enabled.
app.commandLine.appendSwitch('no-sandbox');

const projectRoot = app.isPackaged ? process.resourcesPath : path.resolve(__dirname, '..');
const backendFile = path.join(projectRoot, 'web_app.py');
const appIcon = path.join(__dirname, 'assets', 'icon.png');
const bundledPython = path.join(
  process.env.USERPROFILE || '',
  '.cache', 'codex-runtimes', 'codex-primary-runtime',
  'dependencies', 'python', 'python.exe'
);
const packagedPython = path.join(projectRoot, 'runtime', 'python', 'python.exe');

let backend = null;
let backendUrl = '';
let mainWindow = null;
let shuttingDown = false;

function pythonExecutable() {
  if (fs.existsSync(packagedPython)) return packagedPython;
  return fs.existsSync(bundledPython) ? bundledPython : 'python';
}

function checkInstallation() {
  const missing = [backendFile, path.join(projectRoot, 'ui', 'index.html')]
    .filter((file) => !fs.existsSync(file));
  if (app.isPackaged) {
    for (const file of [packagedPython, path.join(projectRoot, 'runtime', 'node', 'bin', 'node.exe')]) {
      if (!fs.existsSync(file)) missing.push(file);
    }
  }
  if (missing.length) {
    console.error(`Missing files:\n${missing.join('\n')}`);
    process.exitCode = 1;
  } else {
    console.log('Electron UI OK');
  }
}

function startBackend() {
  return new Promise((resolve, reject) => {
    backend = spawn(pythonExecutable(), ['-u', '-X', 'utf8', backendFile], {
      cwd: projectRoot,
      env: {
        ...process.env,
        DEPT_NO_BROWSER: '1',
        DEPT_SETTINGS_FILE: path.join(app.getPath('userData'), 'settings.json'),
        PYTHONUTF8: '1',
      },
      windowsHide: true,
      stdio: ['ignore', 'pipe', 'pipe'],
    });

    let output = '';
    let settled = false;
    const timeout = setTimeout(() => {
      if (!settled) reject(new Error(`Backend startup timed out.\n${output}`));
    }, 30000);

    function consume(chunk) {
      const text = chunk.toString('utf8');
      output = (output + text).slice(-6000);
      const match = output.match(/TaxDeck running at (http:\/\/127\.0\.0\.1:\d+\/)/);
      if (match && !settled) {
        settled = true;
        clearTimeout(timeout);
        backendUrl = match[1];
        resolve(backendUrl);
      }
    }

    backend.stdout.on('data', consume);
    backend.stderr.on('data', consume);
    backend.on('error', (error) => {
      if (!settled) {
        settled = true;
        clearTimeout(timeout);
        reject(error);
      }
    });
    backend.on('exit', (code) => {
      backend = null;
      if (!settled) {
        settled = true;
        clearTimeout(timeout);
        reject(new Error(`Backend stopped before startup (code ${code}).\n${output}`));
      } else if (!shuttingDown) {
        if (code && code !== 0) {
          dialog.showErrorBox('TaxDeck Backend หยุดทำงาน', `รหัส: ${code}\n${output.slice(-1200)}`);
        }
        app.quit();
      }
    });
  });
}

function requestShutdown() {
  if (shuttingDown) return;
  shuttingDown = true;
  if (backendUrl) {
    const request = http.request(new URL('api/shutdown', backendUrl), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Content-Length': '2' },
    });
    request.on('error', () => {});
    request.end('{}');
  }
  const timer = setTimeout(() => {
    if (backend && !backend.killed) backend.kill();
  }, 1800);
  timer.unref();
}

async function createWindow() {
  app.setAppUserModelId('com.dept.taxdeck');
  const url = await startBackend();
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1040,
    minHeight: 680,
    show: true,
    backgroundColor: '#f4f6f8',
    title: 'TaxDeck',
    icon: appIcon,
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(({ url: target }) => {
    if (/^https?:\/\//i.test(target)) shell.openExternal(target);
    return { action: 'deny' };
  });
  mainWindow.webContents.on('will-navigate', (event, target) => {
    if (!target.startsWith(url)) event.preventDefault();
  });
  await mainWindow.loadURL(url);
}

if (process.argv.includes('--check')) {
  checkInstallation();
  app.whenReady().then(() => app.quit());
} else {
  const lock = app.requestSingleInstanceLock();
  if (!lock) {
    app.quit();
  } else {
    app.on('second-instance', () => {
      if (mainWindow) {
        if (mainWindow.isMinimized()) mainWindow.restore();
        mainWindow.focus();
      }
    });
    app.whenReady().then(createWindow).catch((error) => {
      dialog.showErrorBox('เปิด TaxDeck ไม่สำเร็จ', error.message);
      requestShutdown();
      app.quit();
    });
    app.on('before-quit', requestShutdown);
    app.on('window-all-closed', () => app.quit());
  }
}
