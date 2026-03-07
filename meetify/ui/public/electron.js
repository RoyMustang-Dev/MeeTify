const { app, BrowserWindow } = require('electron');
const path = require('path');
const fs = require('fs');
const net = require('net');
const { spawn } = require('child_process');

let mainWindow;
let pyProc = null;
let backendPort = 5000;
let backendLogStream = null;

function resolveBackendPaths() {
  const isPackaged = app.isPackaged;

  if (isPackaged) {
    const resourcesDir = process.resourcesPath;
    const bundledPython = path.join(resourcesDir, 'env', 'bin', 'python');
    const pythonExec = fs.existsSync(bundledPython) ? bundledPython : 'python3';
    return {
      backendModule: 'backend.server',
      pythonExec,
      cwd: resourcesDir,
    };
  }

  const projectRoot = path.join(__dirname, '..', '..');
  const venvPython = path.join(projectRoot, 'env', 'bin', 'python');
  const pythonExec = fs.existsSync(venvPython) ? venvPython : 'python3';
  return {
    backendModule: 'backend.server',
    pythonExec,
    cwd: projectRoot,
  };
}

function ensureBackendLog() {
  const logDir = path.join(app.getPath('userData'), 'logs');
  fs.mkdirSync(logDir, { recursive: true });
  const logPath = path.join(logDir, 'backend.log');
  backendLogStream = fs.createWriteStream(logPath, { flags: 'a' });
  backendLogStream.write(`\n==== MeeTify backend session ${new Date().toISOString()} ====\n`);
  console.log(`[meetify] backend logs: ${logPath}`);
}

function checkPortFree(port) {
  return new Promise((resolve) => {
    const tester = net
      .createServer()
      .once('error', () => resolve(false))
      .once('listening', () => {
        tester.close(() => resolve(true));
      })
      .listen(port, '127.0.0.1');
  });
}

async function pickBackendPort() {
  const forced = Number(process.env.MEETIFY_BACKEND_PORT || '');
  const candidates = Number.isFinite(forced) && forced > 0
    ? [forced]
    : [5050, 5051, 5000, 5001, 5150, 5500];

  for (const candidate of candidates) {
    // eslint-disable-next-line no-await-in-loop
    const free = await checkPortFree(candidate);
    if (free) return candidate;
  }
  return 5000;
}

function createPyProc(port) {
  const { backendModule, pythonExec, cwd } = resolveBackendPaths();
  if (!fs.existsSync(path.join(cwd, 'backend'))) {
    console.error('[meetify] Backend module directory missing in cwd:', cwd);
    return;
  }

  const pythonPath = process.env.PYTHONPATH
    ? `${cwd}${path.delimiter}${process.env.PYTHONPATH}`
    : cwd;

  pyProc = spawn(pythonExec, ['-u', '-m', backendModule, String(port)], {
    cwd,
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
      PYTHONPATH: pythonPath,
      APP_PORT: String(port),
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  pyProc.stdout.on('data', (dataBuffer) => {
    const data = dataBuffer.toString();
    process.stdout.write(`[backend] ${data}`);
    if (backendLogStream) backendLogStream.write(`[stdout] ${data}`);
  });

  pyProc.stderr.on('data', (dataBuffer) => {
    const data = dataBuffer.toString();
    process.stderr.write(`[backend:err] ${data}`);
    if (backendLogStream) backendLogStream.write(`[stderr] ${data}`);
  });

  pyProc.on('exit', (code, signal) => {
    console.log(`[meetify] backend exited code=${code} signal=${signal}`);
    if (backendLogStream) {
      backendLogStream.write(`[exit] code=${code} signal=${signal}\n`);
    }
  });

  console.log(`[meetify] Backend process launched on port ${port}`);
}

function exitPyProc() {
  if (pyProc) {
    try {
      pyProc.kill();
    } catch (error) {
      console.error('[meetify] Failed to kill backend process:', error.message);
    }
    pyProc = null;
  }
  if (backendLogStream) {
    backendLogStream.end();
    backendLogStream = null;
  }
}

function createWindow(port) {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 780,
    minWidth: 980,
    minHeight: 680,
    webPreferences: {
      nodeIntegration: true,
      contextIsolation: false,
    },
  });

  const isDev = !app.isPackaged;
  if (isDev) {
    mainWindow.loadURL(`http://localhost:5173/?apiPort=${port}`);
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'), {
      query: { apiPort: String(port) },
    });
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.on('ready', async () => {
  ensureBackendLog();
  backendPort = await pickBackendPort();
  process.env.API_PORT = String(backendPort);
  createPyProc(backendPort);
  createWindow(backendPort);
});

app.on('will-quit', exitPyProc);
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
app.on('activate', () => {
  if (mainWindow === null) {
    createWindow();
  }
});
