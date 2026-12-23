'use strict';
const el = id => document.getElementById(id);
const canvas = el('board'), ctx = canvas.getContext('2d');
const size = 20, cell = canvas.width / size;
const directions = {up:[0,-1],down:[0,1],left:[-1,0],right:[1,0]};
let snake, food, direction, turns, score=0, status='ready', timer, player='', pending=null, saving=false, records=[];
try { el('nickname').value=localStorage.getItem('snake-nickname') || ''; } catch {}
function message(text,error=false){el('message').textContent=text;el('message').classList.toggle('error',error);}
function personalBest(){const name=el('nickname').value.normalize('NFKC').trim().toLocaleLowerCase();const record=records.find(r=>r.nickname.toLocaleLowerCase()===name);el('best').textContent=record?record.score:'—';}
async function loadLeaders(){
  el('refresh').disabled=true;
  try{
    const response=await fetch('/api/scores',{cache:'no-store'});if(!response.ok)throw Error();
    const data=await response.json();records=data.scores;
    const list=el('leaders');list.replaceChildren();
    records.slice(0,20).forEach((r,i)=>{const li=document.createElement('li');for(const [cls,text] of [['rank',String(i+1).padStart(2,'0')],['name',r.nickname],['points',String(r.score)]]){const part=document.createElement(cls==='points'?'strong':'span');part.className=cls;part.textContent=text;li.append(part);}list.append(li);});
    if(!records.length){const li=document.createElement('li');li.textContent='Пока пусто. Ваш рекорд может стать первым.';list.append(li);}
    personalBest();
  }catch{message('Рекорды недоступны. Запустите сайт командой python3 web/server.py.',true);}
  finally{el('refresh').disabled=false;}
}
function placeFood(){const free=[];for(let y=0;y<size;y++)for(let x=0;x<size;x++)if(!snake.some(p=>p.x===x&&p.y===y))free.push({x,y});food=free.length?free[Math.floor(Math.random()*free.length)]:null;}
function draw(){
  ctx.fillStyle='#202c27';ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.strokeStyle='#2a372d';ctx.lineWidth=1;for(let i=1;i<size;i++){ctx.beginPath();ctx.moveTo(i*cell,0);ctx.lineTo(i*cell,600);ctx.stroke();ctx.beginPath();ctx.moveTo(0,i*cell);ctx.lineTo(600,i*cell);ctx.stroke();}
  if(food){ctx.fillStyle='#d8ad74';ctx.beginPath();ctx.arc((food.x+.5)*cell,(food.y+.5)*cell,cell*.28,0,Math.PI*2);ctx.fill();}
  snake.forEach((p,i)=>{ctx.fillStyle=i===0?'#d7e9b5':'#8fae79';ctx.fillRect(p.x*cell+2,p.y*cell+2,cell-4,cell-4);});
  const h=snake[0];ctx.fillStyle='#263b2b';const d=directions[direction], offsets=d[0]?[[d[0]*6,-6],[d[0]*6,6]]:[[-6,d[1]*6],[6,d[1]*6]];offsets.forEach(([x,y])=>ctx.fillRect((h.x+.5)*cell+x-2,(h.y+.5)*cell+y-2,4,4));
}
function overlay(title,text){el('overlay').hidden=false;el('overlay-title').textContent=title;el('overlay-text').textContent=text;}
function reset(){snake=[{x:6,y:10},{x:5,y:10},{x:4,y:10}];direction='right';turns=[];score=0;el('score').textContent=0;placeFood();draw();}
function schedule(){clearTimeout(timer);if(status==='running')timer=setTimeout(tick,Math.max(65,155-Math.floor(score/50)*10));}
function turn(next){if(status!=='running'||turns.length>=2)return;const prev=turns.length?turns[turns.length-1]:direction;const a=directions[prev],b=directions[next];if(a[0]+b[0]===0&&a[1]+b[1]===0)return;if(next!==prev)turns.push(next);}
function tick(){
  if(status!=='running')return;
  if(turns.length)direction=turns.shift();const [dx,dy]=directions[direction],head={x:snake[0].x+dx,y:snake[0].y+dy};const eating=food&&head.x===food.x&&head.y===food.y;
  const body=eating?snake:snake.slice(0,-1);
  if(head.x<0||head.y<0||head.x>=size||head.y>=size||body.some(p=>p.x===head.x&&p.y===head.y)){finish(false);return;}
  snake.unshift(head);if(eating){score+=10;el('score').textContent=score;placeFood();}else snake.pop();draw();
  if(!food){finish(true);return;}schedule();
}
async function savePending(){
  if(!pending||saving)return;saving=true;el('start').disabled=true;el('retry').hidden=true;message('Сохраняем результат…');
  try{
    const response=await fetch('/api/scores',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(pending)});
    const data=await response.json();if(!response.ok)throw Error(data.error||'Ошибка сохранения.');
    pending=null;await loadLeaders();message(data.improved?`Рекорд сохранён: ${data.best} очков. Отличная партия, ${data.nickname}!`:`Результат сохранён. Ваш лучший счёт: ${data.best}.`);
  }catch(error){message(`Не удалось сохранить: ${error.message} Нажмите «Повторить сохранение».`,true);el('retry').hidden=false;}
  finally{saving=false;el('start').disabled=false;}
}
function finish(won){clearTimeout(timer);status='over';el('state').textContent=won?'Победа!':'Игра окончена';el('pause').disabled=true;el('nickname').disabled=false;el('start').textContent='Ещё раз';overlay(won?'Поле ваше!':'Игра окончена',`${player}, ваш счёт — ${score}. Сыграем ещё?`);pending={nickname:player,score};savePending();}
el('start').onclick=()=>{
  if(pending){message('Сначала сохраните предыдущий результат кнопкой ниже.',true);return;}
  player=el('nickname').value.normalize('NFKC').trim();if(!player||player.length>24||/[\p{Cc}\p{Cf}]/u.test(player)){message('Введите никнейм от 1 до 24 символов без управляющих символов.',true);el('nickname').focus();return;}
  try{localStorage.setItem('snake-nickname',player);}catch{}
  clearTimeout(timer);reset();status='running';el('overlay').hidden=true;el('nickname').disabled=true;el('pause').disabled=false;el('pause').textContent='Пауза';el('start').textContent='Заново';el('state').textContent='В игре';message('Удачи, '+player+'!');canvas.focus();schedule();
};
function pause(){if(!['running','paused'].includes(status))return;if(status==='running'){status='paused';clearTimeout(timer);el('pause').textContent='Продолжить';el('state').textContent='Пауза';overlay('Пауза','Нажмите пробел или «Продолжить».');}else{status='running';el('overlay').hidden=true;el('pause').textContent='Пауза';el('state').textContent='В игре';canvas.focus();schedule();}}
el('pause').onclick=pause;
document.addEventListener('keydown',e=>{if(['INPUT','TEXTAREA','BUTTON'].includes(document.activeElement.tagName))return;const key=e.key.toLowerCase();const map={arrowup:'up',w:'up','ц':'up',arrowdown:'down',s:'down','ы':'down',arrowleft:'left',a:'left','ф':'left',arrowright:'right',d:'right','в':'right'};if(map[key]){e.preventDefault();turn(map[key]);}else if(e.code==='Space'){e.preventDefault();pause();}});
document.querySelectorAll('[data-dir]').forEach(b=>b.addEventListener('click',()=>turn(b.dataset.dir)));
document.addEventListener('visibilitychange',()=>{if(document.hidden&&status==='running')pause();});
let touchStart=null;canvas.addEventListener('pointerdown',e=>{touchStart={x:e.clientX,y:e.clientY};canvas.setPointerCapture(e.pointerId);});canvas.addEventListener('pointerup',e=>{if(!touchStart)return;const dx=e.clientX-touchStart.x,dy=e.clientY-touchStart.y;touchStart=null;if(Math.max(Math.abs(dx),Math.abs(dy))<15)return;turn(Math.abs(dx)>Math.abs(dy)?(dx>0?'right':'left'):(dy>0?'down':'up'));});canvas.addEventListener('pointercancel',()=>touchStart=null);
el('nickname').addEventListener('input',personalBest);el('refresh').onclick=loadLeaders;el('retry').onclick=savePending;
reset();loadLeaders();
