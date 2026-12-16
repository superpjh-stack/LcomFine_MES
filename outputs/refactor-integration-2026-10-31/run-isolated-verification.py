import os, sys, time, json, subprocess
from pathlib import Path
from psycopg import sql
from psycopg.conninfo import make_conninfo
from tools import backup
root=Path.cwd(); out=root/'outputs/refactor-integration-2026-10-31'
params=backup.conn_params(); clone=f'lcf_verify_{int(time.time())}'
meta={'database':clone,'source_database':params['dbname'],'started_at':time.strftime('%Y-%m-%d %H:%M:%S')}
created=False
try:
    with (out/'source-backup.log').open('w') as log:
        result=subprocess.run(['uv','run','python','tools/backup.py','backup'],stdout=log,stderr=subprocess.STDOUT)
    if result.returncode:raise RuntimeError('source backup failed; see source-backup.log')
    dump=backup.latest_dump();meta['source_backup']=str(dump.relative_to(root))
    with backup.connect(params,dbname='postgres') as admin:
        enc=admin.execute('select pg_encoding_to_char(encoding),datcollate,datctype from pg_database where datname=%s',(params['dbname'],)).fetchone()
        admin.execute(sql.SQL('create database {} template template0 encoding {} lc_collate {} lc_ctype {}').format(sql.Identifier(clone),*[sql.Literal(v) for v in enc]));created=True
    with (out/'clone-restore.log').open('w') as log:
        result=subprocess.run(['pg_restore','--no-owner','--no-privileges','--exit-on-error',f'--dbname={backup.conninfo(params,dbname=clone)}',str(dump)],env=backup.child_env(params),stdout=log,stderr=subprocess.STDOUT)
    if result.returncode:raise RuntimeError('clone restore failed')
    env=dict(os.environ,LCOMFINE_PG_DSN=make_conninfo(**{**params,'dbname':clone}),LCOMFINE_HOST_PORT='18020',PYTHONPATH=str(root/'src')+':'+str(root))
    meta['clone_ready']=True;(out/'execution.json').write_text(json.dumps(meta,indent=2))
    print('Clone ready; running gate-full',flush=True)
    with (out/'gate-full.log').open('w') as log:
        result=subprocess.run(['make','gate-full'],env=env,stdout=log,stderr=subprocess.STDOUT)
    meta['gate_full_rc']=result.returncode;(out/'execution.json').write_text(json.dumps(meta,indent=2))
    print(f'gate-full finished rc={result.returncode}; starting browser checks',flush=True)
    browser_code="from pathlib import Path; from tools import check_security as s; s.E2E_DIR=Path('outputs/refactor-integration-2026-10-31/browser'); raise SystemExit(s.e2e(port=18021))"
    with (out/'browser.log').open('w') as log:
        result=subprocess.run(['uv','run','--offline','--with','playwright','python','-c',browser_code],env=env,stdout=log,stderr=subprocess.STDOUT)
    meta['browser_rc']=result.returncode
    print(f'Browser finished rc={result.returncode}',flush=True)
finally:
    if created:
        with backup.connect(params,dbname='postgres') as admin:
            admin.execute(sql.SQL('drop database {} with (force)').format(sql.Identifier(clone)))
        meta['clone_removed']=True
    meta['finished_at']=time.strftime('%Y-%m-%d %H:%M:%S')
    (out/'execution.json').write_text(json.dumps(meta,indent=2))
    print('Temporary DB cleaned up',flush=True)
