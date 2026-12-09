"""Gestão editorial SecTest com dados próprios e edição de texto/atributos seguros."""
import hashlib
import json
import re
import uuid
from pathlib import Path
from bs4 import BeautifulSoup
from flask import Blueprint, abort, redirect, render_template, request, send_from_directory, url_for
from PIL import Image, UnidentifiedImageError
from accounts import current_user, require_admin
from kaka.content import safe_url

PAGES={'index.html':'Início','sobre.html':'Sobre','servicos.html':'Serviços','contato.html':'Contato'}

def initialize(conn):
    conn.executescript('''CREATE TABLE IF NOT EXISTS editorial_settings (key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS editorial_fields (page TEXT NOT NULL,field TEXT NOT NULL,value TEXT NOT NULL,PRIMARY KEY(page,field));
      CREATE TABLE IF NOT EXISTS editorial_history (id INTEGER PRIMARY KEY,actor TEXT NOT NULL,action TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);''')

def fields(soup):
    result={}
    for i,tag in enumerate(soup.select('title,h1,h2,h3,h4,p,li,button,a,label,span,small,img')):
        if tag.find_parent(['script','style','svg','form']) or tag.name=='script':continue
        if tag.name=='img':attrs=['src','alt']
        elif tag.name=='a':attrs=['href']+(['text'] if tag.string and tag.string.strip() else [])
        else:attrs=['text'] if tag.string and tag.string.strip() else []
        for attr in attrs:
            value=str(tag.string) if attr=='text' else tag.get(attr,'')
            if not value:continue
            key=hashlib.sha256((str(i)+':'+tag.name+':'+attr).encode()).hexdigest()[:24]
            result[key]=(tag,attr,value)
    return result

