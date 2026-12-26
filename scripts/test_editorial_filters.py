import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fetch_news
from editorial_categories import CATEGORIES, classify_article
from unittest.mock import patch
from fetch_news import infer_category, is_relevant, source_category, summary_retry_due, image_backfill_due


class EditorialFilterTests(unittest.TestCase):
    def test_excludes_general_interest_feed_noise(self):
        samples = [
            {"title": "Oroscopo di oggi della Bilancia", "url": "https://example.com/oroscopo"},
            {"title": "Apnee del sonno: sintomi e rimedi", "url": "https://example.com/salute"},
            {"title": "Come smettere di guardare il telefono continuamente", "url": "https://example.com"},
            {"title": "Allergie mattutine e materiali in camera da letto", "url": "https://example.com"},
            {"title": "Destinazioni esotiche per l'inverno", "url": "https://example.com"},
        ]
        for article in samples:
            with self.subTest(title=article["title"]):
                self.assertFalse(is_relevant(article))

    def test_unrelated_excerpt_terms_do_not_exclude_a_story(self):
        self.assertTrue(is_relevant({
            "title": "La nuova collezione debutta a Milano",
            "excerpt": "Il testo cita dieta e sintomi soltanto come esempi secondari.",
        }))

    def test_failed_summary_has_a_retry_cooldown(self):
        now = datetime.now(timezone.utc)
        self.assertFalse(summary_retry_due({
            "editorial_retry_after": (now.replace(microsecond=0)).isoformat()
        }, now=now.replace(microsecond=0) - timedelta(seconds=1)))
        self.assertTrue(summary_retry_due({
            "editorial_retry_after": (now - timedelta(seconds=1)).isoformat()
        }, now=now))

    def test_image_backfill_respects_retry_window_and_verified_state(self):
        now = datetime.now(timezone.utc)
        pending = {"image_retry_after": (now + timedelta(hours=2)).isoformat()}
        expired = {"image_retry_after": (now - timedelta(seconds=1)).isoformat()}
        verified = {"image_verified": True}
        self.assertFalse(image_backfill_due(pending, now=now))
        self.assertTrue(image_backfill_due(expired, now=now))
        self.assertFalse(image_backfill_due(verified, now=now))

    def test_legacy_archive_filters_noise_without_writing_before_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "articles.json"
            queue_path = Path(directory) / "queue.json"
            today = datetime.now(timezone.utc).isoformat()
            original = {"archive_status": "active", "articles": [
                {"id": "https://example.com/fashion", "url": "https://example.com/fashion",
                 "title": "La nuova collezione debutta a Milano", "excerpt": "Il designer presenta la collezione di moda.",
                 "source": "vogue.it", "category": "Fashion", "language": "it", "date": today},
                {"id": "https://example.com/oroscopo", "url": "https://example.com/oroscopo",
                 "title": "Oroscopo della settimana", "excerpt": "Previsioni astrologiche.",
                 "source": "vogue.it", "category": "Fashion", "language": "it", "date": today},
            ]}
            archive_path.write_text(json.dumps(original), encoding="utf-8")
            with patch.object(fetch_news, "OUT", str(archive_path)), patch.object(fetch_news, "QUEUE", str(queue_path)):
                previous = fetch_news.load_previous()
                self.assertEqual(len(previous), 1)
                self.assertEqual(next(iter(previous.values()))["title"], "La nuova collezione debutta a Milano")
                self.assertEqual(json.loads(archive_path.read_text(encoding="utf-8")), original)
                self.assertFalse(queue_path.exists())
                with patch.object(fetch_news, "FEEDS", []), patch.object(fetch_news, "fetch_page_metadata", return_value={}), patch.dict("os.environ", {"GROQ_API_KEY": "", "GEMINI_API_KEY": ""}):
                    fetch_news.main()
                self.assertEqual(json.loads(archive_path.read_text(encoding="utf-8"))["articles"], [])
                queued = json.loads(queue_path.read_text(encoding="utf-8"))["articles"]
                self.assertEqual(len(queued), 1)
                self.assertEqual(queued[0]["title"], "La nuova collezione debutta a Milano")

    def test_keeps_editorial_topics(self):
        samples = [
            {"title": "La nuova collezione debutta a Milano"},
            {"title": "Una mostra di fotografia contemporanea"},
            {"title": "Un progetto di architettura nel centro storico"},
            {"title": "Il design dei nuovi oggetti in ceramica"},
        ]
        for article in samples:
            with self.subTest(title=article["title"]):
                self.assertTrue(is_relevant(article))

    def test_art_fiscal_and_market_reports_are_business(self):
        for title in ("IVA al 5% sull’arte, un anno dopo", "Antiquariato in crisi: le sfide del mercato italiano"):
            self.assertEqual(classify_article({"title": title, "source": "finestresullarte.info", "category": "Art & Culture"}), "Business")

    def test_restores_feed_base_category(self):
        self.assertEqual(source_category({"source": "exibart.com", "category": "Technology"}), "Art & Culture")
        self.assertEqual(source_category({"source": "ad-italia.it", "category": "Architecture"}), "Design")
        self.assertEqual(source_category({"source": "pambianconews.com", "category": "Business"}), "Fashion")
        self.assertEqual(source_category({"source": "outpump.com", "category": "Fashion"}), "Streetwear")
        self.assertEqual(source_category({"source": "sneakersmagazine.it", "category": "Fashion"}), "Streetwear")

    def test_classifies_editorial_sections(self):
        cases = [
            ("Sneakers e streetwear", "", "Fashion", "Streetwear"),
            ("Golden Goose: oltre 200 mln nel Q3", "", "Fashion", "Business"),
            ("Una villa di architettura contemporanea", "", "Design", "Architecture"),
            ("L'intelligenza artificiale nel progetto creativo", "", "Fashion", "Technology"),
            ("Il nuovo design degli oggetti", "", "Fashion", "Design"),
            ("Una mostra di fotografia", "", "Fashion", "Art & Culture"),
            ("Nuovi hotel per un weekend di viaggio", "", "Streetwear", "Lifestyle"),
            ("Gli anelli del potere: storia e significato", "Un approfondimento con parole AI e ai materiali", "Fashion", "Fashion"),
            ("A Milano si apre il cantiere del futuro Museo nazionale", "Un progetto di tecnologia e cultura", "Art & Culture", "Art & Culture"),
            ("Come abbinare cappotto midi e décolleté", "Un racconto di street style e moda", "Fashion", "Fashion"),
            ("The game is NOT HER: il progetto di Elena Bellantoni", "Investimenti e retail nel sistema dell'arte", "Art & Culture", "Art & Culture"),
        ]
        for title, excerpt, current, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(infer_category(title, excerpt, current), expected)


    def test_primary_topic_wins_over_incidental_words_and_source(self):
        cases = [
            ("Nike presenta una nuova sneaker in collaborazione con un artista", "Un progetto creativo e una partnership", "Fashion", "Streetwear"),
            ("Adidas: i ricavi delle sneakers crescono", "Nuova strategia commerciale", "Streetwear", "Business"),
            ("Prada mostra la nuova collezione di abiti", "Una partnership tra creativi", "Fashion", "Fashion"),
            ("La nuova collezione di ceramiche", "Oggetti e materiali per la casa", "Fashion", "Design"),
            ("Una villa progettata da un architetto", "Arredi moderni e divani", "Design", "Architecture"),
            ("Come arredare un appartamento a Milano", "L'edificio storico ospita mobili e opere d'arte", "Architecture", "Design"),
            ("Una mostra dedicata alla moda", "Il museo presenta gli abiti della collezione", "Fashion", "Art & Culture"),
            ("L’AI rivoluziona la moda", "Un algoritmo crea nuovi materiali", "Fashion", "Technology"),
            ("Come abbinare i tessuti ai materiali", "La nuova collezione propone abiti", "Fashion", "Fashion"),
            ("Partenza per un weekend in un hotel di design", "Un soggiorno e un itinerario di viaggio", "Design", "Lifestyle"),
            ("Il nuovo museo progettato da un architetto", "Architettura e facciata dell'edificio", "Art & Culture", "Architecture"),
            ("Una nuova stagione", "Il brand annuncia fatturato e ricavi in crescita", "Fashion", "Business"),
            ("Una nuova stagione", "Un articolo dedicato al nuovo museo e alla mostra", "Design", "Art & Culture"),
            ("Fanno parte del nuovo progetto", "", "Design", "Design"),
        ]
        for title, excerpt, current, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(infer_category(title, excerpt, current), expected)

    def test_checked_fabric_is_not_classified_as_visual_art(self):
        self.assertEqual(infer_category(
            "Trench a quadri e stivali Hunter", "Moda e abbigliamento", "Fashion"
        ), "Fashion")

    def test_validated_summary_can_resolve_generic_headline(self):
        self.assertEqual(infer_category(
            "Il futuro prende forma", "", "Fashion",
            summary="Il museo presenta una mostra dedicata alla fotografia contemporanea."
        ), "Art & Culture")

    def test_category_is_valid_and_repeated_words_do_not_inflate_score(self):
        self.assertIn(infer_category("", "", "non esistente"), CATEGORIES)
        self.assertEqual(infer_category("La nuova sfilata", "retail " * 100, "Fashion"), "Fashion")

    def test_classification_uses_enriched_rss_metadata(self):
        xml = b"""<rss><channel><item><title>Il futuro prende forma</title>
            <link>https://www.vogue.it/notizia</link><description>Una notizia.</description>
            <pubDate>Wed, 12 Nov 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        with patch.object(fetch_news, "fetch_page_metadata", return_value={
            "description": "Il museo presenta una mostra di fotografia e opere d'arte.",
            "image": "", "author": "Redazione",
        }):
            articles = fetch_news.parse_rss_items(xml, "Fashion", "vogue.it")
        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0]["category"], "Art & Culture")

    def test_current_archive_reclassifies_interior_design_without_changing_content(self):
        cases = [
            ("Questo appartamento dal gusto retrò ci offre ottimi spunti per ristrutturare casa, valorizzando le cementine d’epoca", "Design"),
            ("L’appartamento a Berlino di due creativi ha il fascino di uno showroom", "Design"),
        ]
        for title, expected in cases:
            article = {"title": title, "source": "ad-italia.it", "category": "Architecture"}
            before = dict(article)
            self.assertEqual(classify_article(article), expected)
            self.assertEqual(article, before)


if __name__ == "__main__":
    unittest.main()
