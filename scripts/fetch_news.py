#!/usr/bin/env python3
"""Collect public RSS/Atom metadata for the ATELIER editorial archive."""
import html
from html.parser import HTMLParser
import json
import os
import re
import time
import io
import concurrent.futures
from collections import Counter
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlparse, urlunparse
from urllib.request import Request, urlopen
from PIL import Image
import editorial_summary
from editorial_categories import classify_article, infer_category, source_category
from editorial_summary import fetch_article_text, generate_editorial_summary, is_valid_editorial_summary

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "articles.json")
QUEUE = os.path.join(ROOT, "_editorial", "queue.json")
FEEDS = [
    ("https://www.vogue.it/feed/rss", "Fashion"),
    ("https://www.pambianconews.com/feed/", "Fashion"),
    ("https://www.ilsole24ore.com/rss/moda.xml", "Fashion"),
    ("https://www.ad-italia.it/feed/rss", "Design"),
    ("https://www.dezeen.com/feed/", "Design"),
    ("https://www.archdaily.com/rss", "Architecture"),
    ("https://fashionista.com/.rss/full/", "Fashion"),
    ("https://www.exibart.com/feed/", "Art & Culture"),
    ("https://www.finestresullarte.info/finestresullarte.xml", "Art & Culture"),
]
MAX_PER_FEED = 18
MAX_ARTICLES = 180
MAX_AGE_DAYS = 120
MAX_SUMMARIES_PER_RUN = 4  # Reserve provider budget for the strongest stories.
MAX_QUEUE = 48
INTERNATIONAL_SOURCES = frozenset({"dezeen.com", "archdaily.com", "fashionista.com"})
EDITORIAL_REBUILD_VERSION = "2026-12-01-atelier-editorial-v4"
MAX_IMAGE_BACKFILLS_PER_RUN = 12
IMAGE_BACKFILL_RETRY_HOURS = 12
EDITORIAL_QUOTA_RETRY_HOURS = 24
EDITORIAL_PROVIDER_RETRY_HOURS = 6

# Keep the archive focused on fashion, design and contemporary culture.
# Exclude recurring general-interest formats that broad publisher feeds can contain.
EXCLUDED_CONTENT = re.compile(
    r"oroscop|segno zodiacale|zodiac|horoscope|apnee? del sonno|sleep apnea|"
    r"come smettere di guardare il telefono|telefono continuamente|"
    r"abitudini facili|dieta|dimagr|ricett[ae]|cucin[ae]|sintomi|"
    r"farmac[io]|integrator[ei]|consigli per dormire|routine del sonno|"
    r"allerg|destinazioni esotiche|paradisi dove fuggire dal freddo|"
    r"galateo|come posizionare i bicchieri|mangiare cioccolato|dormire meglio|rituale viso",
    re.IGNORECASE,
)
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MIN_IMAGE_LONG_EDGE = 1000
MIN_IMAGE_SHORT_EDGE = 500
USER_AGENT = "ATELIER-Magazine/2.0 (+https://github.com/manuelamodeo26-dev/atelier-magazine)"
BROWSER_USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TRACKING_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def is_relevant(article):
    title = str(article.get("title") or "")
    excerpt = str(article.get("excerpt") or "")
    url = str(article.get("url") or "")
    # Match exclusion rules against the headline and URL only. Publisher
    # descriptions can mention unrelated terms in passing and should not
    # disqualify an otherwise relevant fashion/design/culture story.
    text = " ".join((title, url))
    return not EXCLUDED_CONTENT.search(text)




# Editorial merit is separate from the public subject classification.
# Culture remains a legitimate beat, but it does not outrank a collection,
# a creative appointment or a design project merely because it says "museum".
_LOW_VALUE = re.compile(
    r"\b(?:come abbinare|come indossare|idee outfit|modelli di tendenza|consigli per|"
    r"shopping|idee per arredare|idee regalo|regali di natale|da regalare|in offerta|"
    r"trucco (?:occhi|natale|per)|tavola di natale|i migliori|le migliori|"
    r"come (?:truccarsi|apparecchiare)|look da copiare|idee per (?:la camera|il soggiorno)|"
    r"idee per (?:arredare|ristrutturare)|spunti per ristrutturare|camera da letto.*idee|"
    r"appartamento.*(?:gusto|fascino|spunti)|ispirazioni da passerelle|"
    r"matita occhi|balsamo labbra|trattamenti viso|metodo ideato da una psicologa|"
    r"migliori sportiv[ei]|atlete che|look in stile|lo chic definitivo|il look soft tailoring|"
    r"la tendenza 20\d{2} che|beauty tool|sodalizi più iconici|"
    r"mercatini vintage da non perdere|la tendenza dell['’]inverno|"
    r"tutti gli appuntamenti da non perdere)\b", re.I
)
_SUBSTANTIVE = (
    (6, r"sfilat[ae]|passerell[ae]|haute couture|fashion week|direzion[ei] creativ[ae]|"
        r"direttor[ei] creativ[oi]|direttric[ei] creativ[ae]|fatturat[oi]|ricavi|"
        r"acquisizion[ei]|fusione|bilanci[oi]|nomina|ceo|investiment[oi]|export|importazioni"),
    (5, r"collezion[ei]|debutt\w*|collaborazion[ei]|nuov[oa] (?:brand|maison|marchio)|"
        r"designer|artigianalità|manifattur\w*|materiali innovativi|"
        r"progett\w*|architettur\w*|innovazion\w*|design industriale|formazione creativa"),
    (4, r"mostr[ae]|muse[oi]|restauro|retrospettiv[ae]|biennal[ei]|"
        r"allestim\w*|mercato dell['’]arte|patrimonio culturale|spazio espositivo|asta|antiquariato|riconoscimento|intervista|fiera|riapre|cantieri"),
)
_PRIORITY_RULES = [(weight, re.compile(r"\b(?:" + pattern + r")\b", re.I))
                   for weight, pattern in _SUBSTANTIVE]


def editorial_priority(article):
    """Rank substantive reporting; reject shopping/service filler before AI."""
    title = source_headline(article)
    if article.get("source_language") == "en" or article.get("source") in INTERNATIONAL_SOURCES:
        reason = international_importance(article)
        return 6 if reason in ("sviluppo industriale o strategico", "sfilata o lancio creativo concreto") else 5 if reason else -10
    if _LOW_VALUE.search(title):
        return -10
    scores = [weight for weight, pattern in _PRIORITY_RULES if pattern.search(title)]
    # Distinct signals can reinforce a story without repeated keywords inflating it.
    if scores:
        return max(scores) + min(2, max(0, len(scores) - 1))
    # Generic headlines can still conceal substantive reporting. A specific
    # context signal earns a lower priority, never an automatic top ranking.
    context = str(article.get("excerpt") or "")[:600]
    return 2 if any(pattern.search(context) for _, pattern in _PRIORITY_RULES) else 0


