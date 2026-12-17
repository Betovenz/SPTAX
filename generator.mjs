import fs from 'node:fs/promises';
import {FileBlob,SpreadsheetFile} from '@oai/artifact-tool';
if(globalThis.OffscreenCanvas){
  const Orig=globalThis.OffscreenCanvas;
  globalThis.OffscreenCanvas=class extends Orig{
    constructor(w,h){
      super(w,h);
      this.gpu=false;
    }
  };
}
const config=JSON.parse(await fs.readFile(process.argv[2],'utf8'));
const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(config.template));
const receipt=wb.worksheets.getItemAt(0),wht=wb.worksheets.getItemAt(1);
const put=(s,c,v)=>s.getRange(c).values=[[v]];
const date=iso=>new Date(iso+'T00:00:00Z');
const buddhistNumericDate=iso=>{const [year,month,day]=iso.split('-').map(Number);return`${String(day).padStart(2,'0')}/${String(month).padStart(2,'0')}/${year+543}`};
const buddhistLongDate=iso=>{const [year,month,day]=iso.split('-').map(Number);const months=['มกราคม','กุมภาพันธ์','มีนาคม','เมษายน','พฤษภาคม','มิถุนายน','กรกฎาคม','สิงหาคม','กันยายน','ตุลาคม','พฤศจิกายน','ธันวาคม'];return`${String(day).padStart(2,'0')}-${months[month-1]}-${year+543}`};
const whtName=value=>String(value||'').replace(/^(บริษัท|ห้างหุ้นส่วน(?:จำกัด)?|สมาคม|มูลนิธิ)\s+/,'$1  ');
const whtAddress=value=>String(value||'').replace(/\s+(?=(?:หมู่ที่|ตำบล|แขวง|อำเภอ|เขต|จังหวัด|\d{5}\b))/g,'  ');
receipt.showGridLines=false;wht.showGridLines=false;
const r=config.receipt||null,t=config.wht||null;
if(!r&&!t)throw new Error('ไม่มีเอกสารให้สร้าง');
if(r){
const owner=r;
if(!owner.company_name||!owner.company_address||!owner.company_tax_id)throw new Error('อ่านข้อมูลเจ้าของเอกสารจาก PDF ไม่ครบ');
receipt.getRange('C2').clear({applyTo:'contents'});put(receipt,'C2',owner.company_name+(owner.company_branch?' ('+owner.company_branch+')':''));
put(receipt,'C3','ที่อยู่ '+owner.company_address);put(receipt,'C4','เลขประจำตัวผู้เสียภาษี '+owner.company_tax_id);
put(receipt,'L3','ใบเสร็จรับเงิน/ใบกำกับภาษี');receipt.getRange('L3').format.font={bold:true,size:18};
put(receipt,'L7',config.receiptNumber);put(receipt,'L9',date(r.date));receipt.getRange('L9').setNumberFormat('" "dd/mm/yyyy');
receipt.getRange('C15:M29').clear({applyTo:'contents'});
(r.items||[]).slice(0,15).forEach((item,index)=>{const row=15+index;put(receipt,`C${row}`,index+1);put(receipt,`D${row}`,item.description);put(receipt,`J${row}`,item.quantity);put(receipt,`L${row}`,item.unit_price);put(receipt,`M${row}`,item.amount)});
put(receipt,'M31',r.discount);put(receipt,'M33',r.vat);put(receipt,'M34',r.wht);receipt.getRange('M35').formulas=[['=M32+M33-M34']];
put(receipt,'L36',null);receipt.mergeCells('C36:M36');put(receipt,'C36',r.words);receipt.getRange('C36:M36').format.horizontalAlignment='right';
put(receipt,'J34','หักภาษี ณ ที่จ่าย 3%');
const inset='\u2002';
for(const c of ['C2','C3','C4','C7','C8','C10','D7','D8','D9','D10','J7','J9',...(r.items||[]).slice(0,15).map((_,i)=>`D${15+i}`)]){const v=receipt.getRange(c).values[0][0];if(typeof v==='string'&&v)put(receipt,c,inset+v);}
for(const c of ['J30','J31','J32','J33','J34','J35','C36']){const v=receipt.getRange(c).values[0][0];if(typeof v==='string'&&v)put(receipt,c,v+inset);}
receipt.getRange('L15:M29').setNumberFormat('#,##0.00" "');receipt.getRange('M30:M35').setNumberFormat('#,##0.00" "');
}
if(t){
put(wht,'Q3',config.whtNumber);put(wht,'P6','');put(wht,'P12','');put(wht,'P5','');put(wht,'P11','');
const isPerson=t.entity_type==='person'||/^(นาย|นาง|นางสาว|เด็กชาย|เด็กหญิง)/.test(t.company_name||'');
const personalId=(t.personal_id||t.company_tax_id||'').replace(/\D/g,'').replace(/^(\d)(\d{4})(\d{5})(\d{2})(\d)$/,'$1 $2 $3 $4 $5');
const taxpayerId=(t.taxpayer_id||t.company_tax_id||'').replace(/\D/g,'');
put(wht,'O16',isPerson?'X':'');put(wht,'M18',isPerson?'':'X');
for(const [row,taxId,citizenId] of [[5,isPerson?'_ ____ _____ __ _  ':taxpayerId,isPerson?personalId:'_ ____ _____ __ _  '],[11,'0105558019581','_ ____ _____ __ _  ']]){
 wht.getRange(`L${row}:R${row+1}`).clear({applyTo:'contents'});
 for(const line of [row,row+1]){wht.mergeCells(`L${line}:O${line}`);wht.mergeCells(`P${line}:R${line}`);}
 put(wht,`L${row}`,'เลขประจำตัวประชาชน');put(wht,`P${row}`,citizenId);put(wht,`L${row+1}`,'เลขประจำตัวผู้เสียภาษีอากร');put(wht,`P${row+1}`,taxId);
 wht.getRange(`P${row}:R${row+1}`).setNumberFormat('@');wht.getRange(`P${row+1}:R${row+1}`).setNumberFormat('0000000000000"  "');
 wht.getRange(`L${row}:R${row+1}`).format.font={size:11};wht.getRange(`L${row}:O${row+1}`).format.horizontalAlignment='right';wht.getRange(`P${row}:R${row+1}`).format.horizontalAlignment='right';
}
wht.getRange('C6').clear({applyTo:'contents'});wht.getRange('C8').clear({applyTo:'contents'});put(wht,'C6',whtName(t.company_name));put(wht,'C8',whtAddress(t.company_address));
wht.getRange('C6').format.font={name:'CordiaUPC',size:14};wht.getRange('C8').format.font={name:'CordiaUPC',size:14};
put(wht,'M45',buddhistNumericDate(t.date));wht.getRange('M45:N45').setNumberFormat('@');put(wht,'O45',t.base);wht.getRange('Q45').formulas=[['=ROUND(O45*3%,2)']];
put(wht,'I50','-- '+t.words+' --');put(wht,'I58',config.signer);put(wht,'G59',buddhistLongDate(t.date));wht.getRange('G59:K59').setNumberFormat('@');
}
wb.recalculate();
const rv=r?Number(receipt.getRange('M35').values[0][0]):null,tv=t?Number(wht.getRange('Q45').values[0][0]):null;
if((r&&Math.abs(rv-r.net)>0.005)||(t&&Math.abs(tv-t.tax)>0.005))throw new Error('ยอดคำนวณไม่ตรงกับข้อมูล PDF');
if(config.format==='xlsx'||config.format==='both'){
 if(!r)receipt.delete();else if(!t)wht.delete();
 const file=await SpreadsheetFile.exportXlsx(wb);await file.save(config.xlsx);
}
const renders=[];if(r)renders.push([receipt,'receipt','C2:M36']);if(t)renders.push([wht,'wht','A2:R64']);
for(const [s,key,range] of renders){const p=await wb.render({sheetName:s.name,range,scale:3,format:'png',headers:false});await fs.writeFile(config[key+'Preview'],new Uint8Array(await p.arrayBuffer()));}
process.exit(0);
