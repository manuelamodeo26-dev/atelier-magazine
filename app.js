(() => {
  'use strict';
  const $ = (selector, root=document) => root.querySelector(selector);
  const grid=$('#story-grid'), empty=$('#empty-state'), count=$('#story-count');
  const filters=$('#filters');
  const searchDialog=$('#search-dialog'), searchInput=$('#search-input'), searchResults=$('#search-results');
  let articles=[], activeFilter='Tutti', showAll=false, loadFailed=false;
  const escapeHTML=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function safeURL(value){
    if(typeof value!=='string'||!value.trim()||value.trim()==='#') return '';
    try { const url=new URL(value.trim(),location.href); return ['http:','https:'].includes(url.protocol)?url.href:''; }
    catch (_) { return ''; }
  }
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
  function imageFor(article){
    const original=safeURL(article.image);
    if(original)return {url:original,verified:article.image_verified===true,sourceImage:true};
    const category=categoryOf(article.category);
    const choices=fallbackPhotos[category]||fallbackPhotos.Fashion;
    const seed=String(article.title||article.id||'ATELIER').split('').reduce((sum,char)=>sum+char.charCodeAt(0),0);
    const photo=choices[seed%choices.length];
    return {url:'https://images.unsplash.com/'+photo+'?auto=format&fit=crop&w=1400&q=82',verified:false,sourceImage:false};
  }
  function categoryOf(value){
    const c=String(value||'').trim().toLowerCase();
    if(c==='culture'||c==='art'||c==='art & culture'||c==='art and culture') return 'Art & Culture';
    if(c==='tech'||c==='technology'||c==='tecnologia') return 'Technology';
    if(c==='architecture'||c==='business'||c==='lifestyle'||c==='streetwear'||c==='fashion'||c==='design') return c.charAt(0).toUpperCase()+c.slice(1);
    return value||'Rivista';
  }
  function categoryLabel(value){
    return ({Fashion:'Moda', 'Art & Culture':'Arte e cultura', Technology:'Tecnologia', Architecture:'Architettura', Business:'Impresa', Lifestyle:'Stili di vita', Design:'Design', Streetwear:'Streetwear', Journal:'Rivista'})[categoryOf(value)] || categoryOf(value);
  }
  function formatDate(value){
    if(!value) return 'DATA NON DISPONIBILE';
    const date=new Date(value);
    return Number.isNaN(date.getTime())?'DATA NON DISPONIBILE':date.toLocaleDateString('it-IT',{day:'2-digit',month:'short',year:'numeric'}).toUpperCase();
  }
  function isPublishableArticle(article){
    if(!article||article.editorial_status!=='ready'||!['standard','approfondimento'].includes(article.editorial_level))return false;
    const summary=String(article.editorial_summary||'').trim();
    const words=(summary.match(/[\p{L}\p{N}_’'-]+/gu)||[]).length;
    if(words<300||words>400||article.editorial_word_count!==words)return false;
    const paragraphs=summary.split(/\n\s*\n/).map(part=>part.trim()).filter(Boolean);
    if(paragraphs.length<4||paragraphs.length>5)return false;
    const paragraphWords=paragraphs.map(part=>(part.match(/[\p{L}\p{N}_’'-]+/gu)||[]).length);
    if(paragraphWords.some(count=>count<10||count>160))return false;
    if(paragraphs.some(part=>/^(?:#{1,6}\s|[-*]\s|\d+[.)]\s)/.test(part)))return false;
    const marked=[];
    paragraphs.forEach((part,index)=>{
      for(const match of part.matchAll(/\*\*([^*]+)\*\*/g))marked.push({index,sentence:match[1].trim()});
    });
    if(marked.length!==1||marked[0].index!==2)return false;
    const sentence=marked[0].sentence;
    return sentence.length>=15&&sentence.length<=220&&/[.!?]$/.test(sentence);
  }
  function card(article,index){
    const imageInfo=imageFor(article), image=imageInfo.url;
    const category=categoryOf(article.category);
    const visual=image
      ?'<div class="article-image"><img src="'+escapeHTML(image)+'" alt="'+escapeHTML(article.title||'Immagine editoriale ATELIER')+'" loading="lazy" decoding="async" referrerpolicy="no-referrer" onerror="this.closest(\'.article-image\').classList.add(\'image-unavailable\');this.remove()"><span class="image-verified '+(imageInfo.verified?'':'image-illustrative')+'">'+(imageInfo.verified?'IMMAGINE VERIFICATA TECNICAMENTE':imageInfo.sourceImage?'IMMAGINE DELLA FONTE · NON VERIFICATA':'IMMAGINE ILLUSTRATIVA')+'</span></div>'
      :'<div class="story-placeholder '+(index%3===0?'placeholder-red':index%3===1?'placeholder-cream':'placeholder-black')+'"><span>'+escapeHTML(categoryLabel(category).toLocaleUpperCase('it'))+'<br>ATELIER</span><b>A/'+String(index+1).padStart(2,'0')+'</b></div>';
    const preview=String(article.editorial_summary||'').replace(/\*\*/g,'').trim();
    const teaser=preview?(preview.length>155?preview.slice(0,152).replace(/\s+\S*$/,'').trimEnd()+'…':preview):'La fonte non mette a disposizione un estratto editoriale.';
    const articleId=article.id||article.url||String(index);
    return '<article class="story-card'+(index===0?' feature-card':'')+'"><a class="story-card-link" href="./article.html?id='+encodeURIComponent(articleId)+'" aria-label="Apri la notizia: '+escapeHTML(article.title||'Senza titolo')+'">'+visual+'<div class="story-meta">'+escapeHTML(categoryLabel(category))+' · '+formatDate(article.date)+' · '+escapeHTML(article.source||'Fonte non indicata')+'</div><h3>'+escapeHTML(article.title||'Senza titolo')+'</h3><p class="story-card-summary"><span>IN BREVE</span>'+escapeHTML(teaser)+'</p></a><div class="story-card-actions"><button type="button" class="like-article" data-like-article="'+escapeHTML(articleId)+'" aria-label="Mi piace" aria-pressed="false"><span class="like-heart" aria-hidden="true">♥</span> <span data-like-count="'+escapeHTML(articleId)+'">0</span></button><button type="button" class="save-article" data-save-article="'+escapeHTML(articleId)+'" aria-label="Salva articolo nei preferiti" aria-pressed="false"><svg class="save-bookmark-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 3.5h12v17l-6-4-6 4z"/></svg> SALVA</button></div></article>';
  }
  function articleDetail(article){
    const imageInfo=imageFor(article), image=imageInfo.url;
    const date=formatDate(article.date);
    const category=categoryLabel(article.category);
    const source=article.source||'Editore non identificato';
    const author=article.author?'<p class="detail-byline">A cura di '+escapeHTML(article.author)+'</p>':'';
    const editorial=String(article.editorial_summary||'').trim();
    const formatEditorialParagraph=value=>String(value).split(/\*\*([^*]+)\*\*/g).map((part,index)=>index%2?'<strong>'+escapeHTML(part)+'</strong>':escapeHTML(part)).join('');
    const editorialHtml=editorial
      ?'<section class="detail-section editorial-summary"><p class="eyebrow">IL RACCONTO ATELIER · '+(article.editorial_level==='approfondimento'?'APPROFONDIMENTO':'NOTIZIA')+'</p>'+editorial.split(/\n\s*\n/).map(p=>'<p class="detail-excerpt">'+formatEditorialParagraph(p)+'</p>').join('')+'</section>'
      :'';
    const sourceExcerpt=article.excerpt
      ?'<section class="detail-section"><p class="eyebrow">'+(editorial?'DESCRIZIONE DELLA FONTE':'IL RACCONTO DELLA FONTE')+'</p><p class="detail-excerpt">'+escapeHTML(article.excerpt)+'</p></section>'
      :'';
    const excerpt=editorialHtml+sourceExcerpt||(editorial?'':'<section class="detail-section"><p class="eyebrow">SINTESI FORNITA DALLA FONTE</p><p class="detail-muted">La fonte non mette a disposizione una descrizione più ampia. ATELIER non aggiunge dettagli non verificati.</p></section>');
    const photo=image
      ?'<figure class="detail-figure"><img src="'+escapeHTML(image)+'" alt="'+escapeHTML(article.title||'Immagine editoriale ATELIER')+'" referrerpolicy="no-referrer" onerror="this.closest(\'.detail-figure\').classList.add(\'image-unavailable\');this.remove()"><figcaption>'+(imageInfo.verified?'Immagine verificata tecnicamente · ':imageInfo.sourceImage?'Immagine della fonte, non verificata · ':'Immagine illustrativa · ')+escapeHTML(source)+'</figcaption></figure>'
      :'<div class="detail-no-image">IMMAGINE NON DISPONIBILE O NON VERIFICATA</div>';
    const sourceUrl=safeURL(article.url);
    const sourceBlock='<section class="detail-sources"><p class="eyebrow">FONTI E ATTRIBUZIONI</p><p><strong>'+escapeHTML(source)+'</strong> · Fonte originale del contenuto e delle informazioni riportate in questa scheda.</p>'+(sourceUrl?'<a class="text-link" href="'+escapeHTML(sourceUrl)+'" target="_blank" rel="noopener noreferrer">CONSULTA LA FONTE ORIGINALE ↗</a>':'<p class="detail-muted">Collegamento alla fonte non disponibile.</p>')+'<p class="detail-muted">Le fotografie contrassegnate come verificate provengono dai metadati della fonte e hanno superato i controlli tecnici. Le immagini illustrative sono alternative visive e non documentano necessariamente il fatto narrato.</p></section>';
    return '<div class="detail-topline"><span>'+escapeHTML(category.toLocaleUpperCase('it'))+'</span><span>'+escapeHTML(date)+'</span></div><h2 class="detail-title">'+escapeHTML(article.title||'Senza titolo')+'</h2>'+author+photo+excerpt+'<div class="detail-metadata"><span>EDITORE</span><strong>'+escapeHTML(source)+'</strong><span>DATA DI PUBBLICAZIONE</span><strong>'+escapeHTML(date)+'</strong><span>CATEGORIA</span><strong>'+escapeHTML(category)+'</strong>'+(article.language?'<span>LINGUA</span><strong>'+escapeHTML(String(article.language).toLocaleUpperCase('it'))+'</strong>':'')+'</div>'+sourceBlock;
  }
  function openArticle(identifier){
    const article=articles.find(item=>(item.id||item.url)===identifier);
    if(!article)return;
    let dialog=$('#article-dialog');
    if(!dialog){
      dialog=document.createElement('dialog');
      dialog.id='article-dialog';
      dialog.className='article-dialog';
      dialog.innerHTML='<article id="article-detail-content"></article>';
      document.body.appendChild(dialog);
    }
    $('#article-detail-content',dialog).innerHTML=articleDetail(article);
    if(!dialog.open)dialog.showModal();
    dialog.scrollTop=0;
  }
  function visibleArticles(){
    return articles.filter(a=>activeFilter==='Tutti'||categoryOf(a.category)===activeFilter);
  }
  function render(){
    const visible=visibleArticles(), list=showAll?visible:visible.slice(0,9);
    grid.innerHTML=list.map(card).join('');
    grid.classList.toggle('is-compact-selection',list.length===4||list.length===2);
    empty.hidden=list.length!==0;
    empty.textContent=loadFailed?'Archivio temporaneamente non disponibile. Riprova tra poco.':activeFilter!=='Tutti'?'Non ci sono ancora articoli in questa sezione. Seleziona un altro argomento.':'La nuova selezione editoriale è in preparazione. Le prime storie arriveranno presto.';
    count.textContent=loadFailed?'ARCHIVIO TEMPORANEAMENTE NON DISPONIBILE':visible.length+' '+(visible.length===1?'ARTICOLO':'ARTICOLI')+' · '+categoryLabel(activeFilter).toLocaleUpperCase('it');
    $('#show-more').hidden=visible.length<=9;
    $('#show-more').textContent=showAll?'MOSTRA MENO ↑':'MOSTRA TUTTI GLI ARTICOLI ↗';
    $('#show-more').setAttribute('aria-expanded',String(showAll));
    document.dispatchEvent(new Event('atelier:articles-rendered'));
  }
  let maintenanceEnabled=false,adminMaintenanceAccess=window.ATELIER_ADMIN_ACCESS===true;
  function applyMaintenanceVisibility(){
    const screen=document.getElementById('maintenance-screen');
    if(!screen)return;
    const visible=maintenanceEnabled&&!adminMaintenanceAccess;
    screen.hidden=!visible;
    document.body.classList.toggle('is-maintenance',visible);
    Array.from(document.body.children).forEach(child=>{
      if(child===screen)return;
      if(visible)child.setAttribute('inert','');
      else child.removeAttribute('inert');
    });
  }
  function setMaintenanceMode(enabled){
    maintenanceEnabled=Boolean(enabled);
    applyMaintenanceVisibility();
  }
  window.ATELIER_SET_ADMIN_ACCESS=isAdmin=>{
    adminMaintenanceAccess=isAdmin===true;
    window.ATELIER_ADMIN_ACCESS=adminMaintenanceAccess;
    applyMaintenanceVisibility();
  };
  document.addEventListener('atelier:admin-access',event=>{
    window.ATELIER_SET_ADMIN_ACCESS?.(event.detail?.isAdmin===true);
  });
  async function loadArticles(){
    try{
      const response=await fetch('./data/articles.json',{cache:'no-store'});
      if(!response.ok) throw new Error('Archivio non disponibile ('+response.status+')');
      const data=await response.json();
      if(!data||!Array.isArray(data.articles)) throw new Error('Formato archivio non valido');
      if(data.archive_status!=='active'){
        articles=[];
        loadFailed=false;
        if(data.archive_status==='quality_hold'){
          setMaintenanceMode(false);
          render();
        }else{
          setMaintenanceMode(true);
        }
        return;
      }
      setMaintenanceMode(false);
      articles=data.articles.filter(a=>a&&typeof a.title==='string'&&a.title.trim()&&isPublishableArticle(a)).map(a=>({...a,category:categoryOf(a.category)}));
      loadFailed=false;
    }catch(error){
      console.warn('ATELIER: impossibile caricare le notizie.',error);
      articles=[];
      loadFailed=true;
      setMaintenanceMode(false);
      render();
      return;
    }
    const latestArticle=[...articles].sort((a,b)=>new Date(b.date||0)-new Date(a.date||0))[0];
    const latestImage=latestArticle&&safeURL(latestArticle.image);
    const heroLetter=$('.hero-art-letter');
    if(heroLetter&&latestImage){
      const heroImage=new Image();
      heroImage.referrerPolicy='no-referrer';
      heroImage.onload=()=>{heroLetter.style.backgroundImage='url('+JSON.stringify(latestImage)+')';heroLetter.classList.add('has-latest-image');};
      heroImage.src=latestImage;
    }
    render();
  }
  document.addEventListener('click',event=>{
    const link=event.target.closest?.('.story-card-link[href*="article.html"]');
    if(!link)return;
    try{
      sessionStorage.setItem('atelier-article-origin',location.pathname+location.search+location.hash);
      sessionStorage.setItem('atelier-article-scroll',String(window.scrollY));
    }catch(_){}
  },true);
  filters.addEventListener('click',event=>{
    const button=event.target.closest('[data-filter]');
    if(!button)return;
    activeFilter=button.dataset.filter; showAll=false;
    filters.querySelectorAll('.filter-chip').forEach(el=>{const active=el===button;el.classList.toggle('active',active);el.setAttribute('aria-pressed',String(active));});
    render();
  });
  document.querySelectorAll('[data-jump-filter]').forEach(link=>link.addEventListener('click',()=>{
    activeFilter=link.dataset.jumpFilter; showAll=false;
    filters.querySelectorAll('.filter-chip').forEach(el=>{const active=el.dataset.filter===activeFilter;el.classList.toggle('active',active);el.setAttribute('aria-pressed',String(active));});
    render();
  }));
  $('#show-more').addEventListener('click',()=>{showAll=!showAll;render();});
  const normalizeSearchText=value=>String(value??'')
    .normalize('NFD').replace(/[\u0300-\u036f]/g,'')
    .toLocaleLowerCase('it')
    .replace(/[’']/g,' ')
    .replace(/[^\p{L}\p{N}]+/gu,' ')
    .trim();
  const searchIndex=article=>{
    const title=normalizeSearchText(article.title);
    const category=normalizeSearchText(categoryLabel(article.category));
    const source=normalizeSearchText(article.source);
    const excerpt=normalizeSearchText(article.excerpt);
    const summary=normalizeSearchText(article.editorial_summary);
    const language=normalizeSearchText(article.language);
    const date=normalizeSearchText([article.date,formatDate(article.date)].join(' '));
    return {title,category,source,excerpt,summary,language,date,all:[title,category,source,excerpt,summary,language,date].join(' ')};
  };
  function searchArticles(query){
    const normalized=normalizeSearchText(query);
    if(!normalized)return [];
    const terms=[...new Set(normalized.split(/\s+/).filter(term=>term.length>1))];
    if(!terms.length)return [];
    return articles.map((article,index)=>{
      const fields=searchIndex(article);
      const matched=terms.filter(term=>fields.all.includes(term));
      if(matched.length!==terms.length)return null;
      let score=0;
      for(const term of terms){
        if(fields.title===term)score+=16;
        else if(fields.title.startsWith(term))score+=10;
        else if(fields.title.includes(term))score+=8;
        if(fields.category.includes(term))score+=5;
        if(fields.source.includes(term))score+=4;
        if(fields.excerpt.includes(term))score+=3;
        if(fields.summary.includes(term))score+=2;
        if(fields.date.includes(term))score+=1;
      }
      return {article,index,score,date:new Date(article.date||0).getTime()||0};
    }).filter(Boolean).sort((a,b)=>b.score-a.score||b.date-a.date||a.index-b.index);
  }
  function renderSearchResults(){
    const query=searchInput.value.trim();
    if(!query){
      searchResults.innerHTML='<p class="search-hint">Cerca per titolo, designer, brand, categoria, fonte o argomento.</p>';
      return;
    }
    const found=searchArticles(query);
    if(!found.length){
      searchResults.innerHTML='<p class="search-empty">Nessun risultato per <strong>“'+escapeHTML(query)+'”</strong>. Prova con un termine più generico o controlla la scrittura.</p>';
      return;
    }
    const visible=found.slice(0,20);
    searchResults.innerHTML='<p class="search-count">'+found.length+' '+(found.length===1?'risultato':'risultati')+(found.length>20?' · primi 20 mostrati':'')+'</p>'+visible.map(({article})=>{
      const id=article.id||article.url||'';
      const preview=String(article.editorial_summary||'').replace(/\s+/g,' ').trim();
      const teaser=preview?(preview.length>180?preview.slice(0,177).trimEnd()+'…':preview):'Apri la notizia per leggere il contenuto.';
      return '<a class="search-result" href="./article.html?id='+encodeURIComponent(id)+'"><small>'+escapeHTML(categoryLabel(article.category))+' · '+formatDate(article.date)+' · '+escapeHTML(article.source||'Fonte non indicata')+'</small><h4>'+escapeHTML(article.title)+'</h4><p>'+escapeHTML(teaser)+'</p><span class="search-result-cta">APRI ARTICOLO ↗</span></a>';
    }).join('');
  }
  $('#search-open').addEventListener('click',()=>{
    if(!searchDialog.open)searchDialog.showModal();
    renderSearchResults();
    requestAnimationFrame(()=>searchInput.focus());
  });
  searchInput.addEventListener('input',renderSearchResults);
  searchDialog.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&searchDialog.open){
      event.preventDefault();
      searchDialog.close();
    }
  });
  searchDialog.addEventListener('click',event=>{
    if(event.target===searchDialog)searchDialog.close();
  });
  searchDialog.addEventListener('close',()=>{
    searchInput.value='';
    searchResults.innerHTML='';
  });
  // Ticker editoriale: aggiorna i temi dalle ultime pubblicazioni online e ruota una selezione casuale.
  function initEditorialTicker(){
    const track=$('#ticker-track');
    if(!track)return;
    const fallback=[
      'HAUTE COUTURE','PRÊT-À-PORTER','STREETWEAR','SNEAKER CULTURE','RUNWAY','FASHION WEEK',
      'TAILORING','SILHOUETTE','TEXTILE INNOVATION','MATERIALI RICICLATI','CRAFTSMANSHIP',
      'DESIGN CONTEMPORANEO','INDUSTRIAL DESIGN','COLLECTIBLE DESIGN','FURNITURE',
      'ARCHITETTURA','INTERIOR DESIGN','SPATIAL DESIGN','ART & CULTURE','CREATIVE DIRECTION',
      'BRAND IDENTITY','EMERGING DESIGNERS','LUXURY BUSINESS','FASHION BUSINESS',
      'COLLABORATIONS','VISUAL CULTURE','SOSTENIBILITÀ','CIRCULAR DESIGN','NEW MATERIALS',
      'SCULPTURAL FORMS','OBJECT CULTURE','DIGITAL FASHION','INNOVAZIONE'
    ];
    const rules=[
      [/fashion|couture|runway|collection|designer|tailor|garment|apparel|wardrobe|fashion week/i,['MODA','RUNWAY','COLLEZIONI','TAILORING','SILHOUETTE','FASHION WEEK']],
      [/streetwear|sneaker|skate|trainer|footwear|shoe|boot/i,['STREETWEAR','SNEAKER CULTURE','FOOTWEAR','SPORTSTYLE','URBAN CULTURE']],
      [/design|object|product|industrial|chair|lamp|lighting/i,['DESIGN CONTEMPORANEO','INDUSTRIAL DESIGN','OBJECT CULTURE','PRODUCT DESIGN','COLLECTIBLE DESIGN']],
      [/architecture|architect|building|pavilion|interior|space|furniture|home/i,['ARCHITETTURA','INTERIOR DESIGN','FURNITURE','SPATIAL DESIGN','DESIGN DEGLI INTERNI']],
      [/art|artist|exhibition|gallery|museum|culture|creative/i,['ARTE CONTEMPORANEA','ART & CULTURE','VISUAL CULTURE','CREATIVE DIRECTION']],
      [/material|textile|fabric|craft|sustainab|recycl|circular|innovation/i,['RICERCA TESSILE','NEW MATERIALS','CRAFTSMANSHIP','CIRCULAR DESIGN','MATERIALI INNOVATIVI']],
      [/brand|business|retail|store|collab|collaboration|launch/i,['BRAND IDENTITY','FASHION BUSINESS','COLLABORATIONS','RETAIL CULTURE','EMERGING BRANDS']]
    ];
    let available=[...fallback], paused=false;
    const toggle=$('#ticker-toggle');
    toggle?.addEventListener('click',()=>{paused=!paused;track.classList.toggle('is-paused',paused);toggle.setAttribute('aria-pressed',String(paused));toggle.setAttribute('aria-label',paused?'Riprendi i temi in rotazione':'Metti in pausa i temi in rotazione');toggle.textContent=paused?'▶':'Ⅱ';});
    function shuffle(items){
      const result=[...items];
      for(let i=result.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[result[i],result[j]]=[result[j],result[i]];}
      return result;
    }
    function render(){
      if(paused)return;
      const chosen=shuffle(available).slice(0,10);
      let signature=chosen.join('|');
      try{
        const previous=sessionStorage.getItem('atelier-ticker-last');
        if(signature===previous){chosen.push(chosen.shift());signature=chosen.join('|');}
        sessionStorage.setItem('atelier-ticker-last',signature);
      }catch(_){}
      const sequence=chosen.map(term=>'<span>'+escapeHTML(term)+'</span> <b aria-hidden="true">✳</b>').join(' ');
      track.innerHTML='<span class="ticker-sequence">'+sequence+'</span><span class="ticker-sequence" aria-hidden="true">'+sequence+'</span>';
    }
    async function loadOnlineTerms(){
      const feeds=['https://hypebeast.com/feed','https://www.dezeen.com/feed/'];
      const requests=feeds.map(feed=>{
        const url='https://api.rss2json.com/v1/api.json?count=40&rss_url='+encodeURIComponent(feed);
        return fetch(url,{signal:AbortSignal.timeout(7000),cache:'no-store'}).then(response=>{
          if(!response.ok)throw new Error('Feed non disponibile');
          return response.json();
        });
      });
      const results=await Promise.allSettled(requests);
      const titles=results.flatMap(result=>result.status==='fulfilled'&&Array.isArray(result.value.items)?result.value.items.map(item=>String(item.title||'')) : []);
      const onlineTerms=[];
      for(const title of titles){
        for(const [pattern,terms] of rules){
          if(pattern.test(title))onlineTerms.push(...terms);
        }
      }
      const unique=[...new Set(onlineTerms)];
      if(unique.length>=6)available=unique;
      else available=[...new Set([...unique,...fallback])];
      render();
    }
    render();
    loadOnlineTerms().catch(()=>{available=[...fallback];render();});
    window.setInterval(render,45000);
  }
  initEditorialTicker();
  const today=$('#today-label');
  if(today)today.textContent=new Date().toLocaleDateString('it-IT',{day:'2-digit',month:'long',year:'numeric'}).toUpperCase()+' · ITALIA';
  filters.querySelectorAll('[data-filter]').forEach(el=>el.setAttribute('aria-pressed',String(el.dataset.filter==='Tutti')));
  loadArticles();
  if('serviceWorker' in navigator && location.protocol==='https:'){
    window.addEventListener('load',()=>navigator.serviceWorker.register('./sw.js').catch(error=>console.warn('ATELIER: service worker non registrato.',error)));
  }
})();