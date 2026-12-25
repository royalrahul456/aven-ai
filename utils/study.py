"""A4 notes, polynomial plots and process diagrams rendered in memory."""
import io
import math
import re
from html import escape

import pymupdf as pdf

from utils.math_text import readable_math
from utils.maths import _parse


def exam_pdf(title, body):
    body = readable_math(body)
    lines = []
    for line in body[:60000].splitlines():
        heading = line.startswith("#") or (line.startswith("**") and line.endswith("**"))
        line = escape(line.lstrip("#").strip()).replace("`", "")
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        if line:
            lines.append(f"<h2>{line}</h2>" if heading else f"<p>{line}</p>")
    css = """
    body {font-family:sans-serif; font-size:11pt; color:#1a2941; line-height:1.45}
    h1 {font-size:22pt; color:#152841; margin:0 0 17pt}
    h2 {font-size:14pt; color:#00675d; margin:14pt 0 5pt; page-break-after:avoid}
    p {margin:0 0 6pt;overflow-wrap:break-word}
    """
    story = pdf.Story(html=f"<h1>{escape(title[:105])}</h1>" + "".join(lines), user_css=css)
    buf = io.BytesIO()
    writer = pdf.DocumentWriter(buf)
    for _ in range(60):
        device = writer.begin_page(pdf.paper_rect("a4"))
        more, _ = story.place(pdf.Rect(42, 60, 553, 778))
        story.draw(device)
        writer.end_page()
        if not more:
            break
    writer.close()
    if more or len(body) > 60000:
        raise ValueError("Too long for one PDF. Try a smaller topic.")
    with pdf.open(stream=buf.getvalue(), filetype="pdf") as doc:
        for i, page in enumerate(doc):
            page.insert_text((51, 35), "AVEN    /    EXAM NOTES", fontname="hebo", fontsize=10, color=(0,.4,.36))
            page.draw_line((51, 44), (546, 44), color=(.72,.84,.84))
            page.insert_text((51, 805), f"REVISION     /     {i+1:02}    of    {len(doc):02}", fontsize=9)
        return doc.tobytes(garbage=4, deflate=True)


def _canvas(doc, header, height):
    page = doc.new_page(width=720, height=height)
    page.draw_rect(page.rect, fill=(.965,.98,.99), color=None)
    page.draw_rect((0,0,720,68), fill=(.07,.13,.22), color=None)
    page.insert_text((28,42), "AVEN", fontname="hebo", fontsize=19, color=(.38,.95,.82))
    page.insert_text((115,42), header, fontsize=17, color=(1,1,1))
    return page


def diagram(text):
    labels = [s.strip() for s in re.split(r"->|→|\|", text)]
    if not 2 <= len(labels) <= 8 or any(not 0 < len(s) <= 48 or not s.isascii() for s in labels):
        raise ValueError("Use 2–8 short English labels, e.g. /diagram Water -> Steam -> Condensation")
    with pdf.open() as doc:
        page = _canvas(doc, "PROCESS DIAGRAM", 95 + 82*len(labels))
        for i, label in enumerate(labels):
            y = 90 + i*82
            page.draw_rect((60,y,660,y+50), fill=(1,1,1), color=(.69,.8,.85))
            page.insert_text((77,y+32), f"{i+1:02}", fontsize=16, color=(0,.45,.41))
            size = min(18, 500/pdf.get_text_length(label, fontsize=1))
            page.insert_text((122,y+31), label, fontsize=size, color=(.07,.13,.22))
            if i:
                page.draw_line((360,y-32),(360,y-6))
                page.draw_polyline([(354,y-12),(360,y-5),(366,y-12)])
        return page.get_pixmap(matrix=pdf.Matrix(2,2)).tobytes("png")


def graph(text):
    source = re.sub(r"^y\s*=\s*", "", text.lower().strip()).replace("²","^2").replace("−","-").replace("×","*")
    if not re.fullmatch(r"[x0-9. +*/^()-]{1,45}", source) or re.search(r"/\s*\d+\s*[x(]", source):
        raise ValueError("Use a line or quadratic, e.g. /graph x^2 - 4")
    expr = re.sub(r"(?<=\d)(?=x|\()", "*", source).replace("^", "**")
    try:
        c,b,a = map(float, _parse(expr))
    except (ArithmeticError, ValueError, SyntaxError):
        raise ValueError("Use a line or quadratic, e.g. /graph 2x + 3") from None
    if any(v and not 1e-6 <= abs(v) <= 1e6 for v in (a,b,c)):
        raise ValueError("Use smaller coefficients or rescale the equation.")
    points = [(i/40, a*(i/40)**2 + b*(i/40) + c) for i in range(-200,201)]
    ys = [y for _,y in points] + [0]
    step = max((max(ys)-min(ys))/6, 1e-7) if any(ys) else 1
    bottom = math.floor(min(ys)/step)-1
    top = math.ceil(max(ys)/step)+1

    def py(y):
        return 95 + 370*(top-y/step)/(top-bottom)

    with pdf.open() as doc:
        page = _canvas(doc, "y = " + source, 520)
        for i in range(bottom,top+1):
            y = py(i*step)
            page.draw_line((98,y),(678,y), color=(.75,.81,.86))
            page.insert_text((12,y+4), f"{i*step:.4g}", fontsize=12)
        for i in range(-5,6):
            x = 388 + i*58
            page.draw_line((x,95),(x,465), color=(.75,.81,.86))
            page.insert_text((x-4,487), str(i), fontsize=12)
        page.draw_line((388,95),(388,465))
        page.draw_line((98,py(0)),(678,py(0)))
        page.insert_text((696,py(0)+4), "x")
        page.insert_text((384,86), "y")
        page.draw_polyline([(388+58*x,py(y)) for x,y in points], width=3, color=(0,.49,.45))
        return page.get_pixmap(matrix=pdf.Matrix(2,2)).tobytes("png")