# In limited-API mode, admission is independent of ranking. A generic
# relevant story is not enough: there must be a documented news event with
# creative, industrial, institutional or sector-wide significance.
_SERVICE_HEADLINE = re.compile(
    r"\b(?:come (?:scegliere|arredare|applicare|usare|vestirsi)|quando conviene|"
    r"ecco perché visitarlo|perché visitarl[oa]|cosa indossare|cosa comprare|"
    r"party perfetto|look perfetto|red carpet|\d+ foto|\d+ idee|"
    r"tendenze da seguire|da copiare|da acquistare|in saldo|"
    r"mobili ikea o|classici del design\?|arrestat[oa]|"
    r"va all['’]asta|all['’]asta)\b", re.I
)
_SECTOR_CHANGE = re.compile(
    r"\b(?:direzion[ei] creativ[ae]|direttor[ei] creativ[oi]|direttric[ei] creativ[ae]|"
    r"fatturat[oi]|ricavi|in utile|utile netto|utile operativo|perdite operative|acquisizion[ei]|fusione societaria|"
    r"bilanci[oi]|ceo|amministrator[ei] delegat[oi]|amministratrice delegata|"
    r"investiment[oi]|investiam[oa]|export|importazioni|piano industriale|"
    r"ristrutturazione aziendale|fallimento|licenziament[oi]|"
    r"credito (?:d['’]imposta|design)|manovra|legge di bilancio|nuova legge|"
    r"nuova normativ[ae]|riforma del settore)\b", re.I
)
_MARKET_CHANGE = re.compile(
    r"\b(?:mercato|settore|filiera|antiquariato|iva|aliquota)\b", re.I
)
_MARKET_EVIDENCE = re.compile(
    r"\b(?:crisi|crescita|calo|nuovi dati|primi dati|risultati|"
    r"approvat[oa]|entra in vigore|riforma|rinnova|incassi|esportazioni|"
    r"importazioni|investimenti)\b", re.I
)
_FASHION_EVENT = re.compile(
    r"\b(?:sfilat[ae]|passerell[ae]|haute couture|fashion week|"
    r"pr[eê]t[- ]?[aà][- ]?porter)\b", re.I
)
_CREATIVE_LAUNCH = re.compile(
    r"\b(?:present\w*|debutt\w*|lanci\w*|svel\w*|inaugur\w*|"
    r"annunci\w*|nuov[oaie]|prim[oa]|nasce|fondat[oa])\b", re.I
)
_FASHION_OBJECT = re.compile(
    r"\b(?:collezion[ei]|maison|brand|marchi[oa]|stilist[ai]|designer|"
    r"capsule|manifattur\w*|abbigliamento|moda|sartori\w*)\b", re.I
)
_DESIGN_EVENT = re.compile(
    r"\b(?:design industriale|progetto architettonico|rigenerazione urbana|"
    r"concorso di progettazione|concorso architettonico|nuov[oa] (?:edificio|museo|"
    r"grattacielo|ponte|quartiere|materiale|tecnica|tecnologia)|"
    r"materiali innovativi|salone del mobile|milano design week|"
    r"premio compasso d['’]oro|compasso d['’]oro|formazione creativa|"
    r"collezione di (?:arredi|mobili|lampade|ceramiche)|nuov[oa] (?:sistema di illuminazione|sedia|poltrona)|"
    r"progettazione circolare|materiali riciclati)\b", re.I
)
_LANDMARK = re.compile(
    r"\b(?:guggenheim|louvre|metropolitan museum|costume institute|moma|"
    r"maxxi|triennale|biennale|tate|whitney|pompidou|uffizi|pompei|unesco|"
    r"tefaf|art basel|documenta|salone del mobile)\b", re.I
)
_CULTURAL_MILESTONE = re.compile(
    r"\b(?:mostr[ae]|retrospettiv[ae]|prima personale|apertura|riapertura|"
    r"apre|riapre|espansione|ampliamento|restauro|cantieri|inaugur\w*|"
    r"nuovo allestimento|anticipazioni|edizione|fiera)\b", re.I
)
_INSTITUTIONAL_CHANGE = re.compile(
    r"\b(?:apertur[ae]|riapertur[ae]|apert[oa]|apre|riapre|inaugur\w*|"
    r"espansione|ampliamento|fondazione|trasformazione)\b", re.I
)
_PERMANENT_VENUE = re.compile(
    r"\b(?:spazio espositivo permanente|museo permanente|percorso permanente|"
    r"nuovo museo|nuova sede museale)\b", re.I
)
_PUBLIC_RESTORATION = re.compile(
    r"\b(?:restauro|restaurat[oaie]|cantieri|conservazione)\b", re.I
)
_PUBLIC_INVESTMENT = re.compile(
    r"\b(?:pnrr|finanziat[oaie]|finanziamenti|milion[ei] di euro|miliard[oi] di euro)\b", re.I
)
_MAJOR_AWARD = re.compile(
    r"\b(?:compasso d['’]oro|leone d['’]oro|pritzker|commandeur "
    r"des arts et des lettres|legione d['’]onore|premio internazionale)\b", re.I
)


def importance_reason(article):
    """High-precision, fail-closed admission using public feed metadata only."""
    title = source_headline(article)
    if article.get("source_language") == "en" or article.get("source") in INTERNATIONAL_SOURCES:
        return international_importance(article)
    lead = str(article.get("excerpt") or "")[:650]
    context = title + " " + lead
    if not title or not is_relevant(article) or _LOW_VALUE.search(title) or _SERVICE_HEADLINE.search(title):
        return ""
    category = classify_article(article)
    if category not in ("Fashion", "Streetwear", "Business", "Design", "Architecture", "Art & Culture", "Technology"):
        return ""
    # An industry development belongs in the magazine even if the publisher
    # classifies it under design or culture rather than business.
    if (_SECTOR_CHANGE.search(title) or re.search(r"\b\d+\s+milion[ei]\s+per\s+le\s+pmi\b", title, re.I)) and (
            category in ("Fashion", "Streetwear", "Business", "Design", "Architecture")
            or _FASHION_OBJECT.search(context) or _LANDMARK.search(context)):
        return "sviluppo industriale o strategico"
    if _MARKET_CHANGE.search(title) and (
            _MARKET_EVIDENCE.search(title)
            or (re.search(r"\b(?:un anno dopo|bilancio|dati|cosa cambia)\b", title, re.I)
                and _MARKET_EVIDENCE.search(lead))):
        return "cambiamento documentato del settore"
    if category in ("Fashion", "Streetwear", "Art & Culture") and (
            _FASHION_EVENT.search(title)
            or (_CREATIVE_LAUNCH.search(title) and _FASHION_OBJECT.search(title)
                and _FASHION_OBJECT.search(lead)
                and len(title_terms(title)) >= 3)):
        return "sfilata o lancio creativo concreto"
    if _DESIGN_EVENT.search(title) and _CREATIVE_LAUNCH.search(context) and len(title_terms(title)) >= 3:
        return "progetto o innovazione di design/architettura"
    if _MAJOR_AWARD.search(title):
        return "riconoscimento di rilievo"
    # Routine gallery exhibitions, auctions and local event announcements
    # are not sufficient. Require a major institution/event or a tangible
    # long-term cultural development.
    if _LANDMARK.search(title) and _CULTURAL_MILESTONE.search(title):
        return "evento culturale di rilievo"
    if _INSTITUTIONAL_CHANGE.search(title) and _PERMANENT_VENUE.search(title):
        return "apertura culturale permanente"
    if _PUBLIC_RESTORATION.search(title) and _PUBLIC_INVESTMENT.search(lead):
        return "restauro con investimento documentato"
    return ""


def source_headline(article):
    return str(article.get("source_title") or article.get("title") or "").strip()


# International feeds need their own admission signals. Require an actual
# creative/industrial event, not an English keyword or generic house tour.
_EN_SERVICE = re.compile(r"\b(?:how to|best |top \d+|gift guide|shop(?:ping)? |"
                         r"things to|look[s]? to|celebrity style|red carpet|house tour|this week|year in review|review of 20\d{2}|round[- ]?up|recap|"
                         r"interior inspiration|decorating ideas|\d+ ways|\d+ trends|fashion week trends|sales? and deals)\b", re.I)
_EN_INDUSTRY = re.compile(r"\b(?:acquisition|acquires?|merger|appoints?|steps down|"
                          r"creative director|chief executive|revenue|earnings|profits?|"
                          r"bankruptcy|layoffs|investment|funding|factory|supply chain)\b", re.I)
_EN_ACTION = re.compile(r"\b(?:unveil\w*|launch\w*|debut\w*|present\w*|"
                        r"complete\w*|open\w*|inaugurat\w*|win\w*|announce\w*|"
                        r"develop\w*|introduc\w*|designs?|transform\w*|"
                        r"convert\w*|restore\w*)\b", re.I)
