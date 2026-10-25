import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {selectSuites, importSuites} from '../scripts/import-testgen.mjs';
import {openDb} from '../services/shared/db.mjs';

test('oracle filter, locked test integrity, transactional import and rerun', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(),'ktoxzjudge-import-test-'));
  let db;
  try {
    const write = (file, data) => {const p=path.join(root,file);fs.mkdirSync(path.dirname(p),{recursive:true});fs.writeFileSync(p,data);};
    const json = (file,data) => write(file,JSON.stringify(data));
    const hash = text => createHash('sha256').update(text).digest('hex');
    json('config/pipeline.json',{default_checker:{kind:'TOKEN'}});
    for (const [id,tpr,tnr] of [['pass',.8,.8],['low',.79,1],['missing',1,null]]) {
      write(`data/problems/${id}/statement.md`,'# Example');
      const entry={expected_sha256:hash('3\n'),id:'case1',input_sha256:hash('1 2\n')};
      const lock={sha256:hash(JSON.stringify([entry])),cases:[entry]};
      json(`output/${id}/report.json`,{problem_id:id,oracle_metrics:{tpr_label_based:tpr,tnr_label_based:tnr},test_suite_lock:lock,cases:[{id:'case1',input:'1 2\n',expected:'3\n'}]});
      json(`output/${id}/test-suite.lock.json`,lock);
      write(`output/${id}/tests/case1.in`,'1 2\n');write(`output/${id}/tests/case1.out`,'3\n');
    }
    const {suites}=selectSuites(root);
    assert.deepEqual(suites.map(s=>s.id),['pass']);
    db=openDb({path:path.join(root,'test.db'),seed:false});
    assert.deepEqual(importSuites(db,suites),{added:1,skipped:0,testcases:1});
    assert.deepEqual(importSuites(db,suites),{added:0,skipped:1,testcases:0});
    assert.equal(db.prepare('SELECT expected_output FROM testcases').get().expected_output,'3\n');
    assert.throws(()=>importSuites(db,[{...suites[0],id:'new'}, {...suites[0],lock:{sha256:'changed'}}]),/already exists/u);
    assert.equal(db.prepare('SELECT count(*) n FROM problems').get().n,1);
    write('output/pass/tests/case1.out','4\n');
    assert.throws(()=>selectSuites(root),/differs from report/u);
  } finally {
    db?.close();
    if (path.dirname(root)===path.resolve(os.tmpdir()) && path.basename(root).startsWith('ktoxzjudge-import-test-')) fs.rmSync(root,{recursive:true,force:true});
  }
});
