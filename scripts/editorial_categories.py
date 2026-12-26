"""Deterministic, Italian-first editorial classification for ATELIER.

Classify the subject of the story, not isolated words or its publisher.
Streetwear remains an internal subcategory of Moda for existing preferences.
"""
import re
import unicodedata

# Keep these aligned with the archive filters and account preferences.
CATEGORIES = frozenset({
    "Fashion", "Streetwear", "Design", "Art & Culture", "Technology",
    "Architecture", "Business", "Lifestyle",
})
SOURCE_CATEGORIES = {
    "vogue.it": "Fashion",
    "pambianconews.com": "Fashion",
    "ilsole24ore.com": "Fashion",
    "outpump.com": "Streetwear",
    "sneakersmagazine.it": "Streetwear",
    "ad-italia.it": "Design",
    "exibart.com": "Art & Culture",
    "finestresullarte.info": "Art & Culture",
    "dezeen.com": "Design",
    "archdaily.com": "Architecture",
    "fashionista.com": "Fashion",
}

# Each group scores once, irrespective of how often a word is repeated.
# Multiword and specific subject signals receive more weight than generic ones.
_SIGNALS = {
    "Fashion": (
        (5, r"fashion show|runway show|creative director|fashion week|haute couture|pr[eê]t[- ]?[aà][- ]?porter|fashion week|sfilat[ae]|passerell[ae]|runway|lookbook|campagna (?:pubblicitaria|moda)|design (?:di moda|della moda)|direzion[ei] creativ[ae]|direttor[ei] creativ[oi]|direttric[ei] creativ[ae]"),
        (4, r"fashion collection|clothing collection|ready.to.wear|collezion[ei] (?:di |d[ei]l |della )?(?:abit[oi]|abbigliamento|moda|cap[oi]|accessori)|outfit|guardarob[ae]|abbigliamento|vestir[ei]|indoss\w*|abbina\w*|tailoring|sartoria|menswear|womenswear"),
        (3, r"abit[oi]|cappott[oi]|capispalla|capospalla|stival[ei]|blazer|camici[ae]|pantalon[ei]|gonn[ae]|giacc[ae]|giacche|giacchett[ae]|jeans|trench|décolleté|scarpe|calzature|bors[ae]|gioiell[oi]|anell[oi]|accessori|profum[oi]|make[- ]?up|skincare|maglieria|tessut[oi]"),
        (2, r"moda|fashion|maison|stilist[ai]|beauty|lusso|collezion[ei]"),
    ),
    "Streetwear": (
        (5, r"streetwear|street[- ]style|sneakers?|skateboard|skatewear|sneaker culture"),
        (3, r"street fashion|sneakerhead\w*|skate shoes"),
    ),
    "Business": (
        (7, r"revenue|earnings|operating profit|financial results|fatturat[oi]|ricavi|utile netto|utili netti|risultati finanziari|bilanci[oi]|ebitda|margine operativo|mercato azionario|quotazione in borsa|revenue|net profit"),
        (6, r"acquisition|merger|chief executive|appoints? (?:a |new )?(?:ceo|chief executive)|layoffs|bankruptcy|acquisizion[ei] (?:di |del |della |dell['’])?(?:brand|marchi[oi]|azienda|societ[aà]|gruppo)|acquisisc\w* (?:il |la |un |una |l['’])?(?:brand|marchi[oi]|azienda|societ[aà]|gruppo)|fusione societaria|amministrator[ei] delegat[oi]|amministratrice delegata|ceo|chief executive|licenziament[oi]|fallimento|ristrutturazione aziendale"),
        (5, r"\d+(?:[.,]\d+)?\s*(?:mln|milion[ei]|miliard[oi])(?:\s+(?:di )?euro|\s*€|\s+(?:nel|in|al)\s+q[1-4])|q[1-4]|vendite|crescita delle vendite|export|importazioni"),
        (4, r"funding for|finanziamenti? (?:per|alle)|pmi (?:della filiera|del settore)|mercato del lusso|strategia commerciale|piano industriale|espansione commerciale|rete (?:di vendita|distributiva)|apertura di (?:nuovi |nuove )?(?:negozi|store|boutique)|retail|distribuzione commerciale|investiment[oi] aziendal[ei]"),
    ),
    "Architecture": (
        (6, r"architecture|architects?|architetti|urban regeneration|urban planning|skyscrapers?|public infrastructure|architettur\w*|urbanistic\w*|rigenerazione urbana|pianificazione urbana|grattaciel[oi]|infrastruttur[ae]|nuov[oa] (?:edifici(?:o)?|ponte|quartiere)|progetto architettonico|facciat[ae]|struttura portante|masterplan"),
        (5, r"buildings?|housing project|housing|(?:public )?library|school(?: campus)?|museum extension|footbridge|masterplan|edifici(?:o)?|costruzion[ei] (?:di |del |della )?(?:edifici|museo|ponte|quartiere)|ampliamento (?:del|della|di un) (?:edificio|museo|palazzo)|(?:museo|hotel|edificio|grattacielo) progettato|progetta (?:un |una |il )?(?:museo|edificio|ponte|quartiere)|villa progettata"),
        (3, r"cantier[ei]|palazz[oi]|impianto urbano|piazza pubblica"),
    ),
    "Design": (
        (6, r"product design|furniture design|interior design|furniture collection|lighting design|design industriale|industrial design|interior design|design d['’]interni|arred\w*|mobilio|progettazione di (?:oggetti|mobili|prodotti)|design degli oggetti|collezion[ei] di (?:mobili|ceramiche|oggetti|lampade|arredi)"),
        (4, r"furniture|chairs?|lighting|ceramics|apartment|interiors|appartament[oi]|interni|camera da letto|poltron[ae]|divan[oi]|sedie|sedia|lampad[ae]|illuminazione|allestire la tavola|tavola di natale|centrotavola|ristrutturare casa|decorazione d['’]interni"),
        (3, r"design|oggett[oi]|ceramic[ae]|arredi|a casa|home tour"),
        (2, r"materiali|progettazione|showroom|mobili"),
    ),
    "Art & Culture": (
        (6, r"(?:una|la|della|alla|nella|questa|nuova|grande|prima|ultima|in) mostra|mostra (?:di|dedicata|immersiva|retrospettiva|curata)|mostre|esposizion[ei] artistich[ae]|muse[oi]|galleri[ae] d['’]arte|biennal[ei]|retrospettiv[ae]|vernissage|installazion[ei] artistich[ei]|mural[ei]|collezion[ei] di (?:opere|dipinti|sculture)|partecipazione culturale|patrimonio culturale"),
        (4, r"cinema|film|biopic|regista|fotografi[ae]|fotograf[oi]|letteratura|romanzo|teatro|festival|concert[oi]|album|musica|hip[- ]?hop|fumett[oi]|documentari[oi]|restaur\w*|opere d['’]arte|quadri|dipint[oi]"),
        (3, r"arte|artist[ai]|cultur[ae]|cultural[ei]|galleri[ae]|curator[ei]|curatric[ei]|scultur[ae]|tele|bibliotech[ae]|coreografi[ae]"),
    ),
    "Technology": (
        (6, r"artificial intelligence|intelligenza artificiale|(?:l['’]|dell['’])(?-i:AI|IA)|(?-i:AI|IA) (?:generativa|applicata|nel design|nella moda|cambia|trasforma|rivoluziona|crea)|machine learning|realt[aà] (?:virtuale|aumentata)|blockchain|robotic[ao]|algoritm[oi]|videogioch[io]|gaming|software|stampa 3d|3d printing"),
        (4, r"tecnologi[ae]|tecnologic[oaie]|dispositiv[oi] indossabil[ei]|piattaforma digitale|innovazione digitale|strumenti digitali|materiali intelligenti"),
        (2, r"digitale|digitali|virtuale|virtuali"),
    ),
    "Lifestyle": (
        (5, r"viaggi(?:o)?|travel|weekend|hotel|ospitalit[aà]|destinazion[ei]|resort|wellness|benessere|fitness|stile di vita|lifestyle"),
        (3, r"sport|running|outdoor|vita quotidiana|tempo libero|turismo"),
    ),
}
RULES = {
    category: tuple((weight, re.compile(r"\b(?:" + pattern + r")\b", re.IGNORECASE))
                    for weight, pattern in groups)
    for category, groups in _SIGNALS.items()
}