_EN_DESIGN = re.compile(r"\b(?:furniture collection|product design|industrial design|"
                        r"lighting collection|chair|lighting system|recycled material|"
                        r"bio-based material|biomaterial|material innovation|design week|"
                        r"circular design|fabrication|manufacturing)\b", re.I)
_EN_ARCHITECTURE = re.compile(r"\b(?:museum|library|school|housing project|social housing|"
                              r"public space|public building|cultural centre|cultural center|"
                              r"community centre|community center|bridge|station|"
                              r"urban regeneration|masterplan|skyscraper|adaptive reuse)\b", re.I)
_EN_FASHION = re.compile(r"\b(?:fashion week|runway|haute couture|fashion show|"
                          r"fashion collection|ready.to.wear|creative director)\b", re.I)
_EN_AWARD = re.compile(r"\b(?:pritzker|riba royal gold medal|compasso d['’]oro|"
                         r"golden lion|architect of the year)\b", re.I)


def international_importance(article):
    title = source_headline(article)
    lead = str(article.get("excerpt") or "")[:650]
    category = classify_article(article)
    if _EN_SERVICE.search(title) or not is_relevant(article):
        return ""
    if category in ("Fashion", "Streetwear", "Business", "Design", "Architecture") and _EN_INDUSTRY.search(title):
        return "sviluppo industriale o strategico"
    if _EN_AWARD.search(title):
        return "riconoscimento di rilievo"
    if _EN_FASHION.search(title) and (category in ("Fashion", "Streetwear") or article.get("source") == "fashionista.com"):
        return "sfilata o lancio creativo concreto"
    if _EN_ACTION.search(title) and (_EN_DESIGN.search(title) or
            (_EN_DESIGN.search(lead) and category == "Design")):
        return "progetto o innovazione di design/architettura"
    if _EN_ACTION.search(title) and _EN_ARCHITECTURE.search(title + " " + lead) and category in ("Design", "Architecture"):
        return "progetto o innovazione di design/architettura"
    return ""


def is_important_story(article):
    return bool(importance_reason(article))


def editorial_beat(article):
    category = article.get("category") or classify_article(article)
    if category in ("Fashion", "Streetwear", "Business"):
        return "fashion_business"
    if category in ("Design", "Architecture"):
        return "design_architecture"
    # Fashion heritage belongs to the fashion editorial beat even if its
    # actual article category is Art & Culture.
    title = str(article.get("title") or "")
    if category == "Art & Culture" and (
        (source_category(article) == "Fashion")
        or re.search(r"\b(?:moda|fashion|couture|costume institute|maison|stilist[ai])\b", title, re.I)
    ):
        return "fashion_business"
    return "culture" if category == "Art & Culture" else "other"


def select_editorial_candidates(candidates, limit, published=()):
    """Diversify comparable stories across editorial beats and publishers.

    No quotas are filled with rejected material; strong reporting can still
    win over a weaker candidate. Existing public stories only provide a
    bounded preference, so a small source cannot starve the whole queue.
    """
    eligible = [a for a in candidates if is_important_story(a)
                and not any(same_editorial_event(a, p) for p in published)]
    recent = sorted(published, key=lambda a: a.get("date") or "", reverse=True)[:24]
    coverage = Counter(editorial_beat(a) for a in recent)
    picked_beats, picked_sources = Counter(), Counter()
    selected = []
    bias = {"fashion_business": 2, "design_architecture": 2, "culture": 0, "other": -1}
    targets = {"Fashion": 0.35, "Design": 0.25, "Business": 0.10,
               "Art & Culture": 0.20, "Architecture": 0.10}
    source_coverage = Counter(a.get("source") or "" for a in recent)
    category_coverage = Counter(a.get("category") or classify_article(a) for a in recent)
    picked_categories = Counter()

    def category_adjustment(article):
        category = article.get("category") or classify_article(article)
        total = len(recent) + len(selected)
        deficit = targets.get(category, 0) * (total + 1) - category_coverage[category] - picked_categories[category]
        return max(-4.0, min(4.0, deficit * 1.0))

    def score(article):
        beat = editorial_beat(article)
        source = article.get("source") or ""
        return (editorial_priority(article) + bias.get(beat, 0)
                + category_adjustment(article)
                - 0.7 * min(coverage[beat], 6)
                - 1.5 * picked_beats[beat] - 1.0 * picked_sources[source]
                - 0.25 * min(source_coverage[source], 4)
                - 0.5 * min(4, article.get("editorial_failure_count", 0) if type(article.get("editorial_failure_count", 0)) is int else 0),
                editorial_priority(article), article.get("date") or "")

    while eligible and len(selected) < limit:
        best = max(eligible, key=score)
        eligible.remove(best)
        selected.append(best)
        picked_beats[editorial_beat(best)] += 1
        picked_categories[best.get("category") or classify_article(best)] += 1
        picked_sources[best.get("source") or ""] += 1
        eligible = [a for a in eligible if not same_editorial_event(a, best)]
    return selected


def select_summary_candidates(new_candidates, older_candidates, limit):
    """Balance fresh coverage with gradual improvement of the existing archive."""
    if limit <= 0:
        return []
    if not new_candidates:
        return older_candidates[:limit]
    if not older_candidates:
        return new_candidates[:limit]
    selected = new_candidates[:1]
    selected.extend(older_candidates[:limit - len(selected)])
    remaining = new_candidates[1:] + older_candidates[len(selected) - 1:]
    return selected + remaining[:limit - len(selected)]


_TITLE_STOPWORDS = frozenset("il lo la i gli le un una uno di del della dei degli delle da dal dalla al alla per con in su tra e o che a come si è".split())


def title_terms(title):
    return {word for word in re.findall(r"\w+", str(title or "").casefold())
            if len(word) >= 3 and word not in _TITLE_STOPWORDS}


def likely_duplicate_title(title, known):
    terms = title_terms(title)
    if len(terms) < 5:
        return False
    return any(len(terms & other) >= 5 and len(terms & other) / len(terms | other) >= 0.8
               for other in known if other)


def same_calendar_announcement(a, b):
    """Deduplicate bilingual coverage of the same joint Paris schedule announcement.

    Require both men's and couture calendars, and publication dates within a week.
    This must not collapse distinct fashion shows or separate seasonal calendars.
    """
    def joint_schedule(article):
        title = source_headline(article)
        lead = str(article.get("excerpt") or "")[:650]
        context = title + " " + lead
        return (re.search(r"\b(?:calendar[si]?|schedule[s]?|calendari[oi]?)\b", title, re.I)
                and re.search(r"\b(?:paris|parigi)\b", title, re.I)
                and re.search(r"\bcouture\b", context, re.I)
                and re.search(r"\b(?:uomo|maschil[ei]|men(?:['’]s)?|menswear)\b", context, re.I))
    if not joint_schedule(a) or not joint_schedule(b):
        return False
    try:
        dates = [datetime.fromisoformat(str(x.get("date", "")).replace("Z", "+00:00")) for x in (a, b)]
        if any(date.tzinfo is None for date in dates):
            return False
        return abs(dates[0] - dates[1]) <= timedelta(days=7)
    except (ValueError, TypeError):
        return False


def same_fashion_funding_announcement(a, b):
    def amount(article):
        title = source_headline(article)
        if not (re.search(r"\bpmi\b", title, re.I) and re.search(r"\bmoda\b", title, re.I)):
            return None
        match = re.search(r"\b(\d+)\s+milion[ei]\b", title, re.I)
        return match.group(1) if match else None
    if not amount(a) or amount(a) != amount(b):
        return False
    try:
        dates = [datetime.fromisoformat(str(x.get("date", "")).replace("Z", "+00:00")) for x in (a, b)]
        return all(date.tzinfo for date in dates) and abs(dates[0] - dates[1]) <= timedelta(days=3)
    except (ValueError, TypeError):
        return False


