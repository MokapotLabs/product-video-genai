import { spawn } from 'node:child_process';
import { accessSync, constants, closeSync, openSync, statSync } from 'node:fs';
import { basename, delimiter, join } from 'node:path';

export function executable(name: string): string | null {
  const usable = (path: string): boolean => {
    try {
      accessSync(path, constants.X_OK);
      return statSync(path).isFile();
    } catch {
      return false;
    }
  };
  if (name.includes('/')) {
    return usable(name) ? name : null;
  }
  for (const dir of (process.env.PATH ?? '').split(delimiter)) {
    if (dir !== '' && usable(join(dir, name))) {
      return join(dir, name);
    }
  }
  return null;
}

/** Run a command with a hard timeout; stderr goes to the log file (or nowhere). */
export function run(argv: readonly string[], cwd: string, seconds: number, log: string | null = null): Promise<string> {
  const name = basename(argv[0]);
  const stderr = log === null ? 'ignore' : openSync(log, 'a');
  return new Promise<string>((resolvePromise, reject) => {
    const child = spawn(argv[0], argv.slice(1), { cwd, stdio: ['ignore', 'pipe', stderr] });
    const chunks: Buffer[] = [];
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      child.kill('SIGKILL');
    }, seconds * 1000);
    child.stdout?.on('data', (chunk: Buffer) => chunks.push(chunk));
    child.on('error', (error) => {
      clearTimeout(timer);
      reject(new Error(`Could not launch ${name}`, { cause: error }));
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (timedOut) {
        reject(new Error(`${name} timed out`));
      } else if (code !== 0) {
        reject(new Error(`${name} exited with status ${code}`));
      } else {
        resolvePromise(Buffer.concat(chunks).toString('utf8').trim());
      }
    });
  }).finally(() => {
    if (typeof stderr === 'number') {
      closeSync(stderr);
    }
  });
}