def source_category(article):
    """Use a publisher's section only as a fallback, not as the classification."""
    source = str(article.get("source") or "").lower().removeprefix("www.")
    current = article.get("category")
    return SOURCE_CATEGORIES.get(source, current if isinstance(current, str) and current in CATEGORIES else "Fashion")


def _normalize(value):
    return unicodedata.normalize("NFC", str(value or "")).strip()


def _scores(value):
    # A checked fabric pattern is not a painting.
    value = re.sub(r"\b(?:a|con|stampa|motivo) quadri\b", "motivo check", value, flags=re.I)
    return {category: sum(weight for weight, pattern in groups if pattern.search(value))
            for category, groups in RULES.items()}


def infer_category(title, excerpt, current="Fashion", *, summary=""):
    """Prioritize the headline, use context to resolve ambiguity, and always return one valid category."""
    base = current if isinstance(current, str) and current in CATEGORIES else "Fashion"
    headline = _scores(_normalize(title))
    # Limit contextual evidence to the lead, so incidental references deeper in
    # a story cannot outweigh the subject. Only the validated summary is passed in.
    description = _scores(_normalize(excerpt)[:600])
    opening = _scores(_normalize(summary).split("\n\n", 1)[0][:650])
    ranked = {
        category: 4 * headline[category] + min(8, description[category])
        + min(4, opening[category]) for category in RULES
    }
    # Weak generic mentions alone are not sufficient to change the publisher's topic.
    maximum = max(ranked.values())
    if maximum < 3 or (not any(headline.values()) and max(description.values()) < 5 and max(opening.values()) < 5):
        return base
    tied = [category for category, score in ranked.items() if score == maximum]
    if base in tied:
        return base
    if len(tied) > 1:
        # Prefer specific headline evidence to incidental context. The fixed rule
        # order is only a final tie-break and never depends on dictionary input.
        return max(tied, key=lambda category: (headline[category], description[category]))
    return tied[0]