def same_exhibition_program(a, b):
    """Match annual programming announcements, not individual exhibitions."""
    def program(article):
        title = source_headline(article)
        if not re.search(r"\b(?:mostre|programmazione|exhibitions?|programme|program)\b", title, re.I):
            return None
        if not re.search(r"\bguggenheim\b", title, re.I):
            return None
        context = title + " " + str(article.get("excerpt") or "")[:900]
        if not re.search(r"\b(?:peggy|venezia|venice|arte italiana)\b", context, re.I):
            return None
        year = re.search(r"\b20\d{2}\b", title)
        return ("peggy-guggenheim", year.group()) if year else None
    key = program(a)
    if not key or key != program(b):
        return False
    try:
        dates = [datetime.fromisoformat(str(x.get("date", "")).replace("Z", "+00:00")) for x in (a, b)]
        return all(d.tzinfo for d in dates) and abs(dates[0] - dates[1]) <= timedelta(days=14)
    except (ValueError, TypeError):
        return False


def same_editorial_event(a, b):
    return (same_calendar_announcement(a, b) or same_fashion_funding_announcement(a, b)
            or same_exhibition_program(a, b))


def editorial_source_material(article, fetched_text):
    """Use a sufficiently substantial publisher RSS description only when the page text is unavailable."""
    page_text = str(fetched_text or "").strip()
    if len(page_text) >= editorial_summary.MIN_SOURCE_CHARS:
        return page_text, "article_page"
    feed_description = str(article.get("excerpt") or "").strip()
    if len(feed_description) >= editorial_summary.MIN_SOURCE_CHARS:
        return feed_description, "publisher_feed_description"
    return page_text, "insufficient"


def is_after_archive_reset(article, reset_at):
    """Exclude pre-reset stories so a cleared archive cannot silently refill with old feed entries."""
    if not reset_at:
        return True
    try:
        reset_time = datetime.fromisoformat(str(reset_at).replace("Z", "+00:00"))
        if reset_time.tzinfo is None:
            reset_time = reset_time.replace(tzinfo=timezone.utc)
        published = datetime.fromisoformat(str(article.get("date") or "").replace("Z", "+00:00"))
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        return published >= reset_time
    except (TypeError, ValueError):
        return False


def summary_retry_due(article, now=None):
    retry_after = article.get("editorial_retry_after")
    if not retry_after:
        return True
    try:
        retry_at = datetime.fromisoformat(str(retry_after).replace("Z", "+00:00"))
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return retry_at <= (now or datetime.now(timezone.utc))
    except (TypeError, ValueError):
        return True


def image_backfill_due(article, now=None):
    """Avoid retrying the same unavailable image on every hourly run."""
    if article.get("image_verified"):
        return False
    retry_after = article.get("image_retry_after")
    if not retry_after:
        return True
    try:
        retry_at = datetime.fromisoformat(str(retry_after).replace("Z", "+00:00"))
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return retry_at <= (now or datetime.now(timezone.utc))
    except (TypeError, ValueError):
        return True


def retry_window_open(timestamp, now=None):
    if not timestamp:
        return True
    try:
        retry_at = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if retry_at.tzinfo is None:
            retry_at = retry_at.replace(tzinfo=timezone.utc)
        return retry_at <= (now or datetime.now(timezone.utc))
    except (TypeError, ValueError):
        return True


def editorial_ai_ready(retry_after, now=None):
    """Honor a persisted global cooldown for every AI provider."""
    return retry_window_open(retry_after, now)


def editorial_global_retry_after(attempted_at):
    """Persist a shared cooldown when quota is exhausted or a provider is unavailable."""
    if editorial_summary.QUOTA_EXHAUSTED_FOR_RUN:
        hours = EDITORIAL_QUOTA_RETRY_HOURS
    elif editorial_summary.AI_PROVIDER_UNAVAILABLE_FOR_RUN:
        hours = EDITORIAL_PROVIDER_RETRY_HOURS
    else:
        return ""
    # Do not impose a full-day wait on a provider that can recover sooner.
    cooldowns = editorial_summary.active_provider_cooldowns()
    if cooldowns:
        return datetime.fromtimestamp(
            min(item["until"] for item in cooldowns.values()), timezone.utc
        ).isoformat()
    return (attempted_at + timedelta(hours=hours)).isoformat()


def archive_status_from_previous(prior_payload, article_count=0, successful_feeds=0):
    """Preserve the explicit publication gate; healthy feeds must never reopen the homepage."""
    if isinstance(prior_payload, dict) and prior_payload.get("archive_status") == "active":
        return "active"
    return "maintenance"


def local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def clean(value):
    value = html.unescape(re.sub(r"<[^>]*>", " ", value or ""))
    # Remove media URLs often embedded at the start of publisher RSS content.
    value = re.sub(r"https?://\S+", " ", value, flags=re.I)
    value = re.sub(r"\b(?:https?://)?(?:www\.)?[^\s]+\.(?:jpe?g|png|webp|gif)(?:\?[^\s]*)?", " ", value, flags=re.I)
    return re.sub(r"\s+", " ", value).strip()


def child(node, *names):
    wanted = {name.lower() for name in names}
    for item in list(node):
        if local_name(item.tag) in wanted:
            return item
    return None


def child_text(node, *names):
    item = child(node, *names)
    if item is None:
        return ""
    return clean(" ".join(part.strip() for part in item.itertext() if part.strip()))


def best_description(node, *names, limit=2400):
    """Prefer the most informative publisher-supplied RSS/Atom description."""
    wanted = {name.lower() for name in names}
    candidates = []
    for item in node.iter():
        if local_name(item.tag) in wanted:
            value = clean(" ".join(part.strip() for part in item.itertext() if part.strip()))
            if value and value not in candidates:
                candidates.append(value)
    return max(candidates, key=len, default="")[:limit]


def canonical_url(value):
    value = html.unescape((value or "").strip())
    try:
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return ""
        query = [(key, val) for key, val in parse_qsl(parsed.query, keep_blank_values=True)
                 if not key.lower().startswith("utm_") and key.lower() not in TRACKING_KEYS]
        return urlunparse((parsed.scheme, parsed.netloc.lower(), quote(parsed.path, safe="/%:@!$&'()*+,;=-._~"),
                           parsed.params, urlencode(query), ""))
    except (TypeError, ValueError):
        return ""


def article_link(node):
    links = [item for item in list(node) if local_name(item.tag) == "link"]
    for item in links:
        href = canonical_url(item.attrib.get("href") or item.text or "")
        if href and item.attrib.get("rel", "alternate").lower() == "alternate":
            return href
    for item in links:
        href = canonical_url(item.attrib.get("href") or item.text or "")
        if href:
            return href
    return ""


def article_image(node):
    for item in node.iter():
        name = local_name(item.tag)
        candidate = item.attrib.get("url") or item.attrib.get("href")
        if name in ("thumbnail", "content", "enclosure", "image") and candidate:
            image_url = canonical_url(candidate)
            media_type = item.attrib.get("type", "")
            if image_url and (name != "enclosure" or media_type.startswith("image/")):
                return image_url
    for item in node.iter():
        if local_name(item.tag) in ("description", "summary", "encoded", "content"):
            raw = "".join(item.itertext())
            match = re.search(r"""<img\b[^>]*\b(?:src|data-src)\s*=\s*["']([^"']+)""", raw, re.I)
            if match:
                image_url = canonical_url(match.group(1))
                if image_url:
                    return image_url
    return ""


