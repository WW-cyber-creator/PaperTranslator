from pathlib import Path
from dataclasses import dataclass
from statistics import median
from functools import lru_cache
import os
import re
import tempfile
import unicodedata

import ctranslate2
import sentencepiece as spm
import pymupdf as pdf

MODEL = Path(__file__).resolve().parent / "assets" / "translate-en_zh-1_9"
FONT = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "simhei.ttf"


class Cancelled(Exception):
    pass


def cuda_library_directory():
    roots = [Path.home() / "AppData/Local/Python"]
    for root in roots:
        for lib in sorted(root.glob("pythoncore-*/Lib/site-packages/torch/lib"), reverse=True):
            if (lib / "cublas64_12.dll").exists():
                return lib


class Translator:
    def __init__(self):
        self.encoder = spm.SentencePieceProcessor(model_proto=(MODEL / "sentencepiece.model").read_bytes())
        self.files = {p.name: p.read_bytes() for p in (MODEL / "model").iterdir() if p.is_file()}
        self.cache = {}
        from glossary import load_terms
        self.set_terms(load_terms())
        self.device = "CPU"
        if ctranslate2.get_cuda_device_count():
            lib = cuda_library_directory()
            if lib:
                self.dll_handle = os.add_dll_directory(str(lib))
                os.environ["PATH"] = str(lib) + os.pathsep + os.environ["PATH"]
            try:
                self.engine = ctranslate2.Translator("model", files=self.files, device="cuda", compute_type="int8_float16")
                self.engine.translate_batch([self.encoder.encode("Test", out_type=str)], beam_size=1)
                self.device = "GPU"
                return
            except (RuntimeError, OSError, ValueError):
                pass
        self.use_cpu()

    def use_cpu(self):
        self.device = "CPU"
        self.engine = ctranslate2.Translator("model", files=self.files, device="cpu", compute_type="int8",
                                            intra_threads=min(6, os.cpu_count() or 2))

    def set_terms(self, terms):
        self.terms = {k.lower():v for k,v in terms.items()}
        alternatives = "|".join(re.escape(term) for term in sorted(self.terms,key=len,reverse=True))
        self.pattern = re.compile(r"(?<!\w)(?i:" + alternatives + r")(?!\w)|" + PROTECTED.pattern) if alternatives else PROTECTED
        self.cache.clear()

    def pieces(self, paragraph):
        sentences = split_sentences(paragraph)
        pending = ""
        for sentence in sentences:
            pair = pending + " " + sentence
            if pending and RELATED.match(sentence) and len(self.encoder.encode(pair)) <= 110:
                yield pair
                pending = ""
            else:
                if pending:
                    yield from self.limit_length(pending)
                pending = sentence
        if pending:
            yield from self.limit_length(pending)

    def limit_length(self, s):
        if len(self.encoder.encode(s)) <= 256:
            yield s
            return
        points = [m.end() for m in re.finditer(r"[,;:]\s+", s)
                  if len(s)*.2 < m.end() < len(s)*.8]
        if not points:
            points = [m.end() for m in re.finditer(r"\s+", s)]
        if points:
            middle = min(points, key=lambda n: abs(n - len(s)/2))
        else:
            middle = len(s)//2
        yield from self.limit_length(s[:middle].strip())
        yield from self.limit_length(s[middle:].strip())

    def infer(self, inputs):
        tokens = [self.encoder.encode(text, out_type=str) for text in inputs]
        for attempt in range(2):
            try:
                values = self.engine.translate_batch(tokens, beam_size=4, max_input_length=0,
                                                     max_decoding_length=512)
                return [tidy(self.encoder.decode(v.hypotheses[0]).replace("▁", " ")) for v in values]
            except (RuntimeError, OSError):
                if self.device != "GPU" or attempt:
                    raise
                self.use_cpu()

    def translate_texts(self, texts, check):
        segments = []
        for text in texts:
            heading = re.fullmatch(r"(\d+(?:\.\d+)*\.?\s+)?([A-Za-z ]+)",text)
            if text.lower() in self.terms:
                self.cache[text] = self.terms[text.lower()]
                segments.append([text])
            elif heading and heading[2].lower() in HEADINGS:
                self.cache[text] = (heading[1] or "") + HEADINGS[heading[2].lower()]
                segments.append([text])
            else:
                segments.append(list(self.pieces(text)))
        needed = sorted({s for group in segments for s in group if s not in self.cache}, key=len)
        for i in range(0, len(needed), 12):
            check()
            batch = needed[i:i+12]
            masked = [protect(text,self.pattern,self.terms) for text in batch]
            results = self.infer([source_for_model(text) for text, _ in masked])
            for original, (_, literals), result in zip(batch, masked, results):
                restored = restore(result, literals)
                if restored is None:
                    # Retry the prose only when the model drops or duplicates a protected item.
                    check()
                    parts = []
                    last = 0
                    for match in self.pattern.finditer(original):
                        plain = original[last:match.start()]
                        if plain.strip():
                            parts.append(plain)
                        parts.append(match.group())
                        last = match.end()
                    if original[last:].strip():
                        parts.append(original[last:])
                    prose = [part for part in parts if not self.pattern.fullmatch(part) and re.search("[a-zA-Z]", part)]
                    translations = dict(zip(prose, self.infer([source_for_model(t) for t in prose]))) if prose else {}
                    restored = "".join(self.terms.get(part.lower(),translations.get(part,part.strip())) for part in parts)
                self.cache[original] = restored or original
        return ["".join(self.cache[s] for s in group) for group in segments]


