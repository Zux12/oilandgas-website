'use strict';
(async()=>{
 const root=document.getElementById('recognition-home-list');
 if(!root)return;
 const api='https://mterm2026-559f9bf571b5.herokuapp.com/api/oilandgas/recognition/current';
 const el=(name,value,cls)=>{const n=document.createElement(name);if(value)n.textContent=value;if(cls)n.className=cls;return n};
 try{
  const r=await fetch(api,{signal:AbortSignal.timeout(10000)});
  if(!r.ok)throw Error('Unavailable');
  const json=await r.json();
  if(!json.programmeActive && !(json.items||[]).length)return;
  const paper=(json.items||[]).find(row=>row.category==='editors-pick');
  const card=el('article',null,'recognition-card recognition-main');
  card.append(el('p',"RESEARCH EDITOR'S PICK OF THE WEEK",'recognition-category'));
  if(paper){
   card.append(el('h3',paper.title),el('p',paper.byline||'Published research'));
   if(paper.summary)card.append(el('p',paper.summary.slice(0,320)));
  }else{
   card.append(el('h3','No Editor’s Pick for this edition'));
  }
  root.replaceChildren(card);
 }catch{
  // Keep the public introduction when the current selection cannot be loaded.
 }
})();
