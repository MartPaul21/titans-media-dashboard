import datetime as dt
import io
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from openpyxl import Workbook
from app import app, sessions, attempts, connection_sets, active_connections, file_staging, file_providers, cleanup
from file_provider import FileProvider, load_sheet, get_sheet_names, ImportErrorDetail, MAX_BYTES

CSV=b'campaign,date,spend,impressions,clicks,conversions,status,account,currency\nA,2026-01-01,100.50,10000,200,10,ACTIVE,Test,EUR\nA,2026-01-02,80,9000,170,8,ACTIVE,Test,EUR\nB,2026-01-01,20,4000,40,0,PAUSED,Test,EUR\n'
PAYLOAD={'mapping':{'campaign':0,'date':1,'spend':2,'impressions':3,'clicks':4,'conversions':5,'status':6,'account':7,'currency':8},'name':'Test account','currency':'EUR','conversion':'purchase','decimal':'dot','daily':True}
Q={'mode':'file','business':'file-business','account':'file-account','start':'2026-01-01','end':'2026-01-02'}

def workbook(rows,first_cover=False):
    w=Workbook();s=w.active
    if first_cover:s.append(['Cover']);s=w.create_sheet('Stats')
    for r in rows:s.append(r)
    b=io.BytesIO();w.save(b);return b.getvalue()

class FileTests(unittest.TestCase):
    def setUp(self):
        for d in (sessions,attempts,connection_sets,active_connections,file_staging,file_providers):d.clear()
        self.client=TestClient(app)
        self.assertEqual(self.client.post('/api/login',json={'username':'demo','password':'demo-dashboard'}).status_code,200)
    def upload(self,raw=CSV,kind='csv'):return self.client.post('/api/import/upload',params={'kind':kind},content=raw,headers={'content-type':'application/octet-stream'})
    def commit(self,**changes):return self.client.post('/api/import/commit',json=dict(PAYLOAD,**changes))
    def test_demo_cannot_import_or_select_provider(self):
        self.assertFalse(self.client.get('/api/session').json()['file_import_enabled'])
        self.assertEqual(self.upload().status_code,403)
        self.assertEqual(self.client.get('/api/businesses?mode=file').status_code,403)
        self.assertEqual(self.commit().status_code,403)
        self.assertEqual(self.client.delete('/api/import').status_code,403)
    def test_unauthenticated_blocked(self):
        with patch('app.PASSWORD','private-password-123'):
            self.assertEqual(TestClient(app).post('/api/import/upload?kind=csv',content=CSV).status_code,401)
    def test_csv_import_preview_report_filter_and_switch(self):
        with patch('app.PASSWORD','private-password-123'):
            preview=self.upload();self.assertEqual(preview.status_code,200);self.assertEqual(preview.json()['mapping']['spend'],2);self.assertEqual(preview.json()['rows'],3)
            self.assertEqual(self.client.get('/api/businesses?mode=file').status_code,400)
            result=self.commit();self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(self.client.get('/api/session').json()['file_available'],True)
            body=self.client.get('/api/report',params=Q).json();self.assertEqual(body['mode'],'file');self.assertEqual(body['kpis']['spend'],200.5);self.assertEqual(body['kpis']['conversions'],18);self.assertEqual(body['kpis']['clicks'],410);self.assertEqual(body['validation_warnings'],[])
            cid=body['campaigns'][0]['id'];body=self.client.get('/api/report',params=dict(Q,campaign=cid)).json();self.assertEqual(body['kpis']['spend'],180.5)
            demo=self.client.get('/api/businesses?mode=demo').json();self.assertEqual(demo[0]['id'],'demo-b1');self.assertEqual(self.client.get('/api/report',params=Q).json()['kpis']['spend'],200.5)
    def test_xlsx_select_sheet_and_real_date(self):
        raw=workbook([['campaign','date','spend','clicks'],['C',dt.date(2026,1,1),12.5,20]],True)
        with patch('app.PASSWORD','private-password-123'):
            res=self.upload(raw,'xlsx');self.assertEqual(res.status_code,200,res.text);self.assertEqual(res.json()['sheets'],['Sheet','Stats']);self.assertIn('error',res.json());self.assertEqual(self.client.post('/api/import/sheet',json={'sheet':'Stats'}).status_code,200)
            res=self.commit(mapping={'campaign':0,'date':1,'spend':2,'clicks':3});self.assertEqual(res.status_code,200,res.text)
            body=self.client.get('/api/report',params=Q).json();self.assertEqual(body['kpis']['spend'],12.5);self.assertIsNone(body['kpis']['impressions']);self.assertEqual(len(body['validation_warnings']),2)
    def test_mapping_invalid_and_unconfirmed_daily(self):
        with patch('app.PASSWORD','private-password-123'):
            self.assertEqual(self.upload().status_code,200)
            for changes in ({'daily':False},{'mapping':{'campaign':0,'date':0,'spend':2}},{'mapping':{'campaign':0,'date':1,'spend':90}}):
                self.assertEqual(self.commit(**changes).status_code,400)
    def test_session_isolation_remove_logout(self):
        with patch('app.PASSWORD','private-password-123'):
            self.upload();self.assertEqual(self.commit().status_code,200)
            other=TestClient(app);other.post('/api/login',json={'username':'demo','password':'private-password-123'})
            self.assertIsNone(other.get('/api/import').json()['dataset']);self.assertEqual(other.get('/api/report',params=Q).status_code,400)
            self.assertEqual(self.client.delete('/api/import').status_code,200);self.assertEqual(self.client.get('/api/report',params=Q).status_code,400)
            self.upload();self.commit();sid=self.client.cookies.get('session');self.client.post('/api/logout');self.assertNotIn(sid,file_providers);self.assertNotIn(sid,file_staging)
    def test_expired_session_cleanup(self):
        with patch('app.PASSWORD','private-password-123'):
            self.upload();self.commit();self.upload();sid=self.client.cookies.get('session');sessions[sid]=0;cleanup();self.assertNotIn(sid,file_providers);self.assertNotIn(sid,file_staging)
    def test_failed_replace_preserves_valid_file(self):
        with patch('app.PASSWORD','private-password-123'):
            self.upload();self.commit();self.upload();self.assertEqual(self.commit(currency='USD').status_code,400);self.assertEqual(self.client.get('/api/report',params=Q).json()['kpis']['spend'],200.5)
    def test_bad_file_and_limit(self):
        with patch('app.PASSWORD','private-password-123'):
            self.assertEqual(self.upload(b'no workbook','xlsx').status_code,400)
            self.assertEqual(self.upload(b'x'*(MAX_BYTES+1)).status_code,413)
            self.assertEqual(self.upload(CSV,'xls').status_code,400)
    def test_cross_origin_upload_blocked(self):
        with patch('app.PASSWORD','private-password-123'):
            self.assertEqual(self.client.post('/api/import/upload?kind=csv',content=CSV,headers={'origin':'https://untrusted.invalid'}).status_code,403)
    def test_import_date_outside_data_does_not_fallback(self):
        with patch('app.PASSWORD','private-password-123'):
            self.upload();self.commit();body=self.client.get('/api/report',params=dict(Q,start='2026-02-01',end='2026-02-02')).json();self.assertFalse(body['has_data']);self.assertIsNone(body['kpis']['spend']);self.assertEqual(body['mode'],'file')

