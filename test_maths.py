import unittest
from unittest.mock import AsyncMock

from providers.auto import AutoProvider
from utils.maths import MATH_GUIDE, calculate, maths_or_model


class MathsTests(unittest.IsolatedAsyncioTestCase):
    def test_arithmetic(self):
        for question, expected in [
            ("2 + 3 × 4", "14"), ("(2+3)^2", "25"), ("-2²", "-4"),
            ("0.1+0.2", "3/10"), ("1/3 + 1/6", "1/2"),
            ("15% of 840", "126"), ("25% ka 200", "50"), ("2026 - 17", "2009"),
        ]:
            with self.subTest(question=question):
                self.assertIn(f"**Answer**  `{expected}`", calculate(question))
        self.assertIn("Undefined", calculate("2/(3-3)"))

    def test_equations(self):
        for question, expected in [
            ("2x + 5 = 17", "x = 6 → 17 = 17"),
            ("solve 3(x-2) = x+1", "x = 7/2"),
            ("x² - 5x + 6 = 0", "x = 2` or `x = 3"),
            ("(x+1)^2=0", "x = -1 → 0 = 0"),
            ("x + 1 = x", "No solution"),
            ("2x = x+x", "All real"),
            ("x^2 + 1 = 0", "No real roots"),
            ("x^2=2", "Exact roots"),
        ]:
            with self.subTest(question=question):
                self.assertIn(expected, calculate(question))

    def test_fallback(self):
        for text in ["solve 1/2x = 3", "2^9999999", "x^3=8", "x/x=1", "2 1/3 + 1",
                     "2026-12-25", "__import__('os')", "explain 2+3", "2²³", "1//2"]:
            self.assertIsNone(calculate(text), text)

    def test_routing(self):
        auto = AutoProvider(None)
        for text in ["differentiate x²", "solve 2x + 3 = 7", "2026 + 2025", "sin(x)"]:
            self.assertEqual(auto.classify_intent(text), "reasoning")
        self.assertEqual(auto.classify_intent("Python program to calculate 2+3"), "code")
        self.assertEqual(auto.classify_intent("weather in Mumbai today"), "web")

    async def test_calculator_and_tutor(self):
        registry = AsyncMock()
        options = dict(system_prompt="Tutor", temperature=0.9)
        answer = await maths_or_model(registry, prompt="3/4+1/4", **options)
        registry.execute_query.assert_not_awaited()
        self.assertEqual(answer.provider, "calculator")
        await maths_or_model(registry, prompt="integrate x sin(x)", **options)
        self.assertIn(MATH_GUIDE, registry.execute_query.call_args.kwargs["system_prompt"])
        self.assertEqual(registry.execute_query.call_args.kwargs["temperature"], 0.2)
        await maths_or_model(registry, prompt="4+5", explain=True, **options)
        self.assertIn("`9`", registry.execute_query.call_args.kwargs["system_prompt"])
