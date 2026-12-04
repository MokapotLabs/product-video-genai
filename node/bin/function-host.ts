#!/usr/bin/env node
// Loopback host for the pure function steps, or (with `connector`) the Tier-2 media connectors.
import { startAppHost } from '../generated/host.ts';
import { videoConnectors } from '../src/connector/video-connectors.ts';
import { videoHandlers } from '../src/pipeline/handlers.ts';
import { setting } from '../src/settings.ts';

const connector = process.argv[2] === 'connector';
const host = await startAppHost(videoHandlers(!connector), videoConnectors(connector), {
  sharedSecret: setting(connector ? 'VIDEO_CONNECTOR_SECRET' : 'VIDEO_FUNCTION_SECRET'),
  host: '127.0.0.1',
  port: Number(setting(connector ? 'VIDEO_CONNECTOR_PORT' : 'VIDEO_FUNCTION_PORT')),
});
const stop = (): void => {
  void host.close().finally(() => process.exit(0));
};
process.once('SIGTERM', stop);
process.once('SIGINT', stop);
