import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import fetch_news


class EditorialSafetyStateTests(unittest.TestCase):
    def test_long_publisher_feed_description_is_used_when_page_text_is_too_short(self):
        description = "Informazioni documentate dalla fonte. " * 60
        material, kind = fetch_news.editorial_source_material(
            {"excerpt": description}, "Testo pagina insufficiente"
        )
        self.assertEqual(material, description.strip())
        self.assertEqual(kind, "publisher_feed_description")

    def test_page_text_takes_precedence_over_feed_description(self):
        page = "Testo completo della pagina originale. " * 80
        material, kind = fetch_news.editorial_source_material(
            {"excerpt": "Estratto breve"}, page
        )
        self.assertEqual(material, page.strip())
        self.assertEqual(kind, "article_page")

    def test_short_page_and_short_feed_description_are_not_promoted(self):
        material, kind = fetch_news.editorial_source_material(
            {"excerpt": "Estratto breve"}, "Pagina troppo breve"
        )
        self.assertEqual(material, "Pagina troppo breve")
        self.assertEqual(kind, "insufficient")

    def test_archive_reset_excludes_older_feed_stories(self):
        reset_at = "2026-12-17T19:00:00+00:00"
        self.assertFalse(fetch_news.is_after_archive_reset(
            {"date": "2026-12-17T18:59:59+00:00"}, reset_at
        ))
        self.assertTrue(fetch_news.is_after_archive_reset(
            {"date": "2026-12-17T19:00:00+00:00"}, reset_at
        ))
        self.assertTrue(fetch_news.is_after_archive_reset(
            {"date": "2026-12-18T08:00:00+00:00"}, reset_at
        ))

    def test_archive_without_reset_marker_keeps_normal_feed_behavior(self):
        self.assertTrue(fetch_news.is_after_archive_reset(
            {"date": "2020-01-01T00:00:00+00:00"}, ""
        ))

    def test_global_ai_cooldown_blocks_all_providers_until_expiry(self):
        now = datetime(2026, 11, 14, 12, 56, tzinfo=timezone.utc)
        self.assertFalse(fetch_news.editorial_ai_ready(
            "2026-11-15T00:05:44.859508+00:00", now
        ))

    def test_expired_global_ai_cooldown_allows_generation(self):
        now = datetime(2026, 11, 14, 12, 56, tzinfo=timezone.utc)
        self.assertTrue(fetch_news.editorial_ai_ready(
            "2026-11-14T12:55:00+00:00", now
        ))

    def test_provider_unavailability_persists_twelve_hour_global_cooldown(self):
        now = datetime(2026, 11, 18, 7, 27, tzinfo=timezone.utc)
        with (
            patch.object(fetch_news.editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(fetch_news.editorial_summary, "AI_PROVIDER_UNAVAILABLE_FOR_RUN", True),
        ):
            self.assertEqual(
                fetch_news.editorial_global_retry_after(now),
                "2026-11-18T13:27:00+00:00",
            )

    def test_provider_quota_exhaustion_persists_twenty_four_hour_global_cooldown(self):
        now = datetime(2026, 11, 18, 7, 27, tzinfo=timezone.utc)
        with (
            patch.object(fetch_news.editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", True),
            patch.object(fetch_news.editorial_summary, "AI_PROVIDER_UNAVAILABLE_FOR_RUN", True),
        ):
            self.assertEqual(
                fetch_news.editorial_global_retry_after(now),
                "2026-11-19T07:27:00+00:00",
            )

    def test_missing_archive_status_defaults_to_maintenance(self):
        self.assertEqual(fetch_news.archive_status_from_previous({}), "maintenance")

    def test_maintenance_stays_closed_when_new_articles_and_healthy_feeds_arrive(self):
        self.assertEqual(
            fetch_news.archive_status_from_previous({"archive_status": "maintenance"}, 3, 7),
            "maintenance",
        )

    def test_first_valid_feed_with_articles_does_not_open_archive_automatically(self):
        self.assertEqual(
            fetch_news.archive_status_from_previous({"archive_status": "maintenance"}, 1, 1),
            "maintenance",
        )

    def test_previously_active_archive_stays_open_with_articles(self):
        self.assertEqual(
            fetch_news.archive_status_from_previous({"archive_status": "active"}, 3, 0),
            "active",
        )

    def test_empty_archive_preserves_active_publication_gate_for_fresh_stories(self):
        self.assertEqual(
            fetch_news.archive_status_from_previous({"archive_status": "active"}, 0, 0),
            "active",
        )


class FeedStatusTests(unittest.TestCase):
    def test_valid_feed_with_no_matching_stories_is_still_healthy(self):
        with patch.object(fetch_news, "fetch", return_value=b"<rss><channel></channel></rss>"):
            items, ok, error = fetch_news.parse_feed("https://example.com/feed", "Fashion")
        self.assertEqual(items, [])
        self.assertTrue(ok)
        self.assertEqual(error, "")

    def test_unavailable_feed_is_reported_as_failed(self):
        with patch.object(fetch_news, "fetch", side_effect=ValueError("invalid feed")), patch.object(fetch_news.time, "sleep"):
            items, ok, error = fetch_news.parse_feed("https://example.com/feed", "Fashion")
        self.assertEqual(items, [])
        self.assertFalse(ok)
        self.assertIn("ValueError", error)

    def test_outpump_falls_back_to_wordpress_api_when_publisher_feed_is_blocked(self):
        from urllib.error import HTTPError
        payload = [{
            "title": {"rendered": "Outpump streetwear: nuova collezione"},
            "excerpt": {"rendered": "Una nuova storia di moda e streetwear raccontata da Outpump."},
            "link": "https://outpump.com/nuova-collezione/",
            "date_gmt": "2026-11-11T10:00:00",
            "_embedded": {
                "wp:featuredmedia": [{"source_url": "https://outpump.com/image.jpg"}],
                "author": [{"name": "Redazione Outpump"}],
            },
        }]
        with patch.object(fetch_news, "fetch", side_effect=[
            HTTPError("https://outpump.com/feed/", 403, "Forbidden", {}, None),
            HTTPError("https://outpump.com/feed/", 403, "Forbidden", {}, None),
            json.dumps(payload).encode("utf-8"),
        ]) as mocked, patch.object(fetch_news.time, "sleep"):
            items, ok, error = fetch_news.parse_feed("https://outpump.com/feed/", "Streetwear")
        self.assertTrue(ok)
        self.assertEqual(error, "")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "outpump.com")
        self.assertEqual(items[0]["url"], "https://outpump.com/nuova-collezione/")
        self.assertEqual(items[0]["author"], "Redazione Outpump")
        self.assertEqual(mocked.call_count, 3)

    def test_outpump_falls_back_to_google_news_if_wordpress_api_is_blocked(self):
        from urllib.error import HTTPError
        xml = b"""<rss><channel><item>
            <title>Outpump streetwear: nuova collezione</title>
            <link>https://news.google.com/rss/articles/OUTPUMP123</link>
            <description>Una nuova storia di moda e streetwear raccontata da Outpump.</description>
            <pubDate>Wed, 11 Nov 2026 10:00:00 GMT</pubDate>
        </item></channel></rss>"""
        blocked = lambda url, user_agent=None: HTTPError(url, 403, "Forbidden", {}, None)
        with patch.object(fetch_news, "fetch", side_effect=[
            blocked("https://outpump.com/feed/"),
            blocked("https://outpump.com/feed/"),
            blocked("https://outpump.com/wp-json/wp/v2/posts"),
            blocked("https://outpump.com/wp-json/wp/v2/posts"),
            blocked("https://outpump.com/?rest_route=/wp/v2/posts"),
            blocked("https://outpump.com/?rest_route=/wp/v2/posts"),
            xml,
        ]) as mocked, patch.object(fetch_news.time, "sleep"):
            items, ok, error = fetch_news.parse_feed("https://outpump.com/feed/", "Streetwear")
        self.assertTrue(ok)
        self.assertEqual(len(items), 1)
        self.assertIn("news.google.com", items[0]["url"])
        self.assertEqual(mocked.call_count, 7)

    def test_sole24ore_image_upgrade_requests_original_without_resize(self):
        resized = "https://i2.res.24o.it/images/photo.jpg?r=1170x507"
        self.assertEqual(fetch_news.upgrade_image_url(resized),
                         "https://i2.res.24o.it/images/photo.jpg")
        self.assertEqual(fetch_news.upgrade_image_url("https://example.com/image.jpg?r=1170x507"),
                         "https://example.com/image.jpg?r=1170x507")

    def test_real_avif_is_verified_without_lowering_resolution(self):
        from io import BytesIO
        from PIL import Image, features
        from unittest.mock import MagicMock
        if not features.check("avif"):
            self.skipTest("Pillow without AVIF decoder")
        buffer = BytesIO()
        Image.effect_noise((1200, 650), 100).convert("RGB").save(buffer, format="AVIF", quality=90)
        response = MagicMock()
        response.__enter__.return_value.headers = {"Content-Type": "image/avif"}
        response.__enter__.return_value.read.return_value = buffer.getvalue()
        with patch.object(fetch_news, "urlopen", return_value=response):
            result = fetch_news.verify_image({"url": "https://example.com/article", "image": "https://example.com/cover.avif"})
        self.assertTrue(result["image_verified"])
        self.assertEqual(result["image_format"], "avif")
        self.assertEqual((result["image_width"], result["image_height"]), (1200, 650))

    def test_page_metadata_resolves_relative_image_after_redirect(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.geturl.return_value = "https://publisher.example/story/"
        response.__enter__.return_value.read.return_value = (
            b'<html><head><meta property="og:image" content="/media/cover.jpg"></head></html>'
        )
        with patch.object(fetch_news, "urlopen", return_value=response):
            metadata = fetch_news.fetch_page_metadata("https://news.google.com/rss/articles/redirect")
        self.assertEqual(metadata["image"], "https://publisher.example/media/cover.jpg")

    def test_page_metadata_does_not_treat_article_page_as_image(self):
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.geturl.return_value = "https://publisher.example/story/"
        response.__enter__.return_value.read.return_value = b'<html><head><title>Article</title></head></html>'
        with patch.object(fetch_news, "urlopen", return_value=response):
            self.assertEqual(fetch_news.fetch_page_metadata("https://publisher.example/story/")["image"], "")

    def test_summary_backfill_is_balanced_with_new_stories(self):
        selected = fetch_news.select_summary_candidates(
            ["new-1", "new-2", "new-3"],
            ["old-1", "old-2", "old-3"],
            2,
        )
        self.assertEqual(selected, ["new-1", "old-1"])

    def test_summary_backfill_prioritizes_two_archive_items_after_one_new_item(self):
        selected = fetch_news.select_summary_candidates(
            ["new-1", "new-2", "new-3"],
            ["old-1", "old-2", "old-3"],
            3,
        )
        self.assertEqual(selected, ["new-1", "old-1", "old-2"])

    def test_summary_backfill_uses_available_pool_when_one_side_is_empty(self):
        selected = fetch_news.select_summary_candidates([], ["old-1", "old-2"], 2)
        self.assertEqual(selected, ["old-1", "old-2"])

    def test_outpump_uses_browser_user_agent(self):
        with patch.object(fetch_news, "fetch", return_value=b"<rss><channel></channel></rss>") as mocked:
            items, ok, error = fetch_news.parse_feed("https://outpump.com/feed/", "Streetwear")
        self.assertEqual(items, [])
        self.assertTrue(ok)
        self.assertEqual(error, "")
        self.assertEqual(mocked.call_args_list[0].kwargs["user_agent"], fetch_news.BROWSER_USER_AGENT)

    def test_valid_feed_with_story_returns_items_and_healthy_status(self):
        description = "Dettagli sulla nuova collezione e sul lavoro creativo. " * 25
        xml = (
            "<rss><channel><item>"
            "<title>Una nuova collezione di moda</title>"
            "<link>https://example.com/story</link>"
            "<description><![CDATA[" + description + "]]></description>"
            "<author>Redazione</author>"
            "<pubDate>Wed, 12 Nov 2026 10:00:00 GMT</pubDate>"
            "<enclosure url='https://example.com/image.jpg' type='image/jpeg'/>"
            "</item></channel></rss>"
        ).encode("utf-8")
        with patch.object(fetch_news, "fetch", return_value=xml):
            items, ok, error = fetch_news.parse_feed("https://example.com/feed", "Fashion")
        self.assertTrue(ok)
        self.assertEqual(error, "")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://example.com/story")


if __name__ == "__main__":
    unittest.main()
