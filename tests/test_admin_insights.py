import csv
import io
import json
import sqlite3
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from test_integration import app,client,csrf,login,kaka,sectest,accounts
from test_operations import customer,invoice

def test_username_required_unique_brand_scoped_and_immutable_in_portal(client):
    token=csrf(client)
    base=dict(csrf_token=token,name='Francisco Albuquerque',email='fk@example.test',password='CustomerTest123!',confirm_password='CustomerTest123!')
    assert client.post('/kaka/criar-conta',data=base).status_code==400
    assert client.post('/kaka/criar-conta',data={**base,'username':'Kassyo'}).status_code==302
    assert client.post('/kaka/criar-conta',data={**base,'email':'another@example.test','username':'KASSYO'}).status_code==400
    assert client.post('/sectest/criar-conta',data={**base,'username':'kassyo'}).status_code==302
    assert client.post('/kaka/login',data=dict(csrf_token=token,email=base['email'],password=base['password'])).status_code==302
    html=client.get('/kaka/meus-pedidos').text
    assert 'Olá, kassyo.' in html and 'Como você quer ser chamado?' not in html
    assert client.post('/kaka/conta/nome',data=dict(csrf_token=token,name='Outro nome')).status_code==404
    with app.app_context():assert accounts.db().execute("SELECT name FROM accounts WHERE brand='kaka' AND username='kassyo'").fetchone()[0]=='Francisco Albuquerque'

def test_username_migration_preserves_accounts_and_ignores_old_nickname():
    conn=sqlite3.connect(':memory:')
    conn.executescript('CREATE TABLE accounts(id INTEGER PRIMARY KEY,brand TEXT,name TEXT,email TEXT); CREATE TABLE fk_customer_names(user_id INTEGER PRIMARY KEY,name TEXT);')
    conn.executemany('INSERT INTO accounts VALUES (?,?,?,?)',[(1,'kaka','João Silva','one@x.test'),(2,'kaka','João Silva','two@x.test'),(3,'sectest','João Silva','three@x.test')]);conn.commit()
    accounts.migrate_usernames(conn);conn.commit();before=conn.execute('SELECT * FROM accounts').fetchall()
    accounts.migrate_usernames(conn);conn.commit()
    assert conn.execute('SELECT * FROM accounts').fetchall()==before
    assert before[0][4]=='joaosilva' and before[1][4]=='joaosilva_2' and before[2][4]=='joaosilva'
    assert before[0][2]=='João Silva' and before[0][5] is None

def test_finance_exports_actual_customer_names_and_filters(client):
    invoice(client)
    for brand in ['kaka']:
        response=client.get('/'+brand+'/admin/faturamento/exportar.csv?q=one')
        rows=list(csv.reader(io.StringIO(response.data.decode('utf-8-sig')),delimiter=';'))
        assert rows[0][7:10]==['Nome de usuário','Nome completo','E-mail']
        assert rows[1][7:10]==['one','Cliente','one@example.test']
        ws=load_workbook(io.BytesIO(client.get('/kaka/admin/faturamento/exportar.xlsx').data)).active
        assert ws['H2'].value=='one' and ws['F2'].data_type=='n'
    assert '@one' in client.get('/kaka/admin/agendamentos').text
    assert 'one@example.test' in client.get('/kaka/admin/faturamento').text or '@one' in client.get('/kaka/admin/faturamento').text

def activity_config(c,path='/kaka/'):
    response=c.get(path);soup=BeautifulSoup(response.data,'html.parser')
    node=soup.select_one('#activity-config');assert node
    return json.loads(node.string)

def test_tracking_signed_identity_elapsed_cap_duplicates_and_brand_isolation(client,monkeypatch):
    import admin_insights
    token=customer(client);config=activity_config(client)
    def send(seconds,page=None,brand='kaka'):
        return client.post('/'+brand+'/api/atividade',json=dict(page=page or config['page'],seconds=seconds),headers={'X-CSRF-Token':token})
    now=[admin_insights.clock_now()];monkeypatch.setattr(admin_insights,'clock_now',lambda:now[0])
    # Signatures have their own timestamp clock, unrelated to these elapsed-time checks.
    assert send(0).status_code==200
    now[0]+=15;assert send(15).status_code==200
    assert send(15).status_code==200
    now[0]+=5;assert send(5000).status_code==200
    with app.app_context():
        row=kaka.get_db().execute('SELECT * FROM page_activity').fetchone();assert row['active_seconds']==20 and row['path']=='/kaka/'
    assert send(16,'tampered').status_code==400
    assert send(True).status_code==400
    assert send(20,brand='sectest').status_code==401
    other=app.test_client();other_token=customer(other,email='two@example.test')
    assert other.post('/kaka/api/atividade',json=dict(page=config['page'],seconds=20),headers={'X-CSRF-Token':other_token}).status_code==403
    assert client.post('/kaka/api/atividade',json=dict(page=config['page'],seconds=20)).status_code==400

