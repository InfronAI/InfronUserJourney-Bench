"""Verify the pinned data against the two public Infron HTML documents."""

import hashlib
import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import urlopen

from .tasks import CATALOG, EXTRA_FIELDS, MODEL


class PageText(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.lines = []
        self.skip = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.lines.append(data.strip())


def verify_pages(model_html=None, docs_html=None):
    pages, hashes = {}, {}
    for key, path in [("model", model_html), ("docs", docs_html)]:
        if path:
            content = Path(path).read_bytes()
        else:
            with urlopen(CATALOG["sources"][key], timeout=15) as page:
                content = page.read()
        pages[key] = PageText(content.decode("utf-8")).lines
        hashes[key] = hashlib.sha256(content).hexdigest()

    lines = pages["model"]
    model = lines[lines.index("Model specifications") - 1:]
    if MODEL not in lines[:lines.index("Model specifications")]:
        raise ValueError("型号已变化")
    for label, field in (("Context", "context"), ("Max output", "max_output")):
        if model[model.index(label) + 1] != f"{CATALOG[field]:,} tokens":
            raise ValueError(f"{label} 已变化")
    flex = model[model.index("Flex service tier"):]
    for i, row in enumerate(flex[1:], 1):
        if row.endswith(" service tier"):
            flex = flex[:i]
            break
    if not flex[1].startswith(f"{len(CATALOG['flex'])} available providers"):
        raise ValueError("Flex 提供方数量已变化")
    for code, supplier in CATALOG["flex"].items():
        fields = EXTRA_FIELDS[code]
        start = flex.index(supplier["name"])
        info = flex[start:start + 40]
        if f"Region: {supplier['region']} " not in info[1]:
            raise ValueError("区域已变化")
        if not info[1].endswith("Quantization: " + fields["quantization"]):
            raise ValueError("量化精度已变化")
        if info[info.index("BYOK supported") + 1] != ("Yes" if fields["byok"] else "No"):
            raise ValueError("BYOK 支持已变化")
        for label in ("Input", "Output", "Cache read"):
            price = re.fullmatch(r"\$([0-9.]+) / 1M tokens", info[info.index(label) + 1])
            expected = fields["cache_read"] if label == "Cache read" else supplier[label.lower()]
            if not price or Decimal(price[1]) != Decimal(expected):
                raise ValueError(f"{supplier['name']} {label} 已变化")
    docs = pages["docs"]
    for sdk, label in [("Anthropic", "Anthropic SDK"), ("OpenAI", "OpenAI Python / TypeScript SDK")]:
        if docs[docs.index(label) + 1] != CATALOG["sdk"][sdk]:
            raise ValueError(f"{sdk} 地址已变化")
    return hashes
