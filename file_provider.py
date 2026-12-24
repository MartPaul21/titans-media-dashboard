"""Bounded, session-only daily file import. No workbook formulas are evaluated."""
import csv
import datetime as dt
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from openpyxl import load_workbook
from validation import number, warning_summary

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLS = 80
MAX_EXPANDED = 32 * 1024 * 1024
FIELDS = ('campaign','date','spend','impressions','clicks','conversions','status','account','currency','date_end','campaign_id')
ALIASES = {
    'campaign':('campaign','campaignname','kampan','nazovkampane'), 'date':('date','datestart','day','datum','start','reportingstarts'),
    'spend':('spend','cost','costs','amountspent','vydavky','naklady'), 'impressions':('impressions','zobrazenia'),
    'clicks':('clicks','clickcount','kliknutia'), 'conversions':('conversions','purchases','purchase','konverzie','nakupy'),
    'status':('status','campaignstatus','effectivestatus'), 'account':('account','accountname','accountid','adaccount','adaccountname','adaccountid'),
    'currency':('currency','accountcurrency','mena'), 'date_end':('dateend','datestop','end','reportingends'), 'campaign_id':('campaignid','idkampane')}

class ImportErrorDetail(ValueError):
    pass

def fail(message):
    raise ImportErrorDetail(message)

def key(s):
    import unicodedata
    return re.sub(r'[^a-z0-9]','',unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower())

def safe_text(v):
    if v is None:return ''
    if isinstance(v,(dt.datetime,dt.date)):return v.date().isoformat() if isinstance(v,dt.datetime) else v.isoformat()
    return str(v)[:512]

@dataclass
class Sheet:
    headers: list
    rows: list
    name: str
    def preview(self):
        guess={}
        for field in FIELDS:
            matches=[i for i,h in enumerate(self.headers) if key(h) in ALIASES[field]]
            if len(matches)==1:guess[field]=matches[0]
        return {'sheet':self.name,'headers':self.headers,'preview':[[safe_text(v) for v in r] for r in self.rows[:5]],'rows':len(self.rows),'mapping':guess}

def to_sheet(rows,name):
    rows=iter(rows)
    try: head=list(next(rows))
    except StopIteration: fail('The selected sheet is empty.')
    while head and head[-1] in (None,''):head.pop()
    if not head or len(head)>MAX_COLS or any(not isinstance(h,str) or not h.strip() or len(h)>200 for h in head):fail('First row must contain 1–80 non-empty text column headers.')
    head=[h.strip() for h in head]
    if len(set(h.casefold() for h in head))!=len(head):fail('Duplicate column names. Rename the columns before import.')
    result=[]
    for i,r in enumerate(rows,2):
        if i>MAX_ROWS+1:fail('Maximum 5,000 data rows per sheet.')
        r=list(r)
        if any(v not in (None,'') for v in r[len(head):]):fail(f'Row {i} contains data outside the header columns.')
        r=(r+[None]*len(head))[:len(head)]
        if all(v in (None,'') for v in r):continue
        if any(isinstance(v,str) and len(v)>512 for v in r):fail(f'Row {i} contains a cell longer than 512 characters.')
        result.append(r)
    if not result:fail('No data rows found.')
    return Sheet(head,result,name)

