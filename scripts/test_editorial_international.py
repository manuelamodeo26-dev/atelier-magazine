"""Regression tests for bilingual editorial admission, title translation and balanced coverage."""
import json
import unittest
from unittest.mock import MagicMock, patch

import editorial_summary as summary
import fetch_news as news
from editorial_categories import classify_article
from test_sitemap import ready_article
from validate_archive import validate_payload


class InternationalEditorialTests(unittest.TestCase):
    def setUp(self):
        summary.reset_provider_state()

    def test_international_feed_admits_concrete_reporting_only(self):
        cases = [
            ("Studio completes new public library", "archdaily.com", "Architecture", True),
            ("Studio unveils furniture collection made with recycled materials", "dezeen.com", "Design", True),
            ("Brand appoints a new creative director", "fashionista.com", "Fashion", True),
            ("The 10 best interiors to inspire your house", "dezeen.com", "Design", False),
            ("How to dress for fashion week", "fashionista.com", "Fashion", False),
            ("A beautiful house tour", "archdaily.com", "Architecture", False),
        ]
        for title, source, category, expected in cases:
            with self.subTest(title=title):
                article = {"title": title, "category": category, "source": source, "source_language": "en"}
                self.assertEqual(news.is_important_story(article), expected)
                if expected:
                    self.assertEqual(classify_article(article), category)

    def test_international_rss_keeps_original_headline(self):
        raw = b'<rss><channel><item><title>Studio completes new public library</title><link>https://archdaily.com/1</link><description>New library for the city.</description><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>'
        article = news.parse_rss_items(raw, "Architecture", "archdaily.com", enrich_metadata=False)[0]
        self.assertEqual(article["source_language"], "en")
        self.assertEqual(article["source_title"], article["title"])

    def test_title_translation_cannot_be_missing_or_unchanged(self):
        article = ready_article("https://example.com/library", "2026-12-21T10:00:00+00:00")
        article.update(title="Studio completes a new public library", source_title="Studio completes a new public library", source_language="en")
        self.assertFalse(news.publishable(article))
        self.assertTrue(any("titolo italiano" in e for e in validate_payload({"articles":[article],"feeds_ok":0,"feeds_total":0})[0]))
        article.update(title="Lo studio completa una nuova biblioteca pubblica", editorial_title="Lo studio completa una nuova biblioteca pubblica")
        self.assertTrue(news.publishable(article))
        self.assertFalse(summary.valid_italian_headline("A new library opens in Paris", "Studio completes a public library"))

    def test_translation_is_returned_with_successful_provider_response(self):
        article = {"title": "Studio completes new public library", "source_title":"Studio completes new public library", "source_language":"en"}
        paragraphs = [" ".join(["moda"]*80) for _ in range(4)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"]*70)
        response = MagicMock()
        body = {"choices":[{"message":{"content":json.dumps({"level":"standard","paragraphs":paragraphs,"headline":"Lo studio completa una nuova biblioteca pubblica"})}}]}
        response.__enter__.return_value.read.return_value = json.dumps(body).encode()
        with patch.object(summary,"API_KEY","test"),patch.object(summary,"GEMINI_API_KEY",""),patch.object(summary,"urlopen",return_value=response):
            result, _ = summary.generate_editorial_summary(article, "Materiale verificabile della fonte. "*100)
        self.assertTrue(result)
        self.assertEqual(article["editorial_title"], "Lo studio completa una nuova biblioteca pubblica")

    def test_culture_heavy_recent_archive_promotes_design_and_architecture(self):
        recent = [{"title":"Il MAXXI apre una nuova mostra","category":"Art & Culture","source":"exibart.com","date":"2026-12-20"} for _ in range(12)]
        culture = {"title":"Il MAXXI presenta una retrospettiva","category":"Art & Culture","source":"exibart.com"}
        design = {"title":"Studio unveils furniture collection with recycled material","category":"Design","source":"dezeen.com"}
        architecture = {"title":"Studio completes new public library","category":"Architecture","source":"archdaily.com"}
        selected = news.select_editorial_candidates([culture, design, architecture], 2, recent)
        self.assertEqual(selected, [design,architecture])

    def test_bilingual_joint_calendar_dedup_requires_matching_event(self):
        first = {"title":"Svelati i calendari per le fashion week uomo e couture di Parigi","date":"2026-12-21T11:23:27+00:00"}
        second = {"title":"Here's the Paris Haute Couture Week Spring 2027 Provisional Calendar","excerpt":"The provisional schedules for both Paris Haute Couture Week and Paris Fashion Week Men’s.","date":"2026-12-18T16:15:00+00:00"}
        self.assertTrue(news.same_calendar_announcement(first,second))
        self.assertFalse(news.same_calendar_announcement(first,{**second,"date":"2027-01-21T10:00:00+00:00"}))
        self.assertFalse(news.same_calendar_announcement(first,{**second,"excerpt":"Only Paris couture."}))

    def test_unbacked_direct_quote_is_rejected(self):
        source = "La fonte documenta la presentazione della mostra nel museo."
        self.assertIn("citazione", news.editorial_quality_issue("L'artista ha dichiarato «Il progetto cambierà tutta la società contemporanea».", source))

    def test_roundup_is_excluded_and_school_project_is_architecture(self):
        article = {"title":"This week we launched our review of 2026","excerpt":"Best projects include public schools and chairs.","source":"dezeen.com","category":"Design"}
        self.assertFalse(news.is_important_story(article))
        campus = {"title":"Alvisi Kirimoto and Perkins&Will Design First Phase of ABF African SOUP School in Uganda","excerpt":"The integrated campus brings together public facilities.","source":"archdaily.com","category":"Design"}
        self.assertEqual(classify_article(campus), "Architecture")
        self.assertTrue(news.is_important_story(campus))

    def test_same_funding_is_not_queued_twice(self):
        a = {"title":"Moda, 100 milioni per le PMI della filiera: domande dal 28 gennaio","date":"2026-12-21T11:00:00+00:00"}
        b = {"title":"Il Mimit stanzia 100 milioni per le Pmi della filiera moda","date":"2026-12-21T10:00:00+00:00"}
        self.assertTrue(news.same_editorial_event(a,b))
        self.assertFalse(news.same_editorial_event(a,{**b,"title":b["title"].replace("100","120")}))

    def test_high_resolution_cdn_requests_stay_on_original_publisher_asset(self):
        self.assertEqual(news.upgrade_image_url("https://images.adsttc.com/media/images/id/medium_jpg/example.jpg"),
                         "https://images.adsttc.com/media/images/id/large_jpg/example.jpg")
        self.assertEqual(news.upgrade_image_url("https://static-2026.dezeen.com/uploads/photo-411x411.jpg"),
                         "https://static-2026.dezeen.com/uploads/photo.jpg")
        self.assertEqual(news.upgrade_image_url("https://example.com/photo-411x411.jpg"),
                         "https://example.com/photo-411x411.jpg")
