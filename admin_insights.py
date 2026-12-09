"""Atividade autenticada, limitada à marca e sem conteúdo de formulários ou conversas."""
import csv
import io
import math
import secrets
import time
from datetime import date, timedelta
from flask import Blueprint, Response, abort, jsonify, render_template, request, session, url_for
from itsdangerous import URLSafeTimedSerializer, BadSignature
from accounts import current_user, require_admin, verify_csrf, customer_labels

def clock_now():return time.time()


def init_insights(conn):
    conn.executescript('''CREATE TABLE IF NOT EXISTS page_activity (
      token TEXT PRIMARY KEY, owner_id INTEGER NOT NULL, path TEXT NOT NULL,
      started REAL NOT NULL, last_seen REAL NOT NULL, active_seconds INTEGER NOT NULL DEFAULT 0,
      reported INTEGER NOT NULL DEFAULT 0);
      CREATE INDEX IF NOT EXISTS activity_owner_date ON page_activity(owner_id,started);
      CREATE TABLE IF NOT EXISTS activity_clock (owner_id INTEGER PRIMARY KEY,last_seen REAL NOT NULL);''')


def period():
    try:
        end=date.fromisoformat(request.args.get('to') or date.today().isoformat())
        start=date.fromisoformat(request.args.get('from') or (end-timedelta(days=29)).isoformat())
        if start>end or (end-start).days>366:raise ValueError()
    except ValueError:abort(400,'Escolha um período de até 366 dias, com início anterior ao fim.')
    return start.isoformat(),end.isoformat()


def report(conn,brand):
    start,end=period();labels=customer_labels(brand)
    start_epoch=time.mktime(time.strptime(start,'%Y-%m-%d'))
    end_epoch=time.mktime(time.strptime(end,'%Y-%m-%d'))+86400
    visits=conn.execute('SELECT * FROM page_activity WHERE started>=? AND started<? ORDER BY started DESC',(start_epoch,end_epoch)).fetchall()
    requests=conn.execute('SELECT * FROM client_requests ORDER BY id DESC').fetchall()
    from finance import invoice_rows
    invoices=invoice_rows(conn,brand)
    people={ident:dict(p,visits=0,seconds=0,last_seen=None,orders=0,total=0,paid=0,balance=0) for ident,p in labels.items() if p['role']=='customer'}
    needle=request.args.get('q','').strip().lower()
    if needle:
        people={i:p for i,p in people.items() if needle in ' '.join(str(p.get(k) or '') for k in ('username','name','email')).lower()}
    days={};pages={};services={}
    for row in visits:
        p=people.get(row['owner_id'])
        if not p:continue
        p['visits']+=1;p['seconds']+=row['active_seconds']
        p['last_seen']=max(p['last_seen'] or 0,row['last_seen'])
        day=time.strftime('%Y-%m-%d',time.localtime(row['started']))
        days[day]=days.get(day,0)+row['active_seconds']
        pages[row['path']]=pages.get(row['path'],0)+row['active_seconds']
    selected_requests=[r for r in requests if start<=r['created_at'][:10]<=end and r['owner_id'] in people]
    for row in selected_requests:
        people[row['owner_id']]['orders']+=1
        services[row['service']]=services.get(row['service'],0)+1
    for row in invoices:
        if start<=row['due']<=end and not row['canceled'] and row['owner_id'] in people:
            for key in ('total','paid','balance'):people[row['owner_id']][key]+=row[key]
    people=list(people.values())
    for p in people:p['last_seen_label']=time.strftime('%d/%m/%Y %H:%M',time.localtime(p['last_seen'])) if p['last_seen'] else 'Sem registro'
    people.sort(key=lambda p:(p['last_seen'] or 0,p['orders']),reverse=True)
    keep={p['id'] for p in people}
    visits=[v for v in visits if v['owner_id'] in keep]
    return dict(start=start,end=end,people=people,visits=visits,requests=requests,invoices=invoices,
      charts={'daily':list(sorted(days.items())),'pages':sorted(pages.items(),key=lambda p:p[1],reverse=True)[:12],
              'services':sorted(services.items(),key=lambda p:p[1],reverse=True)[:12]},
      metrics=dict(customers=len(people),views=sum(p['visits'] for p in people),minutes=round(sum(p['seconds'] for p in people)/60,1),orders=len(selected_requests)))


