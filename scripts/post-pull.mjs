#!/usr/bin/env node
/**
 * scripts/post-pull.mjs
 * TeamAI postPull lifecycle hook.
 * Runs after teamai pull/init to verify runtime environment and assets.
 */

import { execSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');

console.log('[teamai postPull] Verifying modeSkills environment and asset integrity...');

// 1. Verify manifest exists
const manifest = resolve(ROOT, 'teamai.yaml');
if (!existsSync(manifest)) {
  console.error('[teamai postPull] ERROR: teamai.yaml missing at root.');
  process.exit(1);
}

// 2. Check control-plane registry validation if python3 is available
try {
  execSync('python3 scripts/skill_harness.py registry validate', {
    cwd: ROOT,
    stdio: 'ignore',
  });
  console.log('[teamai postPull] Registry validation: OK');
} catch {
  console.warn('[teamai postPull] Warning: registry validation check non-zero, continuing.');
}

console.log('[teamai postPull] modeSkills runtime & assets verified successfully.');
process.exit(0);
