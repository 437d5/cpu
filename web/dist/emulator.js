'use strict';
const get=id=>document.getElementById(id);
let presets={},state=null,source='',preset='1',busy=false,animating=false,timer=null,dirty=false;
const hex=(n,width=4)=>'0x'+n.toString(16).toUpperCase().padStart(width,'0');
function error(text){get('error').hidden=!text;get('error').textContent=text;}
function controls(){
  ['compile','preset'].forEach(id=>get(id).disabled=busy||animating);
  ['stage','step','animate','run'].forEach(id=>get(id).disabled=busy||animating||dirty||!state||state.halted||state.limited);
  get('stop').disabled=!animating;get('source').readOnly=busy||animating;
}
function pause(){animating=false;clearTimeout(timer);controls();}
function row(values,cls=''){const tr=document.createElement('tr');tr.className=cls;values.forEach(v=>{const td=document.createElement('td');td.textContent=v;tr.append(td);});return tr;}
function render(){
  get('pc').textContent=hex(state.pc);get('ir').textContent=hex(state.ir.word,6);get('asm').textContent=state.ir.asm;
  get('fields').textContent=`OP ${state.ir.opcode.toString(2).padStart(6,'0')} · MODE ${state.ir.mode.toString(2).padStart(2,'0')} · ARG ${state.ir.operand.toString(2).padStart(16,'0')}`;
  get('counter').textContent=`${state.cycles} команд · ${state.stages} стадий`;
  document.querySelectorAll('[data-stage]').forEach(e=>{e.classList.toggle('active',!state.halted&&e.dataset.stage===state.stage);e.classList.toggle('halted',state.halted);});
  get('flags').replaceChildren(...Object.entries(state.flags).map(([k,v])=>{const s=document.createElement('span');s.className=v?'on':'';s.textContent=k.toUpperCase()+' '+v;return s;}));
  const names=['ACC','EXT','PTR1','PTR2','TMP','CNT','RES_L','RES_H'];get('registers').replaceChildren(...state.registers.map((r,i)=>row([`R${i} · ${names[i]}`,hex(r.raw),r.signed])));
  get('code').replaceChildren(...state.code.map(r=>row([hex(r.address),hex(r.raw,6),r.asm],r.address===state.pc?'current':'')));
  get('data').replaceChildren(...state.data.map(r=>{const role=r.address===0x400?'N массива A':r.address===0x410?'N массива B':r.address===0x420?'Результат L':r.address===0x421?'Результат H':r.address>0x400&&r.address<=0x40a?'A['+(r.address-0x401)+']':r.address>0x410&&r.address<=0x41a?'B['+(r.address-0x411)+']':'';return row([hex(r.address),r.signed,role],r.address>=0x420?'result-row':state.registers.slice(2,4).some(v=>v.raw===r.address)?'pointer':'');}));
  const result=preset==='1'?state.result16:state.result32;get('result').textContent=`${result} · ${preset==='1'?'16':'32'} бит`;
  const original=source===presets[preset].source;get('expected').textContent=original?`Ожидается: ${presets[preset].expected}${state.halted?(result===presets[preset].expected?' · Совпало ✓':' · Не совпало'):''}`:'Пользовательская программа';
  get('line').textContent=state.line?`Строка ${state.line}`:'Строка —';get('source-preview').textContent=state.line?`▶ ${state.line}: ${source.split('\n')[state.line-1]}`:'Нет исходной строки для текущего PC';
  // Highlight the current assembly line without moving keyboard focus out of the editor.
  const start=source.split('\n').slice(0,Math.max(0,(state.line||1)-1)).reduce((n,s)=>n+s.length+1,0);
  get('source').setSelectionRange(start,start+(source.split('\n')[(state.line||1)-1]||'').length);
  if(animating&&state.line)get('source').scrollTop=Math.max(0,(state.line-7)*20);
  get('action').textContent=state.limited?'Достигнут предел 15 000 микрошагов. Возможен бесконечный цикл. Исправьте код и выполните сброс.':state.action;
}
async function request(action){
  if(busy)return;busy=true;controls();error('');
  try{
    const response=await fetch('/api/emulator',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source,preset,stages:state?.stages||0,action})});
    const data=await response.json();if(!response.ok)throw Error(data.error||'Ошибка эмулятора.');
    state=data;render();if(state.halted||state.limited)pause();return true;
  }catch(e){pause();error(e.message+' Проверьте запуск: python3 web/server.py');return false;}
  finally{busy=false;controls();}
}
async function compile(){pause();source=get('source').value;preset=get('preset').value;state=null;dirty=true;controls();if(await request('load')){dirty=false;get('dirty').hidden=true;}controls();}
async function animate(){if(!animating)return;const ok=await request('instruction');if(ok&&animating)timer=setTimeout(animate,Number(get('speed').value));}
get('compile').onclick=compile;get('stage').onclick=()=>request('stage');get('step').onclick=()=>request('instruction');get('run').onclick=()=>request('run');get('animate').onclick=()=>{animating=true;controls();animate();};get('stop').onclick=pause;
get('source').addEventListener('input',()=>{dirty=true;get('dirty').hidden=false;controls();});
get('preset').onchange=()=>{get('source').value=presets[get('preset').value].source;compile();};
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause();});
async function init(){controls();try{const response=await fetch('/api/emulator/presets');if(!response.ok)throw Error();presets=(await response.json()).presets;get('source').value=presets['1'].source;await compile();}catch{error('Для демонстрации запустите python3 web/server.py и откройте http://localhost:8000/.');get('action').textContent='Нет соединения с Python-эмулятором.';}}
init();
