import unittest
import xml.etree.ElementTree as ET

from generate_sitemap import BASE_URL, build_sitemap

NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}

SENTENCE = "La notizia descrive elementi verificabili del progetto e del contesto editoriale senza introdurre dettagli non presenti nella fonte."
PARAGRAPH = " ".join((SENTENCE, SENTENCE, SENTENCE, "La ricostruzione mantiene un tono misurato."))
MARKED_PARAGRAPH = " ".join(("**" + SENTENCE + "**", SENTENCE, SENTENCE, "La ricostruzione mantiene un tono misurato."))
VALID_SUMMARY = "\n\n".join((PARAGRAPH, PARAGRAPH, MARKED_PARAGRAPH, PARAGRAPH, PARAGRAPH))


def ready_article(article_id, date="2026-11-15T10:00:00Z"):
    return {
        "id": article_id,
        "url": "https://example.com/source",
        "title": "Una notizia di moda",
        "date": date,
        "category": "Fashion",
        "source": "example.com",
        "language": "it",
        "editorial_status": "ready",
        "editorial_level": "standard",
        "editorial_summary": VALID_SUMMARY,
        "editorial_word_count": 300,
    }


class SitemapTests(unittest.TestCase):
    def test_contains_public_pages_and_only_approved_article_urls(self):
        first = ready_article("https://example.com/story?a=1&b=2")
        second = ready_article("fashion story/uno", "2026-11-14")
        pending = {"id": "pending-story", "editorial_status": "generation_deferred"}
        invalid = ready_article("invalid-story")
        invalid["editorial_summary"] = "Testo troppo breve."
        invalid["editorial_word_count"] = 3
        xml = build_sitemap({
            "archive_status": "active",
            "updated_at": "2026-11-16T19:07:49Z",
            "articles": [first, second, pending, invalid],
        })
        root = ET.fromstring(xml)
        locs = [node.text for node in root.findall("sm:url/sm:loc", NS)]
        self.assertEqual(locs[:3], [
            BASE_URL,
            BASE_URL + "community.html",
            BASE_URL + "atelier-hub.html",
        ])
        self.assertIn(
            BASE_URL + "article.html?id=https%3A%2F%2Fexample.com%2Fstory%3Fa%3D1%26b%3D2",
            locs,
        )
        self.assertIn(BASE_URL + "article.html?id=fashion%20story%2Funo", locs)
        self.assertNotIn(BASE_URL + "article.html?id=pending-story", locs)
        self.assertNotIn(BASE_URL + "article.html?id=invalid-story", locs)

    def test_deduplicates_article_ids_and_skips_empty_or_unapproved_ids(self):
        duplicate = ready_article("same")
        empty = ready_article("")
        empty["url"] = ""
        xml = build_sitemap({
            "archive_status": "active",
            "updated_at": "2026-11-16",
            "articles": [
                duplicate,
                ready_article("same", "2026-11-14"),
                {"id": "pending", "editorial_status": "generation_deferred"},
                empty,
                {},
            ],
        })
        root = ET.fromstring(xml)
        locs = [node.text for node in root.findall("sm:url/sm:loc", NS)]
        self.assertEqual(len(locs), 4)
        self.assertEqual(locs.count(BASE_URL + "article.html?id=same"), 1)

    def test_maintenance_does_not_index_articles(self):
        xml = build_sitemap({"archive_status": "maintenance", "articles": [ready_article("story")]})
        self.assertNotIn("article.html?id=", xml)

    def test_sitemap_xml_is_well_formed_and_uses_fallback_lastmod(self):
        root = ET.fromstring(build_sitemap({
            "archive_status": "active",
            "updated_at": "2026-11-16T19:07:49Z",
            "articles": [ready_article("story", "")],
        }))
        dates = [node.text for node in root.findall("sm:url/sm:lastmod", NS)]
        self.assertTrue(dates)
        self.assertTrue(all(value == "2026-11-16" for value in dates))


if __name__ == "__main__":
    unittest.main()