def upgrade_image_url(value):
    value = canonical_url(value)
    if not value:
        return ""
    try:
        parsed = urlparse(value)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        path = parsed.path
        host = parsed.hostname or ""
        if host == "images.adsttc.com":
            path = re.sub(r"/(?:medium|small|thumb)_jpg/", "/large_jpg/", path)
        elif host.endswith(".dezeen.com"):
            path = re.sub(r"-\d{2,4}x\d{2,4}(?=\.(?:jpg|jpeg|png|webp)$)", "", path, flags=re.I)
        # The Sole 24 Ore image CDN supplies an optional thumbnail resize.
        # Request the publisher's original image instead of weakening minimum dimensions.
        if (parsed.hostname or "").endswith(".res.24o.it") and re.fullmatch(r"\d+x\d+", query.get("r", "")):
            query.pop("r")
        if "width" in query:
            query["width"] = "1600"
        if "w" in query:
            query["w"] = "1600"
        if "quality" in query:
            query["quality"] = "88"
        if "q" in query:
            query["q"] = "88"
        return urlunparse((parsed.scheme, parsed.netloc, path, parsed.params,
                           urlencode(query), ""))
    except (TypeError, ValueError):
        return value


class ImageMetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.image = ""
        self.description = ""
        self.author = ""

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "meta":
            return
        values = {key.lower(): value for key, value in attrs if key and value}
        key = (values.get("property") or values.get("name") or "").lower()
        content = values.get("content", "").strip()
        if key in ("og:image", "twitter:image") and not self.image:
            self.image = content
        elif key in ("og:description", "twitter:description", "description") and not self.description:
            self.description = content
        elif key in ("author", "article:author") and not self.author:
            self.author = content


def fetch_page_metadata(article_url):
    try:
        request = Request(article_url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
        })
        with urlopen(request, timeout=8) as response:
            final_url = response.geturl() or article_url
            parser = ImageMetaParser()
            parser.feed(response.read(350000).decode("utf-8", errors="replace"))
        return {
            "image": upgrade_image_url(urljoin(final_url, parser.image)) if parser.image else "",
            "description": clean(parser.description)[:1400],
            "author": clean(parser.author)[:160],
        }
    except Exception:
        return {"image": "", "description": "", "author": ""}


def verify_image(article):
    image_url = upgrade_image_url(article.get("image"))
    if not image_url or not image_url.startswith("https://"):
        return {**article, "image": "", "image_verified": False}
    try:
        request = Request(image_url, headers={
            "User-Agent": USER_AGENT,
            "Referer": article.get("url", ""),
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
        })
        with urlopen(request, timeout=12) as response:
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
            if not content_type.startswith("image/"):
                raise ValueError("Il server non ha restituito un file immagine")
            raw = response.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            raise ValueError("Immagine troppo pesante")
        if len(raw) < 12000:
            raise ValueError("File immagine troppo piccolo")
        with Image.open(io.BytesIO(raw)) as picture:
            picture.verify()
        with Image.open(io.BytesIO(raw)) as picture:
            width, height = picture.size
            image_format = (picture.format or "").upper()
        if max(width, height) < MIN_IMAGE_LONG_EDGE or min(width, height) < MIN_IMAGE_SHORT_EDGE:
            raise ValueError(f"Risoluzione insufficiente: {width}x{height}")
        if image_format not in ("JPEG", "PNG", "WEBP", "AVIF"):
            raise ValueError(f"Formato non supportato: {image_format}")
        verified = {
            **article,
            "image": image_url,
            "image_verified": True,
            "image_width": width,
            "image_height": height,
            "image_format": image_format.lower(),
        }
        verified.pop("image_retry_after", None)
        verified.pop("image_attempted_at", None)
        return verified
    except Exception as exc:
        print(f"Foto scartata per verifica: {image_url} ({exc})")
        return {
            **article,
            "image": "",
            "image_verified": False,
            "image_width": 0,
            "image_height": 0,
            "image_format": "",
        }


def article_date(node):
    raw = child_text(node, "pubDate", "published", "updated", "date", "dateCreated")
    if not raw:
        return ""
    try:
        try:
            parsed = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


def fetch(url, user_agent=USER_AGENT):
    request = Request(url, headers={
        "User-Agent": user_agent,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
    })
    with urlopen(request, timeout=18) as response:
        return response.read()


