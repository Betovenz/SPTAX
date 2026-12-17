"""Shopee document batch tool. Local files only; no server or external requests."""
from pathlib import Path
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import json, re, os, subprocess, tempfile, threading, queue, sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import pdfplumber
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from PIL import Image

ROOT=Path(__file__).resolve().parent
PACKAGED_RUNTIME=ROOT/'runtime'
RUNTIME=PACKAGED_RUNTIME if PACKAGED_RUNTIME.exists() else Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies'
MONTHS=['มกราคม','กุมภาพันธ์','มีนาคม','เมษายน','พฤษภาคม','มิถุนายน','กรกฎาคม','สิงหาคม','กันยายน','ตุลาคม','พฤศจิกายน','ธันวาคม']
MONEY=r'-?\d[\d,]*\.\d{2}'
def money(value): return Decimal(str(value).replace(',','')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
def text_pdf(path):
    with pdfplumber.open(path) as pdf: text='\n'.join(p.extract_text() or '' for p in pdf.pages)
    if not text.strip(): raise ValueError('PDF นี้ไม่มีข้อความที่อ่านได้ กรุณาใช้ PDF ต้นฉบับจาก Shopee')
    return text
def read_date(text):
    match=re.search(r'(?:Date:|วันที่\s*/\s*Date)\s*(\d{1,2})/(\d{1,2})/(\d{4})',text,re.I)
    if not match: raise ValueError('ไม่พบวันที่เอกสารใน PDF')
    day,month,year=map(int,match.groups())
    if year>=2400: year-=543
    return datetime(year,month,day).date().isoformat()
def last_amount(text,label,required=True):
    for line in text.splitlines():
        if re.search(label,line,re.I):
            values=re.findall(MONEY,line)
            if values:return money(values[-1])
    if required:raise ValueError('ไม่พบยอดเงิน: '+label)
    return Decimal('0.00')
def thai_number(n):
    n=int(n)
    if n==0:return 'ศูนย์'
    if n>=1000000:
        return thai_number(n//1000000)+'ล้าน'+(thai_number(n%1000000) if n%1000000 else '')
    digits=['','หนึ่ง','สอง','สาม','สี่','ห้า','หก','เจ็ด','แปด','เก้า']; units=['','สิบ','ร้อย','พัน','หมื่น','แสน']; out=''
    for pos in range(5,-1,-1):
        d=n//(10**pos)%10
        if not d:continue
        if pos==1:out+=('ยี่' if d==2 else '' if d==1 else digits[d])+'สิบ'
        elif pos==0:out+=('เอ็ด' if d==1 and n>10 else digits[d])
        else:out+=digits[d]+units[pos]
    return out
def baht(n):
    n=money(n);whole=int(n);satang=int((n-whole)*100)
    return (thai_number(whole)+'บาท' if whole else '')+(thai_number(satang)+'สตางค์' if satang else 'ถ้วน') if n else 'ศูนย์บาทถ้วน'

def clean_pdf_value(value):
    value=(value or '').replace('\uf70e','์').replace('\uf70a','่').replace('\uf70b','้').replace('ํา','ำ')
    return re.sub(r'\s+', ' ', value).strip()

def normalize_thai_address(value,village_style='long'):
    """Format Thai addresses without sharing the receipt and WHT display styles."""
    value=clean_pdf_value(value)
    if not value:return ''
    village_word=r'หม(?:ู่|ู่)ที่'
    def format_village(match):
        number=match.group(1)
        return f'ม.{number}' if village_style=='short' else f'หมู่ที่ {number}'
    value=re.sub(r'(?:'+village_word+r'|ม\.)\s*(\d+)',format_village,value)
    value=re.sub(r'^ต\.\s*','ตำบล',value)
    value=re.sub(r'^อ\.\s*','อำเภอ',value)
    value=re.sub(r'^จ\.\s*','จังหวัด',value)
    parts=[part.strip() for part in re.split(r'\s*,\s*',value) if part.strip()]
    if len(parts)<2:return value
    buckets={'base':[],'village':[],'subdistrict':[],'district':[],'province':[],'postal':[]}
    for part in parts:
        if re.fullmatch(r'\d{5}',part):buckets['postal'].append(part)
        elif re.match(r'^(?:หมู่ที่|ม\.)\s*\d+',part):buckets['village'].append(part)
        elif re.match(r'^(?:ต\.|ตำบล|แขวง)',part):buckets['subdistrict'].append(re.sub(r'^ต\.\s*','ตำบล',part))
        elif re.match(r'^(?:อ\.|อำเภอ|เขต)',part):buckets['district'].append(re.sub(r'^อ\.\s*','อำเภอ',part))
        elif re.match(r'^(?:จ\.|จังหวัด)',part):buckets['province'].append(re.sub(r'^จ\.\s*','จังหวัด',part))
        else:buckets['base'].append(part)
    ordered=[]
    for key in ('base','village','subdistrict','district','province','postal'):ordered.extend(buckets[key])
    return clean_pdf_value(' '.join(ordered))

def certificate_identity_lines(candidates):
    """Keep an explicitly printed head-office/branch label, including a separate branch line."""
    if not candidates:return '','',''
    name=clean_pdf_value(candidates[0]);address='';branch=''
    inline=re.search(r'\(([^)]*(?:สำนักงานใหญ่|สาขา)[^)]*)\)',name,re.I)
    if inline:branch=clean_pdf_value(inline.group(1))
    for line in candidates[1:]:
        line=clean_pdf_value(line)
        is_branch=bool(re.match(r'^\(?\s*(?:สำนักงานใหญ่|สาขา(?:ที่)?\b|Branch\b)',line,re.I))
        if is_branch and not branch:
            branch=line.strip().strip('()').strip();continue
        if not address:address=line
    if branch and not re.search(r'(?:สำนักงานใหญ่|สาขา)',name,re.I):name=f'{name} ({branch})'
    return name,normalize_thai_address(address,'long'),branch

def company_from_invoice(text):
    name_match=re.search(r'(?:Company Full Name|Beneficiary Full Name)\s*:\s*(.+)',text,re.I)
    address_match=re.search(r'(?:Company Address|Beneficiary Address)\s*:\s*(.+)',text,re.I)
    tax_match=re.search(r'Tax ID\s*:\s*(\d{13})\s*(.*)',text,re.I)
    if not (name_match and address_match and tax_match):return {}
    branch_text=clean_pdf_value(tax_match.group(2))
    branch='สำนักงานใหญ่' if re.search(r'Head\s*Office',branch_text,re.I) else ('' if branch_text in {'-','000000'} else branch_text)
    return {'company_name':clean_pdf_value(name_match.group(1)),'company_address':normalize_thai_address(address_match.group(1),'short'),'company_branch':branch,'company_tax_id':tax_match.group(1)}

def company_from_tax_invoice(text):
    name_match=re.search(r'ชื่อลูกค้า\s*/\s*Customer name\s+(.+?)(?=\s+เลขที่\s*/\s*No\.)',text,re.I)
    address_match=re.search(r'ที่อยู่\s*/\s*Address\s+(.+)',text,re.I)
    branch_match=re.search(r'สาขา\s*/\s*Branch\s+(.+?)(?=\s+วันที่\s*/\s*Date)',text,re.I)
    tax_match=re.search(r'เลขประจำตัวผู้เสียภาษี\s*/\s*Tax ID\s+(\d{13})',text,re.I)
    if not (name_match and address_match and branch_match and tax_match):raise ValueError('อ่านชื่อ ที่อยู่ สาขา หรือเลขผู้เสียภาษีจาก PDF ไม่ครบ')
    address=clean_pdf_value(address_match.group(1));address=re.sub(r'\s+\d{4}-\d+\s*$','',address);address=normalize_thai_address(address,'long')
    branch=clean_pdf_value(branch_match.group(1))
    return {'company_name':clean_pdf_value(name_match.group(1)),'company_address':address,'company_branch':'' if branch=='-' else branch,'company_tax_id':tax_match.group(1)}

def parse_receipt(path):
    text=text_pdf(path)
    if '0105558019581' not in text:raise ValueError('ไม่พบข้อมูลบริษัท Shopee ใน PDF')
    items=[];item_pattern=re.compile(r'^(Shopee Affiliate Influencer Program\s*-\s*.+?)\s+(\d+)\s+('+MONEY+r')\s+('+MONEY+r')\s*$',re.I)
    for line in text.splitlines():
        match=item_pattern.match(line.strip())
        if match:items.append({'description':clean_pdf_value(match.group(1)),'quantity':int(match.group(2)),'unit_price':float(money(match.group(3))),'amount':float(money(match.group(4)))})
    if not items:raise ValueError('ไม่พบรายการรายได้ในใบแจ้งหนี้ Shopee')
    shopee=next((money(item['amount']) for item in items if re.search(r'-\s*Shopee Commission$',item['description'],re.I)),Decimal('0.00'))
    brand=next((money(item['amount']) for item in items if re.search(r'-\s*Brand Commission$',item['description'],re.I)),Decimal('0.00'))
    base=last_amount(text,r'^Gross Amount After Discount\b')
    vat=last_amount(text,r'^VAT\s',required=False);wht=abs(last_amount(text,r'^WHT\s',required=False))
    net=last_amount(text,r'^Net Amount\s')
    discount=sum((money(item['amount']) for item in items),Decimal('0.00'))-base
    if discount<0 or abs(base+vat-wht-net)>Decimal('.01'):raise ValueError('ยอดรวมในใบแจ้งหนี้ไม่สัมพันธ์กัน กรุณาตรวจ PDF')
    inv_match=re.search(r'Invoice\s*No\s*:\s*([A-Za-z0-9_-]+)',text,re.I)
    ref=inv_match.group(1).strip() if inv_match else ''
    return {'date':read_date(text),'ref':ref,'invoice_no':ref,'items':items,'shopee':float(shopee),'brand':float(brand),'discount':float(discount),'vat':float(vat),'wht':float(wht),'net':float(net),'words':baht(net),**company_from_invoice(text)}
def parse_wht(path):
    text=text_pdf(path)
    if '0105558019581' not in text:raise ValueError('ไม่พบข้อมูลบริษัท Shopee ใน PDF')
    if 'Affiliate Service Fee' not in text:raise ValueError('กรุณาเลือกใบกำกับภาษีค่าบริการ Affiliate Service Fee ของ Shopee')
    base=last_amount(text,r'Affiliate Service Fee');tax=(base*Decimal('.03')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    inv_match=re.search(r'เลขที่\s*/\s*No\.\s*([A-Za-z0-9_-]+)',text,re.I)
    wht_ref=inv_match.group(1).strip() if inv_match else ''
    merchant_match=re.search(r'(?:Top\s+)?([A-Za-z0-9_.-]+)\s*/\s*Merchant\s*name',text,re.I)
    if not merchant_match:merchant_match=re.search(r'Merchant\s*name\s*[:\n\s]+([A-Za-z0-9_.-]+)',text,re.I)
    merchant_name=merchant_match.group(1).strip() if merchant_match else ''
    mid_match=re.search(r'Top\s+(\d+)\s*(?:Merchant\s*ID|/\s*MID)',text,re.I)
    merchant_id=mid_match.group(1).strip() if mid_match else ''
    return {'date':read_date(text),'ref':wht_ref,'merchant_name':merchant_name,'merchant_id':merchant_id,'base':float(base),'tax':float(tax),'words':baht(tax),**company_from_tax_invoice(text)}

def parse_wht_certificate(path):
    text=text_pdf(path);lines=[clean_pdf_value(line) for line in text.splitlines() if clean_pdf_value(line)]
    number_match=re.search(r'\bNSA\d{2}/\d+\b',text,re.I);id_matches=[]
    for match in re.finditer(r'(?<!\d)(?:\d[ \t]*){13}(?!\d)',text):
        value=re.sub(r'\D','',match.group(0))
        if value not in id_matches:id_matches.append(value)
    user_ids=[value for value in id_matches if value!='0105558019581'];user_id=user_ids[-1] if user_ids else ''
    amount_match=re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})\s+('+MONEY+r')\s+('+MONEY+r')',text)
    if not amount_match:raise ValueError('ไม่พบวันที่ ฐานเงิน หรือภาษีในหนังสือรับรองการหักภาษี')
    day,month,year=map(int,amount_match.group(1,2,3));year=year-543 if year>=2400 else year
    date=datetime(year,month,day).date().isoformat();base=money(amount_match.group(4));tax=money(amount_match.group(5))
    if not number_match:raise ValueError('ไม่พบเลขที่หนังสือรับรองการหักภาษี (NSA)')
    if not user_id:raise ValueError('ไม่พบเลขประจำตัว 13 หลักของผู้ใช้ในหนังสือรับรอง')
    id_line=next((i for i,line in enumerate(lines) if user_id in re.sub(r'\D','',line)),None);name='';address='';branch=''
    if id_line is not None:
        candidates=[]
        for line in lines[id_line+1:]:
            if re.fullmatch(r'X',line,re.I) or re.search(r'\d{1,2}/\d{1,2}/\d{4}\s+'+MONEY,line):break
            if re.fullmatch(r'[\d\s]+',line):continue
            candidates.append(line)
        name,address,branch=certificate_identity_lines(candidates)
    if not name:raise ValueError('ไม่พบชื่อผู้ถูกหักภาษีในหนังสือรับรอง')
    entity_type='person' if re.match(r'^(นาย|นาง|นางสาว|เด็กชาย|เด็กหญิง)',name) else 'company'
    return {'ref':number_match.group(0).upper(),'certificate_number':number_match.group(0).upper(),'date':date,'base':float(base),'tax':float(tax),'company_name':name,'company_address':address,'company_branch':branch,'company_tax_id':user_id,'entity_type':entity_type,'personal_id':user_id if entity_type=='person' else '','taxpayer_id':user_id if entity_type=='company' else '','shopee_tax_id':'0105558019581','user_identity_id':user_id}

def _identity(value):return re.sub(r'[\s,\.()\-]+','',clean_pdf_value(value).casefold())

def verify_and_enrich(receipt,wht,certificate):
    errors=[];sources=[data for data in (receipt,wht) if data]
    for data in sources:
        source_id=re.sub(r'\D','',str(data.get('company_tax_id','')))
        if source_id and certificate['company_tax_id'] and source_id!=certificate['company_tax_id']:errors.append(f"เลขประจำตัวไม่ตรงกัน ({source_id} / {certificate['company_tax_id']})")
        source_name=data.get('company_name','')
        if source_name and certificate.get('company_name') and _identity(source_name)!=_identity(certificate['company_name']):errors.append(f"ชื่อไม่ตรงกัน ({source_name} / {certificate['company_name']})")
        if data.get('date') and data['date']!=certificate['date']:errors.append(f"วันที่ไม่ตรงกัน ({data['date']} / {certificate['date']})")
    if receipt:
        expected_base=sum((money(item.get('amount',0)) for item in receipt.get('items',[])),Decimal('0.00'))-money(receipt.get('discount',0))
        if abs(expected_base-money(certificate['base']))>Decimal('.01'):errors.append(f"ฐานเงินไม่ตรงกัน ({expected_base:,.2f} / {certificate['base']:,.2f})")
        if abs(money(receipt.get('wht',0))-money(certificate['tax']))>Decimal('.01'):errors.append(f"ภาษีหัก ณ ที่จ่ายไม่ตรงกัน ({receipt.get('wht',0):,.2f} / {certificate['tax']:,.2f})")
    if errors:raise ValueError('หนังสือรับรองการหักภาษีไม่ตรงกับ PDF หลัก: '+'; '.join(dict.fromkeys(errors)))
    for data in ([wht] if wht else []):
        for key in ('company_name','company_address','company_tax_id'):
            if certificate.get(key):data[key]=certificate[key]
        data['verified_by_certificate']=certificate['certificate_number'];data['entity_type']=certificate['entity_type'];data['personal_id']=certificate['personal_id'];data['taxpayer_id']=certificate['taxpayer_id']
    return certificate
def safe_name(name):
    if not name.strip() or re.search(r'[<>:"/\\|?*\x00-\x1f]',name) or name.endswith(('.', ' ')):raise ValueError('เลขที่เอกสารว่างหรือมีอักขระที่ใช้เป็นชื่อไฟล์ไม่ได้')
    return name.strip()
def unique_path(directory,name):
    p=Path(directory)/name;i=2
    while p.exists():p=Path(directory)/(Path(name).stem+f'_{i}'+Path(name).suffix);i+=1
    return p
def setup_node():
    node=RUNTIME/'node/bin/node.exe';modules=RUNTIME/'node/node_modules'
    if not node.exists() or not modules.exists():raise RuntimeError('ไม่พบ runtime ของ Codex ดูวิธีติดตั้งใน README.txt')
    junction=ROOT/'node_modules'
    if not junction.exists():
        result=subprocess.run(['cmd','/c','mklink','/J',str(junction),str(modules)],capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:raise RuntimeError('สร้างทางเชื่อม runtime ไม่สำเร็จ ให้แตก ZIP ไปยังโฟลเดอร์ที่เขียนได้')
    return node
def image_pdf(image_path,out):
    with Image.open(image_path) as im:iw,ih=im.size
    W,H=A4;scale=min((W-50)/iw,(H-50)/ih);w,h=iw*scale,ih*scale
    c=canvas.Canvas(str(out),pagesize=A4);c.setTitle(out.stem);c.drawImage(str(image_path),(W-w)/2,H-25-h,w,h);c.save()
def discover_documents(directory,progress=None):
    directory=Path(directory).resolve()
    if not directory.is_dir():raise ValueError('ไม่พบโฟลเดอร์ที่เลือก')
    groups={};rejected=[];issues=[];found=0;valid=0
    for parent,dirs,files in os.walk(directory,followlinks=False):
        dirs[:]=sorted(d for d in dirs if not Path(parent,d).is_symlink())
        for name in sorted(files):
            if not name.lower().endswith('.pdf'):continue
            path=Path(parent)/name
            found+=1
            if progress:progress(found,valid,len(rejected),str(path))
            try:
                text=text_pdf(path)
                if 'Shopee Affiliate Influencer Program' in text:kind='receipt';data=parse_receipt(path)
                elif 'Affiliate Service Fee' in text:kind='wht';data=parse_wht(path)
                elif re.search(r'\bNSA\d{2}/\d+\b',text,re.I):kind='wht_certificate';data=parse_wht_certificate(path)
                else:raise ValueError('รูปแบบ PDF ไม่ตรงกับต้นฉบับ Shopee ที่รองรับ')
                groups.setdefault(path.parent,{'receipt':[],'wht':[],'wht_certificate':[]})[kind].append((str(path),data))
                valid+=1
            except Exception as error:rejected.append(f'{path}\n  ไม่ตรงเงื่อนไข: {error}')
            if progress:progress(found,valid,len(rejected),str(path))
    pairs=[]
    for folder,docs in sorted(groups.items(),key=lambda item:str(item[0]).casefold()):
        if len(docs['receipt'])==len(docs['wht'])==1 and len(docs['wht_certificate'])<=1:
            receipt_data=docs['receipt'][0][1];wht_data=docs['wht'][0][1]
            if receipt_data.get('company_tax_id') and receipt_data['company_tax_id']!=wht_data['company_tax_id']:
                issues.append(f'{folder}\n  ไม่สร้างการ์ด: เลขผู้เสียภาษีของ PDF สองใบไม่ตรงกัน')
            else:
                try:
                    certificate=docs['wht_certificate'][0] if docs['wht_certificate'] else None
                    if certificate:verify_and_enrich(receipt_data,wht_data,certificate[1])
                    pairs.append({'folder':str(folder),'receipt':docs['receipt'][0],'wht':docs['wht'][0],'wht_certificate':certificate})
                except Exception as error:issues.append(f'{folder}\n  ไม่สร้างการ์ด: หนังสือรับรองไม่ตรงกับ PDF หลัก: {error}')
        else:issues.append(f'{folder}\n  ไม่สร้างการ์ด: พบใบแจ้งหนี้ {len(docs["receipt"])} ไฟล์ ใบกำกับค่าบริการ {len(docs["wht"])} ไฟล์ และหนังสือรับรอง {len(docs["wht_certificate"])} ไฟล์ (ใบแจ้งหนี้และใบกำกับต้องอย่างละ 1 ไฟล์ หนังสือรับรองมีได้ไม่เกิน 1 ไฟล์)')
    return pairs,rejected,issues
def render_original(path,out):
    images=[]
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:images.append(page.to_image(resolution=150).original.convert('RGB'))
    if not images:raise ValueError('PDF ไม่มีหน้าเอกสาร')
    width=max(im.width for im in images);height=sum(im.height for im in images)+20*(len(images)-1)
    combined=Image.new('RGB',(width,height),'white');y=0
    for im in images:combined.paste(im,((width-im.width)//2,y));y+=im.height+20
    combined.save(out)
def generate(job,signer,fmt,preview_dir=None,progress=None,settings=None):
    receipt_path=str(job.get('receipt_path','')).strip();wht_path=str(job.get('wht_path','')).strip();certificate_path=str(job.get('wht_certificate_path','')).strip()
    if not receipt_path and not wht_path:raise ValueError('เลือก PDF อย่างน้อยหนึ่งฝั่ง')
    r=parse_receipt(receipt_path) if receipt_path else None;t=parse_wht(wht_path) if wht_path else None
    if r and t and r.get('company_tax_id') and r['company_tax_id']!=t['company_tax_id']:raise ValueError('ข้อมูลบริษัทใน PDF ทั้งสองใบไม่ตรงกัน')
    if certificate_path:verify_and_enrich(r,t,parse_wht_certificate(certificate_path))
    rn=safe_name(job['receipt_number']) if r else '';wn=safe_name(job['wht_number']) if t else ''
    if t and not signer.strip():raise ValueError('กรอกชื่อผู้อนุญาต')
    custom_out=str(job.get('output_dir','')).strip()
    if custom_out:
        out_dir=Path(custom_out);out_dir.mkdir(parents=True,exist_ok=True)
        directory=out_dir if r else None;wdirectory=out_dir if t else None
    else:
        directory=Path(receipt_path).parent if r else None;wdirectory=Path(wht_path).parent if t else None
    outputs=[]
    with tempfile.TemporaryDirectory(prefix='shopee-tax-') as temp:
        tmp=Path(temp)
        config={'template':str(ROOT/'template.xlsx'),'receipt':r,'wht':t,'receiptNumber':rn,'whtNumber':wn,'signer':signer.strip(),'settings':settings or {},'format':fmt,'xlsx':str(tmp/'documents.xlsx'),'receiptPreview':str(tmp/'receipt.png'),'whtPreview':str(tmp/'wht.png')}
        cfg=tmp/'job.json';cfg.write_text(json.dumps(config,ensure_ascii=False),encoding='utf8')
        result=subprocess.run([str(setup_node()),str(ROOT/'generator.mjs'),str(cfg)],capture_output=True,text=True,encoding='utf8',errors='replace',timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        expected=[]
        if r:expected.append(tmp/'receipt.png')
        if t:expected.append(tmp/'wht.png')
        if fmt in ['xlsx','both']:expected.append(tmp/'documents.xlsx')
        files_created=bool(expected) and all(p.exists() and p.stat().st_size>0 for p in expected)
        if result.returncode and not files_created:
            err_lines=[l for l in (result.stderr or '').splitlines() if not l.startswith('MONO_WASM:')]
            err='\n'.join(err_lines).strip()
            if not err:
                out_lines=[l for l in (result.stdout or '').splitlines() if not l.startswith('MONO_WASM:') and not l.startswith('Inspect result')]
                out='\n'.join(out_lines).strip()
                if out and not (out.startswith('{') and out.endswith('}')):
                    err=out
            raise RuntimeError(err[-1500:] if err else f'การสร้างเอกสารไม่สำเร็จ (รหัส {result.returncode})')
        if preview_dir:
            import shutil
            dest=Path(preview_dir);dest.mkdir(parents=True,exist_ok=True)
            if r:
                preview_pdf=tmp/'receipt-preview.pdf';image_pdf(tmp/'receipt.png',preview_pdf)
                render_original(preview_pdf,dest/'receipt.png');render_original(receipt_path,dest/'receipt-original.png')
            if t:
                preview_pdf=tmp/'wht-preview.pdf';image_pdf(tmp/'wht.png',preview_pdf)
                render_original(preview_pdf,dest/'wht.png');render_original(wht_path,dest/'wht-original.png')
        if fmt in ['pdf','both']:
            documents=[]
            if r:documents.append(('receipt',rn,directory,'ใบเสร็จรับเงิน'))
            if t:documents.append(('wht',wn,wdirectory,'ใบหักณที่จ่าย'))
            for key,num,folder,title in documents:
                out=unique_path(folder,f'{title}_{num}.pdf');image_pdf(tmp/(key+'.png'),out);outputs.append(str(out))
                if progress:progress(key,str(out))
        if fmt in ['xlsx','both']:
            import shutil
            folder=directory or wdirectory;parts=[value for value in [rn,wn] if value]
            out=unique_path(folder,'เอกสารภาษี_'+'_'.join(parts)+'.xlsx');shutil.copy2(tmp/'documents.xlsx',out);outputs.append(str(out))
            if progress:progress('xlsx',str(out))
    return outputs,r,t

class PreviewPane(ttk.Frame):
    def __init__(self,parent,path,heading):
        super().__init__(parent)
        self.columnconfigure(0,weight=1);self.rowconfigure(2,weight=1)
        ttk.Label(self,text=heading,font=('Tahoma',10,'bold')).grid(row=0,column=0,sticky='w',padx=10,pady=(8,4))
        controls=ttk.Frame(self);controls.grid(row=1,column=0,sticky='w',padx=10,pady=(0,8))
        self.zoom=100;self.percent=tk.StringVar(value='100%');self.source=None
        ttk.Button(controls,text='−',width=3,command=lambda:self.set_zoom(self.zoom-25)).pack(side='left')
        self.zoom_select=ttk.Combobox(controls,textvariable=self.percent,values=['25%','50%','75%','100%','125%','150%','200%','250%','300%'],state='readonly',width=6)
        self.zoom_select.pack(side='left',padx=5);self.zoom_select.bind('<<ComboboxSelected>>',lambda e:self.set_zoom(int(self.percent.get().rstrip('%'))))
        ttk.Button(controls,text='+',width=3,command=lambda:self.set_zoom(self.zoom+25)).pack(side='left')
        ttk.Button(controls,text='พอดีช่อง',command=self.fit_width).pack(side='left',padx=5)
        self.view=tk.Canvas(self,highlightthickness=0,background='#eeeeee',yscrollincrement=24)
        vertical=ttk.Scrollbar(self,orient='vertical',command=self.view.yview);horizontal=ttk.Scrollbar(self,orient='horizontal',command=self.view.xview)
        self.view.configure(yscrollcommand=vertical.set,xscrollcommand=horizontal.set)
        self.view.grid(row=2,column=0,sticky='nsew');vertical.grid(row=2,column=1,sticky='ns');horizontal.grid(row=3,column=0,sticky='ew')
        if Path(path).exists():
            with Image.open(path) as im:self.source=im.copy()
            self.item=self.view.create_image(12,12,anchor='nw');self.set_zoom(100)
        else:self.view.create_text(20,20,text='ไม่พบภาพต้นฉบับ กรุณากดดูตัวอย่างใหม่',anchor='nw')
        self.view.bind('<MouseWheel>',self.wheel);vertical.bind('<MouseWheel>',self.wheel)
        self.view.bind('<Button-4>',lambda e:self.scroll(-1));self.view.bind('<Button-5>',lambda e:self.scroll(1))
    def set_zoom(self,value):
        from PIL import ImageTk
        if self.source is None:return
        x=sum(self.view.xview())/2 if hasattr(self,'photo') else 0
        y=sum(self.view.yview())/2 if hasattr(self,'photo') else 0
        self.zoom=max(25,min(300,int(value)));self.percent.set(f'{self.zoom}%')
        width=round(570*self.zoom/100);height=round(self.source.height*width/self.source.width)
        self.photo=ImageTk.PhotoImage(self.source.resize((width,height),Image.Resampling.LANCZOS))
        self.view.image=self.photo;self.view.itemconfigure(self.item,image=self.photo);self.view.configure(scrollregion=(0,0,width+24,height+24))
        self.view.xview_moveto(max(0,x-self.view.winfo_width()/(2*(width+24))));self.view.yview_moveto(max(0,y-self.view.winfo_height()/(2*(height+24))))
    def fit_width(self):self.set_zoom(round((self.view.winfo_width()-24)*100/570))
    def scroll(self,amount):self.view.yview_scroll(amount,'units');return 'break'
    def wheel(self,event):
        amount=-int(event.delta/120)
        if not amount and event.delta:amount=-1 if event.delta>0 else 1
        if event.state&4:self.set_zoom(self.zoom-amount*25)
        elif event.state&1:self.view.xview_scroll(amount,'units')
        else:self.view.yview_scroll(amount,'units')
        return 'break'

class App:
    def __init__(self,root):
        self.root=root;self.jobs=[];self.events=queue.Queue();self.busy=False
        root.title('Shopee Tax Tool — หลายการ์ด');root.geometry('1020x780');root.minsize(760,600)
        style=ttk.Style();style.theme_use('clam');style.configure('.',font=('Tahoma',10));style.configure('Title.TLabel',font=('Tahoma',15,'bold'));style.configure('Card.TLabelframe',padding=12);style.configure('TButton',padding=7)
        main=ttk.Frame(root,padding=18);main.pack(fill='both',expand=True)
        ttk.Label(main,text='สร้างเอกสารภาษีหลายชุด',style='Title.TLabel').pack(anchor='w')
        ttk.Label(main,text='วันที่และยอดเงินอ่านจาก PDF · เลขที่แยกทุกการ์ด · ผู้อนุญาตคนเดียวกัน').pack(anchor='w',pady=(3,14))
        source=ttk.LabelFrame(main,text='ค้นหาต้นฉบับจากโฟลเดอร์และโฟลเดอร์ย่อย',padding=10);source.pack(fill='x',pady=(0,12))
        self.source_dir=tk.StringVar();ttk.Entry(source,textvariable=self.source_dir).pack(side='left',fill='x',expand=True)
        self.choose_dir=ttk.Button(source,text='เลือกโฟลเดอร์',command=self.choose_folder);self.choose_dir.pack(side='left',padx=6)
        self.scan_button=ttk.Button(source,text='ค้นหาไฟล์',command=self.scan_folder);self.scan_button.pack(side='left')
        self.scan_details=ttk.Button(source,text='รายการที่ไม่ตรงเงื่อนไข',command=self.show_scan_report,state='disabled');self.scan_details.pack(side='left',padx=(6,0));self.scan_report=[]
        shared=ttk.LabelFrame(main,text='ข้อมูลร่วมทุกการ์ด',padding=12);shared.pack(fill='x')
        ttk.Label(shared,text='ชื่อผู้อนุญาต / ผู้ลงชื่อ').grid(row=0,column=0,sticky='w');self.signer=tk.StringVar();ttk.Entry(shared,textvariable=self.signer,width=38).grid(row=0,column=1,sticky='ew',padx=10)
        ttk.Label(shared,text='ส่งออก').grid(row=0,column=2);self.format=tk.StringVar(value='PDF');ttk.Combobox(shared,textvariable=self.format,values=['PDF','Excel','PDF + Excel'],state='readonly',width=14).grid(row=0,column=3,padx=(10,0));shared.columnconfigure(1,weight=1)
        numbers=ttk.LabelFrame(main,text='เลขเริ่มต้นสำหรับรันทุกการ์ดตามลำดับบนลงล่าง',padding=10);numbers.pack(fill='x',pady=(10,0))
        self.receipt_start=tk.StringVar();self.wht_start=tk.StringVar()
        for col,(variable,title) in enumerate([(self.receipt_start,'เลขที่ใบกำกับภาษี / ใบเสร็จ'),(self.wht_start,'เลขที่ใบหัก ณ ที่จ่าย')]):
            box=ttk.Frame(numbers);box.grid(row=0,column=col,sticky='ew',padx=(0,12));numbers.columnconfigure(col,weight=1)
            ttk.Label(box,text=title).pack(anchor='w');ttk.Entry(box,textvariable=variable).pack(fill='x',pady=(3,0))
        self.number_button=ttk.Button(numbers,text='รันตัวเลข',command=self.run_numbers);self.number_button.grid(row=0,column=2,sticky='s')
        toolbar=ttk.Frame(main);toolbar.pack(fill='x',pady=12);self.count=ttk.Label(toolbar,text='');self.count.pack(side='left');self.add=ttk.Button(toolbar,text='+ เพิ่มการ์ด',command=self.add_card);self.add.pack(side='right')
        self.clear_button=ttk.Button(toolbar,text='ล้างการ์ดทั้งหมด',command=self.clear_cards);self.clear_button.pack(side='right',padx=(0,8))
        footer=ttk.Frame(main);footer.pack(side='bottom',fill='x',pady=(10,0))
        bottom=ttk.Frame(footer);bottom.pack(fill='x');ttk.Label(bottom,text='PDF: บันทึกข้างไฟล์ต้นฉบับแต่ละใบ\nExcel: 2 ชีต บันทึกข้างใบแจ้งหนี้ · ไม่ทับไฟล์เดิม').pack(side='left');self.run=ttk.Button(bottom,text='สร้างทุกการ์ดพร้อมกัน',command=self.start);self.run.pack(side='right')
        self.status=ttk.Label(footer,text='พร้อมใช้งาน');self.status.pack(anchor='w',fill='x',pady=(8,0))
        viewport=ttk.Frame(main);viewport.pack(fill='both',expand=True);self.canvas=tk.Canvas(viewport,highlightthickness=0);scroll=ttk.Scrollbar(viewport,orient='vertical',command=self.canvas.yview);self.canvas.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');self.canvas.pack(side='left',fill='both',expand=True)
        self.cards=ttk.Frame(self.canvas);self.window=self.canvas.create_window((0,0),window=self.cards,anchor='nw');self.cards.bind('<Configure>',lambda e:self.canvas.configure(scrollregion=self.canvas.bbox('all')));self.canvas.bind('<Configure>',lambda e:self.canvas.itemconfigure(self.window,width=e.width));self.canvas.bind_all('<MouseWheel>',lambda e:self.canvas.yview_scroll(int(-e.delta/120),'units'))
        self.add_card();root.after(150,self.poll)
    def add_card(self):
        if self.busy:return
        frame=ttk.LabelFrame(self.cards,text='ชุดเอกสาร',style='Card.TLabelframe');frame.pack(fill='x',pady=(0,12),padx=(0,8));job={'frame':frame,'status':tk.StringVar(value='เลือกไฟล์ PDF ทั้งสองใบ')}
        for key in ['receipt_path','wht_path','receipt_number','wht_number']:job[key]=tk.StringVar()
        for kind in ['receipt','wht']:job[kind+'_info']=tk.StringVar(value='วันที่ — · ยอด —')
        for col,(kind,title) in enumerate([('receipt','ใบกำกับภาษี / ใบเสร็จรับเงิน'),('wht','ใบภาษีหัก ณ ที่จ่าย')]):
            box=ttk.Frame(frame);box.grid(row=0,column=col,sticky='nsew',padx=(0,14) if col==0 else 0);frame.columnconfigure(col,weight=1)
            ttk.Label(box,text=title,font=('Tahoma',10,'bold')).pack(anchor='w');row=ttk.Frame(box);row.pack(fill='x',pady=8);ttk.Entry(row,textvariable=job[kind+'_path'],state='readonly').pack(side='left',fill='x',expand=True);ttk.Button(row,text='เลือก PDF',command=lambda k=kind:self.pick(job,k)).pack(side='left',padx=(6,0));ttk.Label(box,text='เลขที่เอกสาร').pack(anchor='w');ttk.Entry(box,textvariable=job[kind+'_number']).pack(fill='x',pady=(3,8))
            info=ttk.Label(box,textvariable=job[kind+'_info'],wraplength=300,justify='left')
            info.pack(anchor='w',fill='x',pady=(0,8))
            box.bind('<Configure>',lambda event,label=info:label.configure(wraplength=max(120,event.width-10)))
        row=ttk.Frame(frame);row.grid(row=1,column=0,columnspan=2,sticky='ew');ttk.Label(row,textvariable=job['status'],wraplength=700).pack(side='left',fill='x',expand=True);ttk.Button(row,text='ดูตัวอย่าง',command=lambda:self.preview(job)).pack(side='right');ttk.Button(row,text='ลบการ์ด',command=lambda:self.remove(job)).pack(side='right',padx=6)
        job['down']=ttk.Button(row,text='ลง ↓',command=lambda:self.move_card(job,1));job['down'].pack(side='right',padx=(3,0))
        job['up']=ttk.Button(row,text='ขึ้น ↑',command=lambda:self.move_card(job,-1));job['up'].pack(side='right',padx=(3,0))
        self.jobs.append(job);self.renumber();return job
    def renumber(self):
        for i,job in enumerate(self.jobs,1):
            job['frame'].configure(text=f'การ์ด {i}'+(' · '+Path(job['folder']).name if job.get('folder') else ''))
            job['up'].configure(state='disabled' if self.busy or i==1 else 'normal')
            job['down'].configure(state='disabled' if self.busy or i==len(self.jobs) else 'normal')
        self.count.configure(text=f'{len(self.jobs)} การ์ด')
    def move_card(self,job,direction):
        if self.busy or job not in self.jobs:return
        index=self.jobs.index(job);target=index+direction
        if not 0<=target<len(self.jobs):return
        self.jobs[index],self.jobs[target]=self.jobs[target],self.jobs[index]
        for item in self.jobs:item['frame'].pack_forget()
        for item in self.jobs:item['frame'].pack(fill='x',pady=(0,12),padx=(0,8))
        self.renumber();self.root.update_idletasks()
        self.canvas.yview_moveto(job['frame'].winfo_y()/max(1,self.cards.winfo_height()))
        self.status.configure(text='สลับตำแหน่งการ์ดแล้ว · กดรันตัวเลขเพื่อเรียงเลขใหม่ตามลำดับนี้')
    def run_numbers(self):
        if self.busy:return
        try:
            if not self.jobs:raise ValueError('เพิ่มการ์ดหรือค้นหาไฟล์ก่อนรันตัวเลข')
            values={}
            for kind,variable,title in [('receipt',self.receipt_start,'ใบกำกับภาษี / ใบเสร็จ'),('wht',self.wht_start,'ใบหัก ณ ที่จ่าย')]:
                seed=safe_name(variable.get().strip());match=re.fullmatch(r'(.*?)([0-9]+)',seed)
                if not match:raise ValueError(f'เลขเริ่มต้น{title}ต้องลงท้ายด้วยตัวเลข เช่น RE202609-23 หรือ WHT2026070203')
                prefix,digits=match.groups()
                values[kind]=[prefix+str(int(digits)+i).zfill(len(digits)) for i in range(len(self.jobs))]
            for i,job in enumerate(self.jobs):
                for kind in ['receipt','wht']:job[kind+'_number'].set(values[kind][i])
            self.status.configure(text=f'รันตัวเลขแล้ว {len(self.jobs)} การ์ด · เพิ่มเลขท้ายทีละ 1 ตามลำดับบนลงล่าง')
        except ValueError as error:messagebox.showerror('รันตัวเลข',str(error))
    def remove(self,job):
        if self.busy:return
        job['frame'].destroy();self.jobs.remove(job);self.renumber()
    def clear_cards(self):
        if self.busy:return
        for job in self.jobs:job['frame'].destroy()
        self.jobs.clear();self.renumber();self.canvas.yview_moveto(0)
        self.status.configure(text='ล้างการ์ดทั้งหมดแล้ว · เพิ่มการ์ดหรือค้นหาไฟล์ใหม่ได้')
    def pick(self,job,kind):
        if self.busy:return
        path=filedialog.askopenfilename(title='เลือกใบแจ้งหนี้ Shopee' if kind=='receipt' else 'เลือกใบกำกับภาษีค่าบริการ Shopee',filetypes=[('PDF','*.pdf')])
        if not path:return
        try:
            self.assign_file(job,kind,path)
        except Exception as error:messagebox.showerror('อ่าน PDF ไม่สำเร็จ',str(error))
    def assign_file(self,job,kind,path,data=None):
        data=data if data is not None else (parse_receipt if kind=='receipt' else parse_wht)(path)
        job[kind+'_path'].set(path)
        date_label=datetime.strptime(data['date'],'%Y-%m-%d').strftime('%d/%m/%Y')
        if kind=='receipt':summary=f"วันที่ {date_label} · ยอดสุทธิ {data['net']:,.2f} บาท"
        else:summary=f"วันที่ {date_label} · ค่าบริการ {data['base']:,.2f} บาท\nภาษีหัก ณ ที่จ่าย {data['tax']:,.2f} บาท"
        job[kind+'_info'].set(summary)
        job['status'].set('อ่านข้อมูลครบทั้งสองใบแล้ว' if all(job[k+'_path'].get() for k in ['receipt','wht']) else 'เลือกไฟล์ PDF อีกฝั่งให้ครบ')
    def choose_folder(self):
        if self.busy:return
        path=filedialog.askdirectory(title='เลือกโฟลเดอร์รวมเอกสาร Shopee')
        if path:
            self.source_dir.set(path)
            self.status.configure(text='เลือกโฟลเดอร์แล้ว · กดค้นหาไฟล์เพื่อเริ่มค้น')
    def scan_folder(self):
        if self.busy:return
        directory=self.source_dir.get().strip().strip('"')
        if not directory or not Path(directory).is_dir():messagebox.showerror('เลือกโฟลเดอร์','กรุณาเลือกโฟลเดอร์ที่มีอยู่จริง');return
        self.scan_counts=(0,0,0)
        self.lock(True);self.status.configure(text='เจอแล้ว 0 ไฟล์ PDF · กำลังค้นหาและตรวจรูปแบบในโฟลเดอร์ย่อย…')
        def worker():
            try:self.events.put(('scan',discover_documents(directory,lambda found,valid,rejected,path:self.events.put(('scan_progress',found,valid,rejected)))))
            except Exception as error:self.events.put(('error',str(error)))
        threading.Thread(target=worker,daemon=True).start()
    def apply_scan(self,result):
        pairs,rejected,issues=result;self.lock(False)
        # Keep existing numbers and cards; remove only completely empty placeholders.
        for job in list(self.jobs):
            if not any(job[k].get().strip() for k in ['receipt_path','wht_path','receipt_number','wht_number']):self.remove(job)
        added=0
        for pair in pairs:
            existing=next((j for j in self.jobs if j['receipt_path'].get()==pair['receipt'][0] and j['wht_path'].get()==pair['wht'][0]),None)
            job=existing or self.add_card();added+=int(existing is None);job['folder']=pair['folder']
            for kind in ['receipt','wht']:self.assign_file(job,kind,*pair[kind])
        self.renumber();self.scan_report=issues+rejected;self.scan_details.configure(state='normal' if self.scan_report else 'disabled')
        self.status.configure(text=f'ค้นเสร็จ · เจอ {self.scan_counts[0]} ไฟล์ PDF · พบ {len(pairs)} ชุด · เพิ่ม {added} การ์ด · ไม่ตรงเงื่อนไข {len(rejected)} ไฟล์ · จับคู่ไม่ได้ {len(issues)} โฟลเดอร์')
    def show_scan_report(self):
        win=tk.Toplevel(self.root);win.title('รายการไฟล์และโฟลเดอร์ที่ไม่ตรงเงื่อนไข');win.geometry('780x450')
        text=tk.Text(win,wrap='word',font=('Tahoma',10));bar=ttk.Scrollbar(win,command=text.yview);text.configure(yscrollcommand=bar.set);bar.pack(side='right',fill='y');text.pack(fill='both',expand=True);text.insert('1.0','\n\n'.join(self.scan_report));text.configure(state='disabled')
    def snapshot(self,job):return {k:job[k].get().strip() for k in ['receipt_path','wht_path','receipt_number','wht_number']}
    def validate(self,jobs):
        if not jobs:raise ValueError('เพิ่มอย่างน้อยหนึ่งการ์ด')
        if not self.signer.get().strip():raise ValueError('กรอกชื่อผู้อนุญาต')
        for kind in ['receipt','wht']:
            numbers=[]
            for i,j in enumerate(jobs,1):
                if not Path(j[kind+'_path']).is_file():raise ValueError(f'การ์ด {i}: เลือก PDF ให้ครบทั้งสองใบ')
                numbers.append(safe_name(j[kind+'_number']).casefold())
            if len(set(numbers))!=len(numbers):raise ValueError('เลขที่เอกสารประเภทเดียวกันซ้ำระหว่างการ์ด')
    def lock(self,value):
        self.busy=value;self.run.configure(state='disabled' if value else 'normal');self.add.configure(state='disabled' if value else 'normal')
        self.clear_button.configure(state='disabled' if value else 'normal')
        self.number_button.configure(state='disabled' if value else 'normal');self.renumber()
        for button in [self.choose_dir,self.scan_button]:button.configure(state='disabled' if value else 'normal')
    def start(self):
        if self.busy:return
        jobs=[self.snapshot(j) for j in self.jobs]
        try:self.validate(jobs)
        except Exception as error:messagebox.showerror('ตรวจข้อมูล',str(error));return
        fmt={'PDF':'pdf','Excel':'xlsx','PDF + Excel':'both'}[self.format.get()];signer=self.signer.get().strip();self.lock(True)
        for j in self.jobs:j['status'].set('รอสร้างเอกสาร')
        self.status.configure(text='กำลังสร้างเอกสาร…')
        def worker():
            outputs=[];errors=[];counts={'receipt':0,'wht':0,'xlsx':0}
            def completed(kind,path):
                counts[kind]+=1
                outputs.append(path)
                self.events.put(('export_progress',dict(counts)))
            for i,j in enumerate(jobs):
                self.events.put(('progress',i,'กำลังอ่าน PDF และสร้างเอกสาร…'))
                try:
                    result,r,t=generate(j,signer,fmt,progress=completed);self.events.put(('progress',i,'สำเร็จ: '+str(len(result))+' ไฟล์ · วันที่หัก ณ ที่จ่าย '+t['date']))
                except Exception as error:errors.append(f'การ์ด {i+1}: {error}');self.events.put(('progress',i,'ไม่สำเร็จ: '+str(error)))
            self.events.put(('done',outputs,errors,dict(counts)))
        threading.Thread(target=worker,daemon=True).start()
    def preview(self,job):
        if self.busy:return
        data=self.snapshot(job)
        try:self.validate([data])
        except Exception as error:messagebox.showerror('ตรวจข้อมูล',str(error));return
        signer=self.signer.get().strip();self.lock(True);self.status.configure(text='กำลังสร้างตัวอย่าง…')
        def worker():
            try:
                folder=Path(tempfile.mkdtemp(prefix='shopee-preview-'));generate(data,signer,'preview',folder);self.events.put(('preview',str(folder)))
            except Exception as error:self.events.put(('error',str(error)))
        threading.Thread(target=worker,daemon=True).start()
    def show_preview(self,folder):
        win=tk.Toplevel(self.root);win.title('ตัวอย่างก่อนส่งออก')
        width=min(1280,win.winfo_screenwidth()-80);height=min(820,win.winfo_screenheight()-100)
        win.geometry(f'{width}x{height}+50+30');win.minsize(360,300)
        tabs=ttk.Notebook(win);tabs.pack(fill='both',expand=True)
        for file,title in [('receipt.png','ใบกำกับภาษี / ใบเสร็จ'),('wht.png','หัก ณ ที่จ่าย')]:
            panel=ttk.Frame(tabs);tabs.add(panel,text=title)
            panes=ttk.Panedwindow(panel,orient='horizontal');panes.pack(fill='both',expand=True)
            for image_file,heading in [(file.replace('.png','-original.png'),'ไฟล์ต้นฉบับ'),(file,'เอกสารที่โปรแกรมสร้าง')]:
                area=PreviewPane(panes,Path(folder)/image_file,heading);panes.add(area,weight=1)
        return win
    def poll(self):
        try:
            while True:
                event=self.events.get_nowait();kind=event[0]
                if kind=='progress':
                    if event[1]<len(self.jobs):self.jobs[event[1]]['status'].set(event[2])
                elif kind=='scan_progress':
                    self.scan_counts=event[1:4]
                    self.status.configure(text=f'เจอแล้ว {event[1]} ไฟล์ PDF · ผ่านรูปแบบ {event[2]} ไฟล์ · ไม่ตรงเงื่อนไข {event[3]} ไฟล์ · กำลังค้นต่อ…')
                elif kind=='export_progress':
                    self.status.configure(text=self.export_summary(event[1]))
                elif kind=='done':
                    self.lock(False);self.status.configure(text=self.export_summary(event[3])+f' · เสร็จสิ้น · ผิดพลาด {len(event[2])} การ์ด')
                    message=self.export_summary(event[3])+'\n\n'+('ไฟล์ที่สร้าง:\n'+'\n'.join(event[1]) if event[1] else '')+('\n\nข้อผิดพลาด:\n'+'\n'.join(event[2]) if event[2] else '')
                    (messagebox.showwarning if event[2] else messagebox.showinfo)('ผลลัพธ์',message)
                elif kind=='preview':self.lock(False);self.status.configure(text='เปิดตัวอย่างแล้ว');self.show_preview(event[1])
                elif kind=='scan':self.apply_scan(event[1])
                elif kind=='error':self.lock(False);self.status.configure(text='เกิดข้อผิดพลาด');messagebox.showerror('ข้อผิดพลาด',event[1])
        except queue.Empty:pass
        self.root.after(150,self.poll)

    def export_summary(self,counts):
        parts=[]
        if self.format.get() in ['PDF','PDF + Excel']:
            parts.extend([f'ทำแล้วใบเสร็จ {counts["receipt"]} ไฟล์',f'ใบหัก ณ ที่จ่าย {counts["wht"]} ไฟล์'])
        if self.format.get() in ['Excel','PDF + Excel']:
            parts.append(f'Excel (2 ชีต) {counts["xlsx"]} ไฟล์')
        return ' · '.join(parts)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--check':
        root=tk.Tk();root.withdraw();App(root);root.update_idletasks();root.destroy();print('Startup OK')
    elif len(sys.argv)>1 and sys.argv[1]=='--cli':
        config=json.loads(Path(sys.argv[2]).read_text(encoding='utf8'));result,r,t=generate(config['job'],config['signer'],config.get('format','both'),config.get('preview_dir'));print(json.dumps({'outputs':result,'receipt':r,'wht':t},ensure_ascii=False))
    else:root=tk.Tk();App(root);root.mainloop()

