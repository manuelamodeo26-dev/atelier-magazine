import io
import json
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import editorial_summary


class EditorialSummaryTests(unittest.TestCase):
    def setUp(self):
        editorial_summary.reset_generation_metrics()

    def _response(self, level="standard"):
        count = 4
        paragraphs = [" ".join(f"termine{i}_{j}" for j in range(80)) for i in range(count)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(f"termine2_{j}" for j in range(70))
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
        paragraphs = [" ".join(f"termine{i}_{j}" for j in range(90)) for i in range(count)]
        paragraphs[2] = "**Questa è la frase centrale che riassume il dato principale.** " + " ".join(f"termine2_{j}" for j in range(80))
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
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        self.assertEqual(payload["response_format"]["json_schema"]["schema"], editorial_summary.EDITORIAL_SCHEMA)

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

    def test_declined_source_is_not_sent_to_another_model(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "choices": [{"message": {"content": json.dumps({"level": "standard", "paragraphs": []})}}],
            "usage": {"total_tokens": 1234},
        }).encode()
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(
            editorial_summary, "GEMINI_API_KEY", "unit-test-key"
        ), patch.object(editorial_summary, "urlopen", return_value=response) as mocked:
            result = editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
        self.assertEqual(result, ("", ""))
        self.assertTrue(editorial_summary.SOURCE_DECLINED_FOR_ARTICLE)
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(editorial_summary.generation_metrics()["providers"]["groq"]["tokens_reported"], 1234)

    def test_global_api_budget_counts_fallbacks_and_retries(self):
        invalid = MagicMock()
        invalid.__enter__.return_value.read.return_value = b'{"choices":[]}'
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(
            editorial_summary, "GEMINI_API_KEY", ""
        ), patch.object(editorial_summary, "MAX_API_REQUESTS_PER_RUN", 3), patch.object(
            editorial_summary, "urlopen", return_value=invalid
        ) as mocked:
            for _ in range(5):
                editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
            self.assertEqual(mocked.call_count, 3)
            self.assertFalse(editorial_summary.api_budget_available())
            self.assertEqual(editorial_summary.generation_metrics()["api_requests"], 3)

    def test_quota_blocked_model_is_not_called_again_during_run(self):
        quota = HTTPError("https://api.groq.com", 429, "Too Many Requests", {},
                          io.BytesIO(b'{"error":{"message":"Rate limit reached for tokens per day"}}'))
        response = self._response()
        with patch.object(editorial_summary, "API_KEY", "unit-test-key"), patch.object(
            editorial_summary, "GEMINI_API_KEY", ""
        ), patch.object(editorial_summary, "MODEL", "openai/gpt-oss-120b"), patch.object(
            editorial_summary, "urlopen", side_effect=[quota, response, response]
        ) as mocked:
            for _ in range(2):
                result = editorial_summary.generate_editorial_summary(self._article(), "Testo della fonte " * 110)
                self.assertTrue(result[0])
            models = [json.loads(c.args[0].data)["model"] for c in mocked.call_args_list]
            self.assertEqual(models, ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "openai/gpt-oss-20b"])

    def test_quality_gate_rejects_repeated_passages_copying_and_unsupported_numbers(self):
        long_sentence = "Questo articolo descrive un fatto preciso del settore e offre dettagli differenti nel contesto documentato."
        self.assertFalse(editorial_summary._quality_check(long_sentence + " " + long_sentence, "Fonte diversa"))
        self.assertFalse(editorial_summary._quality_check(long_sentence, long_sentence))
        self.assertFalse(editorial_summary._quality_check("Il progetto risale al 2027.", "Il progetto risale al 2026."))
        self.assertTrue(editorial_summary._quality_check("Il progetto debutta nel 2026.", "Nel 2026 è annunciato il progetto."))


if __name__ == "__main__":
    unittest.main()