def classify_article(article, *, summary=""):
    """Classify a record using its actual content and original publisher fallback."""
    headline = _normalize(article.get("source_title") or article.get("title"))
    # Fiscal and market developments in the art industry are business stories.
    if (re.search(r"\b(?:iva|aliquota|fisco|fiscalit[aà])\b", headline, re.I)
            and re.search(r"\b(?:arte|opere|antiquariato|gallerie)\b", headline, re.I)) or (
            re.search(r"\b(?:antiquariato|mercato dell[’\']arte)\b", headline, re.I)
            and re.search(r"\b(?:mercato|crisi|ricavi|vendite|fatturato|calo)\b", headline, re.I)):
        return "Business"
    # Building projects are architecture even when "design" is used as a verb.
    if article.get("source") in {"archdaily.com", "dezeen.com"}:
        project = re.search(r"\b(?:conversion|convert\w*|adaptive reuse|redevelop\w*|renovation|design\w*|transform\w*|complet\w*)\b", headline, re.I)
        building = re.search(r"\b(?:warehouse|building|venue|campus|opera|museum|school|housing|waterfront|public space)\b", headline, re.I)
        product = re.search(r"\b(?:furniture|chair|lighting|product|lamp)\b", headline, re.I)
        if project and building and not product:
            return "Architecture"
    return infer_category(headline, article.get("excerpt"), source_category(article), summary=summary)
