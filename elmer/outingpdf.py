"""A day out, on paper: the stops in order, and what to know at each.

This is the sheet that goes on the passenger seat. It carries what the
screen does, in the order the day happens: the leg to each stop as a
straight line and a bearing, the coordinates to type into something that
wants numbers, when the sun sets after you get there, the bands the
forecast likes from there at that hour, the weather if it was packed, and
the UTC day's end where a stop runs past it. Times are printed in the
unit's own clock with UTC beside them, because the clock in the vehicle is
local and the log is not.

The parks keep their green and the summits their blue, as on the screen
and the parks sheet.
"""
import io
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from . import units

INK = colors.HexColor("#1a1a1a")
MUTED = colors.HexColor("#555555")
PARK = colors.HexColor("#1a7f37")
SUMMIT = colors.HexColor("#1f5fbf")
AMBER = colors.HexColor("#9a5b00")


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], fontSize=15, spaceAfter=2, textColor=INK),
        "sub": ParagraphStyle("s", parent=base["Normal"], fontSize=8.6, textColor=MUTED, spaceAfter=8,
                              leading=11.5),
        "head": ParagraphStyle("h", parent=base["Normal"], fontSize=12, spaceBefore=10, spaceAfter=3,
                               textColor=INK, leading=15),
        "body": ParagraphStyle("b", parent=base["Normal"], fontSize=9, leading=12, textColor=INK),
        "warn": ParagraphStyle("w", parent=base["Normal"], fontSize=9, leading=12, textColor=AMBER),
    }


def _local(stamp):
    """A stored UTC time in the unit's own clock, and in UTC: "9:00 AM (1500Z)"."""
    when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    here = when.astimezone()
    return "%s (%sZ)" % (here.strftime("%I:%M %p").lstrip("0"), when.strftime("%H%M"))


def _day(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().strftime("%A %d %B %Y")


def _short_day(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone().strftime("%a %d %b")


def _weather(w, system):
    if not w:
        return None
    if system == "metric":
        temp = "%d°C" % round((w["temperature_f"] - 32) * 5 / 9) if w.get("temperature_f") is not None else ""
        wind = "%d km/h" % round(w.get("wind_mph", 0) * 1.609344)
    else:
        temp = "%d°F" % w["temperature_f"] if w.get("temperature_f") is not None else ""
        wind = "%d mph" % round(w.get("wind_mph", 0))
    parts = [p for p in (w.get("sky_text"), temp, ("wind %s %s" % (w.get("wind_from") or "", wind)).replace("  ", " "),
                         "rain %d%%" % round(100 * (w.get("rain_chance") or 0))) if p]
    return "; ".join(parts)


def build(described, station=None, system=units.DEFAULT, spare=None):
    """The sheet, from outing.describe()."""
    station = station or {}
    s = _styles()
    stops = described.get("stops") or []
    buffer = io.BytesIO()
    first = stops[0]["at"] if stops else None
    doc = SimpleDocTemplate(buffer, pagesize=LETTER, leftMargin=0.6 * inch, rightMargin=0.6 * inch,
                            topMargin=0.55 * inch, bottomMargin=0.55 * inch,
                            title="A day out" + (", " + _day(first) if first else ""),
                            author=station.get("callsign") or "Amateur station")
    flow = [Paragraph("A day out" + (" &middot; " + _day(first) if first else ""), s["title"]),
            Paragraph("Times in this unit's clock, UTC in brackets. Legs are straight lines from %s - a road "
                      "is longer. Nothing here says a park is open or a track passable today; ask whoever "
                      "runs the ground." % (described.get("from", {}).get("label") or "the station"), s["sub"])]
    sky = described.get("sky") or {}
    if sky.get("sfi") is not None:
        flow.append(Paragraph(
            "Bands are the forecast from each stop at its hour, from the flux (%s) and K index (%s) as they were "
            "when this was printed%s." % (round(sky["sfi"]), "%.1f" % float(sky.get("k") or 0),
                                          "" if described.get("same_sky") else
                                          " - the sun is exact that far ahead, the flux and the field are not"),
            s["sub"]))
    for n, stop in enumerate(stops, 1):
        color = SUMMIT if stop["kind"] == "summit" else PARK
        block = [Paragraph('%d. <font color="%s"><b>%s</b></font> %s' % (
            n, color.hexval(), stop["ref"], stop.get("name") or ""), s["head"])]
        lines = ["On the air %s, %s, for %s hour%s." % (_short_day(stop["at"]), _local(stop["at"]), ("%g" % stop["hours"]),
                                                     "" if stop["hours"] == 1 else "s")]
        if stop.get("unknown"):
            lines.append("Not in the held lists, so there is no position for it here - fetch what is near "
                         "before the day.")
        else:
            if stop.get("leg"):
                lines.append("From %s: %s at %d°." % (stop["leg"]["from"] or "the start",
                                                    units.say(stop["leg"]["km"], system), stop["leg"]["bearing"]))
            lines.append("At %.4f, %.4f%s%s." % (stop["lat"], stop["lon"],
                                                 ", grid " + stop["grid"] if stop.get("grid") else "",
                                                 ", %s m up" % stop["alt_m"] if stop.get("alt_m") else ""))
            sun = stop.get("sun") or {}
            if sun.get("up") and sun.get("sets"):
                lines.append("The sun sets at %s, %d h %02d min after you arrive." % (
                    _local(sun["sets"]), sun["light_minutes"] // 60, sun["light_minutes"] % 60))
            elif not sun.get("up"):
                lines.append("You arrive after dark%s." % (", and the sun rises at " + _local(sun["rises"])
                                                          if sun.get("rises") else ""))
            bands = [b for b in (stop.get("bands") or []) if b["usable"]][:4]
            if bands:
                lines.append("Bands the forecast likes there: " + ", ".join(
                    "%s (%s)" % (b["band"], b["word"].lower()) for b in bands) + ".")
            elif stop.get("bands") is not None:
                lines.append("The forecast likes no HF band much from there at that hour.")
            w = _weather(stop.get("weather"), system)
            if w:
                lines.append("Weather: " + w + ".")
            if (stop.get("record") or {}).get("sentence"):
                lines.append(stop["record"]["sentence"])
        for line in lines:
            block.append(Paragraph(line, s["body"]))
        if stop.get("utc_day"):
            block.append(Paragraph(
                "Runs past 0000 UTC, at %s: contacts after that are the next UTC day's, and POTA counts each "
                "day on its own." % _local(stop["utc_day"]["at"]), s["warn"]))
        if stop["kind"] == "summit":
            block.append(Paragraph("A summit: everything carried up, nothing connected to the vehicle, and the "
                                   "operator inside the activation zone.", s["body"]))
        flow.append(KeepTogether(block))
    if not stops:
        flow.append(Paragraph("No stops in the plan.", s["body"]))
    flow.append(Spacer(1, 10))
    if spare is not None:
        flow.append(spare)
    doc.build(flow)
    return buffer.getvalue()
