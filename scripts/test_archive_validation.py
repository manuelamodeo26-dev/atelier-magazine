import unittest

from editorial_summary import _word_count
from validate_archive import validate_payload


class ArchiveValidationTests(unittest.TestCase):
    def article(self):
        article = {
            "id": "https://example.com/story",
            "title": "Una notizia di moda",
            "url": "https://example.com/story",
            "date": "2026-11-12T10:00:00+00:00",
            "category": "Fashion",
            "source": "example.com",
            "language": "it",
            "image_verified": False,
            "editorial_summary": "Il progetto racconta un passaggio significativo per il settore della moda e del design, mettendo al centro le scelte creative e il contesto in cui prendono forma. La notizia viene letta attraverso le informazioni rese disponibili dalla fonte, senza aggiungere interpretazioni non documentate. Nella ricostruzione trovano spazio i protagonisti, i luoghi e gli elementi concreti che definiscono l'iniziativa. Il testo resta aderente ai fatti riportati e non amplia il quadro oltre le evidenze disponibili.\n\nIl materiale descrive inoltre il percorso che ha portato all'annuncio e chiarisce quali aspetti siano già confermati. I dettagli vengono organizzati in modo da distinguere le informazioni principali dai riferimenti secondari. Quando la fonte non fornisce indicazioni precise, il testo evita di colmare le lacune con ipotesi o valutazioni presentate come fatti. La selezione delle informazioni privilegia ciò che è rilevante e chiaramente attribuibile alla fonte.\n\n**La notizia mette in evidenza una scelta creativa precisa e i suoi elementi verificabili.** Il racconto considera quindi i dati disponibili, le dichiarazioni riportate e le caratteristiche esplicitamente descritte. Ogni passaggio mantiene un legame riconoscibile con il materiale consultato, così che il lettore possa distinguere ciò che è stato annunciato da ciò che non risulta ancora definito. In questo modo il passaggio centrale rimane leggibile e non viene confuso con un'opinione.\n\nIl contesto aiuta a comprendere il rilievo dell'iniziativa senza trasformare il testo in un commento promozionale. La ricostruzione si concentra sulle informazioni utili per seguire il tema e sui dettagli che la fonte documenta direttamente. Non vengono attribuite intenzioni ai soggetti coinvolti e non sono anticipate conseguenze che non siano state comunicate. La formulazione evita enfasi superflue e conserva una distinzione netta tra dati e commento.\n\nRestano centrali i contenuti effettivamente disponibili: nomi, elementi progettuali e circostanze confermate. In assenza di ulteriori dati, la sintesi non formula previsioni e non presenta come definitive informazioni ancora non specificate. Il risultato offre una lettura ordinata della notizia, mantenendo precisione, chiarezza e un tono editoriale misurato. La sintesi si chiude sui fatti documentati, senza aggiungere conclusioni o scenari ipotetici.",
            "editorial_level": "standard",
            "editorial_word_count": 335,
            "editorial_status": "ready",
        }
        article["editorial_word_count"] = _word_count(article["editorial_summary"])
        return article

    def payload(self):
        return {"feeds_ok": 7, "feeds_total": 7, "articles": [self.article()]}

    def test_accepts_empty_archive_only_in_maintenance(self):
        payload = {
            "archive_status": "maintenance", "feeds_ok": 0, "feeds_total": 0,
            "feed_status": [], "image_verification": {"method": "test", "verified_count": 0},
            "articles": [],
        }
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_accepts_manually_curated_active_archive_without_rss_feeds(self):
        payload = {
            "archive_status": "active", "feeds_ok": 0, "feeds_total": 0,
            "feed_status": [], "image_verification": {"method": "test", "verified_count": 0},
            "articles": [self.article()],
        }
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("Immagini non verificate: 1/1" in warning for warning in warnings))

    def test_accepts_archived_articles_while_publication_gate_is_closed(self):
        payload = {
            "archive_status": "maintenance",
            "feeds_ok": 7,
            "feeds_total": 7,
            "feed_status": [
                {"source": "feed{}.example".format(index), "ok": True, "articles": 1}
                for index in range(7)
            ],
            "image_verification": {"method": "test", "verified_count": 0},
            "articles": [self.article()],
        }
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("Immagini non verificate: 1/1" in warning for warning in warnings))

    def test_accepts_empty_active_archive_without_feed_metadata(self):
        payload = {
            "archive_status": "active", "feeds_ok": 0, "feeds_total": 0,
            "feed_status": [], "image_verification": {"method": "test", "verified_count": 0},
            "articles": [],
        }
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("Archivio editoriale vuoto" in warning for warning in warnings))

    def test_accepts_empty_archive_for_clean_public_launch(self):
        payload = {"archive_status": "active", "feeds_ok": 7, "feeds_total": 7, "feed_status": [
            {"source": "one.example", "ok": True, "articles": 1},
            {"source": "two.example", "ok": True, "articles": 1},
            {"source": "three.example", "ok": True, "articles": 1},
            {"source": "four.example", "ok": True, "articles": 1},
            {"source": "five.example", "ok": True, "articles": 1},
            {"source": "six.example", "ok": True, "articles": 1},
            {"source": "seven.example", "ok": True, "articles": 1},
        ], "articles": []}
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("Archivio editoriale vuoto" in warning for warning in warnings))

    def test_rejects_incomplete_feed_diagnostics(self):
        payload = self.payload()
        payload["feed_status"] = [{"source": "example.com", "ok": True, "articles": 1}]
        errors, _ = validate_payload(payload)
        self.assertTrue(any("numero di fonti" in error for error in errors))

    def test_accepts_complete_feed_diagnostics(self):
        payload = self.payload()
        payload["feed_status"] = [{"source": "one.example", "ok": True, "articles": 2}, {"source": "two.example", "ok": False, "articles": 0}, {"source": "three.example", "ok": True, "articles": 1}, {"source": "four.example", "ok": True, "articles": 3}, {"source": "five.example", "ok": True, "articles": 4}, {"source": "six.example", "ok": True, "articles": 1}, {"source": "seven.example", "ok": True, "articles": 2}]
        errors, _ = validate_payload(payload)
        self.assertEqual(errors, [])

    def test_rejects_stale_verified_image_count(self):
        payload = self.payload()
        payload["image_verification"] = {"method": "test", "verified_count": 1}
        errors, _ = validate_payload(payload)
        self.assertTrue(any("Conteggio immagini verificate" in error for error in errors))

    def test_keeps_unready_items_in_archive_but_reports_them_as_not_publishable(self):
        payload = self.payload()
        for field in ("editorial_summary", "editorial_level", "editorial_word_count"):
            payload["articles"][0].pop(field, None)
        payload["articles"][0]["editorial_status"] = "generation_deferred"
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("Articoli in archivio non pubblicabili" in warning for warning in warnings))

    def test_rejects_summary_not_marked_ready(self):
        payload = self.payload()
        payload["articles"][0]["editorial_status"] = "generation_deferred"
        errors, _ = validate_payload(payload)
        self.assertTrue(any("stato editoriale diverso da ready" in error for error in errors))

    def test_warns_about_unverified_images_for_ready_article(self):
        _, warnings = validate_payload(self.payload())
        self.assertTrue(any("Immagini non verificate: 1/1" in warning for warning in warnings))

    def test_not_selected_metadata_is_valid_but_not_publishable(self):
        payload = self.payload()
        for field in ("editorial_summary", "editorial_level", "editorial_word_count"):
            payload["articles"][0].pop(field, None)
        payload["articles"][0]["editorial_status"] = "not_selected"
        errors, warnings = validate_payload(payload)
        self.assertEqual(errors, [])
        self.assertTrue(any("non pubblicabili" in warning for warning in warnings))

    def test_rejects_unknown_editorial_category(self):
        payload = self.payload()
        payload["articles"][0]["category"] = "Uncategorized"
        errors, _ = validate_payload(payload)
        self.assertTrue(any("categoria editoriale non riconosciuta" in error for error in errors))

    def test_rejects_duplicate_urls(self):
        payload = self.payload()
        payload['articles'].append(self.article())
        errors, _ = validate_payload(payload)
        self.assertTrue(any("duplicato" in error for error in errors))

    def test_warns_when_a_feed_is_unavailable(self):
        payload = self.payload()
        payload['feeds_ok'] = 6
        _, warnings = validate_payload(payload)
        self.assertTrue(any("6/7" in warning for warning in warnings))

    def test_rejects_summary_with_too_few_paragraphs(self):
        payload = self.payload()
        payload["articles"][0]["editorial_summary"] = "\n\n".join([" ".join(["moda"] * 110) for _ in range(3)])
        payload["articles"][0]["editorial_level"] = "standard"
        errors, _ = validate_payload(payload)
        self.assertTrue(any("sintesi editoriale fuori standard" in error for error in errors))

    def test_accepts_portrait_images_with_minimum_short_and_long_edges(self):
        payload = self.payload()
        payload["articles"][0].update({"image_verified": True, "image": "https://example.com/photo.jpg", "image_width": 683, "image_height": 1024, "image_format": "jpeg"})
        errors, _ = validate_payload(payload)
        self.assertEqual(errors, [])

    def test_rejects_unverified_dimensions_marked_as_verified(self):
        payload = self.payload()
        payload["articles"][0].update({"image_verified": True, "image": "https://example.com/photo.jpg", "image_width": 300, "image_height": 1100, "image_format": "jpeg"})
        errors, _ = validate_payload(payload)
        self.assertTrue(any("risoluzione immagine" in error for error in errors))


if __name__ == "__main__":
    unittest.main()
