const { app, BrowserWindow } = require('electron');
const path = require('path');
const fs = require('fs');
const { spawn } = require('child_process');

let mainWindow;
let pyProc = null;

function resolveBackendPaths() {
  const isPackaged = app.isPackaged;

  if (isPackaged) {
    const resourcesDir = process.resourcesPath;
    const backendScript = path.join(resourcesDir, 'backend', 'server.py');
    const bundledPython = path.join(resourcesDir, 'env', 'bin', 'python');
    const pythonExec = fs.existsSync(bundledPython) ? bundledPython : 'python3';
    return {
      backendScript,
      pythonExec,
      cwd: resourcesDir,
    };
  }

  const projectRoot = path.join(__dirname, '..', '..');
  const backendScript = path.join(projectRoot, 'backend', 'server.py');
  const venvPython = path.join(projectRoot, 'env', 'bin', 'python');
  const pythonExec = fs.existsSync(venvPython) ? venvPython : 'python3';
  return {
    backendScript,
    pythonExec,
    cwd: projectRoot,
  };
}

function createPyProc() {
  const { backendScript, pythonExec, cwd } = resolveBackendPaths();
  if (!fs.existsSync(backendScript)) {
    console.error('[meetify] Backend script missing:', backendScript);
    return;
  }

  pyProc = spawn(pythonExec, ['-u', backendScript], {
    cwd,
    env: {
      ...process.env,
      PYTHONUNBUFFERED: '1',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  pyProc.stdout.on('data', (data) => {
    process.stdout.write(`[backend] ${data.toString()}`);
  });

  pyProc.stderr.on('data', (data) => {
    process.stderr.write(`[backend:err] ${data.toString()}`);
  });

  pyProc.on('exit', (code, signal) => {
    console.log(`[meetify] backend exited code=${code} signal=${signal}`);
  });

  console.log('[meetify] Backend process launched');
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
}

function createWindow() {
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
    mainWindow.loadURL('http://localhost:5173');
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.on('ready', () => {
  createPyProc();
  createWindow();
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
