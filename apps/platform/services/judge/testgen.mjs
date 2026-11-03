import fs from 'node:fs';
import path from 'node:path';
import { projectRoot } from '../shared/config.mjs';
import { spawnCollect } from './runner.mjs';

export async function judgeWithTestgen(submission, tests) {
  const configPath = path.join(projectRoot, 'config', 'testgen.local.json');
  const config = fs.existsSync(configPath) ? JSON.parse(fs.readFileSync(configPath, 'utf8')) : {};
  const root = process.env.TESTGEN_ROOT || config.root;
  if (!root) throw new Error('Set TESTGEN_ROOT to the Final_TestcaseGenerator directory, or run import:testgen -- --source <directory>');
  const result = await spawnCollect(process.env.PYTHON_BIN || 'python', [path.join(projectRoot, 'services/judge/testgen-bridge.py')], {
    input: JSON.stringify({root, language: submission.language, source: submission.source, timeLimitMs: submission.time_limit_ms, memoryLimitMb: submission.memory_limit_mb, checkerType: submission.checker_type, tests}),
    timeoutMs: 900_000 + tests.length * (submission.time_limit_ms + 75_000) * 3,
    maxOutputBytes: Math.max(1024 * 1024, tests.length * 500_000),
  });
  if (result.timedOut || result.outputLimit) throw new Error('Docker bridge timed out or exceeded its response limit');
  let payload;
  try { payload = JSON.parse(result.stdout); } catch { throw new Error(`Invalid Docker bridge response: ${result.stderr.slice(0, 2048)}`); }
  if (result.code !== 0 || payload.error) throw new Error(payload.error || result.stderr);
  if (typeof payload.compileError !== 'string' && (!Array.isArray(payload.results) || payload.results.length !== tests.length || payload.results.some((row, i) => row.id !== tests[i].id || !['AC', 'WA', 'RE', 'TLE', 'MLE'].includes(row.verdict)))) {
    throw new Error('Incomplete or invalid Docker judge results');
  }
  return payload;
}
