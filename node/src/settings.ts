// Paths and environment settings shared by every module in the Node edition.
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

export const PROJECT_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
// Shared by every edition: pipeline.yaml, fixtures/, web/ and .env live one level up.
export const SHARED_ROOT = dirname(PROJECT_ROOT);

/** Read the shared .env file without overriding variables that are already set. */
export function loadDotenv(): void {
  let text: string;
  try {
    text = readFileSync(resolve(SHARED_ROOT, '.env'), 'utf8');
  } catch {
    return;
  }
  for (const line of text.split(/\r?\n/)) {
    const pair = /^([A-Z][A-Z0-9_]*)=(.*)$/.exec(line.trim());
    if (pair && process.env[pair[1]] === undefined) {
      process.env[pair[1]] = pair[2].trim();
    }
  }
}

export function setting(key: string, fallback = ''): string {
  return process.env[key] ?? fallback;
}