HEADINGS = {
    "abstract": "摘要", "introduction": "引言", "contributions": "主要贡献",
    "references": "参考文献", "conclusion": "结论", "discussion": "讨论",
    "appendix": "附录", "related work": "相关工作", "results": "结果",
    "methods": "方法", "experiments": "实验", "acknowledgments": "致谢",
}
RELATED = re.compile(r"^(?:It|Its|They|Their|This|These|Such|Therefore|However|Consequently|Thus)\b")
ABBREVIATION = re.compile(r"\b(?:Figs?|Eqs?|Sec|Dr|Mr|Ms|Prof|et al|e\.g|i\.e|vs|[A-Z])\.$")
SENTENCE_END = re.compile(r'[.!?][”")\]]?\s+(?=[A-Z0-9“"(])')


def split_sentences(text):
    start = 0
    sentences = []
    for m in SENTENCE_END.finditer(text):
        candidate = text[start:m.end()].strip()
        if not ABBREVIATION.search(candidate):
            sentences.append(candidate)
            start = m.end()
    if text[start:].strip():
        sentences.append(text[start:].strip())
    return sentences


PROTECTED = re.compile(
    r"\{[^{}\n]{1,48}\}|\$[^$\n]{1,80}\$|\[\s*\d+(?:\s*[,;–-]\s*\d+)*\s*\]"
    r"|(?<!\w)(?:[A-Za-zα-ωΑ-Ω](?:_?\d+|_[A-Za-z])?|\d+(?:\.\d+)?)"
    r"(?:[ ]*[=<>≤≥≈+×÷^−][ ]*(?:[A-Za-zα-ωΑ-Ω](?:_?\d+|_[A-Za-z])?|\d+(?:\.\d+)?))+(?!\w)"
    r"|[A-Za-z]?[α-ωΑ-Ω](?:ref|[0-9]+)?"
    r"|(?<!\w)(?:DeepSeek[\w.-]*[\w]|[A-Za-z]+[A-Z][A-Za-z0-9]*(?:-[\w]+)*|[A-Z][A-Za-z]*[-_]?[0-9]+(?:[.-][A-Za-z0-9]+)*|[A-Za-z]_[A-Za-z0-9]+|[α-ωΑ-Ω]\d*|[b-z]|[A-HJ-Z])(?!\w)"
    r"|(?<!\w)\d+(?:\.\d+)?%"
)


