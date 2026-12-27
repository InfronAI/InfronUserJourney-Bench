"""Shared renderer for the neutral UX protocol surface.

The current gateway release is built by ``gateway_bench``. This module keeps
only the renderer used by protocol tests and portable tooling.
"""
import json
from . import ROOT
from live_scenarios.portal import icon_tags


def render(data):
    html=(ROOT/'index.html').read_text()
    css=(ROOT/'style.css').read_text()+'\n'+(ROOT/'compare.css').read_text()
    js='\n'.join((ROOT/file).read_text() for file in ('app.js','scenarios.js','player.js','findings.js','compare.js','events.js'))
    data_json=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    data_json=data_json.replace('&',r'\u0026').replace('<',r'\u003c').replace('>',r'\u003e')
    return (html.replace('__ICONS__',icon_tags()).replace('/*BENCH_CSS*/',css)
            .replace('/*BENCH_JS*/',js).replace('__BENCH_DATA__',data_json))


def build(out, batches, scenarios, legacy):
    """Return the already-rendered standalone live report.

    The current gateway report has its own builder. This small hook keeps the
    generic live-report exporter deterministic without reviving old snapshots.
    """
    return legacy
