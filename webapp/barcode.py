"""Code 128 barcodes for the member card, so a store's scanner can read the member number.

Code 128 (set B: letters, digits and punctuation) draws each character as 3 bars and
3 spaces, 1 to 4 modules wide, 11 modules in all. A barcode is: a start symbol, the
characters, a check symbol, and a stop symbol, with blank "quiet zones" on both sides.
"""

# The bar and space widths of symbols 0-105, then the stop symbol (106, 13 modules).
PATTERNS = (
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
)
START_B, STOP = 104, 106
QUIET = 10  # blank modules on each side; scanners need them to find the code


def symbols(text):
    """The symbol values for `text` in set B: start, one per character, check, stop."""
    if not text or any(not 32 <= ord(ch) <= 126 for ch in text):
        raise ValueError(f"Code 128 set B can't encode {text!r}")
    values = [START_B] + [ord(ch) - 32 for ch in text]
    check = (START_B + sum(position * value for position, value in enumerate(values[1:], start=1))) % 103
    return values + [check, STOP]


def code128(text, height=50):
    """An SVG drawing of the barcode: {"width": modules, "height": ..., "path": "M..."}.
    Each bar is one rectangle in the path; the template scales the SVG to fit."""
    widths = [int(w) for value in symbols(text) for w in PATTERNS[value]]
    x, bars = QUIET, []
    for i, width in enumerate(widths):
        if i % 2 == 0:  # bars and spaces alternate, starting with a bar
            bars.append(f"M{x},0h{width}v{height}h-{width}z")
        x += width
    return {"width": x + QUIET, "height": height, "path": "".join(bars), "text": text}


def member_number(member_id):
    """The number printed on the card and encoded in its barcode: 87 -> QM000087."""
    return f"QM{member_id:06d}"
