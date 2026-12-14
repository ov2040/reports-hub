import os
WORK=os.environ.get('MARSAD_WORK','marsad/work')
import json,sys,re
sys.path.insert(0,'pipeline'); from extract_excel import parse_header
nov=json.load(open(WORK+'/nov.json')); chk=json.load(open(WORK+'/checks.json')); yb=json.load(open(WORK+'/yb_all.json'))
cols=['table','section_ar','section_en','item_ar','item_en','header','value','unit','cell','kind','year','month','quarter','sex','nationality','cumulative','verify']
tables={};rows=[]
def add_t(tid,ar,en,src):
    if tid not in tables: tables[tid]={'id':tid,'ar':ar,'en':en,'source':src,'n':0}
    tables[tid]['n']+=1
def clean_t(x):
    x=re.sub(r'تابع\s*\d+\s*-\s*\d+\s*\.?dtnoC','تابع — جدول متصل',x)
    return re.sub(r'\s*\.?dtnoC\s*','',x).strip()
def rnd(v): return round(v,4) if abs(v)<1000 else round(v,2)
for x in nov['records']:
    add_t(x['table'],x['table_ar'],x['table_en'],'bulletin')
    rows.append([x['table'],x['section_ar'],x['section_en'],x['item_ar'],x['item_en'],x['header'],rnd(x['value']),x['unit'],x['cell'],x['kind'],x.get('year'),x.get('month'),x.get('quarter'),x.get('sex'),x.get('nationality'),1 if x.get('cumulative') else 0,'excel'])
ybs={'pages':len(yb),'image':0,'notable':0,'tables':0,'validated':0,'partial':0,'failed':0,'unchecked':0,'values':0,'checks':0,'passed':0}
for p in yb:
    if p['status']=='image': ybs['image']+=1; continue
    if p['status']!='tables': ybs['notable']+=1; continue
    for t in p['tables']:
        ybs['tables']+=1; ybs[t['status']]+=1; ybs['checks']+=t['checks']; ybs['passed']+=t['passed']
        tid='YB '+(t['number'] or f"p{t['page']}")
        for r in t['rows']:
            yl=(' '+r['year']) if r.get('year') else ''
            for j,v in enumerate(r['v']):
                if v is None: continue
                h=t['headers'][j] if j<len(t['headers']) else ''
                ph=parse_header(h)
                if r.get('year') and not ph.get('year'): ph['year']=int(r['year'])
                if not ph.get('year') and t.get('year') and ph.get('kind','value')=='value': ph['year']=t['year']
                u=re.search(r"No\.|Mn\.? ?R\.?O|R\.O ?\(000\)|\(000\)|%|Tons?|MWH|GWH",h,re.I)
                add_t(tid,clean_t(t['title_ar'])[:140],clean_t(t['title_en'])[:140],'yearbook')
                rows.append([tid,'','',(r['ar']+yl).strip(),(r['en']+yl).strip(),h,rnd(v),u.group(0) if u else '',f"page {t['page']}",ph.get('kind','value'),ph.get('year'),ph.get('month'),ph.get('quarter'),ph.get('sex'),ph.get('nationality'),1 if ph.get('cumulative') else 0,t['status']])
                ybs['values']+=1
revs=[r for r in chk['revisions']['items'] if (r['month'] or r['quarter']) and r['table']!='23']
revs=[{k:r[k] for k in ['table','table_ar','item_ar','item_en','year','month','quarter','oct_issue','nov_issue','cell_nov']} for r in revs]
notes=json.load(open('marsad/notes/yb_notes.json'))
for p_ in yb:
    for t in p_.get('tables',[]):
        tid='YB '+(t['number'] or f"p{t['page']}")
        if str(t['page']) in notes and tid in tables: tables[tid]['note']=notes[str(t['page'])]
        if tid in tables:
            tables[tid].setdefault('pages',[]).append(t['page']); tables[tid]['status']=t['status']
import datetime
src=json.load(open(WORK+'/sources.json'))
MON_AR={'january':'يناير','february':'فبراير','march':'مارس','april':'أبريل','may':'مايو','june':'يونيو','july':'يوليو','august':'أغسطس','september':'سبتمبر','october':'أكتوبر','november':'نوفمبر','december':'ديسمبر'}
def bname(t):
    m=re.search(r'([A-Za-z]+)\s+(\d{4})',t.split(':')[-1])
    return ('النشرة الإحصائية الشهرية – '+MON_AR.get(m.group(1).lower(),m.group(1))+' '+m.group(2)) if m else t
def yname(t):
    y=re.search(r'(\d{4})',t); i=re.search(r'issue\s*(\d+)',t,re.I)
    return 'الكتاب الإحصائي السنوي '+(y.group(1) if y else '')+(' – العدد '+i.group(1) if i else '')
u=src.get('urls',{})
links={'bulletin':{'name':bname(src['bulletin_new']),'prev_name':bname(src['bulletin_prev']),'xls':u.get('bulletin_xls',''),'pdf':u.get('bulletin_pdf','')},
       'yearbook':{'name':yname(src['yearbook']),'pdf':u.get('yearbook_pdf','')}}
meta={'cols':cols,'tables':list(tables.values()),'revisions':revs,'stats':{'records':len(rows),'tables':len(tables)},'yb':ybs,'links':links,'built':datetime.date.today().isoformat()}
def tidy(x):
    if not isinstance(x,str): return x
    x=re.sub(r'^\s*\u0640+\s*','- ',x); x=x.replace('\u0640','')
    return re.sub(r'\s+',' ',x).strip()
for r in rows:
    for k in (1,2,3,4): r[k]=tidy(r[k])
for t in tables.values():
    t['ar']=re.sub(r'^\s*[\d\-–:ابجد\s.]{1,8}[-:–]\s*','',tidy(t['ar'])) if t['source']=='bulletin' else tidy(t['ar'])
    t['en']=re.sub(r'^\s*[\dA-Za-z]{0,3}\s*[-:–]\s*[A-Z]?\s*[:\-]?\s*','',tidy(t['en'])) if t['source']=='bulletin' else tidy(t['en'])
json.dump({'meta':meta,'rows':rows},open('site/marsad/data.json','w'),ensure_ascii=False,separators=(',',':'))
print(len(rows),len(tables),len(revs))
