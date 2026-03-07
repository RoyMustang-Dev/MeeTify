const { spawnSync } = require('child_process');
const path = require('path');

const root = path.resolve(__dirname);
const script = path.join(root, 'e2e', 'run_ui_flows.js');
const result = spawnSync('node', [script], {
  cwd: root,
  env: process.env,
  stdio: 'inherit',
});

process.exit(result.status || 0);