def protect(text, pattern=PROTECTED, terms=None):
    literals = {}
    start = 701
    while re.search(rf"K{start}\d*",text):
        start += 1000
    def mark(match):
        key = f"K{start+len(literals)}"
        while key in text or key in literals:
            key = "K" + str(int(key[1:])+1000)
        literals[key] = (terms or {}).get(match.group().lower(),match.group())
        return " " + key + " "
    return pattern.sub(mark,text), literals


def restore(text, literals):
    for key in literals:
        if len(re.findall(rf"{key}(?!\d)",text)) != 1:
            return None
    for key, value in literals.items():
        text = re.sub(rf"{key}(?!\d)",lambda _:value,text)
    return tidy(text)


@dataclass
class Region:
    rect: pdf.Rect
    text: str
    size: float
    rows: list
    prefix: str = ""
    suffix: str = ""


GREEK = {
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "ζ": "zeta",
    "η": "eta", "θ": "theta", "ι": "iota", "κ": "kappa", "λ": "lambda", "μ": "mu",
    "ν": "nu", "ξ": "xi", "π": "pi", "ρ": "rho", "σ": "sigma", "τ": "tau",
    "υ": "upsilon", "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega",
}
SYMBOLS = {
    "≥": " >= ", "≤": " <= ", "≠": " != ", "≈": " ~ ", "∼": " ~ ", "−": "-", "–": "-",
    "—": "-", "×": " x ", "÷": " / ", "√": " sqrt ", "∞": " infinity ", "∑": " sum ",
    "∏": " prod ", "∫": " integral ", "∂": " d ", "∇": " grad ", "→": " -> ",
    "ˆ": "", "˜": "", "∗": "*", "⋯": "...", "…": "...", "′": "'", "″": '"',
}


def tidy(text):
    """Drop the language tags the model likes to prepend and fix CJK spacing."""
    text = re.sub(r"[（(]\s*(?:中文简体|简体中文|中文|Chinese simplified)[^）)]{0,12}[）)]", "", text, flags=re.I)
    text = re.sub(r"\s+([,，.。;；:：!！?？、)）])", r"\1", text)
    text = re.sub(r"([(（])\s+", r"\1", text)
    return text.strip()


