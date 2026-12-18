(() => {
'use strict';
const content=document.getElementById('article-content');
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const inlineText=v=>esc(v).replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/\*([^*]+)\*/g,'<em>$1</em>');
const url=v=>{try{const raw=String(v||'').trim();if(!raw)return '';const u=new URL(raw,location.href);return ['http:','https:'].includes(u.protocol)&&String(v||'').trim()!=='#'?u.href:'';}catch(_){return '';}};
const cat=v=>({'Fashion':'Moda','Streetwear':'Streetwear','Design':'Design','Art & Culture':'Arte e cultura','Technology':'Tecnologia','Architecture':'Architettura','Business':'Impresa','Lifestyle':'Stili di vita','Journal':'Rivista'})[v]||v||'Rivista';
const fallbackPhotos={
Fashion:['photo-1529139574466-a303027c1d8b','photo-1483985988355-763728e1935b','photo-1490481651871-ab68de25d43d'],
Streetwear:['photo-1523398002811-999ca8dec234','photo-1529139574466-a303027c1d8b'],
Design:['photo-1497366754035-f200968a6e72','photo-1494438639946-1ebd1d20bf85'],
'Art & Culture':['photo-1513364776144-60967b0f800f','photo-1518998053901-5348d3961a04'],
Architecture:['photo-1487958449943-2429e8be8625','photo-1511818966892-d7d671e672a2'],
Technology:['photo-1518770660439-4636190af475','photo-1519389950473-47ba0277781c'],
Business:['photo-1486406146926-c627a92ad1ab'],
Lifestyle:['photo-1490481651871-ab68de25d43d','photo-1515886657613-9f3515b0c78f']
};
const imageFor=a=>{
const original=url(a.image);
if(original)return {url:original,verified:a.image_verified===true,sourceImage:true};
const choices=fallbackPhotos[a.category]||fallbackPhotos.Fashion;
const seed=String(a.title||a.id||'ATELIER').split('').reduce((n,c)=>n+c.charCodeAt(0),0);
return {url:'https://images.unsplash.com/'+choices[seed%choices.length]+'?auto=format&fit=crop&w=1600&q=85',verified:false,sourceImage:false};
};
const date=v=>{const d=new Date(v);return v&&!Number.isNaN(d.getTime())?d.toLocaleDateString('it-IT',{day:'2-digit',month:'long',year:'numeric'}).toUpperCase():'DATA NON DISPONIBILE';};
function isPublishableArticle(article){
if(!article||article.editorial_status!=='ready'||!['standard','approfondimento'].includes(article.editorial_level))return false;
const summary=String(article.editorial_summary||'').trim();
const words=(summary.match(/[\p{L}\p{N}_’'-]+/gu)||[]).length;
if(words<300||words>400||article.editorial_word_count!==words)return false;
const paragraphs=summary.split(/\n\s*\n/).map(part=>part.trim()).filter(Boolean);
if(paragraphs.length<4||paragraphs.length>5)return false;
if(paragraphs.some(part=>(part.match(/[\p{L}\p{N}_’'-]+/gu)||[]).length<10||(part.match(/[\p{L}\p{N}_’'-]+/gu)||[]).length>160))return false;
if(paragraphs.some(part=>/^(?:#{1,6}\s|[-*]\s|\d+[.)]\s)/.test(part)))return false;
const marked=[];
paragraphs.forEach((part,index)=>{for(const match of part.matchAll(/\*\*([^*]+)\*\*/g))marked.push({index,sentence:match[1].trim()});});
if(marked.length!==1||marked[0].index!==2)return false;
return marked[0].sentence.length>=15&&marked[0].sentence.length<=220&&/[.!?]$/.test(marked[0].sentence);
}
function compactText(value,maxWords=105){
const clean=String(value||'').replace(/\s+/g,' ').trim();if(!clean)return '';
const sentences=clean.match(/[^.!?]+[.!?]+|[^.!?]+$/g)||[clean];const chosen=[];let count=0;
for(const sentence of sentences){const words=sentence.trim().split(/\s+/);if(count&&count+words.length>maxWords)break;chosen.push(sentence.trim());count+=words.length;if(count>=maxWords)break;}
let result=chosen.join(' ');if(result.length<clean.length)result=result.replace(/[,:;\s]+$/,'')+'…';return result;
}
function editorialParagraphs(value){
const parts=String(value||'').trim().split(/\n\s*\n/).map(part=>part.trim()).filter(Boolean);
const highlightIndex=parts.length>=3?2:Math.max(0,parts.length-1);
return parts.map((part,index)=>{
if(index!==highlightIndex)return '<p>'+inlineText(part)+'</p>';
if(/\*\*[^*]+\*\*/.test(part))return '<p>'+inlineText(part)+'</p>';
const match=part.match(/^(.+?[.!?])(?=\s|$)([\s\S]*)$/);
if(!match)return '<p><strong>'+inlineText(part)+'</strong></p>';
return '<p><strong>'+inlineText(match[1])+'</strong>'+inlineText(match[2])+'</p>';
}).join('');
}
function fail(msg){content.innerHTML='<p class="eyebrow">ATELIER / ARCHIVIO</p><h1 class="detail-title">Articolo non disponibile.</h1><p class="detail-excerpt">'+esc(msg)+'</p><a class="text-link" href="./">TORNA ALLA RIVISTA ↗</a>';}
function render(a){
const source=a.source||'Editore non identificato', category=cat(a.category), published=date(a.date), imageInfo=imageFor(a), image=imageInfo.url;
const photo=image?'<figure class="detail-figure"><img src="'+esc(image)+'" alt="'+esc(a.title||'Immagine editoriale ATELIER')+'" referrerpolicy="no-referrer" onerror="this.closest(\'.detail-figure\').classList.add(\'image-unavailable\');this.remove()"><figcaption>'+(imageInfo.verified?'Immagine verificata tecnicamente · ':imageInfo.sourceImage?'Immagine della fonte, non verificata · ':'Immagine illustrativa · ')+esc(source)+'</figcaption></figure>':'<div class="detail-no-image">IMMAGINE EDITORIALE NON DISPONIBILE</div>';
const editorial=String(a.editorial_summary||'').trim();
const sourceText=String(a.excerpt||'').trim();
const mainText=editorial?editorialParagraphs(editorial):'<p class="detail-muted">La redazione sta preparando il testo editoriale. Per correttezza, non viene mostrato un estratto della fonte come se fosse un articolo completo.</p>';
const summary='<section class="detail-section editorial-summary"><p class="eyebrow">'+(editorial?'ATELIER · LA NOTIZIA':'ATELIER · IN PREPARAZIONE')+'</p><div class="detail-excerpt">'+mainText+'</div></section>';
const sourceUrl=url(a.url);
const articleId=String(a.id||a.url||'');
content.innerHTML='<div class="article-action-bar"><button type="button" class="detail-back article-inline-back" id="article-inline-back" aria-label="Torna all’elenco delle notizie" title="Torna all’elenco delle notizie">←</button><div class="article-action-group"><button type="button" class="like-article" data-like-article="'+esc(articleId)+'" aria-pressed="false"><span class="like-heart" aria-hidden="true">♥</span> <span data-like-count="'+esc(articleId)+'">0</span> MI PIACE</button><button type="button" class="save-article" data-save-article="'+esc(articleId)+'" aria-label="Salva articolo nei preferiti" aria-pressed="false"><svg class="save-bookmark-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 3.5h12v17l-6-4-6 4z"/></svg> SALVA NEI PREFERITI</button></div></div><div class="detail-topline"><span>'+esc(category.toLocaleUpperCase('it'))+'</span><span>'+esc(published)+'</span></div><h1 class="detail-title">'+esc(a.title||'Senza titolo')+'</h1>'+(a.author?'<p class="detail-byline">A cura di '+esc(a.author)+'</p>':'')+photo+summary+'<div class="detail-metadata"><span>EDITORE</span><strong>'+esc(source)+'</strong><span>DATA DI PUBBLICAZIONE</span><strong>'+esc(published)+'</strong><span>CATEGORIA</span><strong>'+esc(category)+'</strong>'+(a.language?'<span>LINGUA</span><strong>'+esc(String(a.language).toLocaleUpperCase('it'))+'</strong>':'')+'</div><section class="detail-sources"><p class="eyebrow">FONTI E ATTRIBUZIONI</p><p><strong>'+esc(source)+'</strong> · Fonte originale del contenuto e delle informazioni riportate in questa scheda.</p>'+(sourceUrl?'<a class="text-link" href="'+esc(sourceUrl)+'" target="_blank" rel="noopener noreferrer">CONSULTA LA FONTE ORIGINALE ↗</a>':'<p class="detail-muted">Collegamento alla fonte non disponibile.</p>')+'<p class="detail-muted">Le fotografie contrassegnate come verificate provengono dai metadati della fonte e hanno superato i controlli tecnici. Le immagini illustrative sono alternative visive e non documentano necessariamente il fatto narrato.</p></section>';
document.title=(a.title||'Articolo')+' — ATELIER';
const description=(a.excerpt||a.title||'Articolo ATELIER').slice(0,155);
document.querySelector('meta[name="description"]').content=description;
const canonical=document.querySelector('link[rel="canonical"]');
if(canonical)canonical.href=location.href;
const ogTitle=document.querySelector('meta[property="og:title"]');
if(ogTitle)ogTitle.content=(a.title||'Articolo')+' — ATELIER';
const ogDescription=document.querySelector('meta[property="og:description"]');
if(ogDescription)ogDescription.content=description;
const ogUrl=document.querySelector('meta[property="og:url"]');
if(ogUrl)ogUrl.content=location.href;
let ogImage=document.querySelector('meta[property="og:image"]');
if(imageInfo.sourceImage&&imageInfo.verified){if(!ogImage){ogImage=document.createElement('meta');ogImage.setAttribute('property','og:image');document.head.appendChild(ogImage);}ogImage.content=image;}else ogImage?.remove();
document.getElementById('article-number').textContent=category.toLocaleUpperCase('it');
document.dispatchEvent(new Event('atelier:article-rendered'));
}
async function init(){
const id=new URLSearchParams(location.search).get('id');
if(!id){fail('Apri un articolo dalla homepage o dalla ricerca.');return;}
try{const r=await fetch('./data/articles.json',{cache:'no-store'});if(!r.ok)throw new Error('Archivio momentaneamente non raggiungibile.');const data=await r.json();if(data.archive_status!=='active')throw new Error('L’archivio editoriale è temporaneamente non disponibile.');const a=(data.articles||[]).find(item=>(item.id||item.url)===id);if(!a)throw new Error('Questo contenuto potrebbe essere stato rimosso o aggiornato.');if(!isPublishableArticle(a))throw new Error('Testo non pubblicato: non ha superato i controlli editoriali ATELIER.');render(a);renderRelated(a,data.articles||[]);}
catch(e){fail(e.message||'Errore durante il caricamento.');}
}
function renderRelated(current,items){
  const valid=items.filter(item=>item&&item!==current&&isPublishableArticle(item)&&(item.id||item.url));
  const related=valid.sort((a,b)=>(Number(b.category===current.category)-Number(a.category===current.category))||((Date.parse(b.date)||0)-(Date.parse(a.date)||0))).slice(0,3);
  if(!related.length)return;
  const section=document.createElement('section');section.className='related-stories';section.setAttribute('aria-labelledby','related-heading');
  section.innerHTML='<h2 id="related-heading">Continua a leggere.</h2><div class="related-list">'+related.map(item=>'<a href="./article.html?id='+encodeURIComponent(item.id||item.url)+'"><small>'+esc(cat(item.category))+' · '+esc(date(item.date))+'</small>'+esc(item.title||'Senza titolo')+'</a>').join('')+'</div>';
  content.appendChild(section);
}
function returnToArticleOrigin(){
  let origin='';
  try{origin=sessionStorage.getItem('atelier-article-origin')||'';sessionStorage.setItem('atelier-restore-reading','1');}catch(_){}
  const previous=document.referrer;
  if(previous){try{const ref=new URL(previous);if(ref.origin===location.origin&&history.length>1){history.back();return;}}catch(_){}}
  if(origin&&origin.startsWith('/')){try{const target=new URL(origin,location.origin);if(target.origin===location.origin){location.href=target.href;return;}}catch(_){}}
  location.href='./#latest';
}
document.addEventListener('click',event=>{if(event.target.closest?.('#article-inline-back,#article-back'))returnToArticleOrigin();});
init();
})();