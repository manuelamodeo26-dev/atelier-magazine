import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import fetch_news as f
from test_sitemap import ready_article
from validate_archive import validate_payload


def record(i, *, ready=False, photo=True):
    url = f"https://example.com/story-{i}"
    a = ready_article(url, datetime.now(timezone.utc).isoformat()) if ready else {
        "id": url, "url": url, "title": "Il MAXXI inaugura una retrospettiva di arte contemporanea",
        "date": datetime.now(timezone.utc).isoformat(), "category": "Art & Culture",
        "source": "example.com", "language": "it", "editorial_status": "pending",
    }
    if ready:
        a["title"] = "Prada presenta la nuova sfilata durante la fashion week"
    a.update(url=url, image="https://example.com/photo.jpg" if photo else "",
             image_verified=photo, image_width=1200 if photo else 0,
             image_height=700 if photo else 0, image_format="jpeg" if photo else "")
    return a


class EditorialQueueTests(unittest.TestCase):
    def test_only_approved_records_and_verified_new_images_enter_public_archive(self):
        old = record(0, ready=True, photo=False)
        valid = record(1, ready=True)
        invalid = record(2, ready=True)
        invalid["editorial_word_count"] = 1
        pending = record(3)
        missing_photo = record(4, ready=True, photo=False)
        public, queued = f.partition_archive([old, valid, invalid, pending, missing_photo], {old["url"]})
        self.assertEqual({a["url"] for a in public}, {old["url"], valid["url"]})
        self.assertEqual({a["url"] for a in queued}, {invalid["url"], pending["url"], missing_photo["url"]})

    def test_queue_is_bounded_and_prioritizes_industry_reporting(self):
        low = record(1)
        low["title"] = "Come abbinare i vestiti: consigli"
        high = record(2)
        high["title"] = "Il MAXXI apre una nuova mostra di arte contemporanea"
        public, queued = f.partition_archive([low, high] + [record(i) for i in range(3, 100)], set())
        self.assertEqual(public, [])
        self.assertEqual(len(queued), f.MAX_QUEUE)
        self.assertNotIn(low, queued)

    def test_unready_record_is_rejected_by_public_validator(self):
        errors, _ = validate_payload({"articles": [record(1)], "feeds_ok": 0, "feeds_total": 0})
        self.assertTrue(any("non pubblicabile" in error for error in errors))

    def test_unavailable_ai_keeps_public_archive_unchanged(self):
        old = record(0, ready=True)
        pending = record(1)
        with tempfile.TemporaryDirectory() as t:
            out, queue = str(Path(t)/"articles.json"), str(Path(t)/"queue.json")
            f.write_payload(out, {"archive_status": "active", "articles": [old], "feeds_ok": 0, "feeds_total": 0})
            with patch.object(f, "OUT", out), patch.object(f, "QUEUE", queue), patch.object(f, "FEEDS", [("https://example.com/feed", "Fashion")]), patch.object(f, "parse_feed", return_value=([pending],True,"")), patch.dict(os.environ, {"GROQ_API_KEY":"", "GEMINI_API_KEY":""}):
                f.main()
                public = f.read_payload(out)
                self.assertEqual([a["url"] for a in public["articles"]], [old["url"]])
                self.assertEqual(f.read_payload(queue)["articles"][0]["editorial_status"], "generation_deferred")
                self.assertEqual(validate_payload(public)[0], [])

    def test_same_title_from_another_url_is_not_imported_twice(self):
        old = record(0, ready=True)
        duplicate = record(1)
        duplicate["title"] = old["title"].upper() + "!"
        with tempfile.TemporaryDirectory() as t:
            out, queue = str(Path(t)/"articles.json"), str(Path(t)/"queue.json")
            f.write_payload(out, {"archive_status": "active", "articles": [old], "feeds_ok": 0, "feeds_total": 0})
            with patch.object(f, "OUT", out), patch.object(f, "QUEUE", queue), patch.object(f, "FEEDS", [("https://example.com/feed", "Fashion")]), patch.object(f, "parse_feed", return_value=([duplicate],True,"")), patch.dict(os.environ, {"GROQ_API_KEY":"", "GEMINI_API_KEY":""}):
                f.main()
                self.assertEqual(len(f.read_payload(out)["articles"]), 1)
                self.assertEqual(f.read_payload(queue)["articles"], [])

    def test_reset_marker_prevents_old_queue_from_reappearing(self):
        with tempfile.TemporaryDirectory() as t:
            queue = str(Path(t)/"queue.json")
            f.write_payload(queue, {"archive_reset_at": "old-reset", "articles": [record(1)]})
            with patch.object(f, "QUEUE", queue):
                self.assertEqual(f.load_previous({"archive_reset_at": "new-reset", "articles": []}), {})

    def test_source_checks_reject_unbacked_numbers_and_verbatim_copy(self):
        source = "Il museo presenta una mostra con 12 opere. " + " ".join(f"termine{i}" for i in range(30))
        self.assertFalse(f.has_source_support("Le opere sono 99.",source))
        self.assertFalse(f.has_source_support(source,source))
        self.assertFalse(f.has_source_support("Il museo apre.\n\nIl museo apre.",source))
        self.assertTrue(f.has_source_support("Una mostra raccoglie 12 lavori.",source))

    def test_selection_prioritizes_core_beats_without_forcing_shopping_filler(self):
        arts = [record(i) for i in range(10)]
        for a in arts:
            a["source"] = "exibart.com"
        fashion, design, shopping = record(20), record(21), record(22)
        fashion.update(title="La nuova collezione debutta in passerella", category="Fashion", source="vogue.it")
        design.update(title="Studio Rossi presenta un nuovo progetto di design industriale", category="Design", source="ad-italia.it")
        shopping.update(title="Regali di Natale: i migliori accessori in offerta", category="Fashion")
        selected = f.select_editorial_candidates(arts + [fashion, design, shopping], 4)
        self.assertIn(fashion, selected)
        self.assertIn(design, selected)
        self.assertNotIn(shopping, selected)
        self.assertTrue(any(a in arts for a in selected))

    def test_only_concrete_high_impact_stories_enter_queue(self):
        cases = [
            ("Prada nomina una nuova direttrice creativa", "Fashion", "", True),
            ("La nuova sfilata di un designer emergente debutta a Milano", "Fashion", "", True),
            ("Acquisizione di un marchio: il nuovo piano industriale", "Business", "", True),
            ("Cento milioni per le pmi: la manovra rinnova il credito design", "Design", "", True),
            ("Il MAXXI inaugura una retrospettiva", "Art & Culture", "", True),
            ("A Trieste apre uno spazio espositivo permanente", "Art & Culture", "", True),
            ("La cappella ritrova i colori dopo il restauro", "Art & Culture", "Finanziati dal PNRR gli interventi sulla cappella.", True),
            ("Nuovo progetto di rigenerazione urbana a Torino", "Architecture", "", True),
            ("Formazione creativa: nasce una rete nazionale", "Fashion", "", True),
            ("Museo EMMA: ecco perché visitarlo", "Art & Culture", "Una nuova mostra.", False),
            ("Una mostra in una galleria di quartiere", "Art & Culture", "In mostra nuove opere.", False),
            ("Taller Marmo e il party perfetto", "Fashion", "", False),
            ("Mobili Ikea o classici del design?", "Design", "", False),
            ("Ginger Rogers a casa: 10 foto", "Design", "", False),
            ("La nuova collezione", "Fashion", "Una notizia di moda.", False),
            ("IVA al 5% sulle opere d'arte: quando conviene e come si applica", "Art & Culture", "", False),
            ("Regali di Natale: i migliori accessori in offerta", "Fashion", "", False),
            ("Una rara scultura va all’asta", "Art & Culture", "", False),
        ]
        for title, category, excerpt, expected in cases:
            with self.subTest(title=title):
                article = {"title": title, "category": category, "excerpt": excerpt, "source": "example.com"}
                self.assertEqual(f.is_important_story(article), expected)

    def test_empty_queue_is_preferred_to_unimportant_filler(self):
        low = record(1)
        low["title"] = "Una mostra in una piccola galleria"
        low["excerpt"] = "Un progetto artistico."
        self.assertEqual(f.partition_archive([low], set()), ([], []))
        self.assertEqual(f.select_editorial_candidates([low], 4), [])

    def test_already_published_valid_article_is_preserved_but_low_priority_draft_is_not(self):
        old = record(0, ready=True)
        old["title"] = "Come abbinare i vestiti: consigli"
        draft = record(1, ready=True)
        draft["title"] = "Come arredare casa: idee regalo"
        published, queued = f.partition_archive([old, draft], {old["url"]})
        self.assertEqual(published, [old])
        self.assertEqual(queued, [])

    def test_rejected_feed_story_never_consumes_image_or_ai_requests(self):
        low = record(1, photo=False)
        low["title"] = "Una mostra in una galleria di quartiere"
        with tempfile.TemporaryDirectory() as t:
            out, queue = str(Path(t)/"articles.json"), str(Path(t)/"queue.json")
            f.write_payload(out, {"archive_status": "active", "articles": [], "feeds_ok": 0, "feeds_total": 0})
            f.write_payload(queue, {"archive_reset_at": None, "articles": [low]})
            with patch.object(f, "OUT", out), patch.object(f, "QUEUE", queue), patch.object(f, "FEEDS", [("https://example.com/feed", "Fashion")]), patch.object(f, "parse_feed", return_value=([low],True,"")), patch.dict(os.environ, {"GROQ_API_KEY":"test-key", "GEMINI_API_KEY":""}), patch.object(f, "fetch_page_metadata") as metadata, patch.object(f, "verify_image") as verify, patch.object(f, "fetch_article_text") as source, patch.object(f, "generate_editorial_summary") as generate:
                f.main()
                self.assertEqual(f.read_payload(queue)["articles"], [])
                self.assertEqual(f.read_payload(out)["feed_status"][0]["eligible_articles"], 0)
                for mocked in (metadata, verify, source, generate):
                    mocked.assert_not_called()

    def test_duplicate_title_variants_but_not_distinct_news_about_same_brand(self):
        titles = [f.title_terms("Prada presenta la nuova collezione primavera estate a Milano")]
        self.assertTrue(f.likely_duplicate_title("A Milano Prada presenta la nuova collezione primavera estate", titles))
        self.assertFalse(f.likely_duplicate_title("Prada annuncia nuovi investimenti per la manifattura italiana", titles))

    def test_heritage_beat_is_not_public_category(self):
        a = record(20)
        a.update(title="Una mostra dedicata alla moda", source="vogue.it")
        self.assertEqual(f.editorial_beat(a), "fashion_business")
        self.assertEqual(a["category"], "Art & Culture")

    def test_source_checks_reject_invented_decimals_repetition_and_language_errors(self):
        source = "Il museo presenta 12 opere e 5 sculture. L'investimento è di 1,5 milioni."
        self.assertFalse(f.has_source_support("Le opere sono 12,5.", source))
        self.assertTrue(f.has_source_support("L'investimento ammonta a 1.5 milioni.", source))
        paragraph = "Il museo presenta una nuova selezione delle opere della propria collezione."
        self.assertFalse(f.has_source_support(paragraph + " " + paragraph, source))
        self.assertFalse(f.has_source_support("I modelli comprendono capospalla voluminose.", source))
        foreign = " ".join("The artist presents a unique installation in the gallery today".split() * 40)
        self.assertTrue(f.editorial_quality_issue(foreign, source))


if __name__ == "__main__":
    unittest.main()