def test_admin_reports_authorization_no_fake_history_and_chart_api(client):
    customer(client)
    assert client.get('/kaka/admin/atividade/dados').status_code==302
    login(client)
    response=client.get('/kaka/admin/atividade/dados');assert response.status_code==200
    assert response.json['metrics']['minutes']==0 and response.json['charts']['daily']==[]
    assert client.get('/kaka/admin/clientes').status_code==200
    assert client.get('/kaka/admin/clientes/exportar.csv').status_code==200
    assert client.get('/kaka/admin/clientes?from=2026-12-09&to=2020-01-01').status_code==400
    assert client.get('/sectest/admin/clientes').status_code==302
    with app.app_context():ident=accounts.db().execute("SELECT id FROM accounts WHERE brand='sectest'").fetchone()[0]
    assert client.get('/kaka/admin/clientes/'+str(ident)).status_code==404
    login(client,'sectest')
    assert client.get('/sectest/admin/atividade/dados').status_code==200

def test_sectest_editor_persists_escaped_text_and_scoped_routes(client):
    login(client,'kaka')
    assert client.get('/sectest/admin/paginas').status_code==302
    login(client,'sectest');token=csrf(client,'/sectest/admin')
    page=client.get('/sectest/admin/paginas/sobre.html');assert page.status_code==200
    soup=BeautifulSoup(page.data,'html.parser');inputs={e['name']:e.get('value','') for e in soup.select('main input[name]')}
    inputs.update({e['name']:e.text for e in soup.select('textarea[name]')})
    field=next(iter(soup.select('textarea[name]')));inputs[field['name']]='Texto <script>seguro</script>'
    assert client.post('/sectest/admin/paginas/sobre.html',data=inputs).status_code==302
    html=client.get('/sectest/sobre.html').text;assert 'Texto &lt;script&gt;seguro' in html and '<script>seguro</script>' not in html
    image=io.BytesIO();__import__('PIL.Image',fromlist=['Image']).new('RGB',(30,30),'blue').save(image,'PNG');image.seek(0)
    assert client.post('/sectest/admin/imagens',data={'csrf_token':token,'image':(image,'test.png')}).status_code==302
    assert client.post('/sectest/admin/configuracoes',data=dict(csrf_token=token,name='SecTest nova',email='contato@sectest.test')).status_code==302
    assert 'contato@sectest.test' in client.get('/sectest/').text


def test_client_export_csv_xlsx_names_numbers_and_filter(client):
    customer(client);login(client)
    csv_rows=list(csv.reader(io.StringIO(client.get('/kaka/admin/clientes/exportar.csv').data.decode('utf-8-sig')),delimiter=';'))
    assert csv_rows[0][:4]==['Nome de usuário','Nome completo','E-mail','Referência interna (ID)']
    assert csv_rows[1][0]=='one' and csv_rows[1][2]=='one@example.test'
    assert client.get('/kaka/admin/clientes/exportar.csv?q=nao-existe').data.decode('utf-8-sig').count('\n')==1
    ws=load_workbook(io.BytesIO(client.get('/kaka/admin/clientes/exportar.xlsx').data)).active
    assert ws['A2'].value=='one' and ws['I2'].data_type=='n'
    assert client.get('/kaka/admin/clientes/exportar.pdf').status_code==404


def test_search_filter_applies_to_metrics_and_charts(client):
    customer(client);login(client)
    assert client.get('/kaka/admin/atividade/dados?q=zzz').json['metrics']['customers']==0
    assert client.get('/kaka/admin/atividade/dados?q=one').json['metrics']['customers']==1


def test_sectest_demo_reset_clears_plan_visibility(client):
    login(client,'sectest');token=csrf(client,'/sectest/admin')
    client.post('/sectest/admin/testes',data=dict(csrf_token=token,action='start'))
    client.post('/sectest/admin/planos',data=dict(csrf_token=token,new='0',slug='pessoal',name='Pessoal',price='39.90',period='mensal',description='x',visible='0'))
    with app.test_request_context():pass
    client.post('/sectest/admin/testes',data=dict(csrf_token=token,action='reset'))
    assert 'Pessoal' in client.get('/sectest/planos').text
    client.post('/sectest/admin/testes',data=dict(csrf_token=token,action='stop'))


def test_saved_admin_has_username():
    with app.app_context():
        accounts.save_admin('kaka','novo-admin@example.test','AdminTest12345!')
        assert accounts.db().execute("SELECT username FROM accounts WHERE email='novo-admin@example.test'").fetchone()[0]
