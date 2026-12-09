(() => {document.querySelectorAll('[data-insights-url]').forEach(root=>{
 if(root.dataset.initialized)return;root.dataset.initialized='true';let data=null,revision=0;
 const range=root.querySelector('[data-range]'),select=root.querySelector('[data-chart]'),chart=root.querySelector('.interactive-chart'),feedback=root.querySelector('.chart-feedback');
 const text=(tag,value)=>{const el=document.createElement(tag);el.textContent=value;return el;};
 function draw(){chart.replaceChildren();feedback.textContent='';const rows=data?.charts[select.value]||[],unit=select.value==='services'?'pedidos':'segundos ativos';
  if(!rows.length){chart.append(text('p','Ainda não há dados para este período.'));return;}
  const max=Math.max(1,...rows.map(r=>r[1]));for(const [label,value] of rows){const button=document.createElement('button');button.type='button';button.className='insights-bar';button.setAttribute('aria-label',`${label}: ${value} ${unit}`);button.title=`${label}: ${value} ${unit}`;
   const track=document.createElement('span');track.className='insights-track';const bar=document.createElement('span');bar.style.width=`${value/max*100}%`;track.append(bar);
   button.append(text('span',label),track,text('strong',String(value)));button.addEventListener('click',()=>{feedback.textContent=`${label}: ${value} ${unit}`;});chart.append(button);}
 }
 async function load(){const current=++revision;const end=new Date(),start=new Date(end);start.setDate(start.getDate()-Number(range.value)+1);const local=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
  feedback.textContent='Carregando dados…';try{const url=new URL(root.dataset.insightsUrl,location.origin);url.searchParams.set('from',local(start));url.searchParams.set('to',local(end));const response=await fetch(url,{cache:'no-store'});if(!response.ok)throw Error();const payload=await response.json();if(current!==revision)return;data=payload;
   const kpis=root.querySelector('.insights-kpis');kpis.replaceChildren();for(const [label,value] of [['Clientes',data.metrics.customers],['Páginas vistas',data.metrics.views],['Minutos ativos',data.metrics.minutes],['Pedidos',data.metrics.orders]]){const card=text('div',label);card.append(text('strong',String(value)));kpis.append(card);}draw();
  }catch(_){if(current===revision)feedback.textContent='Não foi possível carregar os dados. Atualize a página ou entre novamente.';}}
 range.addEventListener('change',load);select.addEventListener('change',draw);load();
});})();
