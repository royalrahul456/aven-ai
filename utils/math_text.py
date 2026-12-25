"""Convert common school-level TeX to readable Unicode outside Markdown code."""
import re

_CODE = re.compile(r"(```[\s\S]*?(?:```|\Z)|`[^`\n]*`|https?://[^\s]+)")
_MATH = re.compile(
    r"\\{1,2}\((.*?)\\{1,2}\)|\\{1,2}\[(.*?)\\{1,2}\]"
    r"|\$\$(.*?)\$\$|(?<![\w\\$])\$(?!\s)([^$\n]+?)(?<!\s)\$(?![\w$])", re.S)
_COMMANDS = {
    "times":"×", "cdot":"·", "div":"÷", "pm":"±", "mp":"∓", "approx":"≈",
    "le":"≤", "leq":"≤", "ge":"≥", "geq":"≥", "neq":"≠", "infty":"∞",
    "to":"→", "rightarrow":"→", "Rightarrow":"⇒", "therefore":"∴",
    "pi":"π", "theta":"θ", "alpha":"α", "beta":"β", "gamma":"γ", "omega":"ω",
    "Delta":"Δ", "delta":"δ", "lambda":"λ", "mu":"μ", "rho":"ρ", "sigma":"σ",
    "phi":"φ", "tau":"τ", "sum":"∑", "int":"∫", "partial":"∂", "circ":"°",
    "sin":"sin", "cos":"cos", "tan":"tan", "log":"log", "ln":"ln", "lim":"lim",
    "left":"", "right":"", "quad":" ", "qquad":" ", "displaystyle":"",
}
_SUPER = dict(zip("0123456789+-n", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿ"))
_SUB = dict(zip("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋"))
_GROUP = re.compile(r"\\(text|mathrm|mathbf|operatorname|boxed|sqrt)\s*\{([^{}]*)\}")
_FRAC = re.compile(r"\\[td]?frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}")
_SCRIPT = re.compile(r"([\^_])(?:\{([^{}]+)\}|([0-9n]))")
_BARE = re.compile(r"\\(?:[td]?frac|sqrt|text|mathrm|boxed)\s*\{|\\(?:times|cdot|div|pm)\b")


def _fraction(match):
    a, b = (s.strip() for s in match.groups())
    if (a, b) == ("1", "2"):
        return "½"

    def group(s):
        return s if re.fullmatch(r"-?(?:\d+(?:\.\d+)?|[^\W\d])", s) else f"({s})"

    return f"{group(a)}/{group(b)}"


def _script(match):
    op, group, single = match.groups()
    digits = _SUPER if op == "^" else _SUB
    value = group or single
    if all(c in digits for c in value):
        return "".join(digits[c] for c in value)
    return op + (value if len(value) == 1 else f"({value})")


def _formula(text):
    text = text.replace("\\\\", "\\")
    # Some JSON decoders turn the leading \t of TeX commands into a tab.
    text = re.sub(r"\t(?=ext\{|frac\{|imes\b)", lambda _: r"\t", text)
    text = re.sub(r"\\[ ,;:]", " ", text).replace(r"\!", "").replace(r"\%", "%")
    text = re.sub(r"\\([a-zA-Z]+)", lambda m: _COMMANDS.get(m[1], m[0]), text)
    text = text.replace("^{°}", "°").replace("^°", "°")
    for _ in range(8):
        old = text
        text = _SCRIPT.sub(_script, text)
        text = _GROUP.sub(lambda m: f"√({m[2]})" if m[1] == "sqrt" else m[2], text)
        text = _FRAC.sub(_fraction, text)
        if text == old:
            break
    return re.sub(r"[ \u202f\u00a0]+", " ", text)


def _prose(text):
    text = re.sub(r"(?im)^[ \t]*(?:&#x20;|&#32;)+", "", text)
    text = re.sub(r"(?m)(?<!\\)\\[ \t]*$", "", text)
    text = _MATH.sub(lambda m: _formula(next(g for g in m.groups() if g is not None).strip()), text)
    return "\n".join(_formula(line) if _BARE.search(line) else line for line in text.split("\n"))


def readable_math(text: str) -> str:
    return "".join(part if i % 2 else _prose(part) for i, part in enumerate(_CODE.split(text)))
