"""
Styles the layers of the files downloaded from the STAC catalogs from the
specs of styles/, see specs.py: their renderer, their labels and their
opacity, built with PyQGIS as they are added to the project.
"""

import os

from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import QColor, QFont, QFontMetricsF
from qgis.core import (
    Qgis,
    QgsExpression,
    QgsFillSymbol,
    QgsFontMarkerSymbolLayer,
    QgsLinePatternFillSymbolLayer,
    QgsLineSymbol,
    QgsMapLayer,
    QgsMapUnitScale,
    QgsMarkerSymbol,
    QgsMarkerSymbolLayer,
    QgsPalLayerSettings,
    QgsProviderRegistry,
    QgsRuleBasedRenderer,
    QgsSimpleFillSymbolLayer,
    QgsSingleSymbolRenderer,
    QgsSimpleLineSymbolLayer,
    QgsSimpleMarkerSymbolLayer,
    QgsSymbol,
    QgsSymbolLayer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)

from swiss_locator.core.language import get_language
from swiss_locator.styles.specs import (
    TITLE_LANGUAGES,
    Labels,
    LayerSpec,
    Names,
    Rule,
    Symbol,
    SymbolLayer,
    spec_for,
)
from swiss_locator.swissgeodownloader.utils.utilities import log

RENDER_UNITS = {
    "mm": Qgis.RenderUnit.Millimeters,
    "point": Qgis.RenderUnit.Points,
    "pixel": Qgis.RenderUnit.Pixels,
    "map_unit": Qgis.RenderUnit.MapUnits,
    "meters": Qgis.RenderUnit.MetersInMapUnits,
}
# The units of the sizes of a plan, at its reference scale
MM_PER_UNIT = {"mm": 1.0, "point": 25.4 / 72}
SYMBOLS = {"marker": QgsMarkerSymbol, "line": QgsLineSymbol, "fill": QgsFillSymbol}


def style_layer(
    layer: QgsMapLayer, catalog_id: str, collection_id: str, language: str = ""
) -> bool:
    """Style a layer of a file of a collection from its spec, if the spec has
    the table of the layer, in the language of the file, and the fields it
    reads, which a Shapefile shortens. The legend in `language`, that of the
    plugin by default. Return whether the layer was styled.

    The polygons of a table of the collection the spec does not style are
    drawn hollow: the fill QGIS gives them would hide the styled layers."""
    spec = spec_for(catalog_id, collection_id)
    if spec is None or not isinstance(layer, QgsVectorLayer):
        return False
    found = spec.layer_of_table(table_name(layer))
    if found is None:
        draw_hollow(layer)
        return False
    layer_spec, names = found
    missing = {names.field(name) for name in layer_spec.fields()} - set(
        layer.fields().names()
    )
    if missing:
        log(f"{layer.name()} not styled: no field {', '.join(sorted(missing))}")
        return False

    language = language or get_language()
    if language not in TITLE_LANGUAGES:
        # Romansh
        language = "de"
    layer.setRenderer(build_renderer(layer_spec, names, language))
    layer.setOpacity(layer_spec.opacity)
    if layer_spec.labels:
        layer.setLabeling(
            QgsVectorLayerSimpleLabeling(build_labels(layer_spec.labels, names))
        )
        layer.setLabelsEnabled(True)
    return True


def draw_hollow(layer: QgsVectorLayer):
    """The polygons of a layer as their outline, in the colour QGIS gave them"""
    renderer = layer.renderer()
    if layer.geometryType() != Qgis.GeometryType.Polygon or not isinstance(
        renderer, QgsSingleSymbolRenderer
    ):
        return
    symbol = renderer.symbol()
    for i in range(symbol.symbolLayerCount()):
        symbol_layer = symbol.symbolLayer(i)
        if isinstance(symbol_layer, QgsSimpleFillSymbolLayer):
            symbol_layer.setStrokeColor(symbol_layer.fillColor())
            symbol_layer.setStrokeWidth(0.4)
            symbol_layer.setBrushStyle(Qt.BrushStyle.NoBrush)
    layer.triggerRepaint()


def table_name(layer: QgsMapLayer) -> str:
    """The table of a layer in its file, e.g. fixpunkt in a GeoPackage, the
    file itself for a single table, e.g. a Shapefile"""
    parts = QgsProviderRegistry.instance().decodeUri(
        layer.providerType(), layer.source()
    )
    if parts.get("layerName"):
        return parts["layerName"]
    return os.path.splitext(os.path.basename(parts.get("path", "")))[0]


