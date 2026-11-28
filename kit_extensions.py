"""Storyroom True-Crime Extension Categories for `storyroom-kit` (`cinegfx` + `sfxlib`).

Registers 5 additional broadcast-grade True Crime motion-graphic categories into
`storyroom_kit.cinegfx.core.REGISTRY["truecrime_ext"]` at runtime WITHOUT modifying
any file inside `storyroom-kit/` (preserving 100% byte-for-byte `sync_engine` parity):

  07. dossier     -> `person_dossier`     (Person / Suspect Dossier)
  08. transcript  -> `audio_transcript`   (911 / Wiretap Verbatim Callout)
  09. messages    -> `message_thread`     (Forensic SMS / Phone Extraction)
  10. location    -> `location_distance`  (Location & Travel Window Callout)
  11. financial   -> `financial_trail`    (Financial / Policy Money Trail)
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from PIL import Image

EXT_COLLECTION_KEY = "truecrime_ext"

EXT_KIT_TO_EDITOR = {
    "dossier": "person_dossier",
    "transcript": "audio_transcript",
    "messages": "message_thread",
    "location": "location_distance",
    "financial": "financial_trail",
}
EXT_EDITOR_TO_KIT = {v: k for k, v in EXT_KIT_TO_EDITOR.items()}

# Episode Theme Presets from Demo 00 ("Cross-Episode Theme & Palette Variations")
EPISODE_THEMES = {
    "classic": {
        "label": "Classic Casefile (Default)",
        "vary": False,
        "palettes": {},
    },
    "auto_vary": {
        "label": "Auto-Vary Across Episodes & Repeats",
        "vary": True,
        "palettes": {},
    },
    "archival_paper": {
        "label": "Theme 01 · Light Archival Paper · Serif · Mirrored",
        "font": "serif",
        "mirror": True,
        "palettes": {
            "findings": "L",
            "timeline": "L",
            "contradiction": "L",
            "legal": "A",
            "digital": "B",
            "turning": "B",
            "dossier": "L",
            "transcript": "L",
            "messages": "L",
            "location": "L",
            "financial": "L",
        },
    },
    "green_phosphor": {
        "label": "Theme 02 · Green Phosphor & Teal · Condensed · Backdrop",
        "font": "condensed",
        "background": "footage",
        "dim": 0.70,
        "palettes": {
            "findings": "C",
            "timeline": "C",
            "contradiction": "B",
            "legal": "C",
            "digital": "C",
            "turning": "C",
            "dossier": "C",
            "transcript": "C",
            "messages": "C",
            "location": "C",
            "financial": "A",
        },
    },
    "dark_docket": {
        "label": "Theme 03 · Dark Obsidian Docket · Mono · Mirrored",
        "font": "mono",
        "mirror": True,
        "palettes": {
            "findings": "B",
            "timeline": "B",
            "contradiction": "C",
            "legal": "D",
            "digital": "B",
            "turning": "B",
            "dossier": "B",
            "transcript": "B",
            "messages": "B",
            "location": "B",
            "financial": "C",
        },
    },
}


# ==============================================================================
# DETECTORS (Story-aware candidate extraction from `storyroom_kit` Story windows)
# ==============================================================================

_DOSSIER_ROLE_RE = re.compile(
    r"\b(?:person\s+of\s+interest|prime\s+suspect|former\s+[\w\s]{2,24}?partner|"
    r"business\s+partner|ex-husband|ex-wife|boyfriend|estranged\s+husband|"
    r"night\s+supervisor|security\s+contractor|harbor\s+manager|operations\s+director)\b",
    re.I,
)
_AGE_RE = re.compile(r"\b(?:aged?\s+(\d{2})|(\d{2})-year-old)\b", re.I)
_DISPATCH_RE = re.compile(
    r"\b(?:911\s+(?:call|operator|dispatch|recording|audio)|"
    r"emergency\s+dispatch|wiretap|interrogation\s+(?:tape|audio|recording)|"
    r"voicemail\s+recording|dispatch\s+(?:log|channel|audio)|radio\s+transmission)\b",
    re.I,
)
_QUOTE_RE = re.compile(r"[\"“]([^\"”]{18,165})[\"”]")
_SMS_RE = re.compile(
    r"\b(?:text\s+messages?|sms\s+(?:log|thread|exchange|messages?)|imessages?|"
    r"whatsapp|cellebrite|phone\s+extraction|texted\s+(?:her|him|back)|message\s+thread)\b",
    re.I,
)
_DIST_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*(?:miles?|mi\.?|kilometers?|km)\b", re.I)
_DRIVE_TIME_RE = re.compile(r"\b(\d{1,3})\s*(?:-\s*)?(?:minutes?|mins?)\s*(?:drive|away|north|south|east|west|transit|trip)?\b", re.I)
_MONEY_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d{1,2})?(?:\s*(?:million|thousand|k))?\b", re.I)
_FIN_TERM_RE = re.compile(
    r"\b(?:wire\s+transfer|insurance\s+policy|life\s+insurance|indemnity|"
    r"escrow|offshore\s+account|bank\s+(?:records|transfer|withdrawal|subpoena)|"
    r"beneficiary|operating\s+account|forensic\s+accounting|payout)\b",
    re.I,
)
_TIME_CLOCK_RE = re.compile(r"\b(\d{1,2}:\d{2}\s*(?:AM|PM|a\.m\.|p\.m\.)?)\b", re.I)


def _detect_dossier(story, a: int, b: int):
    text = story.window_text(a, b)
    # Yield to investigative_findings when passage is an agency briefing enumerating investigation statuses
    if re.search(r"\b(?:led\s+the\s+investigation|sheriff's\s+office|remains\s+under\s+investigation|do\s+not\s+believe)\b", text, re.I):
        return None
    role_m = _DOSSIER_ROLE_RE.search(text)
    age_m = _AGE_RE.search(text)
    attr_hits = re.findall(
        r"\b(?:alibi|vehicle|sedan|truck|pickup|suv|last\s+seen|keycard|employed|worked\s+at|resided|lived\s+on|prior\s+record|known\s+associate|contractor|supervisor|partner)\b",
        text, re.I,
    )
    if not ((role_m and len(attr_hits) >= 2) or (age_m and len(attr_hits) >= 2)):
        return None

    # Prefer canonical person from `story.people` when available
    subject = ""
    if hasattr(story, "people") and isinstance(story.people, dict):
        for p_obj in story.people.values():
            nm = getattr(p_obj, "name", "")
            if nm and len(nm.split()) >= 2 and re.search(rf"\b{re.escape(nm)}\b", text):
                subject = nm
                break
    if not subject:
        skip = {
            "october", "november", "december", "january", "february", "march", "april", "august",
            "king county", "calder county", "sandoval county", "pier north", "gate four", "pine street",
            "lake corrie", "red mesa", "sheriff ray", "detective lena", "defense attorney", "harbor crest",
        }
        names = [m.group(0) for m in re.finditer(r"\b[A-Z][a-z]{2,15}\s+[A-Z][a-z]{2,18}\b", text)
                 if m.group(0).lower() not in skip]
        if not names:
            return None
        subject = names[0]

    age = (age_m.group(1) or age_m.group(2)) if age_m else ""
    role_str = role_m.group(0).upper() if role_m else ""

    def _row_label_for(clause: str, fallback_idx: int) -> str:
        low = clause.lower()
        if any(k in low for k in ("sedan", "truck", "pickup", "suv", "vehicle", "van", "car")):
            return "VEHICLE"
        if any(k in low for k in ("keycard", "access", "gate", "badge", "clearance")):
            return "ACCESS"
        if any(k in low for k in ("alibi", "accounted", "unverified", "claimed")):
            return "ALIBI"
        if any(k in low for k in ("resided", "lived", "drive", "street", "road", "apartment")):
            return "RESIDENCE"
        if any(k in low for k in ("worked", "partner", "contractor", "supervisor", "manager", "employed", "years")):
            return "BACKGROUND"
        return ("PROFILE", "RECORD", "DETAIL", "STATUS")[min(fallback_idx, 3)]

    sents = [s.text.strip() for s in story.sentences[a:b] if s.text.strip()]
    rows = []
    for idx, st in enumerate(sents[:4]):
        clean = re.sub(r"\s+", " ", st).strip(" .")
        if clean:
            rows.append({
                "label": _row_label_for(clean, idx),
                "value": clean[:68].upper(),
                "phrase": " ".join(clean.split()[:5]),
            })
    if len(rows) < 2:
        return None
    badge_str = "UNVERIFIED ALIBI" if re.search(r"\bunverified\s+alibi\b", text, re.I) else ""
    score = 0.78 + (0.06 if age else 0.0) + (0.05 if len(rows) >= 3 else 0.0)
    sub_parts = [x for x in (role_str, f"AGE {age}" if age else "") if x]
    payload = {
        "subject": subject,
        "subtitle": "  ·  ".join(sub_parts),
        "file_code": "",
        "badge": badge_str,
        "badge_phrase": "alibi" if badge_str else "",
        "rows": rows,
    }
    return min(0.92, score), payload, ["Named subject dossier with documented attributes"]


def _detect_transcript(story, a: int, b: int):
    text = story.window_text(a, b)
    if not _DISPATCH_RE.search(text):
        return None
    qm = _QUOTE_RE.search(text)
    if not qm:
        return None
    quote = qm.group(1).strip()
    if len(quote.split()) < 4:
        return None
    clk = _TIME_CLOCK_RE.search(text)
    ts = clk.group(1).upper() if clk else ""
    disp_m = _DISPATCH_RE.search(text)
    hdr = disp_m.group(0).upper() if disp_m else "911 DISPATCH"
    speaker_m = re.search(r"\b(?:local\s+\w+|harbor\s+\w+|night\s+\w+|ranch\s+\w+|caller|operator|dispatcher|watchman|witness|officer|ranger)\b[^,.:\"]{0,20}", text, re.I)
    speaker = speaker_m.group(0).upper() if speaker_m else ""
    payload = {
        "header": hdr,
        "timestamp": ts,
        "speaker": speaker,
        "quote": quote,
        "phrase": " ".join(quote.split()[:4]),
    }
    return 0.88, payload, ["Verbatim recorded dispatch/audio callout"]


def _detect_messages(story, a: int, b: int):
    text = story.window_text(a, b)
    if not _SMS_RE.search(text):
        return None
    quotes = [m.group(1).strip() for m in _QUOTE_RE.finditer(text)]
    sents = [s.text.strip() for s in story.sentences[a:b] if s.text.strip()]
    clocks = [m.group(1).upper() for m in _TIME_CLOCK_RE.finditer(text)]
    msgs = []
    if len(quotes) >= 2:
        for idx, q in enumerate(quotes[:3]):
            msgs.append({
                "side": "in" if idx % 2 == 0 else "out",
                "sender": "INCOMING" if idx % 2 == 0 else "REPLY",
                "time": clocks[idx] if idx < len(clocks) else "",
                "body": q[:115],
                "phrase": " ".join(q.split()[:4]),
            })
    elif len(sents) >= 2 and quotes:
        msgs.append({
            "side": "in",
            "sender": "RECOVERED TEXT",
            "time": clocks[0] if clocks else "",
            "body": quotes[0][:115],
            "phrase": " ".join(quotes[0].split()[:4]),
        })
        msgs.append({
            "side": "out",
            "sender": "REPLY",
            "time": clocks[1] if len(clocks) > 1 else "",
            "body": sents[-1][:115],
            "phrase": " ".join(sents[-1].split()[:4]),
        })
    if len(msgs) < 2:
        return None
    cutoff = ""
    if re.search(r"\b(?:powered\s+off|lost\s+signal|went\s+dark|never\s+replied|unanswered|no\s+further)\b", text, re.I):
        cutoff = sents[-1][:84].upper()
    tool_lbl = "CELLEBRITE EXTRACTION" if "cellebrite" in text.lower() else "PHONE EXTRACTION"
    payload = {
        "exhibit": "",
        "title_top": "CELLEBRITE" if "cellebrite" in text.lower() else "PHONE",
        "title_bottom": "EXTRACTION",
        "device": "",
        "tool": tool_lbl,
        "messages": msgs,
        "alert": cutoff,
    }
    return 0.87, payload, ["Forensic phone / SMS message exchange"]


def _detect_location(story, a: int, b: int):
    text = story.window_text(a, b)
    dm = _DIST_RE.search(text)
    if not dm:
        return None
    tm = _DRIVE_TIME_RE.search(text)
    if not tm:
        return None
    miles = float(dm.group(1))
    mins = int(tm.group(1))
    if miles < 1.5 or mins < 3:
        return None
    clocks = [m.group(1).upper() for m in _TIME_CLOCK_RE.finditer(text)]
    places = [m.group(0) for m in re.finditer(r"\b(?:Pier\s+\d+|Gate\s+\d+|Milepost\s+\d+|Route\s+\d+|SR-\d+|I-\d+|Bellevue|Westbrook|[A-Z][a-z]+\s+(?:Terminal|Station|Bridge|Overlook|Gantry|Harbor|Highway|Tavern|Ramp|Lake|Park|Motel|Mesa))\b", text)]
    dedup_places = []
    for pl in places:
        if pl.upper() not in {x.upper() for x in dedup_places}:
            dedup_places.append(pl)
    if not dedup_places:
        return None
    p0 = dedup_places[0].upper()
    p1 = dedup_places[1].upper() if len(dedup_places) >= 3 else f"{miles:g}-MILE ROUTE"
    p2 = dedup_places[-1].upper() if len(dedup_places) >= 2 else "DESTINATION"
    stops = [
        {"title": p0, "sub": clocks[0] if len(clocks) > 0 else "", "phrase": p0.split()[0]},
        {"title": p1, "sub": f"{mins}-MINUTE DRIVE", "phrase": str(dm.group(1))},
        {"title": p2, "sub": clocks[1] if len(clocks) > 1 else f"{miles:g} MI", "phrase": p2.split()[0]},
    ]
    sents = [s.text.strip() for s in story.sentences[a:b] if s.text.strip()]
    note = sents[-1][:92].upper() if (sents and re.search(r"\b(?:minutes?|impossible|later|window|camera|swipe|gantry|reader)\b", sents[-1], re.I)) else ""
    payload = {
        "corridor": f"{p0} TO {p2}",
        "miles": miles,
        "minutes": mins,
        "stops": stops[:3],
        "discrepancy": note,
    }
    return 0.85, payload, ["Spatial distance and travel-window reconstruction"]


def _detect_financial(story, a: int, b: int):
    text = story.window_text(a, b)
    monies = [m.group(0).strip() for m in _MONEY_RE.finditer(text)]
    fin_hits = _FIN_TERM_RE.findall(text)
    # Require >= 2 monetary figures OR (1 large figure >= $1,000 AND >= 2 financial terms)
    if len(monies) < 2 and not (len(monies) == 1 and len(fin_hits) >= 2):
        return None
    if not fin_hits:
        return None

    def _fin_node_title(ctx_s: str, amt_s: str) -> str:
        low = ctx_s.lower()
        for kw, lbl in (
            ("life insurance", "LIFE INSURANCE POLICY"),
            ("insurance policy", "INSURANCE POLICY"),
            ("indemnity", "INDEMNITY POLICY"),
            ("wire transfer", "WIRE TRANSFER"),
            ("offshore", "OFFSHORE TRANSFER"),
            ("escrow", "ESCROW DISBURSEMENT"),
            ("cash withdrawal", "CASH WITHDRAWAL"),
            ("withdrawal", "BANK WITHDRAWAL"),
            ("body-shop", "BODY-SHOP PAYMENT"),
            ("operating account", "OPERATING ACCOUNT"),
            ("beneficiary", "BENEFICIARY CHANGE"),
            ("retainer", "ACCOUNT TRANSFER"),
        ):
            if kw in low:
                return lbl
        cleaned = re.sub(re.escape(amt_s), "", ctx_s, flags=re.I)
        cleaned = re.sub(r"^\s*(?:on|in|by|and|a|the)\s+", "", cleaned.strip(), flags=re.I)
        return re.sub(r"\s+", " ", cleaned)[:34].upper() or "SUBPOENAED TRANSACTION"

    date_pat = re.compile(r"\b((?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2})\b", re.I)
    dates_found = [m.group(1).upper() for m in date_pat.finditer(text)]
    sents = [s.text.strip() for s in story.sentences[a:b] if s.text.strip()]
    nodes = []
    total_num = 0
    for idx, raw_m in enumerate(monies[:3]):
        digits = re.sub(r"[^\d.]", "", raw_m)
        val_f = float(digits) if digits else 0.0
        if "million" in raw_m.lower():
            val_f *= 1_000_000
        elif "thousand" in raw_m.lower() or raw_m.lower().endswith("k"):
            val_f *= 1_000
        if val_f < 250 and len(monies) < 2:
            continue
        total_num += int(round(val_f))
        # Find clause nearest to `raw_m`
        pos = text.find(raw_m)
        near_clause = text[max(0, pos - 48):min(len(text), pos + len(raw_m) + 56)]
        nodes.append({
            "date": dates_found[idx] if idx < len(dates_found) else "",
            "title": _fin_node_title(near_clause, raw_m),
            "sub": "",
            "amount": f"${int(round(val_f)):,}" if val_f > 0 else raw_m.upper(),
            "phrase": raw_m,
        })
    if len(nodes) < 2:
        return None
    exh_str = "SUBPOENAED BANK RECORDS" if "subpoena" in text.lower() else ""
    hl_str = "FORENSIC ACCOUNTING" if "accounting" in text.lower() else "FINANCIAL TRAIL"
    payload = {
        "exhibit": exh_str,
        "headline": hl_str,
        "total_value": total_num if total_num > 0 else 100000,
        "total_label": "DOCUMENTED TOTAL",
        "nodes": nodes[:3],
        "finding": sents[-1][:92].upper() if sents else "",
    }
    return 0.86, payload, ["Documented financial / policy money trail"]


# ==============================================================================
# GRAPHIC RENDERERS (Pure functions of `t`, using `storyroom_kit.cinegfx` kit)
# ==============================================================================

def register_truecrime_extensions(kit):
    """Idempotently register the 5 extension categories into `REGISTRY['truecrime_ext']`."""
    C = kit.cg_core
    if EXT_COLLECTION_KEY in C.REGISTRY:
        return C.REGISTRY[EXT_COLLECTION_KEY]

    from storyroom_kit.cinegfx import anim as AN
    from storyroom_kit.cinegfx import draw as D
    from storyroom_kit.cinegfx.theme import Theme, hexrgb

    def _c(th, role: str, a: int = 255):
        return hexrgb(getattr(th, role), a)

    def _sc(payload: dict, ext_role: str, th, fallback_role: str, a: int = 255):
        st_cols = ((payload.get("_styling") or {}).get("colors") or {}) if isinstance(payload, dict) else {}
        hx = st_cols.get(ext_role)
        if isinstance(hx, str) and len(hx) == 7 and hx.startswith("#"):
            return hexrgb(hx, a)
        return hexrgb(getattr(th, fallback_role), a)

    # ------------------------------------------------------------------ 07: Dossier
    class DossierGraphic(C.Graphic):
        def build(self):
            rows = self.p.get("rows") or []
            self.cue(0.10, "rwhoosh-1", -2.0, "dossier plate entrance")
            self.cue(0.32, "doc-1", -2.5, "subject portrait lock")
            self.row_times = []
            last_idx = 0
            for idx, r in enumerate(rows[:4]):
                fb = 0.85 + idx * max(0.45, min(0.75, (self.duration - 2.0) / max(1, len(rows))))
                phr = str(r.get("phrase") or "").strip()
                hit = self.tl.phrase(phr, last_idx) if phr else None
                if hit:
                    rt = hit[0]
                    last_idx = hit[3]
                else:
                    rt = self.at(phr, default=fb)
                if self.row_times:
                    rt = max(rt, self.row_times[-1] + 0.35)
                rt = min(max(0.55, rt), max(0.85, self.out - 0.85))
                self.row_times.append(rt)
                self.cue(rt, "tick-1" if idx % 2 == 0 else "tick-2", -3.0, f"dossier row {idx + 1}")
            def_stamp = (self.row_times[-1] + 0.55) if self.row_times else 1.8
            raw_stamp = (self.at(self.p.get("badge_phrase") or "", default=def_stamp)
                         if self.p.get("badge_phrase") else def_stamp)
            if self.row_times:
                raw_stamp = max(raw_stamp, self.row_times[-1] + 0.35)
            self.stamp_t = min(max(raw_stamp, 1.2), max(1.3, self.out - 0.55))
            if str(self.p.get("badge") or "").strip():
                self.cue(self.stamp_t, "impact-tr-1", -1.5, "dossier status stamp")

        def draw(self, canvas: Image.Image, t: float):
            th = self.th
            mirror = bool(th.traits.get("mirror"))
            out_a = 1.0 - AN.out_cubic(AN.prog(t, self.out, AN.EXIT))
            p_in = AN.ease(t, 0.06, 0.32)
            cy_off = int(round((1.0 - p_in) * 24))

            hide_media = bool(self.p.get("_hide_media_box"))
            plate = D.rounded(1560, 780, 14, _c(th, "bg2", 242), _sc(self.p, "border", th, "accent", 125), 2)
            D.blit(canvas, plate, 180, 150 + cy_off, alpha=p_in * out_a)
            D.rect(canvas, 180, 150 + cy_off, 180 + int(1560 * p_in), 155 + cy_off, _c(th, "accent", 255), alpha=out_a)

            f_lbl = getattr(th, "label", "mono")
            f_disp = getattr(th, "display", "oswald")
            f_body = getattr(th, "body", "inter-bold")

            file_code = str(self.p.get("file_code") or "").strip().upper()
            if file_code:
                D.text(canvas, file_code, f_lbl, 18,
                       _c(th, "accent", 255), 236, 186 + cy_off, alpha=p_in * out_a, tracking=0.07)

            top_shift = 0 if file_code else -24
            pw, ph = 450, (575 if file_code else 605)
            px = (1740 - 56 - pw) if mirror else 236
            rx = 236 if (hide_media or mirror) else 752
            row_w = 1448 if hide_media else 920
            py = 238 + top_shift + cy_off

            # Subject portrait (only suppressed if producer explicitly unchecked Show picture/video)
            ph_in = 0.0 if hide_media else AN.ease(t, 0.22, 0.34)
            if ph_in > 0.01:
                frame_bg = D.rounded(pw + 16, ph + 16, 10, _c(th, "bg", 255), _c(th, "muted", 70), 1)
                D.blit(canvas, frame_bg, px - 8, py - 8, alpha=ph_in * out_a)
                subj = str(self.p.get("subject") or "").strip()
                pkey, _ = self.assets.find(person=subj) if subj else (None, None)
                credit = ""
                if pkey and Path(self.assets.path(pkey)).is_file():
                    p_img = D.photo(self.assets.path(pkey), pw, ph, focus=(0.5, 0.38),
                                    zoom=AN.drift(t, self.duration, 0.045), sat=0.82, contrast=1.06)
                    D.blit(canvas, p_img, px, py, alpha=ph_in * out_a)
                    credit = str(self.assets.credit(pkey) or "").strip()
                else:
                    inner = D.rounded(pw, ph, 6, _c(th, "bg2", 255), _c(th, "accent", 55), 1)
                    D.blit(canvas, inner, px, py, alpha=ph_in * out_a)
                    initials = "".join(w[0] for w in subj.split()[:2]).upper() or "—"
                    ring = D.disc(168, _c(th, "bg", 255), _c(th, "accent", 140), 3)
                    D.blit(canvas, ring, px + pw // 2 - 84, py + ph // 2 - 84, alpha=ph_in * out_a)
                    D.text(canvas, initials, f_disp, 68, _c(th, "accent", 230),
                           px + pw // 2, py + ph // 2 - 46, alpha=ph_in * out_a, anchor="c")
                if credit:
                    D.rect(canvas, px, py + ph - 44, px + pw, py + ph, _c(th, "bg", 220), alpha=ph_in * out_a)
                    D.text(canvas, credit[:38], "mono", 14, _c(th, "muted", 240), px + 16, py + ph - 30, alpha=ph_in * out_a, tracking=0.05)

            nm_in = AN.ease(t, 0.38, 0.30)
            subj_up = str(self.p.get("subject") or "").strip().upper()
            if subj_up:
                n_size = D.fit_size(subj_up, f_disp, row_w - 380, 68, minimum=36)
                D.text(canvas, subj_up, f_disp, n_size, _c(th, "ink", 255), rx, 228 + top_shift + cy_off, alpha=nm_in * out_a, tracking=0.02)
            sub_up = str(self.p.get("subtitle") or "").strip().upper()
            if sub_up:
                ss = D.fit_size(sub_up[:68], f_body, row_w - 20, 21, minimum=15)
                D.text(canvas, sub_up[:68], f_body, ss,
                       _c(th, "muted", 255), rx, 320 + top_shift + cy_off, alpha=nm_in * out_a, tracking=0.05)
            D.rect(canvas, rx, 366 + top_shift + cy_off, rx + int(row_w * nm_in), 368 + top_shift + cy_off, _c(th, "muted", 60), alpha=out_a)

            ry = 396 + top_shift + cy_off
            for idx, r in enumerate((self.p.get("rows") or [])[:4]):
                t0 = self.row_times[idx] if idx < len(self.row_times) else (0.9 + idx * 0.5)
                ra = AN.ease(t, t0, 0.28)
                if ra > 0.01:
                    ox = int((1.0 - ra) * 24)
                    rc = D.rounded(row_w, 86, 8, _c(th, "bg", 215), _c(th, "muted", 42), 1)
                    D.blit(canvas, rc, rx + ox, ry, alpha=ra * out_a)
                    D.rect(canvas, rx + ox, ry + 14, rx + ox + 4, ry + 72, _c(th, "accent", 255), alpha=ra * out_a)
                    lbl_str = str(r.get("label") or "").strip().upper()[:36]
                    if lbl_str:
                        D.text(canvas, lbl_str, "mono", 15,
                               _c(th, "accent", 240), rx + ox + 22, ry + 14, alpha=ra * out_a, tracking=0.06)
                    val_str = str(r.get("value") or "")[:68]
                    vs = D.fit_size(val_str, f_body, row_w - 50, 23, minimum=16)
                    D.text(canvas, val_str, f_body, vs, _c(th, "ink", 255), rx + ox + 22, (ry + 43) if lbl_str else (ry + 28), alpha=ra * out_a)
                ry += 100

            badge_txt = str(self.p.get("badge") or "").strip().upper()
            if badge_txt and t >= self.stamp_t:
                sp = AN.prog(t, self.stamp_t, 0.22)
                sa = min(1.0, sp * 2.2) * out_a
                badge = D.rounded(360, 52, 8, _c(th, "accent2", 240), _c(th, "ink", 140), 2)
                bx = rx + row_w - 360
                D.blit(canvas, badge, bx, 236 + top_shift + cy_off, alpha=sa)
                bs = D.fit_size(badge_txt, f_disp, 330, 23, minimum=15)
                D.text(canvas, badge_txt, f_disp, bs, (255, 250, 246, 255), bx + 180, 248 + top_shift + cy_off, alpha=sa, anchor="c", tracking=0.04)

    # ------------------------------------------------------------------ 08: Audio Transcript
    class AudioTranscriptGraphic(C.Graphic):
        def build(self):
            q = str(self.p.get("quote") or "").strip()
            raw_tokens = [w for w in q.split() if w]
            self.cue(0.08, "scan-1", -2.5, "dispatch header lock")
            # Locate the start of the spoken quote monotonically so any narrator lead-in finishes first
            q_hit = None
            for k_len in (4, 3, 2, 1):
                if len(raw_tokens) >= k_len:
                    cand = " ".join(re.sub(r"[^\w']", "", t) for t in raw_tokens[:k_len]).strip()
                    if cand:
                        q_hit = self.tl.phrase(cand, 0)
                        if q_hit:
                            break
            w_cursor = q_hit[2] if q_hit else 0
            span_start = max(0.45, q_hit[0]) if q_hit else 0.75
            span_end = max(span_start + 1.0, self.out - 0.45)
            self.quote_start_t = max(0.35, span_start - 0.12)
            self.cue(self.quote_start_t, "click-mech-1", -2.0, "recording engage")
            self.cue(min(span_end, self.quote_start_t + 0.14), "pulse-low-2", -4.0, "waveform bed")
            self.word_entries = []
            last_hit_end = span_start + 0.5
            for idx, tok in enumerate(raw_tokens[:22]):
                fb = span_start + (span_end - span_start) * (idx / max(1, len(raw_tokens)))
                clean_tok = re.sub(r"[^\w']", "", tok)
                hit = self.tl.phrase(clean_tok, w_cursor) if clean_tok else None
                if hit and (not self.word_entries or hit[0] <= self.word_entries[-1][1] + 2.2):
                    wt = hit[0]
                    last_hit_end = max(last_hit_end, hit[1])
                    w_cursor = hit[3]
                else:
                    wt = (self.word_entries[-1][1] + 0.18) if self.word_entries else fb
                    last_hit_end = max(last_hit_end, wt + 0.20)
                if self.word_entries:
                    wt = max(wt, self.word_entries[-1][1] + 0.08)
                wt = min(max(0.45, wt), span_end)
                clean_up = tok.upper()
                is_key = len(re.sub(r"[^\w]", "", clean_up)) >= 5 or idx >= len(raw_tokens) - 2
                self.word_entries.append((clean_up, wt, is_key))
            if len(self.word_entries) >= 4:
                self.cue(self.word_entries[len(self.word_entries) // 2][1], "tick-1", -3.5, "key phrase emphasis")
            self.stop_t = min(self.out - 0.20, max((self.word_entries[-1][1] + 0.22) if self.word_entries else 2.5, last_hit_end + 0.08))
            self.cue(max(self.quote_start_t + 0.4, self.stop_t), "click-mech-2", -2.0, "recording end")

        def draw(self, canvas: Image.Image, t: float):
            th = self.th
            out_a = 1.0 - AN.out_cubic(AN.prog(t, self.out, AN.EXIT))
            cin = AN.ease(t, 0.06, 0.30)
            f_disp = getattr(th, "display", "oswald")
            f_body = getattr(th, "body", "inter-bold")

            open_mode = bool(self.p.get("_immersive_open"))
            card = D.rounded(1480, 650, 16, _c(th, "bg2", 56 if open_mode else 236), _c(th, "accent", 95 if open_mode else 105), 1 if open_mode else 2)
            D.blit(canvas, card, 220, 215 + int((1 - cin) * 22), alpha=cin * out_a)

            speaking = self.quote_start_t <= t <= self.stop_t
            pulse_a = (0.45 + 0.55 * AN.pulse(t, 0.2, period=1.05)) if speaking else 0.32
            D.blit(canvas, D.disc(18, _c(th, "accent", 255)), 282, 272, alpha=cin * pulse_a * out_a)
            hdr_str = str(self.p.get("header") or "").strip().upper()[:54]
            if hdr_str:
                D.text(canvas, hdr_str, "mono", 18,
                       _c(th, "accent", 255), 314, 268, alpha=cin * out_a, tracking=0.07)
            ts_str = str(self.p.get("timestamp") or "").strip().upper()[:32]
            if ts_str:
                D.text(canvas, ts_str, "mono", 18,
                       _c(th, "muted", 240), 1638, 268, alpha=cin * out_a, anchor="r", tracking=0.05)

            spk_str = str(self.p.get("speaker") or "").strip().upper()[:58]
            if spk_str:
                D.text(canvas, spk_str, f_disp, 34,
                       _c(th, "ink", 255), 282, 316, alpha=cin * out_a, tracking=0.02)

            wf_y = 432
            play_prog = AN.clamp((t - self.quote_start_t) / max(0.5, self.stop_t - self.quote_start_t))
            for bi in range(52):
                bx = 282 + bi * 26
                env = 0.45 * abs(math.sin(bi * 0.43 + t * 9.5)) + 0.35 * abs(math.cos(bi * 0.91 - t * 13.2)) + 0.20 * abs(math.sin(bi * 0.21 + t * 5.1))
                cw = 1.0 - 0.55 * abs((bi - 25.5) / 26.0)
                amp = (env * cw) if speaking else (0.08 + 0.03 * math.sin(bi * 0.5 + t * 2.0))
                bh = max(8, int(round(90 * amp)))
                bcol = _c(th, "accent", 245) if (bi / 52.0) <= play_prog else _c(th, "muted", 105)
                D.blit(canvas, D.rounded(14, bh, 4, bcol), bx, wf_y - bh // 2, alpha=cin * out_a)

            D.rect(canvas, 282, 508, 1638, 510, _c(th, "muted", 55), alpha=cin * out_a)

            # Wrap word_entries into up to 3 balanced centered lines
            fsize = 42 if len(self.word_entries) <= 14 else 34
            lines: list[list[tuple[str, float, bool]]] = []
            cur: list[tuple[str, float, bool]] = []
            cur_w = 0
            for entry in self.word_entries:
                ww, _ = D.measure(entry[0], f_body, fsize)
                if cur and cur_w + ww + 16 > 1320:
                    lines.append(cur)
                    cur, cur_w = [entry], ww
                else:
                    cur.append(entry)
                    cur_w += ww + (16 if len(cur) > 1 else 0)
            if cur:
                lines.append(cur)

            ly = 542
            for ln in lines[:3]:
                tot_w = sum(D.measure(w, f_body, fsize)[0] for w, _, _ in ln) + 16 * max(0, len(ln) - 1)
                wx = (D.W - tot_w) // 2
                for w_txt, wt, is_key in ln:
                    ww, _ = D.measure(w_txt, f_body, fsize)
                    ap = AN.ease(t, wt, 0.18)
                    if ap > 0.01 and is_key:
                        hl = D.rounded(ww + 14, fsize + 14, 6, _c(th, "accent", int(58 * ap)), _c(th, "accent", int(165 * ap)), 1)
                        D.blit(canvas, hl, wx - 7, ly - 3, alpha=out_a)
                        ct = _c(th, "accent2", 255)
                    elif ap > 0.01:
                        ct = _c(th, "ink", 255)
                    else:
                        ct = _c(th, "muted", 130)
                    D.text(canvas, w_txt, f_body, fsize, ct, wx, ly, alpha=cin * out_a)
                    wx += ww + 16
                ly += fsize + 26

    # ------------------------------------------------------------------ 09: Message Thread
    class MessageThreadGraphic(C.Graphic):
        def build(self):
            msgs = (self.p.get("messages") or [])[:3]
            self.cue(0.08, "rwhoosh-2", -2.5, "extraction frame open")
            self.t_tool = self.at(str(self.p.get("tool_phrase") or ""), default=0.32) if self.p.get("tool_phrase") else 0.32
            self.t_device = self.at(str(self.p.get("device_phrase") or ""), default=0.68) if self.p.get("device_phrase") else 0.68
            self.msg_times = []
            last_idx = 0
            last_msg_end = 1.6
            for idx, m in enumerate(msgs):
                fb = 0.75 + idx * max(0.65, min(1.15, (self.duration - 2.1) / max(1, len(msgs))))
                phr = str(m.get("phrase") or "").strip()
                hit = self.tl.phrase(phr, last_idx) if phr else None
                if hit:
                    mt = hit[0]
                    last_idx = hit[3]
                else:
                    mt = self.at(phr, default=fb)
                body_words = [re.sub(r"[^\w']", "", w) for w in str(m.get("body") or "").split() if re.sub(r"[^\w']", "", w)]
                if len(body_words) >= 2:
                    tail_hit = self.tl.phrase(" ".join(body_words[-2:]), last_idx)
                    if tail_hit:
                        last_msg_end = max(last_msg_end, tail_hit[1])
                        last_idx = max(last_idx, tail_hit[3])
                if self.msg_times:
                    mt = max(mt, self.msg_times[-1] + 0.50)
                mt = min(max(0.55, mt), max(0.85, self.out - 1.10))
                self.msg_times.append(mt)
                last_msg_end = max(last_msg_end, mt + 0.65)
                self.cue(mt, "notify-1" if m.get("side") != "out" else "click-muted-1", -2.2, f"message {idx + 1}")
            raw_alert = (self.at(self.p.get("alert_phrase") or "", default=last_msg_end + 0.20)
                         if self.p.get("alert_phrase") else (last_msg_end + 0.20))
            if self.msg_times:
                raw_alert = max(raw_alert, self.msg_times[-1] + 0.65)
            self.alert_t = min(max(raw_alert, 1.6), max(1.7, self.out - 0.55))
            if str(self.p.get("alert") or "").strip():
                self.cue(self.alert_t, "bass-hit-1", -2.0, "signal loss alert")

        def draw(self, canvas: Image.Image, t: float):
            th = self.th
            mirror = bool(th.traits.get("mirror"))
            out_a = 1.0 - AN.out_cubic(AN.prog(t, self.out, AN.EXIT))
            pin = AN.ease(t, 0.06, 0.30)
            f_disp = getattr(th, "display", "oswald")
            f_body = getattr(th, "body", "inter-bold")

            lx = 1250 if mirror else 150
            rx = 150 if mirror else 730

            open_mode = bool(self.p.get("_immersive_open"))
            lp = D.rounded(520, 790, 14, _c(th, "bg2", 56 if open_mode else 242), _c(th, "accent", 75), 1 if open_mode else 2)
            D.blit(canvas, lp, lx, 145, alpha=pin * out_a)
            exh_up = str(self.p.get("exhibit") or "").strip().upper()
            ty_top = 232 if exh_up else 204
            if exh_up:
                exh_sz = D.fit_size(exh_up, "mono", 436, 17, minimum=12)
                D.text(canvas, exh_up, "mono", exh_sz,
                       _c(th, "accent", 255), lx + 42, 190, alpha=pin * out_a, tracking=0.06)
            t1_str = str(self.p.get("title_top") or "PHONE").strip().upper()
            t2_str = str(self.p.get("title_bottom") or "EXTRACTION").strip().upper()
            t1_sz = D.fit_size(t1_str, f_disp, 436, 52, minimum=32)
            t2_sz = D.fit_size(t2_str, f_disp, 436, 52, minimum=32)
            D.text(canvas, t1_str, f_disp, t1_sz, _c(th, "ink", 255), lx + 42, ty_top, alpha=pin * out_a)
            D.text(canvas, t2_str, f_disp, t2_sz, _c(th, "accent", 255), lx + 42, ty_top + 66, alpha=pin * out_a)
            D.rect(canvas, lx + 42, ty_top + 150, lx + 478, ty_top + 152, _c(th, "accent", 65), alpha=pin * out_a)

            meta_rows = []
            dev_str = str(self.p.get("device") or "").strip()
            tool_str = str(self.p.get("tool") or "").strip()
            if tool_str:
                meta_rows.append(("FORENSIC METHOD", tool_str, self.t_tool))
            if dev_str:
                meta_rows.append(("DEVICE", dev_str, self.t_device))
            my = ty_top + 186
            for mk, mv, mt_row in meta_rows:
                m_in = AN.ease(t, min(mt_row, 0.85), 0.30)
                if m_in > 0.01:
                    D.text(canvas, mk, "mono", 15, _c(th, "muted", 230), lx + 42, my, alpha=m_in * out_a, tracking=0.06)
                    mv_lines = D.wrap(mv.upper(), f_body, 20, 436)[:2]
                    for li, mln in enumerate(mv_lines):
                        D.text(canvas, mln, f_body, 20, _c(th, "ink", 255), lx + 42, my + 26 + li * 26, alpha=m_in * out_a)
                my += 98 + (24 if len(D.wrap(mv.upper(), f_body, 20, 436)[:2]) > 1 else 0)

            rp = D.rounded(1040, 790, 16, _c(th, "bg2", 58 if open_mode else 244), _c(th, "muted", 55), 1 if open_mode else 2)
            D.blit(canvas, rp, rx, 145, alpha=pin * out_a)
            D.rect(canvas, rx, 224, rx + 1040, 226, _c(th, "muted", 42), alpha=pin * out_a)
            th_hdr = str(self.p.get("thread_header") or "RECOVERED TEXT MESSAGES").strip().upper()
            pulse_dot = 0.45 + 0.55 * AN.pulse(t, 0.15, period=1.2)
            D.blit(canvas, D.disc(12, _c(th, "accent", 255)), rx + 42, 182, alpha=pin * pulse_dot * out_a)
            D.text(canvas, th_hdr, "mono", 18, _c(th, "muted", 245), rx + 66, 178, alpha=pin * out_a, tracking=0.05)

            # While narration introduces the phone extraction before the first timestamped message lands,
            # show a clean subtle timeline rail inside the thread panel that yields smoothly to the messages
            first_msg_t = self.msg_times[0] if self.msg_times else 1.2
            if first_msg_t > 1.2 and t < first_msg_t + 0.25:
                pre_fade = (1.0 - AN.ease(t, first_msg_t - 0.10, 0.28)) * AN.ease(t, 0.28, 0.35)
                if pre_fade > 0.01:
                    scan_p = AN.in_out_cubic(AN.prog(t, 0.25, max(0.8, first_msg_t - 0.45)))
                    bar_x = rx + 66
                    bar_w = 908
                    D.rounded_into if hasattr(D, "rounded_into") else None
                    D.blit(canvas, D.rounded(bar_w, 6, 3, _c(th, "bg", 220)), bar_x, 512, alpha=pre_fade * out_a)
                    fill_w = max(12, int(round(bar_w * scan_p)))
                    D.blit(canvas, D.rounded(fill_w, 6, 3, _c(th, "accent", 235)), bar_x, 512, alpha=pre_fade * out_a)
                    lead_lbl = str(self.p.get("lead_status") or "RECOVERING DELETED TEXT MESSAGES").strip().upper()
                    if lead_lbl:
                        D.text(canvas, lead_lbl, "mono", 17, _c(th, "accent", 235),
                               rx + 520, 474, alpha=pre_fade * out_a, anchor="c", tracking=0.07)

            by = 256
            for idx, m in enumerate((self.p.get("messages") or [])[:3]):
                t0 = self.msg_times[idx] if idx < len(self.msg_times) else (0.8 + idx * 0.8)
                ma = AN.ease(t, t0, 0.28)
                if ma > 0.01:
                    oy = int((1.0 - ma) * 20)
                    bw = 760
                    is_in = m.get("side") != "out"
                    bx = (rx + 48) if is_in else (rx + 1040 - 48 - bw)
                    fill = _c(th, "bg", 242)
                    bdr = _c(th, "muted", 95) if is_in else _c(th, "accent", 145)
                    D.blit(canvas, D.rounded(bw, 148, 14, fill, bdr, 2), bx, by + oy, alpha=ma * out_a)
                    s_parts = [x for x in (str(m.get("sender") or "").strip().upper(), str(m.get("time") or "").strip().upper()) if x]
                    hdr = "  ·  ".join(s_parts)
                    if hdr:
                        D.text(canvas, hdr[:52], "mono", 15, _c(th, "accent" if not is_in else "muted", 240),
                               bx + 24, by + oy + 16, alpha=ma * out_a, tracking=0.04)
                    wrapped = D.wrap(str(m.get("body") or ""), f_body, 23, bw - 48)
                    ty = by + oy + 50
                    for ln in wrapped[:2]:
                        D.text(canvas, ln, f_body, 23, _c(th, "ink", 255), bx + 24, ty, alpha=ma * out_a)
                        ty += 34
                by += 174

            alert_txt = str(self.p.get("alert") or "").strip().upper()
            if alert_txt:
                fa = AN.ease(t, self.alert_t, 0.28)
                if fa > 0.01:
                    al = D.rounded(944, 86, 10, _c(th, "bg", 248), _c(th, "accent2", 215), 2)
                    D.blit(canvas, al, rx + 48, 792 + int((1 - fa) * 16), alpha=fa * out_a)
                    fs = D.fit_size(alert_txt, f_disp, 890, 27, minimum=18)
                    D.text(canvas, alert_txt, f_disp, fs, _c(th, "accent2", 255),
                           rx + 520, 818 + int((1 - fa) * 16), alpha=fa * out_a, anchor="c", tracking=0.03)

    # ------------------------------------------------------------------ 10: Location & Distance
    class LocationDistanceGraphic(C.Graphic):
        def build(self):
            stops = (self.p.get("stops") or [])[:3]
            self.cue(0.08, "whoosh-mid-1", -2.5, "corridor map open")
            self.stop_times = []
            last_idx = 0
            for idx, st in enumerate(stops):
                fb = 0.55 + idx * max(0.65, min(1.1, (self.duration - 2.2) / max(1, len(stops))))
                phr = str(st.get("phrase") or "").strip()
                hit = self.tl.phrase(phr, last_idx) if phr else None
                if hit:
                    t_s = hit[0]
                    last_idx = hit[3]
                else:
                    t_s = self.at(phr, default=fb)
                if self.stop_times:
                    t_s = max(t_s, self.stop_times[-1] + 0.50)
                t_s = min(max(0.45, t_s), max(0.9, self.out - 1.0))
                self.stop_times.append(t_s)
                self.cue(t_s, "impact-tr-2" if idx == len(stops) - 1 else ("tick-1" if idx == 0 else "tick-2"), -2.4, f"waypoint {idx + 1}")
            self.route_start_t = max(0.35, (self.stop_times[0] - 0.15) if self.stop_times else 0.45)
            def_end_r = self.stop_times[-1] if self.stop_times else 2.5
            self.route_end_t = (self.at(self.p.get("route_end_phrase") or "", default=def_end_r)
                                if self.p.get("route_end_phrase") else def_end_r)
            def_bar = (self.stop_times[-1] + 0.65) if self.stop_times else 2.4
            raw_bar = (self.at(self.p.get("discrepancy_phrase") or "", default=def_bar)
                       if self.p.get("discrepancy_phrase") else def_bar)
            if self.stop_times:
                raw_bar = max(raw_bar, self.stop_times[-1] + 0.35)
            self.bar_t = min(max(raw_bar, 1.5), max(1.6, self.out - 0.55))
            if str(self.p.get("discrepancy") or "").strip():
                self.cue(self.bar_t, "thump-deep-1", -1.8, "transit discrepancy bar")

        def draw(self, canvas: Image.Image, t: float):
            th = self.th
            out_a = 1.0 - AN.out_cubic(AN.prog(t, self.out, AN.EXIT))
            gin = AN.ease(t, 0.06, 0.30)
            f_disp = getattr(th, "display", "oswald")
            f_body = getattr(th, "body", "inter-bold")

            open_mode = bool(self.p.get("_immersive_open"))
            card = D.rounded(1560, 790, 14, _c(th, "bg2", 48 if open_mode else 240), _c(th, "accent", 85), 1 if open_mode else 2)
            D.blit(canvas, card, 180, 145, alpha=gin * out_a)
            for gx in range(260, 1700, 120):
                D.rect(canvas, gx, 235, gx + 1, 760, _c(th, "muted", 28), alpha=gin * out_a)
            for gy in range(260, 760, 100):
                D.rect(canvas, 220, gy, 1700, gy + 1, _c(th, "muted", 28), alpha=gin * out_a)

            corr_str = str(self.p.get("corridor") or "").strip().upper()[:58]
            if corr_str:
                D.text(canvas, corr_str, "mono", 18,
                       _c(th, "accent", 255), 232, 182, alpha=gin * out_a, tracking=0.07)

            t_end_route = self.stop_times[-1] if self.stop_times else 2.5
            rp = AN.in_out_cubic(AN.prog(t, self.route_start_t, max(0.8, t_end_route - self.route_start_t)))
            cnt_p = AN.in_out_cubic(AN.prog(t, self.route_start_t, max(0.8, self.route_end_t - self.route_start_t)))
            miles = float(self.p.get("miles") or 12.0) * cnt_p
            mins = int(round(float(self.p.get("minutes") or 20) * cnt_p))
            D.text(canvas, f"{miles:04.1f} MI  /  {mins:02d} MIN", f_disp, 52,
                   _c(th, "ink", 255), 1688, 172, alpha=gin * out_a, anchor="r")

            route_pts = [(340, 650), (490, 595), (670, 615), (860, 505), (1060, 470), (1240, 415), (1460, 385)]
            D.polyline(canvas, route_pts, _sc(self.p, "line", th, "muted", 110), width=5, alpha=gin * out_a)
            if rp > 0.01:
                head_pt, sub_pts = D.path_point(route_pts, rp)
                D.polyline(canvas, sub_pts, _sc(self.p, "line", th, "accent", 255), width=7, alpha=out_a)
                D.blit(canvas, D.disc(26, _c(th, "accent", 95)), head_pt[0] - 13, head_pt[1] - 13, alpha=out_a)
                D.blit(canvas, D.disc(12, _c(th, "ink", 255)), head_pt[0] - 6, head_pt[1] - 6, alpha=out_a)

            coords = [(340, 650), (860, 505), (1460, 385)]
            stops = (self.p.get("stops") or [])[:3]
            for idx, st in enumerate(stops):
                sx, sy = coords[min(idx, 2)]
                t0 = self.stop_times[idx] if idx < len(self.stop_times) else (0.6 + idx * 0.7)
                sa = AN.ease(t, t0, 0.26)
                if sa > 0.01:
                    rcol = _c(th, "accent2" if idx == len(stops) - 1 else "accent", 255)
                    D.blit(canvas, D.disc(24, _c(th, "bg", 255), rcol, 4), sx - 12, sy - 12, alpha=sa * out_a)
                    ly = (sy - 108) if idx == 0 else (sy + 26)
                    bx = min(max(220, sx - 155), 1370)
                    st_title = str(st.get("title") or "").strip().upper()
                    st_sub = str(st.get("sub") or "").strip()[:30].upper()
                    box_h = 82 if st_sub else 56
                    D.blit(canvas, D.rounded(310, box_h, 8, _c(th, "bg", 242), rcol[:3] + (145,), 1), bx, ly, alpha=sa * out_a)
                    if st_title:
                        ts = D.fit_size(st_title, f_disp, 274, 24, minimum=16)
                        D.text(canvas, st_title, f_disp, ts, _c(th, "ink", 255), bx + 18, ly + (10 if st_sub else 14), alpha=sa * out_a)
                    if st_sub:
                        D.text(canvas, st_sub, "mono", 15, rcol, bx + 18, ly + 47, alpha=sa * out_a, tracking=0.04)

            disc_txt = str(self.p.get("discrepancy") or "").strip().upper()
            if disc_txt:
                ba = AN.ease(t, self.bar_t, 0.28)
                if ba > 0.01:
                    bar = D.rounded(1476, 94, 10, _c(th, "bg", 246), _c(th, "accent2", 195), 2)
                    D.blit(canvas, bar, 222, 800 + int((1 - ba) * 16), alpha=ba * out_a)
                    ds = D.fit_size(disc_txt, f_body, 1410, 24, minimum=16)
                    D.text(canvas, disc_txt, f_body, ds, _c(th, "accent2", 255), 960, 832 + int((1 - ba) * 16), alpha=ba * out_a, anchor="c")

    # ------------------------------------------------------------------ 11: Financial Trail
    class FinancialTrailGraphic(C.Graphic):
        def build(self):
            nodes = (self.p.get("nodes") or [])[:3]
            self.cue(0.08, "paper-2", -2.0, "ledger board open")
            self.node_times = []
            last_idx = 0
            for idx, nd in enumerate(nodes):
                fb = 0.65 + idx * max(0.65, min(1.1, (self.duration - 2.2) / max(1, len(nodes))))
                phr = str(nd.get("phrase") or "").strip()
                hit = self.tl.phrase(phr, last_idx) if phr else None
                if hit:
                    nt = hit[0]
                    last_idx = hit[3]
                else:
                    nt = self.at(phr, default=fb)
                if self.node_times:
                    nt = max(nt, self.node_times[-1] + 0.50)
                nt = min(max(0.50, nt), max(0.95, self.out - 0.95))
                self.node_times.append(nt)
                self.cue(nt, "thump-deep-2" if idx == len(nodes) - 1 else ("doc-1" if idx == 0 else "doc-2"), -2.2, f"ledger node {idx + 1}")
            tot_phr = str(self.p.get("total_phrase") or f"${int(self.p.get('total_value') or 0):,}").strip()
            tot_hit = self.tl.phrase(tot_phr, 0) if tot_phr else None
            self.total_end_t = tot_hit[1] if tot_hit else (self.node_times[-1] if self.node_times else 2.5)
            def_flag = (self.node_times[-1] + 0.85) if self.node_times else 2.3
            raw_flag = (self.at(self.p.get("finding_phrase") or "", default=def_flag)
                        if self.p.get("finding_phrase") else def_flag)
            if self.node_times:
                raw_flag = max(raw_flag, self.node_times[-1] + 0.55)
            self.flag_t = min(max(raw_flag, 1.7), max(1.8, self.out - 0.55))
            if str(self.p.get("finding") or "").strip():
                self.cue(self.flag_t, "impact-tr-1", -1.5, "audit finding banner")

        def draw(self, canvas: Image.Image, t: float):
            th = self.th
            out_a = 1.0 - AN.out_cubic(AN.prog(t, self.out, AN.EXIT))
            fin = AN.ease(t, 0.06, 0.30)
            f_disp = getattr(th, "display", "oswald")

            open_mode = bool(self.p.get("_immersive_open"))
            board = D.rounded(1580, 790, 14, _c(th, "bg2", 54 if open_mode else 242), _sc(self.p, "border", th, "accent", 105 if open_mode else 125), 1 if open_mode else 2)
            D.blit(canvas, board, 170, 145, alpha=fin * out_a)

            exh_up = str(self.p.get("exhibit") or "").strip().upper()[:52]
            if exh_up:
                D.text(canvas, exh_up, "mono", 18,
                       _c(th, "accent", 255), 226, 186, alpha=fin * out_a, tracking=0.07)
            hl = str(self.p.get("headline") or "").strip().upper()
            if hl:
                hs = D.fit_size(hl, f_disp, 960, 54, minimum=32)
                D.text(canvas, hl, f_disp, hs, _c(th, "ink", 255), 226, 224 if exh_up else 204, alpha=fin * out_a, tracking=0.02)

            end_count = self.total_end_t
            amt_p = AN.out_cubic(AN.prog(t, 0.45, max(0.8, end_count - 0.45)))
            amt_val = int(round(float(self.p.get("total_value") or 0) * amt_p))
            tot_lbl = str(self.p.get("total_label") or "").strip().upper()
            D.text(canvas, f"${amt_val:,.0f}", f_disp, 62, _c(th, "accent", 255), 1694, 188 if tot_lbl else 202, alpha=fin * out_a, anchor="r")
            if tot_lbl:
                D.text(canvas, tot_lbl[:32], "mono", 15, _c(th, "muted", 240), 1694, 286, alpha=fin * out_a, anchor="r", tracking=0.07)
            D.rect(canvas, 226, 332, 1694, 334, _c(th, "accent", 55), alpha=fin * out_a)

            nodes = (self.p.get("nodes") or [])[:3]
            card_w = 446 if len(nodes) == 3 else 700
            gap = 65 if len(nodes) == 3 else 68
            xs = [226 + i * (card_w + gap) for i in range(len(nodes))]
            cy, card_h = 378, 340
            for i, nd in enumerate(nodes):
                t0 = self.node_times[i] if i < len(self.node_times) else (0.7 + i * 0.7)
                na = AN.ease(t, t0, 0.28)
                if i > 0:
                    cp = AN.ease(t, t0 - 0.16, 0.22)
                    if cp > 0.01:
                        ax0 = xs[i - 1] + card_w + 8
                        ax1 = ax0 + int((gap - 16) * cp)
                        D.polyline(canvas, [(ax0, cy + card_h // 2), (ax1, cy + card_h // 2)], _c(th, "accent", 235), width=5, alpha=out_a)
                if na > 0.01:
                    oy = int((1.0 - na) * 22)
                    is_last = i == len(nodes) - 1
                    bdr = _c(th, "accent2" if is_last else "accent", 195 if is_last else 115)
                    D.blit(canvas, D.rounded(card_w, card_h, 12, _c(th, "bg", 245), bdr, 2), xs[i], cy + oy, alpha=na * out_a)
                    nd_date = str(nd.get("date") or "").strip().upper()[:26]
                    if nd_date:
                        D.text(canvas, nd_date, "mono", 17,
                               _c(th, "accent", 245), xs[i] + 26, cy + oy + 24, alpha=na * out_a, tracking=0.05)
                    nd_title = str(nd.get("title") or "").strip().upper()
                    wrapped = D.wrap(nd_title, f_disp, 31, card_w - 52) if nd_title else []
                    ty = cy + oy + (66 if nd_date else 48)
                    for ln in wrapped[:2]:
                        D.text(canvas, ln, f_disp, 31, _c(th, "ink", 255), xs[i] + 26, ty, alpha=na * out_a)
                        ty += 39
                    nd_sub = str(nd.get("sub") or "").strip()[:34].upper()
                    if nd_sub:
                        D.text(canvas, nd_sub, "mono", 15, _c(th, "muted", 235),
                               xs[i] + 26, cy + oy + 168, alpha=na * out_a, tracking=0.04)
                    D.rect(canvas, xs[i] + 26, cy + oy + 212, xs[i] + card_w - 26, cy + oy + 214, _c(th, "muted", 45), alpha=na * out_a)
                    asize = D.fit_size(str(nd.get("amount") or "$0"), f_disp, card_w - 52, 54, minimum=28)
                    D.text(canvas, str(nd.get("amount") or "$0"), f_disp, asize,
                           _c(th, "accent2" if is_last else "ink", 255), xs[i] + 26, cy + oy + 236, alpha=na * out_a)

            finding = str(self.p.get("finding") or "").strip().upper()
            if finding:
                fa = AN.ease(t, self.flag_t, 0.28)
                if fa > 0.01:
                    fb = D.rounded(1468, 90, 10, _c(th, "bg", 246), _c(th, "accent2", 210), 2)
                    D.blit(canvas, fb, 226, 776 + int((1 - fa) * 16), alpha=fa * out_a)
                    fs = D.fit_size(finding, f_disp, 1410, 28, minimum=18)
                    D.text(canvas, finding, f_disp, fs, _c(th, "ink", 255), 960, 804 + int((1 - fa) * 16), alpha=fa * out_a, anchor="c", tracking=0.02)

    # ------------------------------------------------------------------ Register Collection & Palettes
    coll = C.Collection()
    coll.key = EXT_COLLECTION_KEY
    coll.label = "True crime (extended)"

    coll.add(C.Category(
        key="dossier",
        label="Person / Suspect Dossier",
        about="Subject portrait, role/age header, documented case attributes, and status stamp.",
        theme=Theme("ext_dossier", "#0B111D", "#121B2D", "#F4F1EA", "#8E9AB3", "#F2B33D", "#C93B3B",
                    "oswald", "oswald-md", "inter-bold", "mono"),
        detect=_detect_dossier,
        graphic=DossierGraphic,
        min_window=2, max_window=4,
        slots=lambda p: ([{"key": "person:" + p["subject"], "kind": "person", "value": p["subject"], "label": f"Photo of {p['subject']}"}] if p.get("subject") else []),
        looks={
            "palettes": [
                ("A", "Navy & amber", None),
                ("B", "Graphite & crimson", {"bg": "#101216", "bg2": "#191D24", "ink": "#F2F2F0", "muted": "#8C939E", "accent": "#E5484D", "accent2": "#C93B3B"}),
                ("C", "Forest & brass", {"bg": "#0B1411", "bg2": "#13211C", "ink": "#EFF3EE", "muted": "#88A298", "accent": "#D9B45B", "accent2": "#C85A3E"}),
                ("L", "Light archival paper", {"bg": "#F3F0E8", "bg2": "#E7E2D6", "ink": "#16181E", "muted": "#666B76", "accent": "#B7791F", "accent2": "#B8322A"}),
            ],
            "backdrops": ("own", "footage", "photo"),
            "fonts": ("condensed", "sans", "serif", "mono"),
            "size": (0.85, 1.15),
            "mirror": "Portrait on the right",
            "place": True,
            "dim": 0.68,
        },
    ))

    coll.add(C.Category(
        key="transcript",
        label="911 / Wiretap Verbatim Callout",
        about="Emergency dispatch or recorded audio header, live reactive voice waveform, and word-highlighted quote.",
        theme=Theme("ext_transcript", "#080B10", "#0E141E", "#F4F2EC", "#909CB0", "#E5484D", "#FFD27D",
                    "oswald", "oswald-md", "inter-black", "mono"),
        detect=_detect_transcript,
        graphic=AudioTranscriptGraphic,
        min_window=1, max_window=3,
        looks={
            "palettes": [
                ("A", "Crimson dispatch", None),
                ("B", "Amber wiretap", {"bg": "#0B0906", "bg2": "#17120B", "ink": "#FFF7EA", "muted": "#B8A582", "accent": "#FFB000", "accent2": "#FFE08A"}),
                ("C", "Cyan comms", {"bg": "#060B0E", "bg2": "#0C171D", "ink": "#EAFFFC", "muted": "#86B5B0", "accent": "#2EE6D6", "accent2": "#A8FFF5"}),
                ("L", "Light transcript", {"bg": "#F2EFE8", "bg2": "#E6E1D6", "ink": "#15171C", "muted": "#686B74", "accent": "#C62828", "accent2": "#9C4221"}),
            ],
            "backdrops": ("own", "footage", "photo"),
            "fonts": ("sans", "condensed", "serif", "mono"),
            "size": (0.85, 1.15),
            "place": True,
            "dim": 0.72,
        },
    ))

    coll.add(C.Category(
        key="messages",
        label="Forensic SMS / Phone Extraction",
        about="Device extraction metadata column and timestamped incoming/outgoing message bubbles.",
        theme=Theme("ext_messages", "#090F15", "#0E1722", "#F0F6F6", "#8BA4B0", "#2EE6D6", "#FF6B78",
                    "oswald", "oswald-md", "inter-bold", "mono"),
        detect=_detect_messages,
        graphic=MessageThreadGraphic,
        min_window=2, max_window=4,
        looks={
            "palettes": [
                ("A", "Cyan UFED extraction", None),
                ("B", "Blue & amber log", {"bg": "#0A101A", "bg2": "#121C2C", "ink": "#F2F5FA", "muted": "#8FA0B8", "accent": "#6CA6FF", "accent2": "#F2B33D"}),
                ("C", "Green phosphor log", {"bg": "#060C08", "bg2": "#0D1912", "ink": "#ECFFF2", "muted": "#84B895", "accent": "#39FF88", "accent2": "#FF6B78"}),
                ("L", "Light forensic print", {"bg": "#F2F1EC", "bg2": "#E5E3DC", "ink": "#14171C", "muted": "#646B75", "accent": "#0E7C7B", "accent2": "#C62828"}),
            ],
            "backdrops": ("own", "footage", "photo"),
            "fonts": ("sans", "condensed", "mono"),
            "size": (0.85, 1.15),
            "mirror": "Metadata on the right",
            "place": True,
            "dim": 0.74,
        },
    ))

    coll.add(C.Category(
        key="location",
        label="Location & Travel Window",
        about="Corridor grid, animated route path with rolling mileage/minutes counter, and transit discrepancy bar.",
        theme=Theme("ext_location", "#090E16", "#0F1724", "#F5F2EA", "#8D99B0", "#E8B04B", "#FF6B74",
                    "oswald", "oswald-md", "inter-bold", "mono"),
        detect=_detect_location,
        graphic=LocationDistanceGraphic,
        min_window=2, max_window=4,
        looks={
            "palettes": [
                ("A", "Midnight & gold route", None),
                ("B", "Charcoal & crimson", {"bg": "#0E1014", "bg2": "#171A21", "ink": "#F4F2EE", "muted": "#90949E", "accent": "#E5484D", "accent2": "#F2B33D"}),
                ("C", "Teal cartographic", {"bg": "#071114", "bg2": "#0E1D22", "ink": "#EDFAFA", "muted": "#84ABA8", "accent": "#2EE6D6", "accent2": "#FF7A59"}),
                ("L", "Light survey map", {"bg": "#F2EFE7", "bg2": "#E5E0D4", "ink": "#15171C", "muted": "#676A72", "accent": "#B7791F", "accent2": "#C62828"}),
            ],
            "backdrops": ("own", "footage", "photo"),
            "fonts": ("condensed", "sans", "mono"),
            "size": (0.85, 1.15),
            "place": True,
            "dim": 0.72,
        },
    ))

    coll.add(C.Category(
        key="financial",
        label="Financial / Policy Money Trail",
        about="Connected ledger flow cards, rolling dollar counter, and pre-incident audit finding banner.",
        theme=Theme("ext_financial", "#0B1310", "#111E1A", "#EFF3EE", "#8AA399", "#D9B45B", "#F08C69",
                    "oswald", "oswald-md", "inter-bold", "mono"),
        detect=_detect_financial,
        graphic=FinancialTrailGraphic,
        min_window=2, max_window=4,
        looks={
            "palettes": [
                ("A", "Forest & brass ledger", None),
                ("B", "Navy & gold audit", {"bg": "#0A111F", "bg2": "#121C30", "ink": "#F4F2EB", "muted": "#8E9BB4", "accent": "#F2B33D", "accent2": "#FF7A59"}),
                ("C", "Obsidian & coral", {"bg": "#111114", "bg2": "#1B1B20", "ink": "#F5F3EF", "muted": "#98948E", "accent": "#E07A5F", "accent2": "#F2B33D"}),
                ("L", "Light subpoena ledger", {"bg": "#F3F0E6", "bg2": "#E6E1D3", "ink": "#151715", "muted": "#646A64", "accent": "#8C6218", "accent2": "#B83B2A"}),
            ],
            "backdrops": ("own", "footage", "photo"),
            "fonts": ("condensed", "sans", "serif", "mono"),
            "size": (0.85, 1.15),
            "place": True,
            "dim": 0.74,
        },
    ))

    return C.register(coll)
