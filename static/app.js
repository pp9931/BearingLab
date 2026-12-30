'use strict';
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
const esc=s=>String(s??'').replace(/[&<>"']/g,t=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[t]));
const icons={
 wave:'M2 12h4l3-9 5 18 3-13 2 4h3',
 folder:'M3 6a2 2 0 012-2h5l2 3h7a2 2 0 012 2v10H3Z M4 11h16',
 check:'M8 5H5v16h14V5h-3 M9 3h6v4H9Z M8 14l3 3 5-6',
 chart:'M3 3v18h18 M8 16v-5m5 5V5m5 11V9',
 cpu:'M5 5h14v14H5Z M9 9h6v6H9Z M9 2v3m6-3v3m-6 14v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
 down:'M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5',
 up:'M12 16V4m-5 5 5-5 5 5 M4 15v5h16v-5',
 left:'M15 6l-6 6 6 6',right:'M9 6l6 6-6 6',close:'M6 6l12 12M18 6 6 18',
 doc:'M5 3h9l5 5v13H5Z M14 3v6h5M9 13h6m-6 4h4',
 scan:'M3 8V4h5m8 0h5v4m0 8v4h-5m-8 0H3v-4m0-4h18',
 grid:'M3 3h7v7H3Zm11 0h7v7h-7ZM3 14h7v7H3Zm11 0h7v7h-7Z',
 edit:'M4 17 16 5l3 3L7 20H4Zm12-12 2-2 3 3-2 2M12 20h9',
 pin:'M12 22S4 14 4 9a8 8 0 1116 0c0 5-8 13-8 13 M15 9a3 3 0 11-6 0 3 3 0 016 0'
};
const icon=k=>`<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
const pages=['信号诊断','记录管理','人工复核','跨工况评估','模型档案'];
const models={Final:'最终判定',Unit:'融合 · 回退前',GN:'增益约束数值',Num:'纯数值',Img:'纯图像',Stack:'直接拼接',Equal:'等权融合','1':'约束融合',RF:'随机森林',SVM:'SVM',WDCNN:'WDCNN'};
const nf=n=>n.toLocaleString('en-US'), fixed=(n,p=3)=>Number(n).toFixed(p);
const btn=(a,s,cls='',props='')=>`<button data-action="${a}" class="${cls}" ${props}>${s}</button>`;
const opts=(arr,sel)=>arr.map(([v,t])=>`<option value="${esc(v)}" ${String(v)==String(sel)?'selected':''}>${esc(t)}</option>`).join('');
const tag=(s,cls='')=>`<span class="tag ${cls}">${esc(s)}</span>`;
const box=(s,cls='')=>`<section class="${cls}">${s}</section>`;
const line=(title,extra='')=>`<div class="line"><h2>${title}</h2><div class="fill"></div>${extra}</div>`;
const table=(headers,body)=>`<div class="scroll"><table><thead><tr>${headers.map(t=>`<th>${t}</th>`).join('')}</tr></thead><tbody>${body||`<tr><td colspan="${headers.length}" class="empty">没有符合条件的记录</td></tr>`}</tbody></table></div>`;
const tr=(list,attr='')=>`<tr ${attr}>${list.map(t=>`<td>${t}</td>`).join('')}</tr>`;
const jump=(rid,i)=>`data-action="jump" data-id="${rid}" data-idx="${i}"`;
const at=i=>`${nf(i*8192)} – ${nf(i*8192+8191)}`;
const view=$('#view'),modal=$('#modal');
let reserve=2;
let cat,run,rid='A11',index=0,page=0,tab=0,signal,queue,ev,seq=0,timer,scope='all',method='Final',cell=null,queueFilter='open',queueSource='all',search='',group='all',branch='f';
const find=id=>cat.runs.find(m=>m.id===id),label=k=>cat.labels[k],cond=k=>cat.conditions[k];
const labelTag=k=>tag(label(k),k?'amber':'green');
function toast(msg){if(modal.open){let error=modal.querySelector('.feedback')||document.createElement('p');error.className='feedback error';error.textContent=msg;modal.appendChild(error);error.scrollIntoView();return}clearTimeout(timer);$('#toast').textContent=msg;$('#toast').classList.add('show');timer=setTimeout(()=>$('#toast').classList.remove('show'),4000)}
async function api(url,data){
 let r=await fetch('/api/'+url,data?{method:'POST',headers:{'X-BearingLab':'local'},body:data}:{}),body=await r.json().catch(()=>null);
 if(!r.ok||!body)throw Error(body?.error||'服务请求失败，请检查本机服务终端');
 return body;
}
const refresh=async()=>{cat=await api('catalog')};
function layout(){
 $('#heading').textContent=pages[page];$('#export').hidden=page!==0;
 $('#nav').innerHTML=pages.map((t,i)=>btn('nav',icon(['wave','folder','check','chart','cpu'][i])+t,i===page?'active':'',`data-page="${i}"`)).join('');
}
async function show(p=0,id=rid,i=index){
 let token=++seq;page=p;layout();signal=null;
 $('#export').disabled=true;
 if(p===0){
  if(!run||rid!==id||run.meta.id!==id){
   let data=await api('run/'+id);if(token!==seq)return;
   run=data;rid=id;tab=0;
  }
  index=Math.min(run.wins.length-1,Math.max(0,i));
  diagnose();
  let data=await api(`run/${rid}/signal/${index}`);
  if(token!==seq)return;
  signal=data;draw();$('#export').disabled=false;return;
 }
 if(p===1)return records();
 if(p===2){let q=await api('queue');if(token===seq){queue=q;reviews()}}
 if(p===3){ev??=await api('eval');if(token===seq)evaluate()}
 if(p===4)archive();
}
function diagnose(){
 let m=run.meta,w=run.wins[index];
 let nav=`<div class="file">${icon('doc')}<select id="file" aria-label="振动记录">${opts(cat.runs.map(r=>[r.id,r.name+(r.created?' · 导入':' · 归档')]),rid)}</select></div>
 <span class="meta">${cond(m.fold)} <em></em> 通道 ${m.channel} <em></em> ${nf(m.points)} 点</span><div class="fill"></div>
 ${btn('prev',icon('left'),'sq',`aria-label="上一窗口" ${index===0?'disabled':''}`)}
 <div class="win">窗口 <input type="number" aria-label="窗口编号" id="num" min="1" max="${m.count}" value="${index+1}"> / ${m.count}</div>
 ${btn('next',icon('right'),'sq',`aria-label="下一窗口" ${index+1===m.count?'disabled':''}`)}`;
 let timeline=`<div class="ruler"><span>记录定位</span><input type="range" id="slider" aria-label="窗口位置" value="${index}" min="0" max="${m.count-1}" style="--pos:${100*index/Math.max(1,m.count-1)}%"><span id="pos">${at(index)} 点</span></div>`;
 let left=box(`${line(icon('wave')+'原始振动波形','<span class="muted">幅值 · 原始单位</span>')}<div class="plot"><canvas id="wave"></canvas><output></output></div>
 <div class="divider"></div>
 ${line(icon('grid')+'STFT 时频图','<div class="legend">−60 <b></b> 0 dB</div>')}
 <div class="plot"><canvas id="spec"></canvas><output></output></div>
 <div class="foot"><span>Hann 窗 256 点 · 帧移 64 点</span><span>横轴为源采样点，纵轴为归一化频率</span></div>`,'plots');
 let right=box(`${line('诊断结果',w.note?tag(w.note.status,'blue'):w.pick?tag('建议复核','amber'):tag('未复核'))}
 <div class="verdict ${w.h?'':'ok'}"><div class="symbol">${icon('scan')}</div><div><small>模型判断</small><strong>${w.h?'疑似':''}${label(w.h)}</strong></div><div class="fill"></div><div class="end"><small>融合分差</small><b>${fixed(w.gap)}</b></div></div>
 <div id="scores"></div>
 <small class="why">${w.u===w.h?('融合与数值支路'+(w.u===w.v?'一致':'判断不同，保留融合判断')):'融合判正常，回退至数值支路判断'}<br>分类分数未经概率校准</small>
 ${btn('review',icon('edit')+(w.note?'查看复核记录':'填写复核意见'),'primary wide')}`,'result');
 let stats=box(line('振动特征',btn('stats','全部指标 '+icon('right'),'link'))+`<div class="numbers">${['均方根 RMS','峰值','峭度','峰值因子'].map((t,j)=>`<div><small>${t}</small><b>${fixed(w.stats[[0,1,5,3][j]],j<2?4:2)}</b></div>`).join('')}</div><small>训练集无同工况健康参考</small>`,'stats');
 view.innerHTML=box(`<div class="line">${nav}</div>${timeline}`,'source')+
 (m.notes.length?`<div class="warn">${esc(m.notes.join(' · '))}</div>`:'')+
 `<div class="split">${left}<div class="rail">${right}${stats}</div></div><section id="bottom"></section>`;
 scores();lower();
 $$('.plot').forEach(el=>{
  el.onpointermove=inspect;el.onpointerleave=()=>{$$('output').forEach(o=>o.style.display='none');draw()};
 });
}
function scores(){
 const w=run.wins[index],s=w[branch],scale=Math.max(.001,...s.map(Math.abs));
 $('#scores').innerHTML=`<div class="line"><b>分类分数</b><div class="fill"></div><div class="switch">${btn('fusion','融合',branch=='f'?'selected':'')}${btn('numeric','数值',branch=='a'?'selected':'')}</div></div>`+
 s.map((v,i)=>`<div class="score"><span>${label(i)}</span><div><i style="width:${Math.abs(v)/scale*100}%;background:${v<0?'#ee8863':v===Math.max(...s)?'#2468ee':'#a2bcf5'}"></i></div><b>${fixed(v)}</b></div>`).join('');
}
function lower(){
 const m=run.meta;
 let tabs=['窗口明细 · '+m.count,'连续故障段 · '+run.segments.length,'复核历史 · '+run.log.length,'数据来源'];
 let top=`<div class="tabs">${tabs.map((s,i)=>btn('tab',s,i===tab?'current':'',`data-n="${i}"`)).join('')}</div>`;
 let body;
 if(tab===0)body=table(['窗口','采样点范围','均方根','峭度','融合分差','疑似类别','复核状态',''],run.wins.map(w=>tr([w.i+1,at(w.i),fixed(w.stats[0],5),fixed(w.stats[5],2),fixed(w.gap),labelTag(w.h),esc(w.note?.status||(w.pick?'建议复核':'未复核')),icon('right')],jump(rid,w.i)+(index===w.i?' class="chosen"':''))).join(''));
 if(tab===1)body=table(['起止窗口','采样点范围','窗口数','最小分差','疑似类别','建议复核数',''],run.segments.map(s=>tr([`${s.i+1} – ${s.end}`,nf(s.i*8192)+' – '+nf(s.end*8192-1),s.end-s.i,fixed(s.gap),labelTag(s.h),s.pick,icon('right')],jump(rid,s.i))).join(''));
 if(tab===2)body=history(run.log);
 if(tab===3)body=`<div class="copy"><p>${m.created?esc(m.created):'论文归档 · 文件标签为'+label(m.truth)}　${esc(m.version)}　尾部未用 ${nf(m.tail)} 点</p><p>窗口从零基采样点 ${nf(index*8192)} 开始，对应 CSV 第 ${nf(index*8192+m.header+1)} 行。${m.created?'本机保存有效窗口的单通道数据。':'归档波形由去均值的单精度样本与原窗口均值还原。'}</p><p>文件 SHA-256　${m.sha}</p></div>`;
 $('#bottom').innerHTML=top+body;
 const row=$('.chosen');if(row)row.parentElement.parentElement.parentElement.scrollTop=Math.max(0,row.offsetTop-100);
}
const history=log=>table(['窗口','处理时间','复核人','操作','人工类别','意见'],[...log].reverse().map(r=>tr([r.idx+1,esc(r.created.slice(0,19).replace('T',' ')),esc(r.person),esc(r.status),r.label==null?'—':label(r.label),esc(r.memo)])).join(''));
const palette=[[7,13,56],[30,22,110],[90,30,154],[168,34,142],[229,61,93],[253,120,48],[255,190,48],[255,250,178]];
function color(v){
 let t=v*6.999,a=Math.floor(t);
 return palette[a].map((x,j)=>Math.round(x+(palette[a+1][j]-x)*(t-a)));
}
function draw(cursor){
 if(!signal||!$('#wave'))return;
 if(!signal.wave){
  for (const canvas of [$('#wave'),$('#spec')]){
   canvas.hidden=true;
   const plot=canvas.parentElement;
   if(!plot.querySelector('.preview-notice')){
    const notice=document.createElement('p');
    notice.className='preview-notice';
    notice.textContent=signal.message;
    plot.appendChild(notice);
   }
  }
  return;
 }
 let data=signal.wave,limit=Math.max(Math.abs(Math.min(...data)),Math.max(...data))*1.03;
 for(const id of ['wave','spec']){
  let cn=$('#'+id),dpr=window.devicePixelRatio||1,c=cn.getContext('2d');
  let W=cn.clientWidth,H=cn.clientHeight,L=53,T=10,w=W-L-24,h=H-37;
  if(w<10||h<10)continue;
  cn.width=W*dpr;cn.height=H*dpr;c.scale(dpr,dpr);
  c.font='11px Arial';c.textAlign='right';c.textBaseline='middle';c.fillStyle='#6d809a';c.strokeStyle='#e8eef6';
  for(let i=0;i<5;i++){
   let y=T+h*i/4, val=limit*(2-i)/2;
   c.fillText(id==='wave'?Number(val.toPrecision(2)).toString():['0.50','0.375','0.25','0.125','0'][i],L-9,y);
   c.beginPath();c.moveTo(L,y);c.lineTo(L+w,y);c.stroke();
  }
  c.textAlign='center';
  for(let i=0;i<=4;i++){
   let x=L+i*w/4;
   if(w>375||i%2===0)c.fillText(nf(index*8192+Math.min(8191,2048*i)),x,T+h+17);
   c.beginPath();c.moveTo(x,T);c.lineTo(x,T+h);c.stroke();
  }
  if(id==='wave'){
   c.strokeStyle='#1465f5';c.lineWidth=1.05;c.beginPath();
   const bins=Math.max(1,Math.floor(w*dpr));
   for(let i=0;i<bins;i++){
    const a=Math.floor(i*8192/bins),b=Math.max(a+1,Math.floor((i+1)*8192/bins));
    let part=data.slice(a,b),mx=Math.max(...part),mn=Math.min(...part),x=L+i*w/bins;
    c.lineTo(x,T+h*(1-mx/limit)/2);c.lineTo(x,T+h*(1-mn/limit)/2);
   }
   c.stroke();
  }else{
   if(!signal.map){
    let off=document.createElement('canvas');off.width=125;off.height=129;
    let oc=off.getContext('2d'),im=oc.createImageData(125,129),bytes=atob(signal.spec);
    for(let i=0;i<bytes.length;i++)im.data.set([...color(bytes.charCodeAt(i)/255),255],4*i);
    oc.putImageData(im,0,0);signal.map=off;
   }
   c.fillStyle='#11143f';c.fillRect(L,T,w,h);
   c.drawImage(signal.map,L+w*96/8192,T,w*8000/8192,h);
  }
  if(cursor!=null){
   let x=L+cursor*w;c.lineWidth=1;c.strokeStyle=id==='spec'?'white':'#eb5c27';
   c.beginPath();c.moveTo(x,T);c.lineTo(x,T+h);c.stroke();
  }
 }
}
function inspect(e){
 if(!signal?.wave)return;
 let cn=e.currentTarget.querySelector('canvas'),rect=cn.getBoundingClientRect();
 let u=Math.max(0,Math.min(1,(e.clientX-rect.left-53)/(rect.width-77))),j=Math.round(8191*u);
 draw(u);
 const o=e.currentTarget.querySelector('output');o.style.display='block';o.style.left=Math.max(0,Math.min(rect.width-165,u*(rect.width-77)+60))+'px';
 let k=Math.max(0,Math.min(128,Math.floor((e.clientY-rect.top-10)/(rect.height-37)*129)));
 let t=Math.floor((u*8192-96)/64);
 if(cn.id==='spec'&&(t<0||t>124)){o.textContent='边缘无时频帧中心';return}
 o.textContent=cn.id==='wave'?`${nf(index*8192+j)} 点 · ${fixed(signal.wave[j],6)}`:`${fixed((128-k)/256)} 周/点 · ${fixed((atob(signal.spec).charCodeAt(k*125+t)/255-1)*60,1)} dB`;
}
window.addEventListener('resize',()=>draw());
function dialog(title,body){
 modal.innerHTML=line(title,btn('close',icon('close'),'sq','aria-label="关闭"'))+body;
 modal.showModal();
}
function stats(){
 const w=run.wins[index],names=['均方根','峰值','平均绝对值','峰值因子','偏度','峭度','归一化峰峰值','波形因子'];
 let bands=w.stats.slice(8);
 dialog('窗口 '+(index+1)+' · 特征详情',`<p>训练集无同工况健康参考。下表仅列出 ${cat.card.folds[run.meta.fold].source.join('、')} 健康窗口的中位数，供跨工况参照。</p>`+
 table(['指标','当前值','异工况健康中位数','差值'],names.map((n,i)=>tr([n,fixed(w.stats[i],5),fixed(run.reference[i],5),fixed(w.stats[i]-run.reference[i],5)])).join(''))+
 `<h3>16 个等宽频带的能量占比</h3><div class="bands">${bands.map((v,i)=>`<div title="${i/32} – ${(i+1)/32} 周/点"><small>${fixed(v,1)}</small><b style="height:${v/Math.max(...bands)*95}px"></b>${i+1}</div>`).join('')}</div><p>单位为 %。按频率从低到高排列，去除直流分量，每带宽度为 1/32 周/点。</p>`);
}
function review(){
 const w=run.wins[index];
 dialog('人工复核 · 窗口 '+(index+1),`<p>${esc(run.meta.name)}　${at(index)} 点　${labelTag(w.h)}</p>
 <form id="reviewForm"><label>复核人<input name="person" required maxlength="48" value="${esc(localStorage.getItem('person')||'')}"></label>
 <label>处理意见<select name="status" id="status">${opts(cat.states.map(t=>[t,t]),w.note?'需复测':'确认判断')}</select></label>
 <label id="correct" hidden>修正类别<select name="label">${opts(cat.labels.map((t,i)=>[i,t]).filter(a=>a[0]!==w.h),-1)}</select></label>
 <label>复核依据<textarea name="memo" rows="3" maxlength="1000" placeholder="记录信号特征或复测建议，修正类别时必填"></textarea></label>
 <p>保留原始判断和每次处理记录。人工意见不参与论文指标计算。</p><button class="primary wide">保存复核意见</button></form>`+
 (w.note?history(run.log.filter(r=>r.idx===index)):''));
 $('#status').onchange=e=>{$('#correct').hidden=e.target.value!=='修正类别';$('textarea').required=!$('#correct').hidden};
 $('#reviewForm').onsubmit=async e=>{
  e.preventDefault();
  let form=e.currentTarget,b=form.querySelector('button'),r=Object.fromEntries(new FormData(form));r.label=Number(r.label);b.disabled=true;
  try{
   await api(`run/${rid}/review/${index}`,new Blob([JSON.stringify(r)],{type:'application/json'}));
   localStorage.setItem('person',r.person);modal.close();run=null;await show();toast('复核意见已保存');
  }catch(err){toast(err.message);b.disabled=false}
 };
}
let busy=false;
function upload(){
 dialog('导入振动记录',`<form id="importer"><p>支持 SEU 八列数据和 JNU 单列数据。每个文件至少 8192 点，最大 128 MB。可一次选择多个文件。</p>
 <label class="drop">${icon('up')}<b>选择或拖放 CSV 文件</b><input id="files" type="file" required multiple accept=".csv"></label>
 <label>目标工况<select id="condition">${opts([['auto','按标准文件名自动识别'],...cat.conditions.map((t,i)=>[i,t])],'auto')}</select></label>
 <p>SEU 使用第 2 通道，JNU 使用第 1 通道。工况决定所用的留出模型。仅支持这五种工况下的四分类。</p>
 <div id="progress"></div><button id="submit" class="primary wide">开始分析</button></form>`);
 const drop=$('.drop'),inp=$('#files');
 drop.ondragover=e=>{e.preventDefault();drop.classList.add('over')};drop.ondragleave=()=>drop.classList.remove('over');
 drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');if(!busy)inp.files=e.dataTransfer.files};
 $('#importer').onsubmit=async e=>{
  e.preventDefault();if(busy)return;
  let list=Array.from(inp.files),sel=$('#condition'),pr=$('#progress'),submit=$('#submit'),success=[];
  if(!list.length)return;
  busy=true;inp.disabled=sel.disabled=submit.disabled=true;pr.innerHTML='';
  try{
   for(let [i,f] of list.entries()){
    submit.textContent=`正在分析 ${i+1} / ${list.length}`;
    let d=new FormData();d.append('file',f);d.append('condition',sel.value);
    let line=document.createElement('p');pr.appendChild(line);line.textContent=f.name+'　读取与推理中…';
    try{
     let r=await api('import',d);success.push(r.id);line.textContent=f.name+(r.duplicate?'　已复用同一记录':'　分析完成');
    }catch(err){line.textContent=f.name+'　'+err.message;line.className='error'}
   }
   await refresh();
   if(success.length===list.length){modal.close();await show(0,success[0],0);toast(list.length+' 份记录已处理，可在记录管理查看')}
   else if(success.length)pr.insertAdjacentHTML('beforeend',btn('openFirst','查看已完成记录','link',`data-id="${success[0]}" type="button"`));
  }catch(err){toast(err.message)}finally{busy=false;inp.disabled=sel.disabled=submit.disabled=false;submit.textContent='开始分析'}
 };
}
modal.oncancel=e=>{if(busy)e.preventDefault()};
function records(){
 view.innerHTML=box(line('振动记录',`<input id="search" placeholder="按文件名筛选" value="${esc(search)}"><select id="group">${opts([['all','全部来源'],['live','本机导入'],['archive','论文归档']],group)}</select>`)+'<div id="records"></div>','panel');
 function list(){
  let data=cat.runs.filter(m=>(group=='all'||(group=='live')===!!m.created)&&m.name.toLowerCase().includes(search.toLowerCase()));
  $('#records').innerHTML=table(['文件名','工况','通道','采样点','故障窗 / 总窗','建议复核','来源或导入时间',''],data.map(m=>tr([esc(m.name),cond(m.fold),m.channel,nf(m.points),m.faults+' / '+m.count,m.flag,m.created?esc(m.created.slice(0,19).replace('T',' ')):tag('论文归档','blue'),icon('right')],jump(m.id,0))).join(''));
 }
 $('#search').oninput=e=>{search=e.target.value;list()};$('#group').onchange=e=>{group=e.target.value;list()};list();
}
function reviews(){
 let data=queue.filter(w=>(queueSource==='all'||!!find(w.id).created===(queueSource==='live'))&&(queueFilter==='all'||w.done===(queueFilter==='done')));
 data.sort((a,b)=>Number(!!find(b.id).created)-Number(!!find(a.id).created)||b.fallback-a.fallback||a.gap-b.gap);
 view.innerHTML=box(line('复核队列 · '+data.length,`<select id="qSrc">${opts([['all','全部来源'],['live','本机导入'],['archive','论文归档']],queueSource)}</select><select id="qFilter">${opts([['open','待处理'],['done','已处理'],['all','全部状态']],queueFilter)}</select>`)+
 `<p>按分差和回退规则筛选，保留人工追加的记录。归档按工况分配名额，导入按单文件分配。点击记录可查看波形与诊断依据。</p>`+
 table(['文件名','工况','窗口','疑似类别','融合分差','判定路径','状态',''],data.map(w=>tr([esc(find(w.id).name),cond(find(w.id).fold),w.i+1,labelTag(w.h),fixed(w.gap,5),w.fallback?'数值回退':'融合',esc(w.note?.status||'待复核'),icon('right')],jump(w.id,w.i))).join('')),'panel');
 $('#qFilter').onchange=e=>{queueFilter=e.target.value;reviews()};$('#qSrc').onchange=e=>{queueSource=e.target.value;reviews()};
}
function evaluate(){
 const data=ev.samples.filter(w=>scope==='all'||w.k==scope);
 const cm=Array.from({length:4},()=>[0,0,0,0]);data.forEach(w=>cm[w.y][w[method]]++);
 const bad=data.filter(w=>w.y!==w[method]),miss=bad.filter(w=>!w[method]).length,fp=bad.filter(w=>!w.y).length;
 const f1=r=>Number(r[scope==='all'?'mean':scope]),row=ev.models.find(r=>r.model===method);
 const filtered=cell?data.filter(w=>w.y===cell[0]&&w[method]===cell[1]):bad;
 let head=line('留出工况验证',`<select id="method">${opts(ev.models.filter(r=>r.model!=='WDCNN').reverse().map(r=>[r.model,models[r.model]]),method)}</select><select id="scope">${opts([['all','全部工况'],...cat.conditions.map((t,i)=>[i,t])],scope)}</select>`);
 let cards=[[scope==='all'?'五工况平均宏 F1':'宏 F1',fixed(f1(row),2)+'%'],['窗口准确率',fixed(100*(1-bad.length/data.length),2)+'%'],['漏判',miss],['误报',fp],['部位错分',bad.length-miss-fp]];
 let info=box(head+`<div class="kpis">${cards.map(([s,v])=>`<div><small>${s}</small><strong>${v}</strong></div>`).join('')}</div><p>仅统计论文归档的 ${nf(data.length)} 个窗口。全工况宏 F1 按工况等权，准确率按窗口汇总。人工意见及新导入数据均不参与统计。</p>`,'panel');
 let labs=['正常','内圈','外圈','滚动体'];
 let matrix=box(line('混淆矩阵',btn('errors','仅看错判','link'))+'<p>行是真实类别，列为预测类别。点击单元格定位窗口。</p><div class="matrix"><span>真 / 预测</span>'+labs.map(l=>'<span>'+l+'</span>').join('')+
 cm.map((r,i)=>'<span>'+labs[i]+'</span>'+r.map((n,j)=>{
 let level=n/r.reduce((a,b)=>a+b),chosen=cell&&i===cell[0]&&j===cell[1];
 return btn('cell',n,chosen?'focus':'',`data-i="${i}" data-j="${j}" style="background:rgba(${i===j?'34,100,230':'239,92,38'},${.04+.94*level});color:${level>.55?'white':'#253958'}"`)
 }).join('')).join('')+'</div>','panel');
 let compare=box(line('基线与消融','<small>宏 F1（%）</small>')+ev.models.slice().sort((a,b)=>f1(b)-f1(a)).map(r=>`<div class="comp ${r.model===method?'mark':''}"><span>${models[r.model]}</span><div><b style="width:${f1(r)}%"></b></div><b>${fixed(f1(r),2)}</b></div>`).join('')+
 '<p>WDCNN 展示多次训练汇总值，不提供单次混淆矩阵。</p>','panel');
 const picked=data.filter(w=>w.reserve[reserve]),hit=picked.filter(w=>w.Final!==w.y),caught=hit.filter(w=>!w.Final).length;
 let policy=method==='Final'?box(line('复核名额分配试算','<span class="muted">为预测正常窗口预留</span><select id="policy">'+opts([0,25,50,75,100].map((v,i)=>[i,v+'%']),reserve)+'</select>')+
 '<p>各工况抽取约 20% 的窗口。按当前比例预留后，余下名额优先分配给触发回退的窗口，同组按分差从小到大排列。实际队列采用 50% 预留，试算不改变复核记录。</p>'+
 '<div class="kpis">'+[['选中窗口',picked.length],['覆盖错判',hit.length+' / '+bad.length],['覆盖漏判',caught+' / '+miss],['未覆盖漏判',miss-caught],['未覆盖错判',bad.length-hit.length]].map(([s,v])=>'<div><small>'+s+'</small><strong>'+v+'</strong></div>').join('')+'</div>','panel'):'';
 view.innerHTML=info+`<div class="half">${matrix}${compare}</div>`+policy+
 box(line((cell?labs[cell[0]]+' → '+labs[cell[1]]:'错判窗口')+' · '+filtered.length)+`<p>下表按当前方法列出。进入诊断页后显示最终模型及其两条支路。</p>`+
 table(['文件名','工况','窗口','真实标签',models[method],...(method==='Final'?[]:['最终判定']),''],filtered.map(w=>tr([esc(find(w.id).name),cond(w.k),w.i+1,label(w.y),...(method==='Final'?[]:[label(w[method])]),labelTag(w.Final),icon('right')],jump(w.id,w.i))).join('')),'panel');
 if($('#policy'))$('#policy').onchange=e=>{reserve=Number(e.target.value);evaluate()};
 $('#scope').onchange=e=>{scope=e.target.value;cell=null;evaluate()};
 $('#method').onchange=e=>{method=e.target.value;cell=null;evaluate()};
}
function archive(){
 let c=cat.card,v=cat.parity;
 view.innerHTML=box(line('双支路融合分类器',tag(c.version,'blue'))+`<p>同一振动片段分别生成 24 维振动特征和 1280 维时频图特征。图像编码器为冻结的 YOLOv8n-cls。双支路采用增益约束的岭回归分类头，约束系数为 1，岭参数为 0.01。</p>
 <p>融合判为正常且数值分类器判为故障时，保留数值分类器的故障判断。此规则优先控制漏判，可能增加部位错分。分差取融合分数前两名之差。</p>`+
 table(['留出工况','训练工况','训练窗口','评估窗口','模型 SHA-256 前 12 位'],c.folds.map(f=>tr([f.name,f.source.join(' / '),f.train,f.test,f.sha.slice(0,12)])).join('')),'panel')+
 box(line('数据与模型核验',(location.search==='?desktop=1'?'关闭窗口即可退出':btn('stop','关闭本机服务','link')))+`<p>核验版本 ${v.version}。共 ${v.results.length} 个源文件，${nf(v.results.reduce((a,b)=>a+b.checked,0))} 个窗口。CSV 重新推理与归档的两支路及最终分类一致，融合分数最大绝对误差为 ${fixed(Math.max(...v.results.map(r=>r.max_score_error)),6)}。</p>
 <p class="hash">编码器 SHA-256　${c.encoder_sha}<br>训练特征 SHA-256　${c.dataset}</p>`,'panel')+
 box(line('适用范围与已知限制')+`<p>两种表征来自同一通道。按数据集内的目标工况选择模型，不支持任意转速或未知故障。SEU 四份记录存在历史标题冲突，归档采用文件名标签。SEU 30-2 外圈故障在最终判定中的召回率为 0，不能依据其部位输出排除外圈问题。</p>
 <p>复合故障不在训练类别内。补充检查的 254 个复合故障窗口中，仅 4 个被判断为非正常。结果仅供研究和辅助筛查，须结合人工复核。</p>`,'panel');
}
document.addEventListener('click',async e=>{
 let el=e.target.closest('[data-action]');if(!el)return;
 let d=el.dataset;
 try{
 switch(d.action){
 case 'stop':
 if(confirm('确认停止本机诊断服务？已保存的记录将保留，下次可运行 start.cmd 启动。')){
  await api('shutdown',new Blob([]));document.body.innerHTML='<main><h1>服务已停止</h1><p>重新运行 start.cmd 可继续使用。</p></main>';
 }break;
 case 'nav': await show(+d.page);window.scrollTo(0,0);break;
 case 'jump':await show(0,d.id,+d.idx);window.scrollTo(0,0);break;
 case 'openFirst':modal.close();await show(0,d.id,0);break;
 case 'next':await show(0,rid,index+1);break;
 case 'prev':await show(0,rid,index-1);break;
 case 'fusion':case 'numeric':branch=d.action==='fusion'?'f':'a';scores();break;
 case 'review':review();break;
 case 'stats':stats();break;
 case 'tab':tab=+d.n;lower();break;
 case 'close':if(!busy)modal.close();break;
 case 'cell':cell=[+d.i,+d.j];evaluate();$('.panel:last-child').scrollIntoView({behavior:'smooth'});break;
 case 'errors':cell=null;evaluate();break;
 }
 }catch(err){toast(err.message)}
});
document.addEventListener('change',e=>{
 let {id,value}=e.target;
 if(id==='file')show(0,value,0).catch(err=>toast(err.message));
 if(id==='num'||id==='slider')show(0,rid,Math.round(Number(value))-(id==='num'?1:0)).catch(err=>toast(err.message));
});
document.addEventListener('input',e=>{
 if(e.target.id==='slider'){$('#pos').textContent=at(+e.target.value)+' 点';e.target.style.setProperty('--pos',100*e.target.value/Math.max(1,e.target.max)+'%')}
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape' && busy)e.preventDefault();
 if(page||modal.open||/INPUT|SELECT|TEXTAREA/.test(e.target.tagName))return;
 if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();show(0,rid,index+(e.key==='ArrowRight'?1:-1)).catch(err=>toast(err.message))}
});
$('#upload').innerHTML=icon('up')+'导入 CSV';$('#upload').onclick=upload;
$('#export').innerHTML=icon('down')+'导出报告';$('#export').onclick=()=>{if(page!==0||!signal||!run)return;location.href=`/api/run/${rid}/report.csv`};
$('#bearing').innerHTML=`<svg viewBox="0 0 200 168" fill="none" stroke="currentColor">
 <g transform="translate(100 84)"><circle r="78" stroke-dasharray="2 5"/><path d="M-108 0H108M0-92V92" stroke-dasharray="8 3 2 3"/>
 ${[68,64,58,35,30,26].map(r=>`<circle r="${r}"/>`).join('')}
 ${Array.from({length:12},(_,i)=>`<g transform="rotate(${i*30})"><circle cx="0" cy="-46.5" r="10" fill="#172e51"/><path d="M-7-46a7 7 0 0 1 7-7"/></g>`).join('')}
 <path d="M0-68a68 68 0 0 1 68 68" stroke="#62d6ff" stroke-width="2"/><circle cx="68" r="3" fill="#62d6ff"/></g></svg>`;
refresh().then(()=>show()).catch(err=>{view.textContent=err.message});