def build_renderer(
    layer_spec: LayerSpec, names: Names, language: str
) -> QgsRuleBasedRenderer:
    root = QgsRuleBasedRenderer.Rule(None)
    sizes = Sizes(layer_spec)
    for rule in layer_spec.rules:
        symbol = build_symbol(rule.symbol, sizes)
        if rule.z is not None:
            for i in range(symbol.symbolLayerCount()):
                symbol.symbolLayer(i).setRenderingPass(rule.z)
        root.appendChild(
            QgsRuleBasedRenderer.Rule(
                symbol, 0, 0, filter_expression(rule, names), rule.title[language]
            )
        )
    renderer = QgsRuleBasedRenderer(root)
    # Without them, the rendering passes have no effect
    renderer.setUsingSymbolLevels(any(rule.z is not None for rule in layer_spec.rules))
    return renderer


def filter_expression(rule: Rule, names: Names) -> str:
    """e.g. "genre" = 'PFP2' AND "accessibilite" = 'accessible'"""
    conditions = []
    for name, values in rule.where.items():
        column = QgsExpression.quotedColumnRef(names.field(name))
        quoted = [QgsExpression.quotedString(names.value(value)) for value in values]
        if len(quoted) == 1:
            conditions.append(f"{column} = {quoted[0]}")
        else:
            conditions.append(f"{column} IN ({', '.join(quoted)})")
    return " AND ".join(conditions)


class Sizes:
    """The sizes of the symbols of a layer. Those of a plan, in mm or point at
    its reference scale, become metres, which scale with the map, within the
    sizes they have at `smallest_at` and `largest_at`."""

    def __init__(self, layer_spec: LayerSpec):
        self.spec = layer_spec

    def apply(self, value: float, unit: str, set_size, set_unit, set_unit_scale):
        spec = self.spec
        if not spec.reference_scale or unit not in MM_PER_UNIT:
            set_size(value)
            set_unit(RENDER_UNITS[unit])
            return
        mm = value * MM_PER_UNIT[unit]
        set_size(mm * spec.reference_scale / 1000)
        set_unit(Qgis.RenderUnit.MetersInMapUnits)
        # Applied to a value at least 0: a negative offset would turn positive
        scale = QgsMapUnitScale()
        if spec.smallest_at:
            scale.minSizeMMEnabled = True
            scale.minSizeMM = mm * spec.reference_scale / spec.smallest_at
        if spec.largest_at:
            scale.maxSizeMMEnabled = True
            scale.maxSizeMM = mm * spec.reference_scale / spec.largest_at
        set_unit_scale(scale)


def build_symbol(symbol_spec: Symbol, sizes: Sizes) -> QgsSymbol:
    symbol = SYMBOLS[symbol_spec.type]()
    # The default one of QGIS
    symbol.deleteSymbolLayer(0)
    for layer_spec in symbol_spec.layers:
        symbol.appendSymbolLayer(build_symbol_layer(layer_spec, sizes))
    return symbol


