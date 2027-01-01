import re
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from collections import Counter
from .indexer import bounded,chunks,python_findings

STOP_WORDS = set('a an the and or of in on for to from it is are be was were what which how does do can could should would please according answer cite number sentence source code repository project file about explain describe where when why this that these those your me i as by with и в на из для о об как что где почему какой какая какие это этот эта по с у за к про можно ли'.split())

class Store:
    def __init__(self,path: Path):
        self.path=path
        path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,name TEXT NOT NULL,kind TEXT NOT NULL,source TEXT NOT NULL,created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY,project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,path TEXT NOT NULL,content TEXT NOT NULL,lines INTEGER NOT NULL,UNIQUE(project_id,path));
            CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(project_id UNINDEXED,path,start UNINDEXED,end UNINDEXED,body,tokenize='unicode61');
            """)
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30)
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db: yield db
        finally: db.close()
    def ingest(self,name,kind,source,files,project_id=None):
        with self.connect() as db:
            if project_id is None:
                project_id=db.execute('INSERT INTO projects(name,kind,source) VALUES(?,?,?)',(name,kind,source)).lastrowid
            else:
                db.execute('DELETE FROM search WHERE project_id=?',(project_id,))
                db.execute('DELETE FROM files WHERE project_id=?',(project_id,))
            count=0
            for path,body in bounded(files):
                db.execute('INSERT INTO files(project_id,path,content,lines) VALUES(?,?,?,?)',(project_id,path,body,len(body.splitlines())))
                db.executemany('INSERT INTO search(project_id,path,start,end,body) VALUES(?,?,?,?,?)',((project_id,path,a,b,c) for a,b,c in chunks(body)))
                count+=1
            if not count: raise ValueError('No supported source files found.')
        return self.project(project_id)
    def projects(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT p.*,COUNT(f.id) AS file_count FROM projects p LEFT JOIN files f ON p.id=f.project_id GROUP BY p.id ORDER BY p.id DESC')]
    def project(self,pid):
        return next((p for p in self.projects() if p['id']==pid),None)
    def files(self,pid):
        with self.connect() as db:
            return [dict(r) for r in db.execute('SELECT path,lines FROM files WHERE project_id=? ORDER BY path',(pid,))]
    def file(self,pid,path):
        with self.connect() as db:
            row=db.execute('SELECT path,content,lines FROM files WHERE project_id=? AND path=?',(pid,path)).fetchone()
            return dict(row) if row else None
    def remove(self,pid):
        with self.connect() as db:
            db.execute('DELETE FROM search WHERE project_id=?',(pid,))
            db.execute('DELETE FROM projects WHERE id=?',(pid,))
    def retrieve(self,pid,query,limit=8):
        tokens=list(dict.fromkeys(t for t in re.findall(r'[\w]+',query.lower()) if t not in STOP_WORDS and len(t)>1))[:24]
        with self.connect() as db:
            rows=[]
            if tokens:
                expression=' OR '.join('"'+x+'"' for x in tokens)
                rows=db.execute('SELECT path,start,end,body FROM search WHERE project_id=? AND search MATCH ? ORDER BY bm25(search,0.0,3.0,0.0,0.0,1.0) LIMIT ?',(pid,expression,limit)).fetchall()
            if not rows:
                rows=db.execute("SELECT path,start,end,body FROM search WHERE project_id=? ORDER BY CASE WHEN lower(path) LIKE '%readme%' THEN 0 ELSE 1 END,start,path LIMIT ?",(pid,limit)).fetchall()
            return [dict(r) for r in rows]
    def report(self,pid):
        with self.connect() as db:
            rows=db.execute('SELECT path,content,lines FROM files WHERE project_id=? ORDER BY path',(pid,)).fetchall()
        counts=Counter(Path(r['path']).suffix.lower() or '(no extension)' for r in rows)
        folders=Counter(r['path'].split('/')[0] if '/' in r['path'] else '(root)' for r in rows)
        findings=[]
        for r in rows:
            findings.extend(python_findings(r['path'],r['content']))
        return {'files':len(rows),'lines':sum(r['lines'] for r in rows),'languages':dict(counts.most_common()),'folders':dict(folders.most_common()),'findings':findings[:250],'findings_total':len(findings)}
