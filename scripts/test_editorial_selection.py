#!/usr/bin/env python3
"""Offline regression tests for the editorial selection gate."""
import unittest
from fetch_news import is_important_story, same_editorial_event, select_editorial_candidates
from editorial_categories import classify_article

def article(title, source="vogue.it", excerpt="", category="Fashion", **extra):
    return {"title": title, "source": source, "excerpt": excerpt, "category": category,
            "date": "2026-12-22T12:00:00+00:00", **extra}

class EditorialSelectionTests(unittest.TestCase):
    def test_service_headline_not_admitted(self):
        for title in (
            "Trucco Natale, le ispirazioni da passerelle e celebrities",
            "Tendenze camera da letto 2027: ecco 11 idee per arredare la stanza",
            "Questo appartamento dal gusto retrò ci offre ottimi spunti per ristrutturare casa",
            "Gonna a quadri: 4 modelli di tendenza",
        ):
            self.assertFalse(is_important_story(article(title)), title)

    def test_substantive_news_remains_admitted(self):
        news = article("Svelati i calendari per le fashion week uomo e couture di Parigi",
                       "pambianconews.com")
        self.assertTrue(is_important_story(news))
        self.assertEqual(select_editorial_candidates(
            [article("Trucco Natale, le ispirazioni da passerelle"), news], 4), [news])

    def test_guggenheim_duplicate(self):
        a = article("Dall’arte italiana degli anni Sessanta all’astrazione internazionale: le mostre della Guggenheim nel 2027",
                    "finestresullarte.info", category="Art & Culture")
        b = article("Dall’arte italiana all’astrazione americana: le mostre del 2027 della Peggy Guggenheim",
                    "exibart.com", category="Art & Culture")
        c = article("Le mostre del 2027 del Guggenheim di New York", "exibart.com", category="Art & Culture")
        self.assertTrue(same_editorial_event(a, b))
        self.assertFalse(same_editorial_event(a, c))
        self.assertEqual(select_editorial_candidates([b], 4, [a]), [])

    def test_architecture_not_product_design(self):
        project = article("Yi Museum: Warehouse Conversion / JK DESIGN OFFICE", "archdaily.com")
        self.assertEqual(classify_article(project), "Architecture")
        product = article("Design studio launches new furniture collection", "dezeen.com", category="Design")
        self.assertEqual(classify_article(product), "Design")

if __name__ == "__main__":
    unittest.main()