def register_content(app):
    from sectest.routes import get_db,SITE_DIR,DB_PATH
    bp=Blueprint('sectest_content',__name__)
    def conn():
        db=get_db()
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='editorial_fields'").fetchone():initialize(db);db.commit()
        return db
    def view(template,**kw):return render_template('sectest/'+template,brand='sectest',brand_name='SecTest',admin=True,**kw)
    def log(action):conn().execute('INSERT INTO editorial_history(actor,action) VALUES (?,?)',(current_user('sectest',True)['email'],action))
    def upload_dir():
        import os
        folder=Path(os.environ.get('SECTEST_UPLOAD_DIR',str(DB_PATH.parent/'uploads')));folder.mkdir(parents=True,exist_ok=True);return folder

    @bp.get('/admin/paginas')
    @require_admin('sectest')
    def pages():return view('content_pages.html',title='Páginas do site',pages=PAGES,history=conn().execute('SELECT * FROM editorial_history ORDER BY id DESC LIMIT 20').fetchall())

    @bp.route('/admin/paginas/<page>',methods=['GET','POST'])
    @require_admin('sectest')
    def edit_page(page):
        if page not in PAGES:abort(404)
        soup=BeautifulSoup((SITE_DIR/page).read_text(encoding='utf-8'),'html.parser');items=fields(soup);db=conn();error=None
        saved={r['field']:r['value'] for r in db.execute('SELECT * FROM editorial_fields WHERE page=?',(page,))}
        if request.method=='POST':
            changes={}
            for key,(tag,attr,original) in items.items():
                value=request.form.get(key,original).strip()
                if len(value)>5000:error='Use até 5.000 caracteres por campo.';break
                if attr=='src' and not safe_url(value,True):error='Endereço de imagem inválido.';break
                if attr=='href' and not safe_url(value):error='Endereço de link inválido.';break
                changes[key]=value
            if not error:
                db.executemany('INSERT INTO editorial_fields VALUES (?,?,?) ON CONFLICT(page,field) DO UPDATE SET value=excluded.value',[(page,key,value) for key,value in changes.items()])
                log('Página atualizada: '+PAGES[page]);db.commit();return redirect(url_for('sectest_content.edit_page',page=page,saved=1))
        rows=[dict(key=key,kind=attr,label=('Texto' if attr=='text' else 'Imagem' if attr=='src' else 'Descrição da imagem' if attr=='alt' else 'Destino do link'),value=saved.get(key,value)) for key,(tag,attr,value) in items.items()]
        return view('content_edit.html',title='Editar '+PAGES[page],rows=rows,page=page,error=error),400 if error else 200

    @bp.route('/admin/configuracoes',methods=['GET','POST'])
    @require_admin('sectest')
    def settings():
        labels={'name':'Nome da empresa','email':'E-mail','phone':'Telefone','address':'Endereço','hours':'Horário de atendimento'}
        db=conn();values={r['key']:r['value'] for r in db.execute('SELECT * FROM editorial_settings')};error=None
        if request.method=='POST':
            values={k:request.form.get(k,'').strip()[:500] for k in labels}
            if not values['name']:error='Informe o nome da empresa.'
            elif values['email'] and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',values['email']):error='E-mail inválido.'
            else:
                db.executemany('INSERT INTO editorial_settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',values.items());log('Dados da empresa atualizados');db.commit();return redirect(url_for('sectest_content.settings',saved=1))
        return view('content_settings.html',title='Dados da empresa',values=values,labels=labels,error=error),400 if error else 200

    @bp.route('/admin/imagens',methods=['GET','POST'])
    @require_admin('sectest')
    def images():
        folder=upload_dir();error=None
        if request.method=='POST':
            from kaka.demo import active
            if active('sectest'):abort(400,'Saia do modo de testes para enviar imagens à biblioteca real.')
            try:
                file=request.files.get('image')
                if not file:raise ValueError()
                picture=Image.open(file.stream)
                if picture.width*picture.height>24000000:raise ValueError()
                picture.load();picture.thumbnail((3000,3000));name=uuid.uuid4().hex+'.webp';picture.convert('RGB').save(folder/name,'WEBP',quality=88)
                log('Imagem enviada: '+name);conn().commit();return redirect(url_for('sectest_content.images',saved=1))
            except (ValueError,UnidentifiedImageError,OSError,Image.DecompressionBombError):error='Envie uma imagem PNG, JPEG ou WebP de até 8 MB e 24 megapixels.'
        urls=[url_for('sectest_content.asset',filename=p.name) for p in sorted(folder.glob('*.webp'),key=lambda p:p.stat().st_mtime,reverse=True)]
        return view('content_images.html',title='Biblioteca de imagens',images=urls,error=error),400 if error else 200

    @bp.get('/media/<filename>')
    def asset(filename):
        if not re.fullmatch(r'[a-f0-9]{32}\.webp',filename):abort(404)
        return send_from_directory(upload_dir(),filename)

    @app.after_request
    def apply_content(response):
        if request.endpoint not in ('sectest.index','sectest.page') or response.status_code!=200 or response.mimetype!='text/html':return response
        page=request.view_args.get('filename','index.html') if request.view_args else 'index.html'
        if page not in PAGES:return response
        response.direct_passthrough=False;soup=BeautifulSoup(response.get_data(as_text=True),'html.parser');items=fields(soup);db=conn()
        for row in db.execute('SELECT * FROM editorial_fields WHERE page=?',(page,)):
            if row['field'] not in items:continue
            tag,attr,_=items[row['field']]
            if attr=='text':tag.string=row['value']
            elif attr not in ('href','src') or safe_url(row['value'],attr=='src'):tag[attr]=row['value']
        values={r['key']:r['value'] for r in db.execute('SELECT * FROM editorial_settings')}
        if values and soup.body:
            block=soup.new_tag('section');block['class']='container company-details';block['aria-label']='Dados da empresa'
            for key in ('name','email','phone','address','hours'):
                if values.get(key):tag=soup.new_tag('p');tag.string=values[key];block.append(tag)
            (soup.find('footer') or soup.body).append(block)
            if values.get('email'):
                for tag in soup.select('a[href^="mailto:"]'):tag['href']='mailto:'+values['email'];tag.string=values['email']
            if values.get('phone'):
                for tag in soup.select('a[href^="tel:"]'):tag['href']='tel:'+re.sub(r'[^+0-9]','',values['phone']);tag.string=values['phone']
        response.set_data(str(soup));response.headers.pop('ETag',None);response.headers['Cache-Control']='no-store';return response
    app.register_blueprint(bp,url_prefix='/sectest')
