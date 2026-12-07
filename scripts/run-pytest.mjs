import { existsSync } from 'node:fs';
import { spawnSync } from 'node:child_process';

const windows = process.platform === 'win32';
const local = windows ? 'venv/Scripts/python.exe' : 'venv/bin/python';
const python = existsSync(local) ? local : windows ? 'python' : 'python3';
const result = spawnSync(python, ['-m', 'pytest', '-q', 'tests'], {
  stdio: 'inherit',
});
process.exit(result.status ?? 1);