class ParserTests(unittest.TestCase):
    def provider(self,raw,mapping=None,decimal='dot'):
        return FileProvider(load_sheet(raw,'csv','CSV'),mapping or PAYLOAD['mapping'],'Test','EUR','purchase',decimal)
    def test_semicolon_decimal_comma_and_slovak_date(self):
        data=b'campaign;date;spend;clicks\nA;01.01.2026;12,50;20\n';p=self.provider(data,{'campaign':0,'date':1,'spend':2,'clicks':3},'comma');self.assertEqual(p.rows[0]['spend'],12.5)
    def test_invalid_nonfinite_missing_metrics_warn(self):
        data=b'campaign,date,spend,clicks\nA,2026-01-01,NaN,20\n';p=self.provider(data,{'campaign':0,'date':1,'spend':2,'clicks':3});self.assertIsNone(p.rows[0]['spend']);self.assertIn(('spend','invalid'),p.rows[0]['_validation_issues'])
    def test_duplicate_daily_rows_rejected(self):
        with self.assertRaisesRegex(ImportErrorDetail,'duplicate'):self.provider(CSV+CSV.splitlines()[1]+b'\n')
    def test_aggregate_data_rejected(self):
        data=b'campaign,start,end,spend\nA,2026-01-01,2026-01-31,120\n';m={'campaign':0,'date':1,'date_end':2,'spend':3}
        with self.assertRaisesRegex(ImportErrorDetail,'aggregated'):self.provider(data,m)
        with self.assertRaisesRegex(ImportErrorDetail,'date_end'):self.provider(data,{'campaign':0,'date':1,'spend':3})
    def test_mixed_currency_accounts_rejected(self):
        with self.assertRaisesRegex(ImportErrorDetail,'currency'):self.provider(CSV.replace(b'PAUSED,Test,EUR',b'PAUSED,Test,USD'))
        with self.assertRaisesRegex(ImportErrorDetail,'account'):self.provider(CSV.replace(b'PAUSED,Test,EUR',b'PAUSED,Other,EUR'))
    def test_formulas_not_evaluated(self):
        raw=workbook([['campaign','date','spend'],['A',dt.date(2026,1,1),'=10+2']]);self.assertEqual(get_sheet_names(raw,'xlsx'),['Sheet'])
        with self.assertRaisesRegex(ImportErrorDetail,'formulas'):load_sheet(raw,'xlsx','Sheet')
    def test_bad_header_and_bounds(self):
        for data in (b'campaign,date,date\nA,2026-01-01,1\n',b'campaign,,spend\nA,2026-01-01,1\n'):
            with self.assertRaises(ImportErrorDetail):load_sheet(data,'csv','CSV')
        data=b'campaign,date,spend\n'+b'A,2026-01-01,1\n'*5001
        with self.assertRaisesRegex(ImportErrorDetail,'5,000'):load_sheet(data,'csv','CSV')
