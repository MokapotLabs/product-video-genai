#!/usr/bin/env node
// Run the demo: demo:run [product.json] | demo:verify | serve [host:port].
import { main } from '../src/console.ts';

process.exitCode = await main(process.argv.slice(2));
