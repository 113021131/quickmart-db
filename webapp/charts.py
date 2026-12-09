"""Geometry for the dashboard's "Revenue by hour" column chart.

Python does the arithmetic here; templates/dashboard.html only draws the SVG.
The SVG is 1100 x 300 units, about the width of its card on a laptop, and scales to fit.
"""
import math
from decimal import Decimal

WIDTH, HEIGHT = 1100, 300
LEFT, RIGHT, TOP, BOTTOM = 52, 10, 26, 30  # room for the y labels, the peak label and the hour labels
BAR_MAX = 18                               # a column is never wider than this; the rest of its slot is air


def nice_ticks(top, count=4):
    """Round gridline values from 0 to just past `top`: 930 -> 0, 250, 500, 750, 1000."""
    top = Decimal(top)
    if top <= 0:
        return [Decimal(0)]
    raw = top / count
    magnitude = Decimal(10) ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (Decimal(1), Decimal(2), Decimal("2.5"), Decimal(5), Decimal(10))
                if m * magnitude >= raw)
    return [step * i for i in range(math.ceil(top / step) + 1)]


def column_path(x, base, width, height, radius=4):
    """An SVG path for one column: rounded top corners, square where it stands on the baseline."""
    r = min(radius, width / 2, height)
    top = base - height
    return (f"M{x:.1f},{base:.1f} V{top + r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x + r:.1f},{top:.1f} "
            f"H{x + width - r:.1f} A{r:.1f},{r:.1f} 0 0 1 {x + width:.1f},{top + r:.1f} V{base:.1f} Z")


def hour_chart(rows):
    """rows: the "Sales by hour" query result (hour, checkouts, revenue). Hours without
    sales are missing from it; here they become 0, so the chart always shows 00:00-23:00."""
    found = {int(r["hour"]): r for r in rows}
    hours = []
    for h in range(24):
        row = found.get(h)
        hours.append({
            "hour": h,
            "label": f"{h:02d}:00",
            "until": f"{(h + 1) % 24:02d}:00",
            "checkouts": row["checkouts"] if row else 0,
            "revenue": Decimal(row["revenue"]) if row else Decimal(0),
        })
    top = max(h["revenue"] for h in hours)
    if top <= 0:
        return {"empty": True, "hours": hours}

    ticks = nice_ticks(top)
    plot_width, plot_height = WIDTH - LEFT - RIGHT, HEIGHT - TOP - BOTTOM
    base = TOP + plot_height
    slot = plot_width / 24
    bar_width = min(BAR_MAX, slot * 0.66)

    def y(value):
        return base - plot_height * float(value) / float(ticks[-1])

    peak = max(hours, key=lambda h: h["revenue"])  # the earliest hour, if two hours tie
    for h in hours:
        slot_x = LEFT + slot * h["hour"]
        bar_x = slot_x + (slot - bar_width) / 2
        height = base - y(h["revenue"])
        h.update(slot_x=round(slot_x, 1), center=round(slot_x + slot / 2, 1),
                 path=column_path(bar_x, base, bar_width, height) if height > 0 else "",
                 peak=h is peak)

    # The peak gets the chart's one value label, above its column; at the edges it is
    # anchored to the column's side so it never runs off the chart.
    anchor, label_x = "middle", peak["center"]
    if peak["hour"] <= 1:
        anchor, label_x = "start", peak["slot_x"] + (slot - bar_width) / 2
    elif peak["hour"] >= 22:
        anchor, label_x = "end", peak["slot_x"] + (slot + bar_width) / 2

    return {
        "empty": False,
        "hours": hours,
        "width": WIDTH,
        "height": HEIGHT,
        "left": LEFT,
        "right": WIDTH - RIGHT,
        "top": TOP,
        "base": round(base, 1),
        "slot": round(slot, 1),
        "ticks": [{"value": t, "y": round(y(t), 1)} for t in ticks],
        "peak": peak,
        "peak_label": {"x": round(label_x, 1), "y": round(y(peak["revenue"]) - 7, 1), "anchor": anchor},
    }