def parse_wordpress_posts(raw, category, host):
    try:
        posts = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Risposta REST WordPress non valida") from exc
    if not isinstance(posts, list):
        raise ValueError("La REST API WordPress non ha restituito una lista")

    articles = []
    for post in posts[:MAX_PER_FEED]:
        title = clean((post.get("title") or {}).get("rendered", ""))
        excerpt = clean((post.get("excerpt") or {}).get("rendered", ""))
        link = canonical_url(post.get("link", ""))
        if not title or not link:
            continue

        embedded = post.get("_embedded") or {}
        media = embedded.get("wp:featuredmedia") or []
        authors = embedded.get("author") or []
        image = media[0].get("source_url", "") if media and isinstance(media[0], dict) else ""
        author = authors[0].get("name", "") if authors and isinstance(authors[0], dict) else ""
        date_raw = post.get("date_gmt") or post.get("date") or ""
        date_value = ""
        if date_raw:
            try:
                parsed = datetime.fromisoformat(str(date_raw).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                date_value = parsed.astimezone(timezone.utc).isoformat()
            except (TypeError, ValueError, OverflowError):
                pass

        article = {
            "id": link,
            "title": title[:300],
            "excerpt": excerpt[:2200],
            "author": clean(author)[:160],
            "category": infer_category(title, excerpt, category),
            "source": host,
            "date": date_value,
            "url": link,
            "image": upgrade_image_url(image),
            "image_verified": False,
            "language": "it",
        }
        if host in INTERNATIONAL_SOURCES:
            article["source_language"] = "en"
            article["source_title"] = article["title"]
        if is_relevant(article):
            articles.append(article)
    return articles


def parse_rss_items(raw, category, host, enrich_metadata=True):
    root = ET.fromstring(raw)
    nodes = [item for item in root.iter()
             if local_name(item.tag) in ("item", "entry")]
    articles = []
    for node in nodes[:MAX_PER_FEED]:
        title = child_text(node, "title")
        link = article_link(node)
        if not title or not link:
            continue
        description = best_description(node, "description", "summary", "encoded", "content")
        author = child_text(node, "creator", "author", "artist")
        article = {
            "id": link,
            "title": title[:300],
            "excerpt": description[:2200],
            "author": author[:160],
            "category": infer_category(title, description, category),
            "source": host,
            "date": article_date(node),
            "url": link,
            "image": upgrade_image_url(article_image(node)),
            "image_verified": False,
            "language": "it",
        }
        if host in INTERNATIONAL_SOURCES:
            article["source_language"] = "en"
            article["source_title"] = article["title"]
        if is_relevant(article):
            articles.append(article)

    if enrich_metadata:
        metadata_candidates = [
            article for article in articles
            if not article["image"] or len(article["excerpt"]) < 900 or not article["author"]
        ][:18]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            metadata_rows = list(executor.map(
                fetch_page_metadata,
                [article["url"] for article in metadata_candidates],
            ))
        for article, metadata in zip(metadata_candidates, metadata_rows):
            if not article["image"]:
                article["image"] = metadata["image"]
            if len(metadata["description"]) > len(article["excerpt"]):
                article["excerpt"] = metadata["description"][:2200]
            if not article["author"]:
                article["author"] = metadata["author"]
    for article in articles:
        article["category"] = classify_article(article)
    return articles


def parse_feed(feed_url, category, *, enrich_metadata=True):
    last_error = "Errore non specificato"
    host = urlparse(feed_url).netloc.lower().removeprefix("www.")
    request_user_agent = BROWSER_USER_AGENT if host == "outpump.com" else USER_AGENT
    feed_candidates = [("rss", feed_url)]
    if host == "outpump.com":
        feed_candidates.extend([
            ("wordpress", "https://outpump.com/wp-json/wp/v2/posts?per_page=20&_embed=1&_fields=id,date,date_gmt,link,title,excerpt,_embedded"),
            ("wordpress", "https://outpump.com/?rest_route=/wp/v2/posts&per_page=20&_embed=1"),
            ("rss", "https://news.google.com/rss/search?q=site%3Aoutpump.com&hl=it&gl=IT&ceid=IT%3Ait"),
        ])

    for index, (candidate_type, candidate_url) in enumerate(feed_candidates):
        is_fallback = index > 0
        for attempt in range(2):
            try:
                user_agent = request_user_agent if host == "outpump.com" and candidate_type != "rss" or not is_fallback else USER_AGENT
                raw = fetch(candidate_url, user_agent=user_agent)
                if candidate_type == "wordpress":
                    articles = parse_wordpress_posts(raw, category, host)
                else:
                    articles = parse_rss_items(raw, category, host, enrich_metadata=enrich_metadata and not is_fallback)

                if articles:
                    if is_fallback:
                        label = "REST WordPress" if candidate_type == "wordpress" else "Google News"
                        print(f"Outpump: uso {label} come fallback; i link rimandano agli articoli originali")
                    print(f"{host}: {len(articles)} articoli")
                    return articles, True, ""

                if index == 0 and host == "outpump.com":
                    raise ValueError("Feed Outpump vuoto; provo una fonte alternativa")
                if is_fallback and index < len(feed_candidates) - 1:
                    raise ValueError("Fonte alternativa senza articoli")
                print(f"{host}: 0 articoli")
                return [], True, ""
            except Exception as exc:
                last_error = "{}: {}".format(type(exc).__name__, str(exc)[:220])
                if attempt == 0:
                    time.sleep(1.5)
                else:
                    print(f"Feed non disponibile {candidate_url}: {exc}")
    return [], False, last_error

def publishable(article):
    summary = article.get("editorial_summary")
    return (
        article.get("editorial_status") == "ready"
        and is_valid_editorial_summary(summary, article.get("editorial_level"))
        and (article.get("source_language") != "en" or
             (article.get("editorial_title") == article.get("title") and
              editorial_summary.valid_italian_headline(article.get("title"), article.get("source_title"))))
        and type(article.get("editorial_word_count")) is int
        and article["editorial_word_count"] == editorial_summary._word_count(summary)
    )


def editorial_quality_issue(summary, source_text):
    """Screen for detectable factual, copying and editorial-language errors.

    This is a conservative automated check, not independent fact-checking.
    """
    if not isinstance(summary, str) or not source_text:
        return "materiale della fonte mancante"
    def tokens(value):
        return re.findall(r"\w+", value.casefold(), flags=re.UNICODE)
    def numbers(value):
        # Keep decimals together: having 12 and 5 in a source does not prove 12.5.
        return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)*", value)}
    if not numbers(summary).issubset(numbers(source_text)):
        return "dati numerici non riscontrati nella fonte"
    paragraphs = [tuple(tokens(p)) for p in re.split(r"\n\s*\n", summary)]
    if len(set(paragraphs)) != len(paragraphs):
        return "paragrafi ripetuti"
    sentences = [tuple(tokens(p)) for p in re.split(r"[.!?]\s+|\n+", summary)]
    substantial = [p for p in sentences if len(p) >= 8]
    if len(set(substantial)) != len(substantial):
        return "frasi informative ripetute"
    source_words = tokens(source_text)
    summary_words = tokens(summary)
    normalized_source = " ".join(source_words)
    for quote in re.findall(r'«([^»]+)»|“([^”]+)”|"([^"\n]+)"', summary):
        words = tokens(next((part for part in quote if part), ""))
        if len(words) >= 5 and " ".join(words) not in normalized_source:
            return "citazione diretta non riscontrata nella fonte"
    # Close paraphrases repeated verbatim with only a few substitutions are
    # a reliable signal of padding; ordinary shared names are not enough.
    informative = [set(sentence) for sentence in substantial if len(set(sentence)) >= 12]
    for i, current in enumerate(informative):
        if any(len(current & earlier) / len(current | earlier) >= 0.88 for earlier in informative[:i]):
            return "frasi informative quasi identiche"
    # Very conservative language gate. It detects a wholly foreign-language
    # or word-salad response, not every possible grammatical error.
    italian_words = {
        "il", "lo", "la", "gli", "le", "un", "una", "di", "del", "della",
        "delle", "dei", "degli", "nel", "nella", "nelle", "che", "per",
        "con", "anche", "al", "alla", "dal", "dalla", "sono", "è",
        "degli", "tra", "viene", "questo", "questa", "come", "sul", "sulla",
    }
    if len(summary_words) >= 300 and (
        len(set(summary_words) & italian_words) < 10
        or sum(word in italian_words for word in summary_words) < 24
    ):
        return "italiano non riconoscibile o testo privo di struttura linguistica"
    # Detect substantial verbatim reuse and long copied passages within the text.
    width = 18
    spans = {tuple(source_words[i:i+width]) for i in range(len(source_words)-width+1)}
    seen = set()
    for i in range(len(summary_words)-width+1):
        window = tuple(summary_words[i:i+width])
        if window in spans:
            return "passaggi copiati dalla fonte"
        if window in seen:
            return "passaggi ripetuti nel testo"
        seen.add(window)
    if re.search(r"\b(?:capospalla voluminose|brocche soffiati|coppe a alzate|"
                 r"una triplice distribuzione su tre livelli)\b", summary, re.I):
        return "errore linguistico o ridondanza rilevata"
    return ""


def has_source_support(summary, source_text):
    return not editorial_quality_issue(summary, source_text)


def candidate_rank(article):
    """Prefer meaningful, recent reporting; never spend AI on shopping lists."""
    return (editorial_priority(article), article.get("date") or "")


def partition_archive(articles, previously_published):
    """Keep approved texts public; new stories also require a verified photo."""
    published, queued = [], []
    for article in articles:
        if publishable(article) and (article.get("url") in previously_published
                                    or (article.get("image_verified") is True and is_important_story(article))):
            published.append(article)
        elif not article.get("editorial_duplicate") and is_important_story(article):
            queued.append(article)
    published.sort(key=lambda item: item.get("date") or "", reverse=True)
    queued = select_editorial_candidates(queued, MAX_QUEUE, published)
    return published[:MAX_ARTICLES], queued


def read_payload(path, *, missing_ok=False):
    """Fail closed on corrupt files rather than overwriting a healthy archive."""
    try:
        with open(path, encoding="utf-8") as file:
            payload = json.load(file)
    except FileNotFoundError:
        if missing_ok:
            return {}
        raise
    if not isinstance(payload, dict) or not isinstance(payload.get("articles"), list):
        raise ValueError(f"Archivio non valido: {path}")
    return payload


