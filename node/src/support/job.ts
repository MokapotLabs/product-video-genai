import { existsSync, mkdirSync, readFileSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { PROJECT_ROOT } from '../settings.ts';

export type TelemetryEvent = Record<string, unknown> & { stage: string; status: string; warning: string | null };

/** One generation job and its output directory (output/<32-hex-id>/). */
export class Job {
  readonly id: string;
  readonly dir: string;

  constructor(id: string) {
    if (!/^[a-f0-9]{32}$/.test(id)) {
      throw new Error('Invalid job ID');
    }
    this.id = id;
    this.dir = join(PROJECT_ROOT, 'output', id);
  }

  initialize(): void {
    try {
      mkdirSync(this.dir, { recursive: true, mode: 0o755 });
    } catch (error) {
      throw new Error('Could not create job directory', { cause: error });
    }
  }

  path(name: string): string {
    return join(this.dir, name);
  }

  write(name: string, data: string | Uint8Array): void {
    const target = this.path(name);
    try {
      writeFileSync(target + '.tmp', data);
      renameSync(target + '.tmp', target);
    } catch (error) {
      throw new Error('Could not save ' + name, { cause: error });
    }
  }

  telemetry(): TelemetryEvent[] {
    const path = this.path('telemetry.jsonl');
    if (!existsSync(path)) {
      return [];
    }
    return readFileSync(path, 'utf8').split('\n').filter((line) => line.trim() !== '')
      .map((line) => JSON.parse(line) as TelemetryEvent);
  }
}