def build_symbol_layer(spec: SymbolLayer, sizes: Sizes) -> QgsSymbolLayer:
    p = spec.properties
    if spec.kind == "font_marker":
        layer = QgsFontMarkerSymbolLayer()
        layer.setFontFamily(p["font"])
        if p.get("style"):
            # Else any style of the family, e.g. Mask for CadastraSymbol
            layer.setFontStyle(p["style"])
        layer.setCharacter(str(p["character"]))
        layer.setColor(QColor(p.get("color", "#000000")))
        size, unit = float(p.get("size", 4)), p.get("size_unit", "mm")
        sizes.apply(
            size, unit, layer.setSize, layer.setSizeUnit, layer.setSizeMapUnitScale
        )
        # A symbol of Cadastra has its point on the baseline, which QGIS would
        #  draw at half the ascent: the bottom of the glyph on the point, then
        #  moved down by what is under the baseline
        layer.setVerticalAnchorPoint(QgsMarkerSymbolLayer.VerticalAnchorPoint.Bottom)
        font = QFont(layer.fontFamily())
        font.setStyleName(layer.fontStyle())
        font.setPixelSize(1000)
        below = 0.5 - QFontMetricsF(font).ascent() / 1000 / 2
        sizes.apply(
            below * size,
            unit,
            lambda offset: layer.setOffset(QPointF(0, offset)),
            layer.setOffsetUnit,
            layer.setOffsetMapUnitScale,
        )
        return layer

    if spec.kind == "simple_marker":
        layer = QgsSimpleMarkerSymbolLayer()
        # circle, cross_fill: Qgis.MarkerShape.Circle, CrossFill
        shape = "".join(
            part.capitalize() for part in p.get("shape", "circle").split("_")
        )
        layer.setShape(getattr(Qgis.MarkerShape, shape))
        layer.setColor(QColor(p.get("color", "#000000")))
        layer.setStrokeColor(QColor(p.get("stroke_color", "#00000000")))
        sizes.apply(
            float(p.get("size", 2)),
            p.get("size_unit", "mm"),
            layer.setSize,
            layer.setSizeUnit,
            layer.setSizeMapUnitScale,
        )
        sizes.apply(
            float(p.get("stroke_width", 0)),
            p.get("stroke_width_unit", "mm"),
            layer.setStrokeWidth,
            layer.setStrokeWidthUnit,
            layer.setStrokeWidthMapUnitScale,
        )
        return layer

    if spec.kind == "simple_line":
        layer = QgsSimpleLineSymbolLayer()
        layer.setColor(QColor(p.get("color", "#000000")))
        sizes.apply(
            float(p.get("width", 0.26)),
            p.get("width_unit", "mm"),
            layer.setWidth,
            layer.setWidthUnit,
            layer.setWidthMapUnitScale,
        )
        return layer

    if spec.kind == "simple_fill":
        layer = QgsSimpleFillSymbolLayer()
        layer.setColor(QColor(p.get("color", "#00000000")))
        if "stroke_color" in p:
            layer.setStrokeColor(QColor(p["stroke_color"]))
            sizes.apply(
                float(p.get("stroke_width", 0.26)),
                p.get("stroke_width_unit", "mm"),
                layer.setStrokeWidth,
                layer.setStrokeWidthUnit,
                layer.setStrokeWidthMapUnitScale,
            )
        else:
            layer.setStrokeStyle(Qt.PenStyle.NoPen)
        return layer

    if spec.kind == "line_pattern_fill":
        layer = QgsLinePatternFillSymbolLayer()
        layer.setLineAngle(float(p.get("angle", 45)))
        layer.setColor(QColor(p.get("color", "#000000")))
        sizes.apply(
            float(p.get("distance", 2)),
            p.get("distance_unit", "mm"),
            layer.setDistance,
            layer.setDistanceUnit,
            layer.setDistanceMapUnitScale,
        )
        width, width_unit = float(p.get("width", 0.26)), p.get("width_unit", "mm")
        sizes.apply(
            width,
            width_unit,
            layer.setLineWidth,
            layer.setLineWidthUnit,
            layer.setLineWidthMapUnitScale,
        )
        # The line of the pattern draws in a unit of its own
        line = layer.subSymbol()
        line.setColor(QColor(p.get("color", "#000000")))
        sizes.apply(width, width_unit, line.setWidth, line.setWidthUnit, lambda _: None)
        return layer

    raise ValueError(f"no symbol layer of kind {spec.kind}")


def build_labels(labels: Labels, names: Names) -> QgsPalLayerSettings:
    text = QgsTextFormat()
    text.setFont(QFont(labels.font))
    text.setSize(labels.size)
    text.setSizeUnit(Qgis.RenderUnit.Points)
    text.setColor(QColor(labels.color))
    if labels.buffer:
        buffer = QgsTextBufferSettings()
        buffer.setEnabled(True)
        buffer.setSize(labels.buffer)
        buffer.setSizeUnit(Qgis.RenderUnit.Millimeters)
        buffer.setColor(QColor("#ffffff"))
        text.setBuffer(buffer)

    settings = QgsPalLayerSettings()
    settings.setFormat(text)
    settings.fieldName = names.field(labels.field)
    settings.placement = Qgis.LabelPlacement.AroundPoint
    # Clear of the symbol
    settings.dist = 1.5
    settings.distUnits = Qgis.RenderUnit.Millimeters
    if labels.visible_from:
        settings.scaleVisibility = True
        # The most zoomed out scale they show at
        settings.minimumScale = labels.visible_from
    return settings
