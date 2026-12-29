"""A small Word (.docx) writer, the same as web/js/docx.js. A .docx is a zip of a few XML files; no library needed."""
from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape

from core import fmt_ts

_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_H = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_PKG = "http://schemas.openxmlformats.org/package/2006"
_OFF = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml"


def _x(s) -> str:
    return escape(re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", str(s if s is not None else "")), {'"': "&quot;"})


def _run(text, pr="") -> str:
    return f'<w:r>{f"<w:rPr>{pr}</w:rPr>" if pr else ""}<w:t xml:space="preserve">{_x(text)}</w:t></w:r>'


def _p(style, *runs) -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{"".join(runs)}</w:p>'


def _style(sid, name, ppr, rpr) -> str:
    return (f'<w:style w:type="paragraph" w:customStyle="{int(sid != "Title")}" w:styleId="{sid}"><w:name w:val="{name}"/>'
            f'<w:basedOn w:val="Normal"/><w:qFormat/><w:pPr>{ppr}</w:pPr><w:rPr>{rpr}</w:rPr></w:style>')


def docx(title: str, paras, info=(), times=True) -> bytes:
    """paras: transcript.Para · info: (label, value) pairs shown under the title."""
    body = _p("Title", _run(title)) + "".join(_p("Info", _run(k + ": ", "<w:b/>"), _run(v)) for k, v in info if v)
    for p in paras:
        body += _p("Turn", _run(f"[{fmt_ts(p.t)}] ", '<w:color w:val="7A7264"/><w:sz w:val="18"/>') if times else "",
                   _run(p.who + ": ", "<w:b/>") if p.who else "", _run(p.text))
    files = {
        "[Content_Types].xml": f'<Types xmlns="{_PKG}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               f'<Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{_CT}.document.main+xml"/>'
                               f'<Override PartName="/word/styles.xml" ContentType="{_CT}.styles+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{_PKG}/relationships"><Relationship Id="rId1" Type="{_OFF}/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": f'<Relationships xmlns="{_PKG}/relationships"><Relationship Id="rId1" Type="{_OFF}/styles" Target="styles.xml"/></Relationships>',
        "word/styles.xml": f'<w:styles {_W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
                           '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
                           + _style("Title", "Title", '<w:spacing w:after="120"/>', '<w:b/><w:sz w:val="34"/>')
                           + _style("Info", "Recording details", '<w:spacing w:after="20"/>', '<w:color w:val="5E554C"/><w:sz w:val="19"/>')
                           + _style("Turn", "Transcript turn", '<w:spacing w:before="120" w:after="60" w:line="288" w:lineRule="auto"/>', "") + "</w:styles>",
        "word/document.xml": f'<w:document {_W}><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                             '<w:pgMar w:top="1304" w:right="1304" w:bottom="1304" w:left="1304" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>',
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in files.items():
            z.writestr(name, _H + xml)
    return out.getvalue()