def register_insights(app,brand,prefix,get_db):
    bp=Blueprint(brand+'_insights',__name__)
    def conn():
        db=get_db()
        # Also supports the existing per-administrator demonstration databases.
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_activity'").fetchone():init_insights(db);db.commit()
        return db
    def serializer():return URLSafeTimedSerializer(app.secret_key,salt='activity-'+brand)
    def view(template,**kwargs):
        from finance import money
        return render_template('insights/'+template,brand=brand,brand_name='FK Káka Autodetail' if brand=='kaka' else 'SecTest',admin=True,money=money,**kwargs)

    @bp.after_request
    def private(response):
        response.headers['Cache-Control']='no-store';return response

    @bp.post('/api/atividade')
    def heartbeat():
        user=current_user(brand)
        if not user or user['role']!='customer' or session.get(brand+'_demo_owner'):abort(401)
        verify_csrf();body=request.get_json(silent=True)
        if not isinstance(body,dict):abort(400)
        try:
            signed=serializer().loads(body.get('page',''),max_age=7200)
            if signed['owner']!=user['id']:abort(403)
            count=body.get('seconds')
            if isinstance(count,bool) or not isinstance(count,int) or not 0<=count<=7200:abort(400)
        except (BadSignature,TypeError,KeyError):abort(400)
        now=clock_now();db=conn();db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM page_activity WHERE token=?',(signed['token'],)).fetchone()
        if row is None:
            # A signed page may start once; the first request only records the visit.
            db.execute('INSERT INTO page_activity(token,owner_id,path,started,last_seen,reported) VALUES (?,?,?,?,?,?)',
              (signed['token'],user['id'],signed['path'],now,now,count))
            db.execute('INSERT OR IGNORE INTO activity_clock VALUES (?,?)',(user['id'],now));db.commit()
            return jsonify(ok=True)
        if row['owner_id']!=user['id']:db.rollback();abort(403)
        last=db.execute('SELECT last_seen FROM activity_clock WHERE owner_id=?',(user['id'],)).fetchone()
        # Cap increments to elapsed server time; duplicate/reordered requests and
        # concurrent tabs cannot multiply the total time credited to this account.
        elapsed=max(0,int(now-max(row['last_seen'],last[0] if last else row['last_seen'])))
        delta=min(max(0,count-row['reported']),elapsed,30)
        db.execute('UPDATE page_activity SET active_seconds=active_seconds+?,last_seen=?,reported=max(reported,?) WHERE token=?',
          (delta,now,count,signed['token']))
        db.execute('INSERT INTO activity_clock VALUES (?,?) ON CONFLICT(owner_id) DO UPDATE SET last_seen=excluded.last_seen',(user['id'],now))
        db.execute('DELETE FROM page_activity WHERE started<?',(now-180*86400,));db.commit()
        return jsonify(ok=True)

    @bp.get('/admin/clientes')
    @require_admin(brand)
    def dashboard():return view('dashboard.html',title='Clientes e atividade',data=report(conn(),brand))

    @bp.get('/admin/clientes/<int:ident>')
    @require_admin(brand)
    def customer(ident):
        person=customer_labels(brand).get(ident)
        if person is None:abort(404)
        data=report(conn(),brand)
        visits=[dict(v,when=time.strftime('%d/%m/%Y %H:%M',time.localtime(v['started']))) for v in data['visits'] if v['owner_id']==ident]
        return view('customer.html',title='@'+(person['username'] or person['name']),person=person,visits=visits,
                    orders=[r for r in data['requests'] if r['owner_id']==ident],invoices=[r for r in data['invoices'] if r['owner_id']==ident],data=data)

    @bp.get('/admin/atividade/dados')
    @require_admin(brand)
    def chart_data():
        data=report(conn(),brand)
        return jsonify(charts=data['charts'],metrics=data['metrics'])

    @bp.get('/admin/clientes/exportar.<extension>')
    @require_admin(brand)
    def export(extension):
        if extension not in ('csv','xlsx'):abort(404)
        headers=['Nome de usuário','Nome completo','E-mail','Referência interna (ID)','Páginas visitadas','Tempo ativo (segundos)','Último acesso','Pedidos no período','Cobrado (R$)','Recebido (R$)','Saldo (R$)']
        def last(p):return time.strftime('%d/%m/%Y %H:%M',time.localtime(p['last_seen'])) if p['last_seen'] else ''
        rows=[[p['username'] or p['name'],p['name'],p['email'],p['id'],p['visits'],p['seconds'],last(p),p['orders'],p['total']/100,p['paid']/100,p['balance']/100] for p in report(conn(),brand)['people']]
        def safe(v):return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v
        if extension=='csv':
            output=io.StringIO();writer=csv.writer(output,delimiter=';');writer.writerow(headers)
            for row in rows:writer.writerow([format(v,'.2f').replace('.',',') if isinstance(v,float) else safe(v) for v in row])
            blob=output.getvalue().encode('utf-8-sig');mime='text/csv; charset=utf-8'
        else:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            book=Workbook();sheet=book.active;sheet.title='Clientes';sheet.append(headers)
            for row in rows:sheet.append([safe(v) for v in row])
            for cell in sheet[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='182431')
            for row in sheet.iter_rows(min_row=2,min_col=9,max_col=11):
                for cell in row:cell.number_format='"R$" #,##0.00'
            for i,width in enumerate([24,32,36,22,18,22,20,18,16,16,16]):sheet.column_dimensions[chr(65+i)].width=width
            sheet.freeze_panes='A2'
            out=io.BytesIO();book.save(out);blob=out.getvalue();mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        return Response(blob,mimetype=mime,headers={'Content-Disposition':f'attachment; filename="{brand}-clientes.{extension}"','Cache-Control':'no-store'})

    @app.after_request
    def activity_script(response):
        endpoint=request.endpoint or ''
        if not (endpoint.startswith(brand+'.') or endpoint.startswith(brand+'_')) or '/admin' in request.path or '_accounts.' in endpoint:return response
        if response.status_code!=200 or response.mimetype!='text/html':return response
        user=current_user(brand)
        if not user or user['role']!='customer' or session.get(brand+'_demo_owner'):return response
        # Canonical path only. Query parameters, page contents and form inputs are never collected.
        token=serializer().dumps(dict(owner=user['id'],token=secrets.token_hex(16),path=request.path[:200]))
        response.direct_passthrough=False
        html=response.get_data(as_text=True)
        snippet=render_template('insights/tracker.html',activity_url=url_for(brand+'_insights.heartbeat'),page_token=token)
        response.set_data(html.replace('</body>',snippet+'</body>'));response.headers['Cache-Control']='no-store';response.headers.pop('ETag',None)
        return response
    app.register_blueprint(bp,url_prefix=prefix)
