"""
Cadastra, the font of the Swiss cadastral survey, as swisstopo publishes it on
https://www.cadastre-manual.admin.ch: Cadastra for the labels, CadastraSymbol
for the symbols of the plans, e.g. the fixed points, with the white masks they
are drawn over. The plugin ships them under their licence, Cadastra_EULA.pdf.
"""

from pathlib import Path

from qgis.PyQt.QtGui import QFontDatabase

FONTS_DIR = Path(__file__).parent / "fonts"


def font_styles(family: str) -> list[str]:
    try:
        return QFontDatabase.styles(family)
    except TypeError:
        # Qt 5: not static
        return QFontDatabase().styles(family)


def register_fonts() -> list[int]:
    """Add the fonts of FONTS_DIR to the session, but those of a family and
    style it has already: installed on the system, maybe in a newer version,
    or added before the plugin was reloaded. Return the ids of the fonts
    added, -1 for one Qt refused."""
    added = []
    for path in sorted(FONTS_DIR.glob("*.ttf")):
        # Named after their family and style, e.g. CadastraSymbol-Regular.ttf
        family, _, style = path.stem.partition("-")
        if style not in font_styles(family):
            # From its data, not its path, which Windows would keep open: the
            #  plugin could not be upgraded until QGIS quits
            added.append(QFontDatabase.addApplicationFontFromData(path.read_bytes()))
    return added
