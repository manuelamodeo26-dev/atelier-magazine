import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import editorial_summary


class EditorialSummaryTests(unittest.TestCase):
    def setUp(self):
        editorial_summary.reset_provider_state()

    def _response(self, level="standard"):
        count = 4
        paragraphs = [" ".join(["moda"] * 80) for _ in range(count)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"] * 70)
        body = json.dumps({
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps({
                    "level": level,
                    "paragraphs": paragraphs,
                })},
            }]
        }).encode("utf-8")
        response = MagicMock()
        response.__enter__.return_value.read.return_value = body
        return response

    def _gemini_response(self, level="standard"):
        count = 4
        paragraphs = [" ".join(["moda"] * 90) for _ in range(count)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"] * 80)
        body = json.dumps({
            "candidates": [{
                "content": {"parts": [{"text": json.dumps({
                    "level": level,
                    "paragraphs": paragraphs,
                })}]}
            }]
        }).encode("utf-8")
        response = MagicMock()
        response.__enter__.return_value.read.return_value = body
        return response

    def _article(self):
        return {
            "title": "Una nuova collezione",
            "excerpt": "Contesto editoriale " * 40,
            "source": "Fonte di prova",
        }

    def test_groq_retries_only_explicitly_unsupported_reasoning_parameter(self):
        exc = HTTPError("https://example.test", 400, "Bad request", {},
                        io.BytesIO(b'{"error":{"message":"reasoning_effort is not supported"}}'))
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", side_effect=[exc, self._response()]) as request,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110)
        self.assertTrue(summary)
        self.assertEqual(level, "standard")
        self.assertIn("reasoning_effort", json.loads(request.call_args_list[0].args[0].data))
        self.assertNotIn("reasoning_effort", json.loads(request.call_args_list[1].args[0].data))

    def test_three_paragraph_output_is_split_after_the_central_sentence(self):
        paragraphs = [
            " ".join(["prima"] * 100) + ".",
            " ".join(["seconda"] * 100) + ".",
            "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["chiusura"] * 110) + ".",
        ]
        normalized = editorial_summary._normalize_paragraph_count(paragraphs)
        self.assertEqual(len(normalized), 4)
        summary = "\n\n".join(editorial_summary._fit_editorial_paragraphs(normalized))
        self.assertTrue(editorial_summary.is_valid_editorial_summary(summary, "standard"))

    def test_six_paragraph_output_is_merged_without_moving_the_highlight(self):
        paragraphs = [" ".join(["moda"] * 55) + "." for _ in range(6)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"] * 45) + "."
        normalized = editorial_summary._normalize_paragraph_count(paragraphs)
        self.assertEqual(len(normalized), 5)
        self.assertTrue(editorial_summary.is_valid_editorial_summary("\n\n".join(normalized), "standard"))

    def test_overlong_output_is_trimmed_at_sentence_boundaries(self):
        paragraphs = []
        for i in range(4):
            sentences = [" ".join(["parola"] * 35) + "." for _ in range(3)]
            if i == 2:
                sentences[1] = "**Questa è la frase centrale che riassume il dato principale.**"
            paragraphs.append(" ".join(sentences))
        fitted = editorial_summary._fit_editorial_paragraphs(paragraphs)
        summary = "\n\n".join(fitted)
        self.assertTrue(300 <= editorial_summary._word_count(summary) <= 400)
        self.assertTrue(editorial_summary.is_valid_editorial_summary(summary, "standard"))

    def test_generator_rejects_three_paragraph_output_instead_of_rewriting_it(self):
        paragraphs = [" ".join(["moda"] * 100) for _ in range(3)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"] * 90)
        response_body = json.dumps({
            "choices": [{
                "message": {"content": json.dumps({"level": "standard", "paragraphs": paragraphs})}
            }]
        }).encode("utf-8")
        response = MagicMock()
        response.__enter__.return_value.read.return_value = response_body
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", return_value=response),
        ):
            result = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(result, ("", ""))

    def test_summary_format_validator_accepts_only_complete_editorial_summaries(self):
        valid_parts = [" ".join(["moda"] * 80) for _ in range(4)]
        valid_parts[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"] * 70)
        valid = "\n\n".join(valid_parts)
        self.assertTrue(editorial_summary.is_valid_editorial_summary(valid, "standard"))
        short = "\n\n".join([" ".join(["moda"] * 50) for _ in range(3)])
        self.assertFalse(editorial_summary.is_valid_editorial_summary(short, "standard"))
        invalid = "\n\n".join([" ".join(["moda"] * 50) for _ in range(1)])
        self.assertFalse(editorial_summary.is_valid_editorial_summary(invalid, "standard"))
        self.assertFalse(editorial_summary.is_valid_editorial_summary(valid, "unknown"))
        self.assertTrue(editorial_summary.is_valid_editorial_summary(valid, "approfondimento"))
        too_long = "\n\n".join([" ".join(["moda"] * 85) for _ in range(5)])
        self.assertFalse(editorial_summary.is_valid_editorial_summary(too_long, "standard"))
        deep_parts = [" ".join(["moda"] * 90) for _ in range(4)]
        deep_parts[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(["moda"] * 80)
        valid_deep = "\n\n".join(deep_parts)
        self.assertTrue(editorial_summary.is_valid_editorial_summary(valid_deep, "approfondimento"))
        missing_central = valid.replace("**Questa è la frase centrale che riassume il dato principale.** ", "")
        self.assertFalse(editorial_summary.is_valid_editorial_summary(missing_central, "standard"))

    def test_article_parser_prefers_article_body_over_unrelated_page_text(self):
        parser = editorial_summary.ArticleTextParser()
        inside = "Questo paragrafo contiene informazioni rilevanti e specifiche della notizia."
        outside = "Questa è una promozione non pertinente presente in un'altra sezione del sito."
        parser.feed("<p>" + outside + "</p><main><article><p>" + inside
                    + "</p></article></main>")
        self.assertEqual(parser.article_parts, [inside])
        self.assertNotIn(outside, parser.article_parts)

    def test_quality_gate_is_applied_before_accepting_provider_result(self):
        quality = MagicMock(side_effect=["frasi informative ripetute", ""])
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(
            editorial_summary, "MODEL", "openai/gpt-oss-120b"
        ), patch.object(editorial_summary, "urlopen", side_effect=[self._response(), self._response()]) as mocked:
            summary, _ = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110, quality_check=quality
            )
        self.assertTrue(summary)
        self.assertEqual(quality.call_count, 2)
        fallback_prompt = json.loads(mocked.call_args.args[0].data)["messages"][0]["content"]
        self.assertIn("frasi informative ripetute", fallback_prompt)

    def test_model_with_daily_quota_is_not_retried_on_next_article(self):
        error = HTTPError("https://api.groq.com", 429, "Too Many Requests", {},
            io.BytesIO(b'{"error":{"message":"Rate limit reached for requests per day"}}'))
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(
            editorial_summary, "MODEL", "openai/gpt-oss-120b"
        ), patch.object(editorial_summary, "urlopen", side_effect=[error, self._response(), self._response()]) as mocked:
            for _ in range(2):
                result, _ = editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
                self.assertTrue(result)
        self.assertEqual(mocked.call_count, 3)
        self.assertEqual(json.loads(mocked.call_args.args[0].data)["model"], "openai/gpt-oss-20b")

    def test_uses_groq_chat_completions_and_json_mode(self):
        response = self._response()
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", return_value=response) as mocked,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(editorial_summary._word_count(summary), 320)
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer unit-test-key")
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["model"], "openai/gpt-oss-120b")
        self.assertEqual(payload["response_format"], {"type": "json_object"})

    def test_respects_retry_after_for_rate_limits(self):
        response = self._response()
        rate_limit = HTTPError(
            "https://api.groq.com", 429, "Too Many Requests",
            {"Retry-After": "7"}, None,
        )
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", side_effect=[rate_limit, response]),
            patch.object(editorial_summary.time, "sleep") as sleep,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(editorial_summary._word_count(summary), 320)
        sleep.assert_called_once_with(7)

    def test_long_retry_after_skips_model_and_persists_cooldown(self):
        error = HTTPError("https://api.groq.com", 429, "Too Many Requests",
                          {"Retry-After": "240"}, None)
        with patch.object(editorial_summary, "API_KEY", "test"), \
                patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"), \
                patch.object(editorial_summary, "urlopen", side_effect=[error, self._response(), self._response()]) as mocked, \
                patch.object(editorial_summary.time, "sleep") as sleep:
            self.assertTrue(editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)[0])
            saved = editorial_summary.active_provider_cooldowns()
            self.assertEqual(saved["groq:openai/gpt-oss-120b"]["reason"], "rate_limit")
            editorial_summary.reset_provider_state()
            editorial_summary.restore_provider_cooldowns(saved)
            self.assertTrue(editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)[0])
            self.assertEqual(mocked.call_count, 3)
            payload = json.loads(mocked.call_args.args[0].data)
            self.assertEqual(payload["model"], "openai/gpt-oss-20b")
            sleep.assert_not_called()

    def test_groq_network_failure_is_not_repeated_for_next_article(self):
        with patch.object(editorial_summary, "API_KEY", "test"), \
                patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"), \
                patch.object(editorial_summary, "urlopen", side_effect=[TimeoutError(), self._response(), self._response()]) as mocked:
            for _ in range(2):
                self.assertTrue(editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)[0])
            self.assertEqual(mocked.call_count, 3)

    def test_gemini_short_429_is_not_daily_exhaustion(self):
        error = HTTPError("https://generativelanguage.googleapis.com", 429, "Too Many Requests",
                          {"Retry-After": "90"}, io.BytesIO(b'{"error":{"message":"per minute"}}'))
        with patch.object(editorial_summary, "API_KEY", ""), \
                patch.object(editorial_summary, "GEMINI_API_KEY", "test"), \
                patch.object(editorial_summary, "urlopen", side_effect=error) as mocked:
            self.assertEqual(editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110), ("", ""))
            self.assertFalse(editorial_summary.QUOTA_EXHAUSTED_FOR_RUN)
            self.assertTrue(editorial_summary.AI_PROVIDER_UNAVAILABLE_FOR_RUN)
            self.assertEqual(mocked.call_count, 1)

    def test_run_budget_prevents_extra_provider_requests(self):
        with patch.object(editorial_summary, "API_KEY", "test"), \
                patch.object(editorial_summary, "GEMINI_API_KEY", "test"), \
                patch.object(editorial_summary, "MAX_PROVIDER_REQUESTS_PER_RUN", 1), \
                patch.object(editorial_summary, "urlopen", side_effect=TimeoutError()) as mocked:
            self.assertEqual(editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110), ("", ""))
            self.assertEqual(editorial_summary.LAST_FAILURE_KIND, "run_budget")
            self.assertEqual(mocked.call_count, 1)
            self.assertFalse(editorial_summary.provider_budget_available())

    def test_falls_back_to_smaller_model_on_quota_exhaustion(self):
        error_body = json.dumps({
            "error": {"message": "Rate limit reached for requests per day", "type": "requests"}
        }).encode("utf-8")
        quota_error = HTTPError(
            "https://api.groq.com", 429, "Too Many Requests", {}, io.BytesIO(error_body)
        )
        response = self._response()
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", side_effect=[quota_error, response]) as mocked,
            patch.object(editorial_summary.time, "sleep") as sleep,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(editorial_summary._word_count(summary), 320)
        self.assertEqual(mocked.call_count, 2)
        second_payload = json.loads(mocked.call_args_list[1].args[0].data.decode("utf-8"))
        self.assertEqual(second_payload["model"], "openai/gpt-oss-20b")
        sleep.assert_not_called()

    def test_default_small_model_has_distinct_fallback_on_short_output(self):
        parts = [" ".join(["moda"] * 60) for _ in range(4)]
        parts[2] = "**Questa è la frase centrale che riassume il dato principale.** " + parts[2]
        short = MagicMock()
        short.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": json.dumps({"level":"standard","paragraphs":parts})}}]
        }).encode()
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(editorial_summary, "GEMINI_API_KEY", ""), patch.object(editorial_summary, "MODEL", "openai/gpt-oss-20b"), patch.object(editorial_summary, "urlopen", side_effect=[short, self._response()]) as mocked:
            summary, _ = editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
        self.assertEqual(editorial_summary._word_count(summary), 320)
        payloads = [json.loads(c.args[0].data) for c in mocked.call_args_list]
        self.assertEqual([p["model"] for p in payloads], ["openai/gpt-oss-20b", "openai/gpt-oss-120b"])
        self.assertIn("lunghezza", payloads[1]["messages"][0]["content"])

    def test_structural_failure_is_explained_to_fallback_not_silently_truncated(self):
        parts = [" ".join(["moda"] * 110) for _ in range(4)]
        parts[2] = "**Questa è la frase centrale che riassume il dato principale.** " + parts[2]
        invalid = MagicMock()
        invalid.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": json.dumps({"level":"standard","paragraphs":parts})}}]
        }).encode()
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"), patch.object(editorial_summary, "urlopen", side_effect=[invalid, self._response()]) as mocked:
            summary, _ = editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
        self.assertEqual(editorial_summary._word_count(summary), 320)
        fallback_prompt = json.loads(mocked.call_args.args[0].data)["messages"][0]["content"]
        self.assertIn("lunghezza di 450 parole", fallback_prompt)

    def test_gemini_retries_truncated_json_with_more_output_budget(self):
        truncated = MagicMock()
        truncated.__enter__.return_value.read.return_value = json.dumps({
            "candidates": [{"finishReason":"MAX_TOKENS","content":{"parts":[{"text":"{\"level\":\"standard\""}]}}]
        }).encode()
        with patch.object(editorial_summary, "API_KEY", ""), patch.object(editorial_summary, "GEMINI_API_KEY", "unit-test-key"), patch.object(editorial_summary, "urlopen", side_effect=[truncated, self._gemini_response()]) as mocked:
            summary, _ = editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
        self.assertEqual(editorial_summary._word_count(summary), 360)
        request = json.loads(mocked.call_args.args[0].data)
        self.assertGreater(request["generationConfig"]["maxOutputTokens"], 2400)
        self.assertIn("JSON troncato", request["contents"][0]["parts"][0]["text"])

    def test_explicit_insufficient_source_is_not_reasked(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": json.dumps({"level":"standard","paragraphs":[]})}}]
        }).encode()
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(editorial_summary, "GEMINI_API_KEY", "unit-test-key"), patch.object(editorial_summary, "urlopen", return_value=response) as mocked:
            self.assertEqual(editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110), ("",""))
        self.assertEqual(mocked.call_count, 1)

    def test_keeps_short_in_depth_text_with_its_editorial_level(self):
        response = self._response(level="approfondimento")
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", return_value=response),
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "approfondimento")
        self.assertEqual(editorial_summary._word_count(summary), 320)

    def test_falls_back_to_gemini_when_both_groq_models_exhaust_quota(self):
        def quota_error():
            error_body = json.dumps({
                "error": {"message": "Rate limit reached for requests per day", "type": "requests"}
            }).encode("utf-8")
            return HTTPError(
                "https://api.groq.com", 429, "Too Many Requests", {}, io.BytesIO(error_body)
            )
        gemini_response = self._gemini_response()
        with (
            patch.object(editorial_summary, "API_KEY", "groq-unit-test-key"),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", side_effect=[
                quota_error(), quota_error(), gemini_response
            ]) as mocked,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(editorial_summary._word_count(summary), 360)
        self.assertEqual(mocked.call_count, 3)
        gemini_request = mocked.call_args_list[2].args[0]
        self.assertIn("gemini-3.8-flash:generateContent", gemini_request.full_url)
        self.assertEqual(gemini_request.get_header("X-goog-api-key"), "gemini-unit-test-key")
        self.assertFalse(editorial_summary.QUOTA_EXHAUSTED_FOR_RUN)

    def test_retries_gemini_after_a_transient_timeout(self):
        response = self._gemini_response()
        with (
            patch.object(editorial_summary, "API_KEY", ""),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", side_effect=[TimeoutError(), response]) as mocked,
            patch.object(editorial_summary.time, "sleep") as sleep,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(editorial_summary._word_count(summary), 360)
        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(mocked.call_args_list[0].kwargs["timeout"], 120)
        sleep.assert_called_once_with(5)

    def test_stops_repeating_gemini_after_repeated_transient_failures(self):
        with (
            patch.object(editorial_summary, "API_KEY", ""),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "AI_PROVIDER_UNAVAILABLE_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", side_effect=[TimeoutError(), TimeoutError()]) as mocked,
            patch.object(editorial_summary.time, "sleep"),
        ):
            first = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
            second = editorial_summary.generate_editorial_summary(
                self._article(), "Altro testo della fonte " * 100
            )
            self.assertTrue(editorial_summary.AI_PROVIDER_UNAVAILABLE_FOR_RUN)
        self.assertEqual(first, ("", ""))
        self.assertEqual(second, ("", ""))
        self.assertEqual(mocked.call_count, 2)

    def test_groq_quota_and_gemini_404_trigger_global_quota_cooldown(self):
        def quota_error():
            error_body = json.dumps({
                "error": {"message": "Rate limit reached for requests per day", "type": "requests"}
            }).encode("utf-8")
            return HTTPError(
                "https://api.groq.com", 429, "Too Many Requests", {}, io.BytesIO(error_body)
            )
        not_found = HTTPError(
            "https://generativelanguage.googleapis.com", 404, "Not Found", {},
            io.BytesIO(b'{"error":{"message":"model not found"}}'),
        )
        with (
            patch.object(editorial_summary, "API_KEY", "groq-unit-test-key"),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "urlopen", side_effect=[quota_error(), quota_error(), not_found]) as mocked,
        ):
            first = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
            second = editorial_summary.generate_editorial_summary(
                self._article(), "Altro testo della fonte " * 100
            )
        self.assertEqual(first, ("", ""))
        self.assertEqual(second, ("", ""))
        self.assertTrue(editorial_summary.QUOTA_EXHAUSTED_FOR_RUN)
        self.assertTrue(editorial_summary.AI_PROVIDER_PERMANENTLY_UNAVAILABLE_FOR_RUN)
        self.assertEqual(mocked.call_count, 3)

    def test_retries_gemini_after_http_503(self):
        response = self._gemini_response()
        unavailable = HTTPError(
            "https://generativelanguage.googleapis.com", 503, "Service Unavailable", {},
            io.BytesIO(b'{"error":{"message":"temporary overload"}}'),
        )
        with (
            patch.object(editorial_summary, "API_KEY", ""),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "AI_PROVIDER_UNAVAILABLE_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", side_effect=[unavailable, response]) as mocked,
            patch.object(editorial_summary.time, "sleep") as sleep,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(editorial_summary._word_count(summary), 360)
        self.assertEqual(mocked.call_count, 2)
        sleep.assert_called_once_with(10)
        self.assertFalse(editorial_summary.AI_PROVIDER_UNAVAILABLE_FOR_RUN)

    def test_gemini_404_stops_repeated_provider_requests_for_the_run(self):
        not_found = HTTPError(
            "https://generativelanguage.googleapis.com", 404, "Not Found", {},
            io.BytesIO(b'{"error":{"message":"model not found"}}'),
        )
        with (
            patch.object(editorial_summary, "API_KEY", ""),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "urlopen", side_effect=[not_found]) as mocked,
        ):
            first = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
            second = editorial_summary.generate_editorial_summary(
                self._article(), "Altro testo della fonte " * 100
            )
        self.assertEqual(first, ("", ""))
        self.assertEqual(second, ("", ""))
        self.assertTrue(editorial_summary.AI_PROVIDER_UNAVAILABLE_FOR_RUN)
        self.assertTrue(editorial_summary.AI_PROVIDER_PERMANENTLY_UNAVAILABLE_FOR_RUN)
        self.assertEqual(mocked.call_count, 1)

    def test_groq_quota_and_gemini_timeout_do_not_trigger_daily_cooldown(self):
        def quota_error():
            error_body = json.dumps({
                "error": {"message": "Rate limit reached for requests per day", "type": "requests"}
            }).encode("utf-8")
            return HTTPError(
                "https://api.groq.com", 429, "Too Many Requests", {}, io.BytesIO(error_body)
            )
        with (
            patch.object(editorial_summary, "API_KEY", "groq-unit-test-key"),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", side_effect=[
                quota_error(), quota_error(), TimeoutError(), TimeoutError()
            ]),
            patch.object(editorial_summary.time, "sleep"),
        ):
            result = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(result, ("", ""))
        self.assertFalse(editorial_summary.QUOTA_EXHAUSTED_FOR_RUN)

    def test_uses_gemini_when_groq_key_is_not_configured(self):
        response = self._gemini_response()
        with (
            patch.object(editorial_summary, "API_KEY", ""),
            patch.object(editorial_summary, "GEMINI_API_KEY", "gemini-unit-test-key"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", return_value=response) as mocked,
        ):
            summary, level = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
        self.assertEqual(level, "standard")
        self.assertEqual(mocked.call_count, 1)
        request = mocked.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
        self.assertNotIn("temperature", payload["generationConfig"])

    def test_quota_exhaustion_stops_repeated_requests_for_the_run(self):
        error_body = json.dumps({
            "error": {"message": "Rate limit reached for requests per day", "type": "requests"}
        }).encode("utf-8")
        errors = [
            HTTPError(
                "https://api.groq.com", 429, "Too Many Requests", {},
                io.BytesIO(error_body),
            )
            for _ in range(2)
        ]
        with (
            patch.object(editorial_summary, "API_KEY", "unit-test-key"),
            patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"),
            patch.object(editorial_summary, "QUOTA_EXHAUSTED_FOR_RUN", False),
            patch.object(editorial_summary, "urlopen", side_effect=errors) as mocked,
        ):
            first = editorial_summary.generate_editorial_summary(
                self._article(), "Testo della fonte " * 110
            )
            second = editorial_summary.generate_editorial_summary(
                self._article(), "Altro testo della fonte " * 100
            )
        self.assertEqual(first, ("", ""))
        self.assertEqual(second, ("", ""))
        self.assertEqual(mocked.call_count, 2)


if __name__ == "__main__":
    unittest.main()
