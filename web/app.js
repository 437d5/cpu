const $ = s => document.querySelector(s);
const links = [...document.querySelectorAll('nav a')];
$('#search').addEventListener('input', e => {
  const q = e.target.value.toLocaleLowerCase('ru').trim();
  links.forEach(a => a.hidden = !a.textContent.toLocaleLowerCase('ru').includes(q));
  $('#no-results').hidden = links.some(a => !a.hidden);
});
document.addEventListener('keydown', e => {
  if (e.key === '/' && !['INPUT','TEXTAREA','SELECT'].includes(document.activeElement.tagName)) {
    e.preventDefault(); $('#sidebar').classList.add('open'); $('#menu').setAttribute('aria-expanded','true'); $('#search').focus();
  }
  if (e.key === 'Escape') { $('#sidebar').classList.remove('open'); $('#menu').setAttribute('aria-expanded','false'); $('#search').blur(); }
});
$('#menu').onclick = () => { const open = $('#sidebar').classList.toggle('open'); $('#menu').setAttribute('aria-expanded',String(open)); };
links.forEach(a => a.addEventListener('click', () => { $('#sidebar').classList.remove('open'); $('#menu').setAttribute('aria-expanded','false'); }));
document.querySelectorAll('table').forEach(t => { const wrap = document.createElement('div'); wrap.className='table-wrap'; wrap.tabIndex=0; wrap.setAttribute('role','region'); wrap.setAttribute('aria-label','Таблица документации, прокрутка по горизонтали'); t.before(wrap); wrap.append(t); });
let toastTimer;
document.querySelectorAll('pre').forEach(pre => {
  const code = pre.querySelector('code');
  if (!code) return;
  const source = code.textContent;
  const button = document.createElement('button'); button.className='copy'; button.textContent='Копировать';
  button.onclick = async () => {
    try {
      if (navigator.clipboard && window.isSecureContext) await navigator.clipboard.writeText(source);
      else { const ta=document.createElement('textarea'); ta.value=source; ta.style.position='fixed'; ta.style.opacity='0'; document.body.append(ta); ta.select(); const ok=document.execCommand('copy'); ta.remove(); if(!ok) throw Error(); }
      $('#toast').textContent='Код скопирован';
    } catch { $('#toast').textContent='Не удалось скопировать. Выделите код вручную.'; }
    $('#toast').classList.add('show'); clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),2200);
  };
  pre.append(button);
  if (code.classList.contains('language-assembly')) {
    code.innerHTML = source.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\b(LDA|STA|ADD|ADC|SUB|CMP|IMUL|SAR|JMP|JZ|JNZ|HLT)\b/g,'<span class="asm-op">$1</span>').replace(/(;[^\n]*)/g,'<span class="asm-comment">$1</span>');
  }
});
const sections=[...document.querySelectorAll('article section[id]')];
function onScroll(){
  const height=document.documentElement.scrollHeight-innerHeight;
  $('#progress').style.width=(height>0?scrollY/height*100:0)+'%';
  let current=sections[0]; for(const section of sections) if(section.getBoundingClientRect().top<150) current=section;
  links.forEach(a=>{const active=decodeURIComponent(a.hash.slice(1))===current?.id;a.classList.toggle('active',active);if(active)a.setAttribute('aria-current','location');else a.removeAttribute('aria-current');});
}
window.addEventListener('scroll',onScroll,{passive:true});onScroll();
function updateWord(){
  const op=Number($('#opcode').value), mode=Number($('#mode').value), input=$('#operand');
  const max=mode===0||mode===3?7:65535, min=mode===1?-32768:0;
  input.max=max;input.min=min;
  if(input.value==='' || !Number.isInteger(Number(input.value)) || Number(input.value)<min || Number(input.value)>max){input.setCustomValidity(`Введите целое число от ${min} до ${max}`);$('#instruction').textContent=`Операнд: целое число от ${min} до ${max}.`;return;}
  input.setCustomValidity(''); const n=Number(input.value), operand=n&65535, word=(op<<18)|(mode<<16)|operand;
  $('#word').textContent='0x'+word.toString(16).toUpperCase().padStart(6,'0');
  $('#opcode-bits').textContent=op.toString(2).padStart(6,'0'); $('#mode-bits').textContent=mode.toString(2).padStart(2,'0'); $('#operand-bits').textContent=operand.toString(2).padStart(16,'0');
  const name=$('#opcode').selectedOptions[0].textContent;
  const arg=mode===0?'R'+n:mode===3?'[R'+n+']':mode===2?'[0x'+operand.toString(16).toUpperCase().padStart(4,'0')+']':String(n);
  const invalid=op===2&&mode===1;
  $('#instruction').textContent=op===0?'HLT — останов процессора. Поля MODE и OPERAND игнорируются.':invalid?'STA с непосредственной адресацией недопустима: выберите регистр или память.':`${name} ${arg} · машинное слово: ${word.toString(2).padStart(24,'0')}`;
}
['#opcode','#mode','#operand'].forEach(s=>$(s).addEventListener('input',updateWord));
$('#mode').addEventListener('change',()=>{if(['0','3'].includes($('#mode').value))$('#operand').value=Math.min(7,Math.max(0,Number($('#operand').value)));updateWord();});updateWord();
