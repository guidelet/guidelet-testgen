import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';
import { openDb, nowIso, newId } from '../services/shared/db.mjs';
import { dbPath, projectRoot } from '../services/shared/config.mjs';

const readJson = (file) => JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/u, ''));
const hash = (text) => createHash('sha256').update(text).digest('hex');
function reports(dir) {
  return fs.readdirSync(dir, {withFileTypes: true}).flatMap(entry => {
    const file = path.join(dir, entry.name);
    if (entry.isDirectory()) return reports(file);
    return entry.isFile() && entry.name === 'report.json' ? [file] : [];
  });
}

export function selectSuites(root) {
  const selected = new Map();
  const excluded = [];
  for (const file of reports(path.join(root, 'output'))) {
    let report;
    try { report = readJson(file); } catch { excluded.push({file, reason: 'invalid JSON'}); continue; }
    const m = report.oracle_metrics;
    if (!report.problem_id) continue;
    if (!m || ![m.tpr_label_based, m.tnr_label_based].every(v => typeof v === 'number' && Number.isFinite(v) && v >= .8 && v <= 1)) {
      excluded.push({file, problemId: report.problem_id, reason: 'oracle TPR/TNR missing or below 0.8'});
      continue;
    }
    const id = report.problem_id;
    if (!/^[a-zA-Z0-9_-]+$/u.test(id)) throw new Error(`Invalid problem ID: ${id}`);
    const problemDir = path.join(root, 'data', 'problems', id);
    if (!fs.existsSync(path.join(problemDir, 'statement.md'))) continue;
    // Fail closed: never publish a suite that differs from its oracle evaluation.
    const lock = readJson(path.join(path.dirname(file), 'test-suite.lock.json'));
    if (!report.cases?.length || report.cases.length !== lock.cases.length || report.test_suite_lock?.sha256 !== lock.sha256) throw new Error(`Invalid suite lock: ${file}`);
    const entries = report.cases.map((c, index) => {
      if (!/^[a-zA-Z0-9_-]+$/u.test(c.id)) throw new Error(`Invalid case ID: ${file}`);
      const entry = {expected_sha256: hash(c.expected), id: c.id, input_sha256: hash(c.input)};
      const locked = lock.cases[index];
      if (locked.id !== c.id || locked.input_sha256 !== entry.input_sha256 || locked.expected_sha256 !== entry.expected_sha256) throw new Error(`Case hash mismatch: ${file}: ${c.id}`);
      for (const [ext, value] of [['in', c.input], ['out', c.expected]]) {
        const stored = fs.readFileSync(path.join(path.dirname(file), 'tests', `${c.id}.${ext}`), 'utf8').replaceAll('\r\n', '\n');
        if (stored !== value) throw new Error(`Test file differs from report: ${file}: ${c.id}.${ext}`);
      }
      return entry;
    });
    if (hash(JSON.stringify(entries)) !== lock.sha256) throw new Error(`Suite hash mismatch: ${file}`);
    const metadataPath = path.join(problemDir, 'metadata.json');
    const metadata = fs.existsSync(metadataPath) ? readJson(metadataPath) : {};
    const statement = fs.readFileSync(path.join(problemDir, 'statement.md'), 'utf8');
    const checkerPath = path.join(problemDir, 'checker.json');
    const checker = fs.existsSync(checkerPath) ? readJson(checkerPath) : readJson(path.join(root, 'config', 'pipeline.json')).default_checker;
    if (!['TOKEN', 'EXACT'].includes(checker.kind) || Object.keys(checker).length !== 1) throw new Error(`Unsupported checker profile: ${id}`);
    const timeLimitMs = metadata.time_limit_ms || Number(statement.match(/time limit per test\s*\n([\d.]+) seconds?/iu)?.[1] || 1) * 1000;
    const memoryLimitMb = metadata.memory_limit_kb ? Math.ceil(metadata.memory_limit_kb / 1024) : metadata.memory_limit_mb || Number(statement.match(/memory limit per test\s*\n(\d+) megabytes/iu)?.[1] || 256);
    const suite = {id, file, report, lock, statement, checker: checker.kind.toLowerCase(), timeLimitMs, memoryLimitMb, title: metadata.title || metadata.name || statement.match(/^#\s+(.+)/mu)?.[1] || id, modified: fs.statSync(file).mtimeMs};
    if (!selected.has(id) || suite.modified > selected.get(id).modified) selected.set(id, suite);
  }
  return {suites: [...selected.values()].sort((a,b) => a.id.localeCompare(b.id)), excluded};
}

export function importSuites(db, suites) {
  db.exec(`CREATE TABLE IF NOT EXISTS testgen_imports (problem_id TEXT PRIMARY KEY REFERENCES problems(id), source_problem_id TEXT NOT NULL, report_path TEXT NOT NULL, suite_sha256 TEXT NOT NULL, oracle_metrics TEXT NOT NULL, imported_at TEXT NOT NULL)`);
  let added = 0, skipped = 0, testcases = 0;
  db.exec('BEGIN IMMEDIATE');
  try {
    for (const suite of suites) {
      const existing = db.prepare('SELECT id FROM problems WHERE slug = ?').get(suite.id);
      if (existing) {
        const previous = db.prepare('SELECT suite_sha256 FROM testgen_imports WHERE problem_id = ?').get(existing.id);
        if (previous?.suite_sha256 === suite.lock.sha256) { skipped++; continue; }
        throw new Error(`Problem ${suite.id} already exists with a different suite; refusing to overwrite submissions/test history`);
      }
      const id = newId('prb'), now = nowIso();
      db.prepare(`INSERT INTO problems (id,slug,title,statement,time_limit_ms,memory_limit_mb,checker_type,allowed_languages,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,'["python3","cpp20"]','published',?,?)`).run(id,suite.id,suite.title,suite.statement,suite.timeLimitMs,suite.memoryLimitMb,suite.checker,now,now);
      const insert = db.prepare('INSERT INTO testcases (id,problem_id,ordinal,input_text,expected_output,hidden,points,created_at) VALUES (?,?,?,?,?,1,1,?)');
      suite.report.cases.forEach((c,i) => insert.run(newId('tst'),id,i+1,c.input,c.expected,now));
      db.prepare('INSERT INTO testgen_imports VALUES (?,?,?,?,?,?)').run(id,suite.id,suite.file,suite.lock.sha256,JSON.stringify(suite.report.oracle_metrics),now);
      added++; testcases += suite.report.cases.length;
    }
    db.exec('COMMIT');
  } catch (error) { db.exec('ROLLBACK'); throw error; }
  return {added, skipped, testcases};
}

async function main() {
  const {values} = parseArgs({options: {source: {type:'string'}, 'dry-run': {type:'boolean',default:false}}});
  const source = values.source || process.env.TESTGEN_ROOT;
  if (!source) throw new Error('Usage: npm run import:testgen -- --source <Final_TestcaseGenerator> [--dry-run]');
  const root = path.resolve(source);
  const {suites, excluded} = selectSuites(root);
  const summary = {source: root, policy:'newest qualifying report by modification time; oracle TPR and TNR >= 0.8', problems:suites.map(s => ({id:s.id, title:s.title, tests:s.report.cases.length, tpr:s.report.oracle_metrics.tpr_label_based, tnr:s.report.oracle_metrics.tnr_label_based, report:s.file, sha256:s.lock.sha256})), excluded};
  if (!values['dry-run']) {
    const db = openDb({seed:false});
    try {
      const backup = `${dbPath}.before-testgen-${Date.now()}.bak`;
      db.prepare('VACUUM INTO ?').run(backup);
      summary.backup = backup;
      summary.result = importSuites(db,suites);
    } finally { db.close(); }
    fs.mkdirSync(path.join(projectRoot,'config'),{recursive:true});
    fs.writeFileSync(path.join(projectRoot,'config/testgen.local.json'),JSON.stringify({root},null,2)+'\n');
    fs.mkdirSync(path.join(projectRoot,'outputs'),{recursive:true});
    fs.writeFileSync(path.join(projectRoot,'outputs/testgen-import.json'),JSON.stringify(summary,null,2)+'\n');
  }
  console.log(JSON.stringify(summary,null,2));
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) main().catch(error => {console.error(error);process.exitCode=1;});
