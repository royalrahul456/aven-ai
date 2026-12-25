import unittest
from unittest.mock import AsyncMock

from bot.delivery import deliver_answer
from utils.formatting import markdown_to_telegram_html
from utils.math_text import readable_math
from utils.maths import looks_like_maths


SAMPLE = r"""**Velocity**

\(v = u + a t\)
\(u = 0\) (starts from rest) → \(v = 3\ \text{m/s}² \times 5\ \text{s} = 15\ \text{m/s}\)

**Distance covered**

\(s = u t + \tfrac{1}{2} a t^{2}\)
\(s = 0 + \tfrac{1}{2} \times 3\ \text{m/s}² \times (5\ \text{s})^{2}\)
\(s = 1.5 \times 25 = 37.5\ \text{m}\)

**Result**
✦ Velocity after 5 s: **15 m/s**
✦ Distance travelled in 5 s: **37.5 m**"""


class MathTextTests(unittest.IsolatedAsyncioTestCase):
    def test_user_example(self):
        for sample in (SAMPLE, SAMPLE.replace("\\", "\\\\"),
                       SAMPLE.replace(r"\t", "\t"), "&#x20;" + SAMPLE.replace("\n", "\\\n")):
            result = markdown_to_telegram_html(sample)
            self.assertNotIn("\\", result)
            self.assertIn("v = 3 m/s² × 5 s = 15 m/s", result)
            self.assertIn("s = 0 + ½ × 3 m/s² × (5 s)²", result)
            self.assertIn("s = 1.5 × 25 = 37.5 m", result)
            self.assertIn("<b>37.5 m</b>", result)
            self.assertIn("<b>Velocity</b>", result)
            self.assertNotIn("&amp;#x20;", result)
            self.assertEqual(readable_math(sample), readable_math(readable_math(sample)))

    def test_more_math(self):
        self.assertEqual(readable_math(r"\[v_{0} = \frac{a+b}{2}\]"), "v₀ = (a+b)/2")
        self.assertEqual(readable_math(r"$$\sqrt{x^{2}+1}$$"), "√(x²+1)")
        self.assertEqual(readable_math(r"Area $A = \pi r^2$"), "Area A = π r²")
        self.assertEqual(markdown_to_telegram_html(r"\(x < 3\)"), "x &lt; 3")
        self.assertTrue(looks_like_maths("Find velocity after 5 seconds from rest."))

    def test_code(self):
        source = r"""```python
print(r"\frac{1}{2}")
```
Keep `\times` exactly. Costs $5 and $10."""
        self.assertEqual(readable_math(source), source)

    async def test_delivery(self):
        message, status = AsyncMock(), AsyncMock()
        message.chat.type = "private"
        await deliver_answer(message, status, SAMPLE, "Aven Auto (Aven Pro)", "aven")
        self.assertIn("<b>15 m/s</b>", status.edit_text.call_args.args[0])
        await deliver_answer(message, status, SAMPLE*30, "Aven", "aven")
        self.assertNotIn("\\", message.reply_document.call_args.args[0].data.decode())
