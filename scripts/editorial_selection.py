"""Editorial triage before spending AI quota.

Rank newsworthiness rather than publisher, popularity or date alone. This is
a conservative metadata filter; the writing model still has to decline thin
or unsuitable source material. Existing published articles are not removed.
"""
import re
from datetime import datetime, timezone

# Consumer advice and self-promotion are not the editorial priority of ATELIER.
LOW_PRIORITY = re.compile(
    r"\b(?:come (?:indossare|abbinare|abbinarlo|abbinarli|vestirsi|arredare|decorare|"
    r"allestire|scegliere|comprare)|come abbinar\w*|consigli per|guida allo shopping|"
    r"da acquistare|da comprare|da indossare|must[- ]?have|shopping|"
    r"i migliori|le migliori|\d+\s+(?:idee|look|modelli|outfit|foto|prodotti|profumi|"
    r"consigli|tendenze|fragranze|capi)|ritual[ei] viso|skincare|trattamento viso|"
    r"dormire meglio|abitudin[ei] per dormire|oroscop\w*|dieta|dimagr\w*|"
    r"è uscito [\w ]*magazine|nuovo numero (?:di|del)\b)\b",
    re.IGNORECASE,
)
# These are groups of editorial events, not isolated category labels.
SIGNALS = (
    (7, r"fatturat[oi]|ricavi|risultati finanziari|utile netto|acquisizion\w*|"
        r"fusione societaria|nomina\w*|direttor[ei] creativ[oi]|direttric[ei] creativ[ae]|"
        r"direzione creativa|amministrator[ei] delegat[oi]|ceo|fallimento|licenziament[oi]"),
    (7, r"fashion week|haute couture|pr[eê]t[- ]?[aà][- ]?porter|sfilat[ae]|"
        r"passerell[ae]|nuova collezione|collezione (?:primavera|estate|autunno|inverno)|debutto (?:creativo|in passerella)|collezione (?:debutta|presentata)|"
        r"(?:presenta|svela|lancia|debutta con) (?:la |una |il )?(?:nuova )?collezione"),
    (7, r"restaur\w*|rigenerazione urbana|nuovo museo|riapr\w*|"
        r"patrimonio culturale|recupero (?:di|del|delle|degli) (?:opere|patrimonio|beni|"
        r"dipinti|orologi|tele|luoghi)|art bonus|ritrovament[oi]"),
    (6, r"mostr[ae] (?:di|dedicata|immersiva|a|al|alla)|"
        r"(?:una|la|nuova|in) mostra|retrospettiv[ae]|biennal[ei]|"
        r"premio (?:di|per)|arte fiera|museo (?:inaugura|nazionale)|"
        r"inaugur\w*|performance artistic\w*|nuovo allestimento"),
    (6, r"progetto (?:architettonico|di architettura|di design|industriale|di conservazione)|"
        r"design industriale|designer emergent[ei]|stilist[ai] emergent[ei]|intervista (?:al|alla|con il|con la) (?:designer|stilista)|materiali (?:innovativi|intelligenti|riciclati)|"
        r"nuov[oa] (?:edificio|quartiere|infrastruttura|grattacielo)|"
        r"architetto (?:progetta|firma)|stampa 3d|intelligenza artificiale|"
        r"tecnologia (?:innovativa|indossabile)|ricerca (?:scientifica|tessile)"),
    (6, r"studio (?:istat|di settore)|rapporto (?:istat|annuale)|"
        r"partecipazione culturale|dati (?:istat|di mercato)|"
        r"(?:scomparsa|scomparso|morta|morto) (?:il|la|a)|"
        r"primo [\w'’ -]{0,20}direttore|direttore donna"),
    (4, r"collaborazion\w*|progetto (?:speciale|creativo)|nuova collezione|"
        r"collezione [\w'’ -]{0,40}(?:202[0-9]|primavera|estate|autunno|inverno)|"
        r"brand emergent[ei]|designer emergent[ei]|intervista (?:al|alla|con)|"
        r"designer|stilist[ai]|artigianat[oi]|muse[oi]|galleria|"
        r"fotograf\w*|architettur\w*|opera d['’]arte"),
)
RULES = tuple((weight, re.compile(r"\b(?:" + pattern + r")\b", re.I))
              for weight, pattern in SIGNALS)
CORE_CATEGORIES = {"Fashion", "Streetwear", "Design", "Art & Culture",
                   "Architecture", "Business", "Technology"}
MIN_PRIORITY = 6


def editorial_priority(article):
    title = str(article.get("title") or "").strip()
    excerpt = str(article.get("excerpt") or "")[:900]
    if not title or LOW_PRIORITY.search(title):
        return 0
    # General lifestyle is selected only when an actual cultural/design/business
    # angle is evident, rather than a treatment, advice or consumer promotion.
    if article.get("category") not in CORE_CATEGORIES and not re.search(
        r"\b(?:progetto architettonico|architettura|design industriale|patrimonio culturale|risultati finanziari|mostra)\b", title + " " + excerpt, re.I
    ):
        return 0
    title_weights = [weight for weight, pattern in RULES if pattern.search(title)]
    context_weights = [weight for weight, pattern in RULES if pattern.search(excerpt)]
    direct = max(title_weights, default=0)
    context = max(context_weights, default=0)
    # A specific headline can stand alone. Context can identify a concrete
    # event in a generic title, but repetition and vague mentions cannot.
    if direct < MIN_PRIORITY and context < MIN_PRIORITY:
        return 0
    return max(direct, context) + min(3, max(0, len(title_weights) - 1)) + (1 if direct >= MIN_PRIORITY else 0)


def _published_at(article):
    try:
        date = datetime.fromisoformat(str(article.get("date") or "").replace("Z", "+00:00"))
        return (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, OverflowError):
        return 0


def select_summary_candidates(candidates, limit):
    """Select the strongest eligible news first; never fill a quota with weak stories."""
    ranked = [(editorial_priority(article), article) for article in candidates]
    ranked = [(score, article) for score, article in ranked if score >= MIN_PRIORITY]
    ranked.sort(key=lambda pair: (pair[0], _published_at(pair[1]),
                                  str(pair[1].get("id") or pair[1].get("url") or "")), reverse=True)
    return [article for _, article in ranked[:max(0, limit)]]

def bounded_archive(items, limit):
    """Retain published work before unselected feed metadata within the existing cap."""
    items = list(items)
    def retention(article):
        ready = article.get("editorial_status") == "ready" and bool(article.get("editorial_summary"))
        return (int(ready), 0 if ready else editorial_priority(article), _published_at(article))
    kept = sorted(items, key=retention, reverse=True)[:max(0, limit)]
    return sorted(kept, key=_published_at, reverse=True)