def source_for_model(text):
    """Fold symbols the translation model cannot tokenise into plain words."""
    out = []
    for ch in unicodedata.normalize("NFKC", text):
        if ch in GREEK:
            out.append(" " + GREEK[ch] + " ")
        elif ch in SYMBOLS:
            out.append(SYMBOLS[ch])
        elif ch.isascii() and ch.isprintable():
            out.append(ch)
        elif ch in "，。、；：？！（）《》【】“”‘’":
            out.append(" ")
        else:
            out.append(" ")
    text = "".join(out)
    text = re.sub(r"[{}\[\]|_^]", " ", text)
    text = re.sub(r"\s+([,.;:!?%])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def looks_like_math(text):
    dense = [c for c in text if not c.isspace()]
    if not dense:
        return True
    letters = sum(c.isalpha() for c in dense)
    return letters/len(dense) < .62 or bool(re.search(r"[=<>≈∫∑√]", text)) and letters/len(dense) < .8


def join_line(previous, following):
    if previous.endswith("\u00ad"):
        return previous[:-1] + following
    if previous.endswith("-") and re.match("[a-z]", following):
        # Common compound prefixes keep their hyphen across a wrap.
        compound = re.search(r"\b(?:pre|post|fine|well|self|multi|cross|non|state|open|large|domain|high|low|long|short|chain|off|on|in|real|zero|few|math|step|test|out|task|rule|model|token|sentence)-$", previous, re.I)
        return (previous if compound else previous[:-1]) + following
    return previous + " " + following


def paragraph_blocks(block):
    """Split a PDF text block at visual paragraph boundaries before joining its lines."""
    lines = [line for line in block.get("lines", []) if any(s["text"].strip() for s in line["spans"])]
    if len(lines) < 2:
        yield block
        return
    boxes = [pdf.Rect(line["bbox"]) for line in lines]
    if any(line["dir"][0] < .98 for line in lines) or any(
        b.y0 < a.y0 + .23*b.height for a,b in zip(boxes,boxes[1:])
    ):
        yield block
        return
    size = median(s["size"] for line in lines for s in line["spans"] if s["text"].strip())
    bounds = pdf.Rect(block["bbox"])
    steps = [b.y1-a.y1 for a,b in zip(boxes,boxes[1:])]
    normal = min(median(steps), 1.35*size)
    start = 0
    for i in range(1,len(lines)+1):
        if i < len(lines):
            a,b = boxes[i-1:i+1]
            prev = "".join(s["text"] for s in lines[i-1]["spans"]).strip()
            text = "".join(s["text"] for s in lines[i]["spans"]).strip()
            marker_pattern = r"^(?:[•●▪‣·◦]|[-–]\s|\(?(?:[0-9]{1,2}|[A-Za-z])[.)]\s)"
            marker = re.match(marker_pattern,text)
            # A line that ran to the right margin was wrapped, so the next line
            # continues the same paragraph even if it opens with a number or dash.
            wrapped = a.x1 >= bounds.x1 - 1.7*size
            returns_to_margin = i+1 < len(lines) and boxes[i+1].x0 < b.x0-.45*size
            indent = (b.x0-a.x0 > .85*size and not re.match(marker_pattern,prev)
                      and (returns_to_margin or re.search(r'[.!?][)”"]?$',prev)))
            short_end = bounds.x1-a.x1 > max(3*size,.12*bounds.width) and re.search(r'[.!?][)”"]?$',prev)
            larger_gap = b.y1-a.y1 > normal+.32*size
            bullet = text.startswith(("•","●","▪","‣","·","◦"))
            if not (bullet or larger_gap or short_end or indent or (marker and not wrapped)):
                continue
        area = pdf.Rect(boxes[start])
        for box in boxes[start+1:i]:
            area |= box
        yield dict(block, bbox=area, lines=lines[start:i], paragraph_start=start>0)
        start = i


def regions_on(page):
    regions = []
    blocks = page.get_text("dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES, sort=True)["blocks"]
    for block in (part for original in blocks for part in paragraph_blocks(original)):
        rows = []
        sizes = []
        parts = []
        items = []
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            s = unicodedata.normalize("NFKC", "".join(x["text"] for x in line["spans"])).strip()
            if not s:
                continue
            if line["dir"][0] < .98:
                # Rotated marginalia and vertical labels keep their original layout.
                rows = []
                break
            items.append((pdf.Rect(line["bbox"]), s, [x["size"] for x in line["spans"] if x["text"].strip()]))
        if items:
            # Lines cut by inline formulas arrive as fragments: cluster by baseline so
            # that a superscript does not become a row of its own.
            items.sort(key=lambda it: ((it[0].y0+it[0].y1)/2, it[0].x0))
            clusters = []
            for rect, s, sizes_ in items:
                middle = (rect.y0+rect.y1)/2
                for c in clusters:
                    height = min(rect.height, c["height"])
                    gap = max(rect.x0-c["rect"].x1, c["rect"].x0-rect.x1)
                    if abs(middle-c["middle"]) < .55*height and gap < 1.6*height:
                        c["rect"] |= rect
                        c["middle"] = (c["middle"]*c["count"]+middle)/(c["count"]+1)
                        c["count"] += 1
                        c["text"] += " " + s
                        c["sizes"] += sizes_
                        break
                else:
                    clusters.append(dict(rect=pdf.Rect(rect), middle=middle, count=1, height=rect.height, text=s, sizes=sizes_))
            for c in clusters:
                rows.append(c["rect"])
                sizes.extend(c["sizes"])
                parts.append(c["text"])
        if sum(1 for s in parts if re.match(r"^\d+\s*:", s) or "\u2190" in s) >= 3:
            # Pseudocode and algorithm listings read better in their original form.
            continue
        # Judge prose as a whole. Short closing lines often carry the sentence object.
        text = ""
        for part in parts:
            text = join_line(text, part) if text else part
        if not rows or pdf.Rect(block["bbox"]).is_empty or not re.search(r"[A-Za-z]{2,}", text):
            continue
        if looks_like_math(text) and len(re.findall(r"[A-Za-z]{3,}",text)) < 4:
            # Displayed equations keep their original glyphs; only prose is translated.
            continue
        if re.search(r"https?://|\S+@\S+|arXiv:\d", text) and len(text.split()) < 12:
            continue
        r = Region(pdf.Rect(block["bbox"]),text,median(sizes),rows)
        if any(a.x1 < b.x0 or b.x1 < a.x0 for a,b in zip(rows,rows[1:])):
            continue
        if regions and not block.get("paragraph_start"):
            prev = regions[-1]
            gap = r.rect.y0 - prev.rows[-1].y1
            # A sentence that the PDF split across two blocks continues here:
            # the previous line ran to the right edge and did not end the sentence.
            filled_line = prev.rows[-1].x1 >= prev.rect.x1 - 1.7*prev.size
            opening = not re.search(r'[.!?:;。！？：；]["”’)\]]?$', prev.text.rstrip())
            if (not re.match(r"^(?:[•●▪‣·◦]|\d+\.\s)", r.text)
                and (r.text[0].islower() or prev.text.endswith(("-", ",", "\u00ad")) or len(prev.rows)>1)
                and -.3*prev.size <= gap < .6*prev.size and filled_line and opening
                and abs(r.size-prev.size) < .12*prev.size
                and abs(prev.rows[-1].x0-r.rows[0].x0) <= prev.size*.9):
                prev.text = join_line(prev.text, r.text)
                prev.rect |= r.rect
                prev.rows.extend(r.rows)
                continue
        if len(text) <= 4 and len(rows) == 1:
            continue
        if len(re.findall(r"[A-Za-z]{2,}",text)) < 2 and not re.match(
            r"^(?:[0-9.]+\s*)?(?:abstract|references|introduction|contributions|conclusion|appendix|discussion|acknowledgments)$",
            text,re.I
        ) and not (text[0].islower() and text.endswith((".", "?", "!"))):
            continue
        regions.append(r)
    return regions


@lru_cache(maxsize=16000)
def char_width(font, char):
    return font.text_length(char, fontsize=1)


PITCH = 1.34      # baseline advance as a multiple of the font size
INDENT_EM = 2.0   # first-line indent of a paragraph, in characters


def wrap(text, box, size, font, indent=0.0):
    """Break the Chinese line into rows no wider than the text box."""
    lines, row, width = [], [], 0.0
    for ch in text:
        w = char_width(font,ch)*size
        available = box.width - (indent if not lines else 0.0)
        if row and width+w > available:
            cut = len(row)
            if ch.isascii() and ch.isalnum():
                word_start = cut
                while word_start and row[word_start-1].isascii() and (row[word_start-1].isalnum() or row[word_start-1] in "-_"):
                    word_start -= 1
                if 0 < word_start < cut:
                    cut = word_start
            if cut == len(row) and ch.isascii() and ch.isalnum():
                # Keep a Latin word or model name whole when the wrap lands inside it.
                head = row[max(0,cut-24):cut]
                for k in range(len(head)-1,0,-1):
                    if head[k].isspace():
                        cut = max(0,cut-24)+k
                        break
            carry = "".join(row[cut:]).strip()
            lines.append("".join(row[:cut]).rstrip())
            row, width = list(carry), sum(char_width(font,c)*size for c in carry)
        row.append(ch)
        width += w
    if row:
        lines.append("".join(row).rstrip())
    return [line for line in lines if line]


def fit(text, box, size, font, indent_em=0.0, floor=.74):
    """Shrink the Chinese body text until it sits inside the original paragraph box."""
    limit = size*floor
    if indent_em*size > box.width - 4*size:
        indent_em = 0.0
    while True:
        lines = wrap(text, box, size, font, indent_em*size)
        needed = size*(1 + PITCH*(len(lines)-1)) + .22*size
        if needed <= box.height + .35*size:
            return size, lines
        if size <= limit:
            # Fit the complete text instead of truncating the final lines.
            size = min(size, box.height / (1.1 + PITCH * (len(lines)-1)))
            return size, lines
        size *= .94


FALLBACK = {"−": "-", "–": "-", "—": "-", "ˆ": "^", "˜": "~", "′": "'", "″": '"'}


@lru_cache(maxsize=8192)
def drawable(char, font):
    """Keep characters the Chinese font can actually draw, folding maths symbols to ASCII."""
    if font.has_glyph(ord(char)):
        return char
    folded = unicodedata.normalize("NFKC", char)
    if folded != char and folded and all(font.has_glyph(ord(c)) for c in folded):
        return folded
    return FALLBACK.get(char, "")


def place(panel, rect, source, index):
    pg = source[index]
    if pg.rotation or pg.first_annot or pg.first_widget:
        scale = min(2, 2400/max(pg.rect.width,pg.rect.height))
        panel.insert_image(rect,pixmap=pg.get_pixmap(matrix=pdf.Matrix(scale,scale)))
    elif pg.get_contents():
        panel.show_pdf_page(rect,source,index)


def render_page(out, src, number, regions, translated, font):
    original = src[number]
    w,h = original.rect.width,original.rect.height
    margin = 16
    top = 32
    sheet = out.new_page(width=2*w+3*margin,height=h+top+margin)
    left = pdf.Rect(margin,top,margin+w,top+h)
    right = left + (w+margin,0,w+margin,0)
    sheet.insert_font(fontname="ReaderFont",fontfile=str(FONT))
    for x,title in [(left.x0,"原文"),(right.x0,"中文译文")]:
        sheet.insert_text((x,21),f"{title}   /   第 {number+1} 页",fontsize=11,fontname="ReaderFont",color=(.14,.25,.21))
    place(sheet,left,src,number)
    body = median([r.size for r in regions]) if regions else 10.0
    with pdf.open() as copy:
        copy.insert_pdf(src,from_page=number,to_page=number)
        pg = copy[0]
        for r in regions:
            for line in r.rows:
                # Interior stripe avoids deleting text on the adjacent baseline.
                mid = (line.y0+line.y1)/2
                pg.add_redact_annot(pdf.Rect(line.x0,mid-.15,line.x1,mid+.15),fill=False,cross_out=False)
        if regions:
            pg.apply_redactions(images=0, graphics=0)
            pg.insert_font(fontname="ReaderFont",fontfile=str(FONT))
        for r,text in zip(regions,translated):
            if not text and not r.text:
                continue
            text = "".join(drawable(c,font) for c in (text or r.text))
            if r.text.startswith(("•","●","▪","‣","·","◦")):
                text = "· " + text.lstrip("•●▪‣·◦ ")
            paragraph = abs(r.size-body) <= .18*body and r.rect.width > 9*r.size
            size = body if paragraph else r.size
            indent_em = INDENT_EM if paragraph and len(r.rows) >= 2 else 0.0
            size, wrapped = fit(text or r.text,r.rect,size,font,indent_em)
            indent = indent_em*size if wrapped else 0.0
            for j,s in enumerate(wrapped):
                pg.insert_text((r.rect.x0+(indent if j==0 else 0),r.rect.y0+size*(1.02+PITCH*j)),s,fontsize=size,fontname="ReaderFont",color=(.09,.15,.12))
        place(sheet,right,copy,0)


def page_bridge(current, following, height, next_height):
    """Return just the unfinished sentence, leaving unrelated sentences on their pages."""
    if not current or not following:
        return
    tail = max(current, key=lambda r: (r.rect.y1,r.rect.x0))
    head = min(following, key=lambda r: (r.rect.y0,r.rect.x0))
    if (tail.rect.y1 < height*.76 or head.rect.y0 > next_height*.22
            or abs(tail.size-head.size) > .12*tail.size
            or not tail.text or not head.text
            or re.search(r'[.!?:;][”")\]]?$',tail.text)
            or not re.match(r"(?:[a-z]|\([A-Z]|\d{4}\))",head.text)
            or re.match(r"(?:figure|table|section|appendix|references)\b",head.text,re.I)
            or re.search(r"^(?:Figure|Table|Algorithm)\s+\d",tail.text)):
        return
    last = split_sentences(tail.text)[-1]
    first = split_sentences(head.text)[0]
    if len(last.split()) < 2 and not last.endswith("-"):
        return
    return tail,head,last,first


def split_translation(text, ratio):
    # Keep restored equations, citations and model names together.
    protected = {i for match in PROTECTED.finditer(text)
                 for i in range(match.start()+1,match.end())}
    # Prefer a clause boundary close to the original page break. Keep identifiers intact.
    ideal = len(text)*ratio
    choices = []
    for i in range(1,len(text)):
        if i in protected or text[i] in "，。！？；：、,.!?;:)]）":
            continue
        if text[i-1].isascii() and text[i].isascii() and not text[i-1].isspace():
            continue
        penalty = min(8,len(text)*.22)
        if text[i-1] in "，。！？；：、,.!?;:":
            penalty = 0
        elif text[i-1] in "了的和与及在将为对从把":
            penalty *= .3
        choices.append((abs(i-ideal)+penalty,i))
    cut = min(choices)[1] if choices else len(text)
    return text[:cut],text[cut:]


def translate_page(model, current, bridge, check):
    inputs = [r.text for r in current]
    if bridge:
        tail,head,last,first = bridge
        inputs[current.index(tail)] = tail.text[:-len(last)].rstrip()
        inputs.append(join_line(last,first))
    results = model.translate_texts(inputs,check)
    if bridge:
        joined = results.pop()
        tail.suffix,head.prefix = split_translation(joined,len(last)/(len(last)+len(first)))
        head.text = head.text[len(first):].lstrip()
    return [r.prefix + text + r.suffix for r,text in zip(current,results)]


def convert(source, target, progress, cancelled, engine=None):
    source, target = Path(source), Path(target)
    if source.resolve() == target.resolve() or (target.exists() and source.samefile(target)):
        raise ValueError("请选择与原文不同的输出文件。")
    def check():
        if cancelled():
            raise Cancelled()
    skipped = []
    font = pdf.Font(fontfile=str(FONT))
    with pdf.open(source) as src, pdf.open() as out:
        if src.needs_pass:
            raise ValueError("请先用 PDF 阅读器解锁文件，再导入解锁后的副本。")
        if not len(src):
            raise ValueError("文件没有页面。")
        following = regions_on(src[0])
        for i,page in enumerate(src):
            check()
            regions = following
            following = regions_on(src[i+1]) if i+1 < len(src) else []
            translated = []
            if regions:
                if engine is None:
                    progress(i,len(src),"正在加载本机英译中模型")
                    engine = Translator()
                progress(i,len(src),f"正在翻译第 {i+1} / {len(src)} 页 · {engine.device}")
                bridge = page_bridge(regions,following,page.rect.height,src[i+1].rect.height) if following else None
                translated = translate_page(engine,regions,bridge,check)
            elif not page.get_text().strip():
                skipped.append(i+1)
            render_page(out,src,i,regions,translated,font)
        check()
        if len(skipped)==len(src):
            raise ValueError("整份 PDF 未检测到文字。请先进行 OCR 文字识别，再导入。")
        progress(len(src),len(src),"正在保存双语 PDF")
        fd,tmp = tempfile.mkstemp(dir=target.parent,suffix=".pdf")
        os.close(fd)
        try:
            out.save(tmp,garbage=4,deflate=True)
            check()
            os.replace(tmp,target)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return skipped

