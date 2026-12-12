"""CRMOS 3.0: private contact workspace."""
import csv
import io
import os
import secrets
import sqlite3
import time
from datetime import date
from functools import wraps
from pathlib import Path
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for, Response, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from database import connect, initialize, defaults
from session_key import load_secret

FIELDS = ('name','phone','email','address','notes','category','organization','job_title','tags')


def create_app(config=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.environ.get('CRMOS_SECRET_KEY'), DATABASE=os.environ.get('CRMOS_DATABASE','contacts.db'), SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.environ.get('CRMOS_HTTPS')=='1', MAX_CONTENT_LENGTH=2*1024*1024, ALLOW_REGISTRATION=os.environ.get('CRMOS_REGISTRATION','0')=='1')
    if config:
        app.config.update(config)
    if not app.config['SECRET_KEY']:
        app.config['SECRET_KEY'] = load_secret(app.config['DATABASE'])
    initialize(app.config['DATABASE'])

    def db():
        return connect(app.config['DATABASE'])

    def uid():
        return session['user_id']

    def login_required(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if 'user_id' not in session:
                return redirect(url_for('login'))
            return fn(*args, **kwargs)
        return wrapped

    @app.context_processor
    def context():
        return {'csrf': session.setdefault('csrf', secrets.token_urlsafe(32))}

    @app.before_request
    def protect():
        if request.method == 'POST':
            token = session.get('csrf','')
            if not token or not secrets.compare_digest(token, request.form.get('csrf','')):
                abort(400)

    @app.after_request
    def headers(response):
        response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        return response

    def owned(conn, cid):
        row = conn.execute('SELECT * FROM contacts WHERE id=? AND user_id=?',(cid,uid())).fetchone()
        if row is None:
            abort(404)
        return row

    @app.route('/register', methods=['GET','POST'])
    def register():
        with db() as conn:
            if not app.config['ALLOW_REGISTRATION'] and conn.execute('SELECT 1 FROM users LIMIT 1').fetchone():
                abort(403)
            if request.method == 'POST':
                name = request.form.get('username','').strip()
                password = request.form.get('password','')
                if not 3 <= len(name) <= 64 or not 12 <= len(password) <= 256:
                    flash('Username: 3–64 characters; password: 12–256 characters.')
                else:
                    try:
                        conn.execute('BEGIN IMMEDIATE')
                        if not app.config['ALLOW_REGISTRATION'] and conn.execute('SELECT 1 FROM users LIMIT 1').fetchone():
                            abort(403)
                        cur = conn.execute('INSERT INTO users(username,password_hash) VALUES(?,?)',(name,generate_password_hash(password)))
                        defaults(conn,cur.lastrowid)
                        return redirect(url_for('login'))
                    except sqlite3.IntegrityError:
                        flash('Username unavailable.')
        return render_template('auth.html', register=True)

    @app.route('/login', methods=['GET','POST'])
    def login():
        if request.method == 'POST':
            name = request.form.get('username','').strip()
            password = request.form.get('password','')
            bucket = request.remote_addr or 'unknown'
            now = int(time.time())
            with db() as conn:
                conn.execute('DELETE FROM login_attempts WHERE expires<=?',(now,))
                conn.execute('INSERT INTO login_attempts VALUES(?,1,?) ON CONFLICT(bucket) DO UPDATE SET count=count+1',(bucket,now+300))
                count = conn.execute('SELECT count FROM login_attempts WHERE bucket=?',(bucket,)).fetchone()[0]
                user = conn.execute('SELECT * FROM users WHERE username=?',(name,)).fetchone()
            if count > 10:
                return 'Too many attempts. Try again later.',429
            if user and len(password)<=256 and check_password_hash(user['password_hash'],password):
                session.clear()
                session['user_id'] = user['id']
                return redirect(url_for('dashboard'))
            flash('Invalid credentials.')
        return render_template('auth.html', register=False)

    @app.post('/logout')
    def logout():
        session.clear()
        return redirect(url_for('login'))

    @app.get('/')
    @login_required
    def dashboard():
        with db() as conn:
            counts = conn.execute('SELECT COUNT(*) total, COALESCE(SUM(favorite),0) favorites FROM contacts WHERE user_id=?',(uid(),)).fetchone()
            groups = conn.execute('SELECT category,COUNT(*) n FROM contacts WHERE user_id=? GROUP BY category ORDER BY n DESC',(uid(),)).fetchall()
            recent = conn.execute('SELECT * FROM contacts WHERE user_id=? ORDER BY updated_at DESC LIMIT 6',(uid(),)).fetchall()
            pending = conn.execute('SELECT COUNT(*) FROM followups f JOIN contacts c ON c.id=f.contact_id WHERE c.user_id=? AND f.done=0',(uid(),)).fetchone()[0]
        return render_template('dashboard.html',counts=counts,groups=groups,recent=recent,pending=pending)

    @app.get('/contacts')
    @login_required
    def contacts():
        q = request.args.get('q','')[:200]
        category = request.args.get('category','')
        page = max(1,min(100000,request.args.get('page',1,type=int)))
        where = 'user_id=? AND (name LIKE ? OR email LIKE ? OR phone LIKE ? OR notes LIKE ? OR tags LIKE ? OR organization LIKE ?)'
        args = [uid()]+['%'+q+'%']*6
        if category:
            where += ' AND category=?'
            args.append(category)
        if request.args.get('favorite')=='1':
            where += ' AND favorite=1'
        with db() as conn:
            rows = conn.execute('SELECT * FROM contacts WHERE '+where+' ORDER BY favorite DESC,name COLLATE NOCASE LIMIT 21 OFFSET ?',args+[20*(page-1)]).fetchall()
            cats = conn.execute('SELECT * FROM categories WHERE user_id=? ORDER BY name',(uid(),)).fetchall()
        return render_template('contacts.html',rows=rows[:20],more=len(rows)>20,page=page,q=q,category=category,cats=cats)

    @app.route('/contact/new',methods=['GET','POST'])
    @app.route('/contact/<int:cid>/edit',methods=['GET','POST'])
    @login_required
    def edit(cid=None):
        with db() as conn:
            row = owned(conn,cid) if cid else {}
            cats = conn.execute('SELECT * FROM categories WHERE user_id=? ORDER BY name',(uid(),)).fetchall()
            if request.method=='POST':
                values = [request.form.get(f,'').strip() for f in FIELDS]
                if not values[0] or any(len(v)>10000 for v in values):
                    abort(400)
                if values[5] not in {c['name'] for c in cats}:
                    abort(400)
                favorite = int(request.form.get('favorite')=='1')
                if cid:
                    conn.execute('UPDATE contacts SET '+','.join(f+'=?' for f in FIELDS)+',favorite=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND user_id=?',values+[favorite,cid,uid()])
                else:
                    cur=conn.execute('INSERT INTO contacts(user_id,'+','.join(FIELDS)+',favorite) VALUES('+','.join('?' for _ in range(len(FIELDS)+2))+')',[uid()]+values+[favorite])
                    cid=cur.lastrowid
                return redirect(url_for('detail',cid=cid))
        return render_template('edit.html',row=dict(row),cats=cats,fields=FIELDS)

    @app.get('/contact/<int:cid>')
    @login_required
    def detail(cid):
        with db() as conn:
            row=owned(conn,cid)
            activities=conn.execute('SELECT * FROM activities WHERE contact_id=? ORDER BY id DESC',(cid,)).fetchall()
            tasks=conn.execute('SELECT * FROM followups WHERE contact_id=? ORDER BY done,due',(cid,)).fetchall()
        return render_template('detail.html',row=row,activities=activities,tasks=tasks)

    @app.post('/contact/<int:cid>/delete')
    @login_required
    def delete(cid):
        with db() as conn:
            owned(conn,cid)
            conn.execute('DELETE FROM contacts WHERE id=? AND user_id=?',(cid,uid()))
        return redirect(url_for('contacts'))

    @app.post('/contact/<int:cid>/activity')
    @login_required
    def activity(cid):
        kind=request.form.get('kind','')
        body=request.form.get('body','').strip()
        if kind not in ('Call','Email','Meeting','Note') or not 1<=len(body)<=10000:
            abort(400)
        with db() as conn:
            owned(conn,cid)
            conn.execute('INSERT INTO activities(contact_id,kind,body) VALUES(?,?,?)',(cid,kind,body))
        return redirect(url_for('detail',cid=cid))

    @app.post('/contact/<int:cid>/followup')
    @login_required
    def followup(cid):
        body=request.form.get('body','').strip()
        try:
            due=date.fromisoformat(request.form.get('due','')).isoformat()
        except ValueError:
            abort(400)
        if not 1<=len(body)<=10000:
            abort(400)
        with db() as conn:
            owned(conn,cid)
            conn.execute('INSERT INTO followups(contact_id,body,due) VALUES(?,?,?)',(cid,body,due))
        return redirect(url_for('detail',cid=cid))

    @app.post('/followup/<int:tid>/done')
    @login_required
    def done(tid):
        with db() as conn:
            task=conn.execute('SELECT f.* FROM followups f JOIN contacts c ON c.id=f.contact_id WHERE f.id=? AND c.user_id=?',(tid,uid())).fetchone()
            if not task:
                abort(404)
            conn.execute('UPDATE followups SET done=1 WHERE id=?',(tid,))
        return redirect(url_for('detail',cid=task['contact_id']))

    @app.get('/followups')
    @login_required
    def followups():
        with db() as conn:
            rows=conn.execute('SELECT f.*,c.name FROM followups f JOIN contacts c ON c.id=f.contact_id WHERE c.user_id=? ORDER BY f.done,f.due',(uid(),)).fetchall()
        return render_template('followups.html',rows=rows)

    @app.route('/categories',methods=['GET','POST'])
    @login_required
    def categories():
        with db() as conn:
            if request.method=='POST':
                name=request.form.get('name','').strip()
                if not 1<=len(name)<=80:
                    abort(400)
                conn.execute('INSERT OR IGNORE INTO categories(user_id,name) VALUES(?,?)',(uid(),name))
                return redirect(url_for('categories'))
            rows=conn.execute('SELECT * FROM categories WHERE user_id=? ORDER BY name',(uid(),)).fetchall()
        return render_template('categories.html',rows=rows)

    @app.get('/export/<fmt>')
    @login_required
    def export(fmt):
        with db() as conn:
            rows=[dict(r) for r in conn.execute('SELECT '+','.join(FIELDS)+',favorite FROM contacts WHERE user_id=? ORDER BY name',(uid(),))]
        if fmt=='json':
            return jsonify(rows)
        if fmt!='csv':
            abort(404)
        out=io.StringIO()
        writer=csv.DictWriter(out,fieldnames=FIELDS+('favorite',))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for k,v in row.items()})
        return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=contacts.csv'})

    return app


if __name__=='__main__':
    create_app().run(host='127.0.0.1',port=8000,debug=False)