def workbook(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members=z.infolist()
            if len(members)>500 or sum(x.file_size for x in members)>MAX_EXPANDED:fail('Expanded workbook is too large.')
            for x in members:
                if x.filename.lower().endswith(('.xml','.rels')):
                    # No DTD/entity declarations; standard OOXML is UTF-8/16. Reject NUL-encoded XML.
                    b=z.read(x)
                    if b'\x00' in b or b'<!DOCTYPE' in b.upper() or b'<!ENTITY' in b.upper():fail('Unsupported or unsafe workbook XML.')
        return load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    except ImportErrorDetail:raise
    except Exception:fail('Invalid or unsupported .xlsx workbook.')

def get_sheet_names(raw,kind):
    if kind=='csv':return ['CSV']
    w=workbook(raw)
    try:
        names=w.sheetnames
        if not names or len(names)>20:fail('Workbook must have between 1 and 20 sheets.')
        return names
    finally:w.close()

def load_sheet(raw,kind,name):
    if kind=='csv':
        try:text=raw.decode('utf-8-sig')
        except UnicodeDecodeError:fail('CSV must use UTF-8 encoding.')
        try:
            dialect=csv.Sniffer().sniff(text[:16384],delimiters=',;\t')
            return to_sheet(csv.reader(io.StringIO(text,newline=''),dialect,strict=True),'CSV')
        except csv.Error:fail('Invalid CSV structure. Use comma, semicolon or tab delimiters.')
    w=workbook(raw)
    try:
        if name not in w.sheetnames:fail('Selected sheet not found.')
        ws=w[name]
        if ws.max_row and ws.max_row>MAX_ROWS+1 or ws.max_column and ws.max_column>MAX_COLS:fail('Worksheet exceeds 5,000 rows or 80 columns.')
        # Do not trust declared worksheet dimensions; stream actual cells within limits.
        ws.reset_dimensions()
        def values():
            for row in ws.iter_rows():
                if len(row)>MAX_COLS:fail('Worksheet exceeds 80 columns.')
                if any(c.data_type in ('f','e') for c in row):fail('Workbook contains formulas or error cells. Save a values-only copy before import.')
                yield [c.value for c in row]
        return to_sheet(values(),name)
    except ImportErrorDetail:raise
    except Exception:fail('Could not read the selected worksheet.')
    finally:w.close()

def date_value(v):
    if isinstance(v,dt.datetime):return v.date()
    if isinstance(v,dt.date):return v
    if isinstance(v,str):
        for fmt in ('%Y-%m-%d','%d.%m.%Y'):
            try:return dt.datetime.strptime(v.strip(),fmt).date()
            except ValueError:pass
    return None

class FileProvider:
    mode='file'
    def __init__(self,sheet,mapping,name,currency,conversion,decimal):
        if not {'campaign','date'}<=set(mapping):fail('Map the campaign and daily date columns.')
        if not any(k in mapping for k in ('spend','impressions','clicks','conversions')):fail('Map at least one numeric metric.')
        if any(k not in FIELDS or type(i)!=int or not 0<=i<len(sheet.headers) for k,i in mapping.items()) or len(set(mapping.values()))!=len(mapping):fail('Invalid or duplicate column mapping.')
        # Common account/currency/end columns must be mapped, preventing accidental mixed or aggregated imports.
        for field in ('account','currency','date_end','campaign_id'):
            possible=[i for i,h in enumerate(sheet.headers) if key(h) in ALIASES[field]]
            if possible and mapping.get(field) not in possible:fail(f'Map the detected {field} column before importing.')
        self.name=name;self.currency=currency;self.conversion=conversion;self.rows=[];self.campaigns=[]
        known={};seen=set();accounts=set()
        account_cols=[i for i,h in enumerate(sheet.headers) if key(h) in ALIASES["account"]]
        currency_cols=[i for i,h in enumerate(sheet.headers) if key(h) in ALIASES["currency"]]
        observed_accounts={i:set() for i in account_cols}
        for index,r in enumerate(sheet.rows,2):
            def value(k):return r[mapping[k]] if k in mapping else None
            label=safe_text(value('campaign')).strip();day=date_value(value('date'))
            if not label or not day or day>dt.date.today():fail(f'Data row {index}: missing campaign or invalid/future daily date.')
            if 'date_end' in mapping and date_value(value('date_end'))!=day:fail(f'Data row {index}: aggregated date range is not supported. Export daily campaign data.')
            if 'account' in mapping:
                a=safe_text(value('account')).strip()
                if not a:fail(f'Data row {index}: empty account.')
                accounts.add(a)
                if len(accounts)>1:fail('More than one account detected. Import one account per file.')
            for col in account_cols:
                v=safe_text(r[col]).strip()
                if not v:fail(f'Data row {index}: empty account identifier.')
                observed_accounts[col].add(v)
                if len(observed_accounts[col])>1:fail('More than one account detected. Import one account per file.')
            for col in currency_cols:
                if safe_text(r[col]).strip().upper()!=currency:fail(f'Data row {index}: currency differs from the selected currency.')
            if 'currency' in mapping and safe_text(value('currency')).strip().upper()!=currency:fail(f'Data row {index}: currency differs from the selected currency.')
            identity=safe_text(value('campaign_id')).strip() if 'campaign_id' in mapping else label
            if not identity:fail(f'Data row {index}: missing campaign ID.')
            cid='file-'+hashlib.sha256(identity.encode()).hexdigest()[:24];d=day.isoformat()
            if (cid,d) in seen:fail(f'Data row {index}: duplicate campaign/day. Aggregate or deduplicate before importing.')
            seen.add((cid,d));status=safe_text(value('status')).strip().upper() or 'UNKNOWN'
            if cid not in known:known[cid]=dict(id=cid,name=label,status=status)
            elif known[cid]['name']!=label:fail(f'Data row {index}: conflicting campaign names for the same ID.')
            elif known[cid]['status']!=status:known[cid]['status']='UNKNOWN'
            row=dict(campaign_id=cid,date=d,_validation_issues=[])
            for field in ('spend','impressions','clicks','conversions'):
                v=value(field);raw=v
                if isinstance(v,str):
                    v=v.strip()
                    if decimal=='comma' and ',' in v:
                        if '.' in v or v.count(',')>1:v=None
                        else:v=v.replace(',','.')
                    elif decimal=='comma' and '.' in v:v=None
                row[field]=number(v)
                if row[field] is None:row['_validation_issues'].append((field,'missing' if raw in (None,'') else 'invalid'))
            self.rows.append(row)
        self.campaigns=list(known.values())
        if not any(r[k] is not None for r in self.rows for k in ('spend','impressions','clicks','conversions')):fail('No usable numeric metrics found. Check mapping and decimal format.')
        self.start=min(r['date'] for r in self.rows);self.end=max(r['date'] for r in self.rows)
    def info(self):return {'name':self.name,'currency':self.currency,'conversion':self.conversion,'rows':len(self.rows),'start':self.start,'end':self.end,'warnings':warning_summary(self.rows)}
    def businesses(self):return [{'id':'file-business','name':'Imported file'}]
    def accounts(self,business):return [{'id':'file-account','name':self.name,'currency':self.currency}] if business=='file-business' else []
    def report(self,account,start,end):return self.campaigns,[r for r in self.rows if str(start)<=r['date']<=str(end)]