def write_payload(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
        file.write("\n")
    os.replace(temporary, path)


def load_previous(payload=None):
    if payload is None:
        payload = read_payload(OUT, missing_ok=True)
    reset_at = payload.get("archive_reset_at")
    queue = read_payload(QUEUE, missing_ok=True)
    queue_items = queue.get("articles", []) if queue.get("archive_reset_at") == reset_at else []
    previous = {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    # Public records win over duplicate queued records. Only previously
    # published valid records get an exemption from the stricter admission rule.
    public_urls = {canonical_url(item.get("url")) for item in payload.get("articles", [])
                   if isinstance(item, dict) and publishable(item)}
    public_records = [item for item in payload.get("articles", [])
                      if isinstance(item, dict) and publishable(item)]
    for item in queue_items + payload.get("articles", []):
        if not isinstance(item, dict) or item.get("language") != "it":
            continue
        if not is_after_archive_reset(item, reset_at):
            continue
        already_ready = publishable(item)
        if not already_ready and item.get("source") in INTERNATIONAL_SOURCES:
            item.setdefault("source_language", "en")
            item.setdefault("source_title", item.get("title", ""))
        if not (already_ready and canonical_url(item.get("url")) in public_urls):
            if not is_important_story(item) or any(
                    canonical_url(item.get("url")) == canonical_url(p.get("url"))
                    or same_editorial_event(item, p)
                    or likely_duplicate_title(source_headline(item), [title_terms(source_headline(p))])
                    for p in public_records):
                continue
        if not already_ready:
            for key in ("editorial_summary", "editorial_level", "editorial_word_count"):
                item.pop(key, None)
            if item.get("editorial_status") not in ("generation_deferred", "source_unavailable"):
                item["editorial_status"] = "pending"
        item["category"] = classify_article(item, summary=item.get("editorial_summary", ""))
        if item["category"] == "Streetwear":
            item["category"] = "Fashion"
        url = canonical_url(item.get("url"))
        if not url:
            continue
        try:
            published = datetime.fromisoformat((item.get("date") or "").replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            if published < cutoff:
                continue
        except (TypeError, ValueError):
            continue
        item["id"] = item["url"] = url
        previous[url] = item
    return previous


def main():
    editorial_summary.reset_provider_state()
    prior_payload = read_payload(OUT, missing_ok=True)
    previous_queue = read_payload(QUEUE, missing_ok=True)
    if previous_queue.get("archive_reset_at") == prior_payload.get("archive_reset_at"):
        editorial_summary.restore_provider_cooldowns(previous_queue.get("provider_cooldowns"))
    previous_snapshot = json.dumps(prior_payload.get("articles", []), ensure_ascii=False, sort_keys=True)
    previously_published = {
        canonical_url(item.get("url")) for item in prior_payload.get("articles", [])
        if isinstance(item, dict) and publishable(item)
    }
    previous = load_previous(prior_payload)
    fresh = []
    successful_feeds = 0
    feed_status = []
    archive_reset_at = prior_payload.get("archive_reset_at")
    for feed_url, category in FEEDS:
        items, feed_ok, feed_error = parse_feed(feed_url, category, enrich_metadata=False)
        before_reset = len(items)
        items = [item for item in items if is_after_archive_reset(item, archive_reset_at)]
        ignored_before_reset = before_reset - len(items)
        if ignored_before_reset:
            print("{}: ignorati {} contenuti precedenti alla cancellazione archivio.".format(
                urlparse(feed_url).netloc, ignored_before_reset
            ))
        feed_status.append({
            "source": urlparse(feed_url).netloc.lower().removeprefix("www."),
            "ok": feed_ok,
            "articles": len(items),
            "eligible_articles": sum(1 for item in items
                                     if is_important_story(item)),
            "error": feed_error,
        })
        if feed_ok:
            successful_feeds += 1
        fresh.extend(items)

    if not fresh:
        print("Nessuna nuova notizia dai feed: continuo il backfill dell’archivio esistente.")

    # Do not re-import or overwrite stories already in the archive.
    # Normalize every URL before comparing so tracking parameters and URL
    # variants do not create duplicate entries.
    merged = dict(previous)
    seen_urls = set(previous)
    added = 0
    duplicates = 0
    new_article_urls = set()
    known_titles = {re.sub(r"\W+", " ", str(title).casefold()).strip()
                    for item in previous.values() for title in (item.get("title"), source_headline(item)) if title}
    known_title_terms = [title_terms(title) for item in previous.values()
                         for title in (item.get("title"), source_headline(item)) if title]
    for article in fresh:
        url = canonical_url(article.get("url"))
        if not url:
            continue
        article["url"] = url
        article["id"] = url
        if not is_important_story(article):
            continue
        article["editorial_status"] = "pending"
        article["category"] = classify_article(article)
        if url in seen_urls:
            duplicates += 1
            # Keep the existing record and its verified image, but enrich its
            # publisher-supplied description when the fresh feed has more detail.
            existing = merged[url]
            if len(article.get("excerpt", "")) > len(existing.get("excerpt", "")):
                existing["excerpt"] = article["excerpt"][:2200]
            if not existing.get("author") and article.get("author"):
                existing["author"] = article["author"]
            # A refreshed publisher feed can restore an image discarded by a
            # previous verification. Keep the existing retry window intact.
            if not existing.get("image_verified") and not existing.get("image") and article.get("image"):
                existing["image"] = article["image"]
            continue
        if any(same_editorial_event(article, item) for item in merged.values()):
            duplicates += 1
            continue
        title_key = re.sub(r"\W+", " ", str(article.get("title") or "").casefold()).strip()
        if title_key and (title_key in known_titles or likely_duplicate_title(article.get("title"), known_title_terms)):
            duplicates += 1
            continue
        known_titles.add(title_key)
        known_title_terms.append(title_terms(article.get("title")))
        seen_urls.add(url)
        new_article_urls.add(url)
        merged[url] = article
        added += 1
    print(f"Nuovi articoli: {added}; già presenti/duplicati ignorati: {duplicates}.")
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_AGE_DAYS)
    recent = []
    for item in merged.values():
        if item.get("language") != "it":
            continue
        try:
            published = datetime.fromisoformat((item.get("date") or "").replace("Z", "+00:00"))
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            if published < cutoff:
                continue
        except (TypeError, ValueError):
            continue
        recent.append(item)
    published_candidates, queued_candidates = partition_archive(recent, previously_published)
    articles = published_candidates + queued_candidates


    # Recheck every unverified archive image in bounded batches, including records
    # that already have an image URL and a complete excerpt. This prevents older
    # records from being skipped forever by metadata-only backfill filters.
    image_now = datetime.now(timezone.utc)
    image_due = [item for item in articles if not item.get("image_verified") and image_backfill_due(item, image_now)]
    ready_images = sorted((item for item in image_due if publishable(item)), key=candidate_rank, reverse=True)
    image_backfill_candidates = ready_images[:MAX_IMAGE_BACKFILLS_PER_RUN]
    image_backfill_candidates += select_editorial_candidates(
        [item for item in image_due if not publishable(item)],
        MAX_IMAGE_BACKFILLS_PER_RUN - len(image_backfill_candidates), published_candidates
    )
    image_backfill_urls = {
        canonical_url(item.get("url")) for item in image_backfill_candidates
        if canonical_url(item.get("url"))
    }
    metadata_backfill_candidates = [
        item for item in image_backfill_candidates
        if not item.get("image") or len(item.get("excerpt", "")) < 250
    ]
    for item in image_backfill_candidates:
        item["image_attempted_at"] = image_now.isoformat()
        item["image_retry_after"] = (image_now + timedelta(hours=IMAGE_BACKFILL_RETRY_HOURS)).isoformat()
    if metadata_backfill_candidates:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
            metadata_rows = list(executor.map(
                fetch_page_metadata,
                [item.get("url", "") for item in metadata_backfill_candidates],
            ))
        for article, metadata in zip(metadata_backfill_candidates, metadata_rows):
            if not article.get("image_verified") and metadata.get("image"):
                article["image"] = metadata["image"]
            if len(metadata.get("description", "")) > len(article.get("excerpt", "")):
                article["excerpt"] = metadata["description"][:2200]
            if not article.get("author") and metadata.get("author"):
                article["author"] = metadata["author"]

    # Verify the bounded image batch before spending requests on editorial generation.
    to_verify = [item for item in articles
                 if canonical_url(item.get("url")) in image_backfill_urls
                 and item.get("image") and not item.get("image_verified")]
    if to_verify:
        print(f"Verifica fotografica: {len(to_verify)} immagini da controllare.")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            checked = list(executor.map(verify_image, to_verify))
        checked_by_url = {item["url"]: item for item in checked}
        articles = [checked_by_url.get(item["url"], item) for item in articles]
        valid_images = sum(1 for item in articles if item.get("image_verified"))
        print(f"Fotografie verificate: {valid_images}/{len(articles)} articoli.")

    # Process existing articles even when RSS has no new entries. Publisher
    # excerpts are metadata only and are never substituted for editorial copy.
    editorial_api_retry_after = prior_payload.get("editorial_api_retry_after")
    has_ai_provider = bool(os.getenv("GROQ_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip())
    # Gemini fallback is attempted within one generation attempt. A persisted
    # global cooldown means every configured provider has already been exhausted.
    editorial_api_ready = editorial_ai_ready(editorial_api_retry_after)
    if has_ai_provider and editorial_api_ready:
        prior_payload["editorial_api_retry_after"] = ""
        now = datetime.now(timezone.utc)
        new_candidates = sorted(
            (item for item in articles
             if canonical_url(item.get("url")) in new_article_urls
             and not item.get("editorial_summary")
             and item.get("image_verified") is True
             and is_important_story(item)
             and summary_retry_due(item, now)),
            key=lambda item: item.get("date") or "0000",
            reverse=True,
        )
        older_candidates = sorted(
            (item for item in articles
             if canonical_url(item.get("url")) not in new_article_urls
             and not item.get("editorial_summary")
             and item.get("image_verified") is True
             and is_important_story(item)
             and summary_retry_due(item, now)),
            key=lambda item: item.get("date") or "9999",
            reverse=False,
        )
        candidates = select_editorial_candidates(
            new_candidates + older_candidates, MAX_SUMMARIES_PER_RUN, published_candidates
        )
        print("Sintesi AI in coda: {} (massimo {} per esecuzione).".format(len(candidates), MAX_SUMMARIES_PER_RUN))
        for article in candidates:
            if not editorial_summary.provider_budget_available():
                print("Budget richieste AI per esecuzione raggiunto: conservo i candidati rimanenti.")
                break
            fetched_text = fetch_article_text(article.get("url", ""))
            source_text, source_kind = editorial_source_material(article, fetched_text)
            if source_kind == "publisher_feed_description":
                print("Pagina non disponibile in forma completa: uso la descrizione estesa della fonte RSS — {}.".format(
                    str(article.get("title") or "")[:90]
                ))
            evidence = editorial_summary.editorial_evidence(article, source_text)
            summary, level = generate_editorial_summary(
                article, source_text,
                quality_check=lambda text: editorial_quality_issue(text, evidence),
            )
            # Keep the publication gate independent of provider behavior.
            if summary and (issue := editorial_quality_issue(summary, evidence)):
                print("Sintesi scartata: " + issue)
                summary = ""
            if summary and article.get("source_language") == "en":
                translated = article.get("editorial_title")
                if not editorial_summary.valid_italian_headline(translated, article.get("source_title")):
                    summary = ""
                elif any(likely_duplicate_title(translated, [title_terms(item.get("title"))])
                         or str(translated).strip().casefold() == str(item.get("title", "")).strip().casefold()
                         for item in published_candidates if item.get("url") != article.get("url")):
                    print("Notizia internazionale già coperta: scarto il duplicato.")
                    article["editorial_duplicate"] = True
                    summary = ""
                else:
                    article["title"] = translated
            if summary:
                article["editorial_summary"] = summary
                article["editorial_level"] = level
                article["editorial_word_count"] = editorial_summary._word_count(summary)
                article["editorial_status"] = "ready"
                article["editorial_source_kind"] = source_kind
                article["editorial_quality_version"] = "2026-12-21-v2"
                article.pop("editorial_retry_after", None)
                article.pop("editorial_attempted_at", None)
                article.pop("editorial_failure_count", None)
                article.pop("editorial_failure_reason", None)
                print("Sintesi editoriale generata: {}".format(article.get("title", "")[:90]))
            else:
                if editorial_summary.LAST_FAILURE_KIND == "run_budget":
                    print("Budget richieste AI raggiunto durante il tentativo: conservo il candidato per la prossima esecuzione.")
                    break
                attempted_at = datetime.now(timezone.utc)
                article["editorial_attempted_at"] = attempted_at.isoformat()
                source_insufficient = (len(source_text.strip()) < editorial_summary.MIN_SOURCE_CHARS
                                       or editorial_summary.LAST_FAILURE_KIND == "source_insufficient")
                article["editorial_status"] = (
                    "source_unavailable" if source_insufficient
                    else "generation_deferred"
                )
                global_retry_after = editorial_global_retry_after(attempted_at)
                if editorial_summary.QUOTA_EXHAUSTED_FOR_RUN:
                    article["editorial_retry_after"] = global_retry_after
                    prior_payload["editorial_api_retry_after"] = global_retry_after
                    print("Quota AI esaurita: sospendo la coda fino a {}.".format(global_retry_after))
                    break
                if editorial_summary.AI_PROVIDER_UNAVAILABLE_FOR_RUN:
                    article["editorial_retry_after"] = global_retry_after
                    prior_payload["editorial_api_retry_after"] = global_retry_after
                    print("Provider AI non disponibile: sospendo la coda fino a {}.".format(global_retry_after))
                    break
                # Repeatedly invalid or insufficient sources should not crowd out fresh stories.
                prior_count = article.get("editorial_failure_count", 0)
                failures = min(4, (prior_count if type(prior_count) is int and prior_count >= 0 else 0) + 1)
                article["editorial_failure_count"] = failures
                article["editorial_failure_reason"] = "source_insufficient" if source_insufficient else "invalid_output"
                hours = min(48, (12 if source_insufficient else EDITORIAL_PROVIDER_RETRY_HOURS) * 2 ** (failures - 1))
                article["editorial_retry_after"] = (attempted_at + timedelta(hours=hours)).isoformat()
                print("Sintesi editoriale rinviata per {} ore: {}".format(hours, article.get("title", "")[:90]))
    elif has_ai_provider and not editorial_api_ready:
        print("Quota AI in pausa fino a {}: evito richieste inutili.".format(editorial_api_retry_after))
    else:
        for article in articles:
            if not article.get("editorial_summary"):
                article["editorial_status"] = "generation_deferred"
        print("Nessun provider AI configurato: nessun estratto viene promosso ad articolo editoriale.")
    print("Richieste AI effettuate: {}/{}.".format(
        editorial_summary.PROVIDER_REQUESTS, editorial_summary.MAX_PROVIDER_REQUESTS_PER_RUN))

    # Final classification uses the enriched metadata and any validated editorial
    # opening, including when a duplicate receives a better publisher description.
    for article in articles:
        article["category"] = classify_article(
            article, summary=article.get("editorial_summary", "") if article.get("editorial_status") == "ready" else ""
        )

    for article in articles:
        if article["category"] == "Streetwear":
            article["category"] = "Fashion"
    articles, queued = partition_archive(articles, previously_published)
    queue_payload = {"archive_reset_at": archive_reset_at, "articles": queued}
    cooldowns = editorial_summary.active_provider_cooldowns()
    if cooldowns:
        queue_payload["provider_cooldowns"] = cooldowns
    if read_payload(QUEUE, missing_ok=True) != queue_payload:
        write_payload(QUEUE, queue_payload)
    current_snapshot = json.dumps(articles, ensure_ascii=False, sort_keys=True)
    if (current_snapshot == previous_snapshot
            and prior_payload.get("feed_status") == feed_status
            and prior_payload.get("feeds_ok") == successful_feeds
            and prior_payload.get("editorial_api_retry_after", "") == (editorial_api_retry_after or "")
            and prior_payload.get("editorial_queue_count") == len(queued)):
        print(f"Nessuna modifica pubblica: {len(articles)} articoli, {len(queued)} in coda.")
        return

    payload = {
        "editorial_rebuild_version": EDITORIAL_REBUILD_VERSION,
        "editorial_queue_count": len(queued),
        "editorial_api_retry_after": prior_payload.get("editorial_api_retry_after", ""),
        "archive_reset_at": archive_reset_at,
        "archive_status": archive_status_from_previous(prior_payload, len(articles), successful_feeds),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "feeds_ok": successful_feeds,
        "feeds_total": len(FEEDS),
        "feed_status": feed_status,
        "language": "it",
        "image_verification": {
            "method": "HTTP, MIME, formato reale e risoluzione minima 1000x500",
            "verified_count": sum(1 for item in articles if item.get("image_verified")),
        },
        "articles": articles,
    }
    write_payload(OUT, payload)
    print(f"Archivio aggiornato: {len(articles)} articoli da {successful_feeds}/{len(FEEDS)} feed.")


if __name__ == "__main__":
    main()
