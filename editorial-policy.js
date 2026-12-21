/* One publication gate for every consumer of the local editorial archive. */
(() => {
  'use strict';
  function isPublishableArticle(article){
    if(!article||article.editorial_status!=='ready'||!['standard','approfondimento'].includes(article.editorial_level))return false;
    if(article.source_language==='en'&&(typeof article.source_title!=='string'||!article.source_title.trim()||typeof article.title!=='string'||article.editorial_title!==article.title||
      article.source_title.trim().toLowerCase()===article.title.trim().toLowerCase()))return false;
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
  function publishedArticles(data){
    if(data?.archive_status!=='active'||!Array.isArray(data.articles))return [];
    return data.articles.filter(a=>a&&typeof a.title==='string'&&a.title.trim()&&isPublishableArticle(a));
  }
  window.ATELIER_EDITORIAL=Object.freeze({isPublishableArticle,publishedArticles});
})();
