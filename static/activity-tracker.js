(() => {
 const node=document.getElementById('activity-config');if(!node)return;
 const config=JSON.parse(node.textContent);let seconds=0,last=performance.now(),interaction=Date.now(),pending=false;
 for(const event of ['pointerdown','pointermove','keydown','scroll','touchstart'])addEventListener(event,()=>{interaction=Date.now();},{passive:true});
 function tick(){const now=performance.now();if(!document.hidden&&document.hasFocus()&&Date.now()-interaction<60000)seconds+=Math.min((now-last)/1000,2);last=now;}
 async function flush(){if(pending)return;pending=true;try{await fetch(config.url,{method:'POST',credentials:'same-origin',keepalive:true,headers:{'Content-Type':'application/json','X-CSRF-Token':config.csrf},body:JSON.stringify({page:config.page,seconds:Math.floor(seconds)})});}catch(_){}finally{pending=false;}}
 flush();setInterval(tick,1000);setInterval(flush,15000);
 document.addEventListener('visibilitychange',()=>{tick();flush();});addEventListener('pagehide',()=>{tick();flush();});
})();
