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
        "id": url, "url": url, "title": "Una nuova mostra di arte",
        "date": datetime.now(timezone.utc).isoformat(), "category": "Art & Culture",
        "source": "example.com", "language": "it", "editorial_status": "pending",
    }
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
        high["title"] = "Nuova mostra al museo"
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


if __name__ == "__main__":
    unittest.main()
