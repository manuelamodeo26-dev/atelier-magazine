(() => {
  'use strict';
  const cfg = window.ATELIER_SUPABASE || {};
  const configured = /^https:\/\/[a-z0-9-]+\.supabase\.co$/.test(cfg.url || '') &&
    typeof cfg.anonKey === 'string' && cfg.anonKey.length > 20 &&
    !cfg.url.includes('INSERISCI') && !cfg.anonKey.includes('INSERISCI');
  const categories = ['Fashion','Design','Art & Culture','Technology','Architecture','Business','Lifestyle'];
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
  const labels = {'Fashion':'Moda','Streetwear':'Streetwear','Design':'Design','Art & Culture':'Arte e cultura','Technology':'Tecnologia','Architecture':'Architettura','Business':'Impresa','Lifestyle':'Stili di vita'};
  let client=null, user=null, avatarUrl='', saved=new Set(), savedRecords=new Map(), liked=new Set(), likeCounts=new Map(), preferred=categories.slice(), articles=[];
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const $=(s,r=document)=>r.querySelector(s);
  const safeURL=v=>{try{const raw=String(v||'').trim();if(!raw||raw==='#')return '';const u=new URL(raw,location.href);return ['http:','https:'].includes(u.protocol)?u.href:'';}catch(_){return '';}};
  function mount(){
    const header=$('.site-header');
    if(header && !$('#account-open') && !header.querySelector('.community-header-actions,.hub-header-actions')){
      const b=document.createElement('button'); b.id='account-open'; b.className='search-open account-open'; b.type='button'; b.setAttribute('aria-controls','account-dialog'); b.setAttribute('aria-haspopup','dialog'); b.setAttribute('aria-label','Accedi'); b.title='Accedi'; b.textContent='ACCEDI ↗';
      const nav=header.querySelector('.main-nav');
      if(document.body.classList.contains('magazine-home')&&nav)header.insertBefore(b,nav);else header.appendChild(b);
    }
    if(!$('#account-dialog')){
      const d=document.createElement('dialog'); d.id='account-dialog'; d.className='search-dialog account-dialog'; d.setAttribute('aria-labelledby','account-heading'); d.setAttribute('aria-describedby','account-status');
      d.innerHTML='<form method="dialog"><button class="dialog-close" type="submit" aria-label="Chiudi">×</button></form><p class="eyebrow">ATELIER / ACCOUNT</p><h2 id="account-heading" class="account-heading">Il tuo spazio.</h2><div class="hub-auth-switch"><button type="button" class="outline-button is-active" data-account-view="login">ACCEDI</button><button type="button" class="outline-button" data-account-view="signup">REGISTRATI</button></div><p id="account-status" class="account-status" role="status" aria-live="polite">Accedi con email e password.</p><form id="account-login-form" class="account-form"><label for="account-login-email">Email</label><input id="account-login-email" type="email" autocomplete="email" required placeholder="Inserisci la tua email"><label for="account-login-password">Password</label><input id="account-login-password" type="password" autocomplete="current-password" minlength="8" required placeholder="Almeno 8 caratteri"><label class="auth-remember"><input id="account-remember" type="checkbox"> Ricordami su questo dispositivo</label><button class="outline-button" type="submit">ACCEDI</button></form><form id="account-signup-form" class="account-form" hidden><label for="account-signup-nickname">Nickname</label><input id="account-signup-nickname" type="text" minlength="3" maxlength="20" pattern="[A-Za-z0-9_]{3,20}" autocomplete="nickname" required placeholder="Es. Atelier_01"><label for="account-signup-email">Email</label><input id="account-signup-email" type="email" autocomplete="email" required placeholder="Inserisci la tua email"><label for="account-signup-password">Password</label><input id="account-signup-password" type="password" autocomplete="new-password" minlength="12" required placeholder="Almeno 12 caratteri"><button class="outline-button" type="submit">CREA ACCOUNT</button></form><div id="account-tools" hidden><div class="account-session-setting"><label for="account-remember-setting"><input id="account-remember-setting" type="checkbox"> Mantieni l’accesso su questo dispositivo</label><p>Se disattivato, l’accesso termina quando chiudi la scheda o la finestra del browser.</p></div><h3>Il mio feed</h3><p class="account-help">Scegli gli argomenti che vuoi vedere nel tuo feed personale.</p><div id="account-categories" class="account-categories"></div><button id="save-preferences" class="outline-button" type="button">SALVA PREFERENZE</button><button id="account-logout" class="outline-button" type="button">ESCI DALL’ACCOUNT</button></div><p id="account-message" class="account-message" role="status" aria-live="polite"></p>';
      document.body.appendChild(d);
    }
    // The magazine has a single public news stream; personal reading and saved
    // articles belong to the profile (accessible from the account icon).
    if(document.body.classList.contains('profile-page')&&!$('#personal-feed')){
      const host=document.createElement('section'); host.id='personal-feed'; host.className='section-block personal-area'; host.hidden=true;
      host.innerHTML='<div class="section-heading"><div><p class="eyebrow">ATELIER / PER TE</p><h2>Il tuo <em>feed.</em></h2></div><button type="button" class="text-link" id="open-account-settings">GESTISCI PREFERENZE ↗</button></div><div class="story-grid" id="personal-feed-grid"></div><p id="personal-feed-empty" class="empty-state" hidden>Non ci sono ancora articoli nei tuoi argomenti preferiti.</p><div class="section-heading saved-heading"><div><p class="eyebrow">ATELIER / COLLEZIONE PERSONALE</p><h2>I tuoi <em>preferiti.</em></h2></div></div><div class="story-grid" id="saved-grid"></div><p id="saved-empty" class="empty-state">Accedi per conservare gli articoli che vuoi ritrovare.</p></section>';
      const manifesto=$('.manifesto'); if(manifesto) manifesto.before(host);
    }
    $('#account-open')?.addEventListener('click',()=>{if(user){if(!location.pathname.endsWith('/account.html'))location.href='./account.html';return;}$('#account-dialog').showModal();});
    $('#maintenance-admin-login')?.addEventListener('click',()=>{const dialog=$('#account-dialog');if(!dialog)return;dialog.removeAttribute('inert');if(!dialog.open)dialog.showModal();});
    $('#account-dialog')?.addEventListener('close',()=>{if(document.body.classList.contains('is-maintenance'))$('#account-dialog')?.setAttribute('inert','');});
    $('#profile-manage')?.addEventListener('click',()=>{location.href='./settings.html';});
    $('#profile-login')?.addEventListener('click',()=>$('#account-dialog').showModal());
    $('#profile-logout')?.addEventListener('click',logout);
    $('#profile-avatar-input')?.addEventListener('change',uploadAvatar);
    $('#profile-avatar-remove')?.addEventListener('click',removeAvatar);
    $('#open-account-settings')?.addEventListener('click',()=>$('#account-dialog').showModal());
    $('#account-login-form')?.addEventListener('submit',event=>handleAuth(event,'login'));
    $('#account-signup-form')?.addEventListener('submit',event=>handleAuth(event,'signup'));
    document.querySelectorAll('[data-account-view]').forEach(btn=>btn.addEventListener('click',()=>{const view=btn.dataset.accountView;document.querySelectorAll('[data-account-view]').forEach(x=>x.classList.toggle('is-active',x===btn));$('#account-login-form').hidden=view!=='login';$('#account-signup-form').hidden=view!=='signup';status(view==='login'?'Accedi con email e password.':'Crea il tuo account: scegli un nickname, poi inserisci email e password.');message('');}));
    $('#account-logout')?.addEventListener('click',logout);
    const rememberLogin=$('#account-remember');
    if(rememberLogin)rememberLogin.checked=window.ATELIER_GET_REMEMBER?.()===true;
    const rememberSetting=$('#account-remember-setting');
    if(rememberSetting){rememberSetting.checked=window.ATELIER_GET_REMEMBER?.()===true;rememberSetting.addEventListener('change',()=>{window.ATELIER_SET_REMEMBER?.(rememberSetting.checked);message(rememberSetting.checked?'Accesso persistente attivato su questo dispositivo.':'Uscirai automaticamente quando chiudi il browser.');});}
    $('#save-preferences')?.addEventListener('click',savePreferences);
    document.addEventListener('atelier:articles-rendered',()=>{syncSaveButtons();syncLikeButtons();syncLikeCounts();});
    document.addEventListener('atelier:article-rendered',()=>{syncSaveButtons();syncLikeButtons();syncLikeCounts();});
    document.addEventListener('click',event=>{
      const btn=event.target.closest?.('[data-save-article]');
      if(btn){event.preventDefault();event.stopPropagation();toggleSaved(btn.dataset.saveArticle);}
      const like=event.target.closest?.('[data-like-article]');
      if(like){event.preventDefault();event.stopPropagation();toggleLiked(like.dataset.likeArticle);}
    });
  }
  function isAdminAccount(){return user?.id==='9edafb88-2507-4a83-847e-9bae0b027dc6';}
  function publishAdminAccess(){const isAdmin=isAdminAccount();window.ATELIER_ADMIN_ACCESS=isAdmin;window.ATELIER_SET_ADMIN_ACCESS?.(isAdmin);document.dispatchEvent(new CustomEvent('atelier:admin-access',{detail:{isAdmin}}));}
  async function verifyCurrentUser(){
    if(!client)return null;
    const {data,error}=await client.auth.getUser();
    if(error)throw error;
    user=data.user||null;
    publishAdminAccess();
    return user;
  }
  function message(text,error=false){for(const el of [$('#account-message'),$('#profile-action-status')])if(el){el.textContent=text;el.classList.toggle('is-error',error);}}
  function status(text){const el=$('#account-status');if(el)el.textContent=text;}
  function setLoggedIn(on){
    const open=$('#account-open');
    if(open){
      if(on){
        open.classList.add('has-account-avatar');
        open.setAttribute('aria-label','Apri il profilo personale');
        open.title='Apri il profilo personale';
        open.innerHTML=avatarUrl
          ? '<img class="account-avatar-image" src="'+esc(avatarUrl)+'" alt="">'
          : '<span class="account-avatar-placeholder" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><circle cx="12" cy="8" r="3.5"></circle><path d="M4.5 21a7.5 7.5 0 0 1 15 0"></path></svg></span>';
      }else{
        open.classList.remove('has-account-avatar');
        open.setAttribute('aria-label','Accedi');
        open.title='Accedi';
        open.textContent='ACCEDI ↗';
      }
    }
    const loginForm=$('#account-login-form'), signupForm=$('#account-signup-form'), tools=$('#account-tools'), feed=$('#personal-feed');
    if(loginForm)loginForm.hidden=on;if(signupForm)signupForm.hidden=true;if(tools)tools.hidden=!on;if(feed)feed.hidden=!on;
    if(on)status('Accesso effettuato. Il tuo spazio ATELIER è pronto.');
    const profileAction=$('#profile-manage');if(profileAction)profileAction.hidden=!on;
    const profileGuest=$('#profile-guest');if(profileGuest)profileGuest.hidden=on;
    const profileContent=$('#profile-content');if(profileContent)profileContent.hidden=!on;
    const avatar=$('#profile-avatar-image'), avatarFallback=$('#profile-avatar-fallback');
    if(avatar){avatar.hidden=!on||!avatarUrl;if(avatarUrl)avatar.src=avatarUrl;else avatar.removeAttribute('src');}
    if(avatarFallback)avatarFallback.hidden=!!(on&&avatarUrl);
    const removeAvatarButton=$('#profile-avatar-remove');if(removeAvatarButton)removeAvatarButton.hidden=!avatarUrl;
    if(on){const nick=user?.user_metadata?.display_name||'Membro ATELIER';const welcome=$('#profile-nickname');if(welcome)welcome.textContent=nick;const since=$('#profile-member-since');if(since&&user?.created_at)since.textContent='MEMBRO DAL '+new Date(user.created_at).toLocaleDateString('it-IT',{month:'long',year:'numeric'}).toUpperCase();}
    else status(configured?'Accedi o crea un account per personalizzare la rivista.':'Configurazione necessaria: collega prima il progetto Supabase.');
  }
  async function handleAuth(event,mode){
    event.preventDefault();
    if(!client){message('Il servizio account non è ancora configurato.',true);return;}
    const prefix=mode==='signup'?'account-signup':'account-login';
    const email=$('#'+prefix+'-email').value.trim(), password=$('#'+prefix+'-password').value;
    const nickname=mode==='signup'?$('#account-signup-nickname').value.trim():'';
    window.ATELIER_SET_REMEMBER?.($('#account-remember')?.checked===true);
    if(password.length<(mode==='signup'?12:8)){message(mode==='signup'?'Scegli una password di almeno 12 caratteri.':'La password deve contenere almeno 8 caratteri.',true);return;}
    if(mode==='signup'&&!/^[A-Za-z0-9_]{3,20}$/.test(nickname)){message('Il nickname deve avere 3–20 caratteri: lettere, numeri o underscore.',true);return;}
    message('Operazione in corso…');
    try{
      if(mode==='signup'){
        const {data,error}=await client.auth.signUp({email,password,options:{data:{display_name:nickname}}});
        if(error)throw error;
        if(data.session){user=data.user;await loadUserData();message('Account creato. Benvenuto in ATELIER.');const dialog=$('#account-dialog');if(dialog?.open)dialog.close();location.replace('./index.html');}
        else message('Registrazione avviata. Controlla la tua email per confermare l’indirizzo, poi accedi.');
      }else{
        const {data,error}=await client.auth.signInWithPassword({email,password});
        if(error)throw error;
        user=data.user;
        publishAdminAccess();
        const refreshed=await client.auth.refreshSession();
        if(!refreshed.error&&refreshed.data.session?.user)user=refreshed.data.session.user;
        await verifyCurrentUser();
        const existing=await client.from('profiles').select('id,display_name').eq('id',user.id).maybeSingle();
        if(existing.error)throw existing.error;
        if(!existing.data){const fallback=String(user.user_metadata?.display_name||('Membro_'+user.id.slice(0,6))).replace(/[^A-Za-z0-9_]/g,'').slice(0,20)||('Membro_'+user.id.slice(0,6));const created=await client.from('profiles').insert({id:user.id,display_name:fallback});if(created.error&&created.error.code!=='23505')throw created.error;}
        await loadUserData();message('Accesso effettuato.');const dialog=$('#account-dialog');if(dialog?.open)dialog.close();if(location.pathname.endsWith('/account.html'))location.replace('./index.html');
      }
    }catch(e){message(e.message||'Non è stato possibile completare l’operazione.',true);}
  }
  async function loadUserData(){
    const [prefs,favs,likes,profile]=await Promise.all([
      client.from('user_preferences').select('categories').eq('user_id',user.id).maybeSingle(),
      client.from('saved_articles').select('article_id,title,category,excerpt,source,url,image,saved_at').eq('user_id',user.id),
      client.from('article_likes').select('article_id').eq('user_id',user.id),
      client.from('profiles').select('avatar_url,display_name').eq('id',user.id).maybeSingle()
    ]);
    if(prefs.error)throw prefs.error;if(favs.error)throw favs.error;if(likes.error)throw likes.error;if(profile.error)throw profile.error;
    avatarUrl=profile.data?.avatar_url||'';
    if(profile.data?.display_name&&user?.user_metadata)user.user_metadata.display_name=profile.data.display_name;
    preferred=Array.isArray(prefs.data?.categories)?[...new Set(prefs.data.categories.map(c=>c==='Streetwear'?'Fashion':c))]:categories.slice();
    savedRecords=new Map((favs.data||[]).map(x=>[x.article_id,x]));
    saved=new Set(savedRecords.keys());
    liked=new Set((likes.data||[]).map(x=>x.article_id));
    renderAccount();setLoggedIn(true);
  }
  function syncSaveButtons(){
    document.querySelectorAll('[data-save-article]').forEach(b=>{
      const active=saved.has(b.dataset.saveArticle);
      b.classList.toggle('is-saved',active);
      b.setAttribute('aria-pressed',String(active));
      b.setAttribute('aria-label',active?'Rimuovi dai preferiti':'Salva articolo nei preferiti');
      b.innerHTML='<svg class="save-bookmark-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 3.5h12v17l-6-4-6 4z"/></svg> '+(active?'SALVATO':'SALVA');
    });
  }
  function syncLikeButtons(){
    document.querySelectorAll('[data-like-article]').forEach(b=>{
      const active=liked.has(b.dataset.likeArticle);
      b.classList.toggle('is-liked',active);
      b.setAttribute('aria-pressed',String(active));
      b.setAttribute('aria-label',active?'Rimuovi Mi piace':'Mi piace');
      const count=b.querySelector('[data-like-count]');
      if(count)count.textContent=String(likeCounts.get(b.dataset.likeArticle)||0);
    });
  }
  function syncLikeCounts(){
    document.querySelectorAll('[data-like-count]').forEach(el=>{el.textContent=String(likeCounts.get(el.dataset.likeCount)||0);});
  }
  async function loadLikeCounts(){
    const ids=[...new Set([...articles.map(a=>String(a.id||a.url||'')),...savedRecords.keys()].filter(Boolean))];
    if(!client||!ids.length)return;
    const {data,error}=await client.from('article_like_counts').select('article_id,like_count').in('article_id',ids);
    if(error)throw error;
    likeCounts=new Map((data||[]).map(row=>[row.article_id,Number(row.like_count)||0]));
    syncLikeButtons();syncLikeCounts();
  }
  async function toggleLiked(id){
    if(!user){$('#account-dialog').showModal();message('Accedi per mettere Mi piace alle notizie.');return;}
    const wasLiked=liked.has(id);
    message('Aggiornamento Mi piace…');
    try{
      if(wasLiked){
        const {error}=await client.from('article_likes').delete().eq('user_id',user.id).eq('article_id',id);
        if(error)throw error;liked.delete(id);likeCounts.set(id,Math.max(0,(likeCounts.get(id)||0)-1));
      }else{
        const {error}=await client.from('article_likes').insert({user_id:user.id,article_id:id});
        if(error)throw error;liked.add(id);likeCounts.set(id,(likeCounts.get(id)||0)+1);
      }
      syncLikeButtons();syncLikeCounts();message(wasLiked?'Mi piace rimosso.':'Hai messo Mi piace.');
    }catch(e){message(e.message||'Errore durante l’aggiornamento del Mi piace.',true);}
  }
  function renderAccount(){
    const box=$('#account-categories');
    if(box)box.innerHTML=categories.map(c=>'<label class="account-category"><input type="checkbox" value="'+esc(c)+'" '+(preferred.includes(c)?'checked':'')+'> '+esc(labels[c])+'</label>').join('');
    syncSaveButtons();syncLikeButtons();syncLikeCounts();
    renderPersonal();
  }
  function renderPersonal(){
    const feed=$('#personal-feed-grid'), fav=$('#saved-grid'); if(!feed||!fav)return;
    const picked=articles.filter(a=>preferred.includes(a.category==='Streetwear'?'Fashion':a.category)).slice(0,9);
    feed.innerHTML=picked.map((a,i)=>accountCard(a,i)).join('');
    $('#personal-feed-empty').hidden=picked.length>0;
    const currentById=new Map(articles.map(a=>[String(a.id||a.url||''),a]));
    const favourites=[...savedRecords.values()].map(record=>{
      const id=String(record.article_id||'');
      const current=currentById.get(id);
      return current||{
        id, article_id:id, title:record.title||'Articolo salvato',
        category:record.category||'Fashion', excerpt:record.excerpt||'',
        source:record.source||'', url:record.url||'', image:record.image||'',
        image_verified:false, date:record.saved_at||'', archived:false
      };
    });
    fav.innerHTML=favourites.map((a,i)=>accountCard(a,i)).join('');
    $('#saved-empty').hidden=favourites.length>0;
  }
  function accountCard(a,i){
    const id=String(a.id||a.article_id||a.url||'');
    const inArchive=articles.some(item=>String(item.id||item.url||'')===id);
    const original=typeof a.image==='string'&&/^https:\/\//.test(a.image)?a.image:'';
    const choices=fallbackPhotos[a.category]||fallbackPhotos.Fashion;
    const seed=String(a.title||id).split('').reduce((n,c)=>n+c.charCodeAt(0),0);
    const image=original||('https://images.unsplash.com/'+choices[seed%choices.length]+'?auto=format&fit=crop&w=1200&q=82');
    const imageLabel=a.image_verified===true?'IMMAGINE VERIFICATA TECNICAMENTE':original?'IMMAGINE DELLA FONTE · NON VERIFICATA':'IMMAGINE ILLUSTRATIVA';
    const visual='<div class="article-image"><img loading="lazy" decoding="async" src="'+esc(image)+'" alt="'+esc(a.title||'Immagine editoriale ATELIER')+'" referrerpolicy="no-referrer" onerror="this.parentElement.classList.add(\'image-unavailable\');this.remove()"><span class="image-verified '+(a.image_verified===true?'':'image-illustrative')+'">'+imageLabel+'</span></div>';
    const preview=String(a.excerpt||a.editorial_summary||'').trim();
    const teaser=preview?(preview.length>260?preview.slice(0,257).trimEnd()+'…':preview):'La fonte non mette a disposizione un estratto editoriale.';
    const action=inArchive
      ?'<a class="text-link card-link" href="./article.html?id='+encodeURIComponent(id)+'">APRI ARTICOLO ↗</a>'
      :safeURL(a.url)?'<a class="text-link card-link" href="'+esc(safeURL(a.url))+'" target="_blank" rel="noopener noreferrer">APRI FONTE ORIGINALE ↗</a>'
      :'<span class="card-link detail-muted">CONTENUTO NON PIÙ DISPONIBILE</span>';
    return '<article class="story-card">'+visual+'<div class="story-meta">'+esc(labels[a.category]||a.category||'ATELIER')+' · '+esc(a.source||'')+'</div><h3>'+esc(a.title)+'</h3><p>'+esc(teaser)+'</p>'+action+'<button type="button" class="like-article '+(liked.has(id)?'is-liked':'')+'" data-like-article="'+esc(id)+'" aria-label="Mi piace" aria-pressed="'+String(liked.has(id))+'">♡ <span data-like-count="'+esc(id)+'">'+(likeCounts.get(id)||0)+'</span></button><button type="button" class="save-article '+(saved.has(id)?'is-saved':'')+'" data-save-article="'+esc(id)+'" aria-label="Salva articolo nei preferiti" aria-pressed="'+String(saved.has(id))+'">'+ '<svg class="save-bookmark-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M6 3.5h12v17l-6-4-6 4z"/></svg> '+(saved.has(id)?'SALVATO':'SALVA')+'</button></article>';
  }
  async function toggleSaved(id){
    if(!user){$('#account-dialog').showModal();message('Accedi per salvare i tuoi articoli.');return;}
    const a=articles.find(x=>String(x.id||x.url)===id);
    const wasSaved=saved.has(id);
    if(!wasSaved&&!a)return;
    message('Aggiornamento preferiti…');
    try{
      if(wasSaved){
        const {error}=await client.from('saved_articles').delete().eq('user_id',user.id).eq('article_id',id);
        if(error)throw error;
        saved.delete(id);savedRecords.delete(id);
      }else{
        const record={user_id:user.id,article_id:id,title:a.title,category:a.category,excerpt:a.excerpt||'',source:a.source||'',url:a.url||'',image:a.image_verified===true?a.image||'':''};
        const {error}=await client.from('saved_articles').insert(record);
        if(error)throw error;
        saved.add(id);savedRecords.set(id,{...record,saved_at:new Date().toISOString()});
      }
      renderAccount();message(wasSaved?'Articolo rimosso dai preferiti.':'Articolo aggiunto ai preferiti.');
    }catch(e){message(e.message||'Errore durante il salvataggio.',true);}
  }
  async function uploadAvatar(event){
    const file=event.target.files?.[0];
    if(!file)return;
    event.target.value='';
    const allowed=['image/jpeg','image/png','image/webp','image/avif'];
    if(!allowed.includes(file.type)){message('Scegli un’immagine JPG, PNG, WEBP o AVIF.',true);return;}
    if(file.size>5*1024*1024){message('L’immagine deve pesare al massimo 5 MB.',true);return;}
    if(!user||!client){message('Accedi per modificare la foto profilo.',true);return;}
    message('Caricamento della foto…');
    try{
      const path=user.id+'/avatar';
      const {error:uploadError}=await client.storage.from('avatars').upload(path,file,{upsert:true,contentType:file.type,cacheControl:'3600'});
      if(uploadError)throw uploadError;
      const {data}=client.storage.from('avatars').getPublicUrl(path);
      const nextUrl=data.publicUrl+'?v='+Date.now();
      const {error:profileError}=await client.from('profiles').update({avatar_url:nextUrl}).eq('id',user.id);
      if(profileError)throw profileError;
      avatarUrl=nextUrl;
      setLoggedIn(true);
      message('Foto profilo aggiornata.');
    }catch(e){message(e.message||'Non è stato possibile caricare la foto.',true);}
  }
  async function removeAvatar(){
    if(!user||!client||!avatarUrl)return;
    message('Rimozione della foto…');
    try{
      const {error:storageError}=await client.storage.from('avatars').remove([user.id+'/avatar']);
      if(storageError)throw storageError;
      const {error:profileError}=await client.from('profiles').update({avatar_url:null}).eq('id',user.id);
      if(profileError)throw profileError;
      avatarUrl='';
      setLoggedIn(true);
      message('Foto profilo rimossa.');
    }catch(e){message(e.message||'Non è stato possibile rimuovere la foto.',true);}
  }
  async function savePreferences(){
    const chosen=[...$('#account-categories').querySelectorAll('input:checked')].map(x=>x.value);
    if(!chosen.length){message('Seleziona almeno un argomento.',true);return;}
    const {error}=await client.from('user_preferences').upsert({user_id:user.id,categories:chosen,updated_at:new Date().toISOString()});
    if(error){message(error.message,true);return;} preferred=chosen;renderPersonal();message('Preferenze aggiornate.');
  }
  async function logout(){
    const {error}=await client.auth.signOut();
    if(error){message(error.message,true);return;}
    user=null;publishAdminAccess();avatarUrl='';saved.clear();savedRecords.clear();liked.clear();setLoggedIn(false);renderAccount();message('Hai effettuato la disconnessione.');
  }
  async function init(){
    mount();
    try{
      const response=await fetch('./data/articles.json',{cache:'no-store'});const data=await response.json();articles=window.ATELIER_EDITORIAL.publishedArticles(data).map(a=>({...a,category:a.category||'Fashion'}));
    }catch(_){articles=[];}
    if(!configured){setLoggedIn(false);message('Per attivare gli account: collega il progetto Supabase.',true);return;}
    try{
      const {createClient}=await import('https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2/+esm');
      client=createClient(cfg.url,cfg.anonKey,{auth:{storage:window.ATELIER_AUTH_STORAGE,persistSession:true,autoRefreshToken:true,detectSessionInUrl:true}});
      const {data:sessionData}=await client.auth.getSession();
      let activeSession=sessionData.session;
      // Riconosci subito il ruolo dalla sessione già presente: il rinnovo token
      // non deve tenere bloccata la navigazione dell'amministratore.
      user=activeSession?.user||null;
      publishAdminAccess();
      if(activeSession){
        const refreshed=await client.auth.refreshSession();
        if(!refreshed.error&&refreshed.data.session){
          activeSession=refreshed.data.session;
          user=activeSession.user||user;
          publishAdminAccess();
        }
      }
      if(user) await verifyCurrentUser(); else publishAdminAccess();
      if(user){await loadUserData();}else{setLoggedIn(false);if(location.pathname.endsWith('/account.html'))$('#account-dialog')?.showModal();}publishAdminAccess();
      if(location.hash==='#account-settings')$('#account-dialog')?.showModal();
      loadLikeCounts().catch(error=>console.warn('ATELIER: conteggi Mi piace non disponibili.',error));
      client.auth.onAuthStateChange((_event,session)=>{setTimeout(async()=>{try{user=session?.user||null;publishAdminAccess();if(user)await verifyCurrentUser();else publishAdminAccess();if(user){await loadUserData();publishAdminAccess();loadLikeCounts().catch(error=>console.warn('ATELIER: conteggi Mi piace non disponibili.',error));}else{saved.clear();savedRecords.clear();liked.clear();setLoggedIn(false);renderAccount();publishAdminAccess();}}catch(e){user=null;publishAdminAccess();avatarUrl='';saved.clear();setLoggedIn(false);message(e.message||'Impossibile caricare i dati dell’account.',true);}},0);});
    }catch(e){setLoggedIn(false);message('Servizio account non raggiungibile. Riprova più tardi.',true);}
  }
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init);else init();
})();