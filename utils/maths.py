"""Bounded, exact school maths. Unsupported expressions stay with the tutor."""
import ast
from fractions import Fraction
from math import isqrt
import re



MATH_GUIDE = """
Act as a maths tutor. Follow the requested language and answer length. For a worked
solution, identify the unknown, show the formula, substitute values with units,
and give short, justified steps. Keep exact fractions or radicals until the end.
Check domains, excluded values and extraneous roots. Verify by substitution or
a second calculation where possible. Never claim a check without showing it.
Give the final result clearly with units. If notation is ambiguous, ask for
clarification. Use Telegram plain text (×, ÷, √, ², π) and inline code for
formulas, without LaTeX delimiters. For a hint request, stop before the solution.
"""


def looks_like_maths(text: str) -> bool:
    if re.search(r"\b(?:code|script|python|javascript|debug|program|java|sql|html|css)\b|```", text, re.I):
        return False
    if re.search(r"\b(?:velocity|acceleration|displacement|speed|distance|kinematics|starts? from rest)\b", text, re.I) and re.search(r"\d", text):
        return True
    return bool(re.search(
        r"\b(?:maths?|algebra|trigonometry|quadratic|equations?|differentiate|derivative|"
        r"integrate|integral|calculus|probability|simplify|percentage|fractions?|"
        r"factorise|factorize|sin|cos|tan|log|sqrt|pythagoras|ganit)\b|"
        r"\b(?:solve|calculate|evaluate|find)\b.*(?:\d|\bx\b)|"
        r"\d\s*(?:[+*/÷×^−-]\s*[\d(x]|\s*%\s*(?:of|ka)\b)|"
        r"[√∫²³π]|\b[xy]\s*[\^=+*/-]|\d\s*[xy]\b", text, re.I))


# Coefficients are in ascending order: constant, x, x².
ZERO = Fraction(0)
ONE = Fraction(1)


def _multiply(p, q):
    if p[2] * q[2] or p[1] * q[2] + p[2] * q[1]:
        raise ValueError("degree above two")
    return tuple(sum(p[k] * q[i-k] for k in range(i+1)) for i in range(3))


def _parse(source):
    source = source.strip()
    tree = ast.parse(source, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 100:
        raise ValueError("expression too long")

    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            result = (Fraction(ast.get_source_segment(source, node)), ZERO, ZERO)
        elif isinstance(node, ast.Name) and node.id == "x":
            result = (ZERO, ONE, ZERO)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            p = visit(node.operand)
            result = tuple(-v for v in p) if isinstance(node.op, ast.USub) else p
        elif isinstance(node, ast.BinOp):
            p, q = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add):
                result = tuple(a+b for a, b in zip(p, q))
            elif isinstance(node.op, ast.Sub):
                result = tuple(a-b for a, b in zip(p, q))
            elif isinstance(node.op, ast.Mult):
                result = _multiply(p, q)
            elif isinstance(node.op, ast.Div) and not any(q[1:]):
                result = tuple(v / q[0] for v in p)
            elif isinstance(node.op, ast.Pow) and not any(q[1:]) and q[0].denominator == 1:
                n = int(q[0])
                if n == 2:
                    result = _multiply(p, p)
                elif not any(p[1:]) and abs(n) <= 100 and (p[0] or n):
                    result = (p[0] ** n, ZERO, ZERO)
                else:
                    raise ValueError("unsupported power")
            else:
                raise ValueError("unsupported operation")
        else:
            raise ValueError("unsupported syntax")
        if any(max(v.numerator.bit_length(), v.denominator.bit_length()) > 384 for v in result):
            raise ValueError("value too large")
        return result

    return visit(tree.body)


def _solve(left, right):
    c, b, a = (l-r for l, r in zip(left, right))
    if not a and not b:
        return "**No solution**" if c else "**All real values of x satisfy the equation.**"
    if not a:
        steps = f"Collect like terms\n`({b}) × x = {-c}`\n\nDivide both sides by `{b}`."
        roots = [-c / b]
    else:
        d = b*b - 4*a*c
        steps = (f"**Quadratic formula**\n`a = {a}, b = {b}, c = {c}`\n"
                 f"`D = b² − 4ac = {d}`\n`x = (−b ± √D) / (2a)`")
        if d < 0:
            return steps + f"\n\n**No real roots.** Complex roots\n`x = ({-b} ± i√({-d})) / ({2*a})`"
        root = Fraction(isqrt(d.numerator), isqrt(d.denominator))
        if root * root != d:
            return steps + f"\n\n**Exact roots**\n`x = ({-b} ± √({d})) / ({2*a})`"
        roots = sorted({(-b + sign*root)/(2*a) for sign in (-1, 1)})

    def value(p, x):
        return p[0] + x*(p[1] + x*p[2])

    checks = []
    for x in roots:
        lhs, rhs = value(left, x), value(right, x)
        if lhs != rhs:
            raise ValueError("substitution failed")
        checks.append(f"`x = {x} → {lhs} = {rhs}`")
    return steps + "\n\n**Answer**  " + " or ".join(f"`x = {x}`" for x in roots) + "\n\n**Check**\n" + "\n".join(checks)


def calculate(text: str) -> str | None:
    """Accept only standalone expressions, never evaluate arbitrary Python."""
    if not 1 <= len(text) <= 180:
        return None
    s = re.sub(r"^(?:solve(?: for x)?|calculate|evaluate|what is)\s*:?\s+", "", text.strip().lower())
    if re.search(r"[\u00b2\u00b3][\d\u00b2\u00b3]", s):
        return None
    s = s.removesuffix("?").strip().translate(str.maketrans({"×": "*", "÷": "/", "−": "-", "²": "^2", "³": "^3"}))
    percent = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%\s*(?:of|ka)\s*(\d+(?:\.\d+)?)", s)
    if percent:
        s = f"{percent[1]} / 100 * {percent[2]}"
    if not re.fullmatch(r"[0-9x +*/^().=-]+", s) or not re.search(r"[+*/^=-]", s):
        return None
    if re.search(r"/\s*\d+(?:\.\d+)?\s*[x(]|\d\s+\d|//", s):
        return None
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}", s):
        return None
    s = re.sub(r"(?<=\d)\s*(?=x|\()", "*", s).replace("^", "**")
    try:
        if "=" in s and "x" in s:
            left, right = s.split("=")
            return _solve(_parse(left), _parse(right))
        if "x" in s or "=" in s:
            return None
        result = _parse(s)[0]
        formula = s.replace("**", "^").replace("*", "×").replace("/", "÷")
        approx = f"\nDecimal ≈ `{float(result):.10g}`" if result.denominator != 1 else ""
        return f"`{formula}`\n\n**Answer**  `{result}`{approx}"
    except ZeroDivisionError:
        return "**Undefined** · Division by zero is not defined."
    except (ValueError, SyntaxError, OverflowError, RecursionError):
        return None


async def maths_or_model(registry, *, force=False, explain=False, **request):
    prompt = request["prompt"]
    from providers.base import ProviderResponse
    result = calculate(prompt)
    if result and not explain:
        return ProviderResponse(result, "Aven Maths", "calculator")
    if force or result or looks_like_maths(prompt):
        if result:
            request["system_prompt"] += "\nExplain this exact calculator result for the problem:\n" + result
        request["system_prompt"] += MATH_GUIDE
        request["temperature"] = min(request["temperature"], 0.2)
    return await registry.execute_query(**request)
