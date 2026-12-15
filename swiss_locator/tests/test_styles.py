import json
import os
import tempfile
import unittest
import zipfile
from unittest import mock
from pathlib import Path

from qgis.PyQt.QtCore import QMetaType, QSize, Qt, QThread
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransformContext,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsFontMarkerSymbolLayer,
    QgsGeometry,
    QgsLinePatternFillSymbolLayer,
    QgsMapRendererSequentialJob,
    QgsMapSettings,
    QgsPointXY,
    QgsRectangle,
    QgsRuleBasedRenderer,
    QgsSingleSymbolRenderer,
    QgsStacAsset,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.testing import start_app

from swiss_locator.core.results import STACResult
from swiss_locator.styles.fonts import FONTS_DIR, font_styles, register_fonts
from swiss_locator.styles.specs import (
    DATA_LANGUAGES,
    SpecError,
    StyleSpec,
    all_specs,
    load_spec,
)
from swiss_locator.styles.styling import style_layer, table_name
from swiss_locator.swissgeodownloader.api.catalogs import ApiGeodienste
from swiss_locator.swissgeodownloader.api.response_objects import SgdAsset
from swiss_locator.swissgeodownloader.utils.qgis_layer_creator_task import (
    QgisLayerCreatorTask,
)

start_app()
register_fonts()

# A fixed point in Basel, in LV95
POINT = QgsPointXY(2611000, 1267000)

# The fixed points as geodienste.ch names them in each language: the table,
#  the fields of a kind, an accessibility and a number, the kinds and the
#  accessibilities
FIXPUNKTE = {
    "de": ("fixpunkt", ["art", "begehbarkeit", "nummer"], ["LFP2", "HFP2"], ["begehbar", "nicht_begehbar"]),
    "fr": ("points_fixes", ["genre", "accessibilite", "numero"], ["PFP2", "PFA2"], ["accessible", "inaccessible"]),
    "it": ("punti_fissi", ["genere", "accessibilità", "numero"], ["PFP2", "PFA2"], ["accessibile", "inaccessibile"]),
}  # fmt: skip

# The hazard maps: the synoptic table and its field, the table of each main
#  process and its field, the levels from the highest
GEFAHRENKARTEN = {
    "de": (
        "synoptisches_gefahrengebiet",
        "maximale_gefahrenstufe",
        "gefahrengebiet",
        "gefahrenstufe",
        ["erheblich", "mittel", "gering", "Restgefaehrdung", "nicht_gefaehrdet"],
    ),
    "fr": (
        "secteur_de_danger_synoptique",
        "degre_de_danger_maximal",
        "secteur_de_danger",
        "degre_de_danger",
        ["eleve", "moyen", "faible", "danger_residuel", "non_expose"],
    ),
    "it": (
        "area_di_pericolo_sinottica",
        "grado_di_pericolo_massimo",
        "area_di_pericolo",
        "grado_di_pericolo",
        ["elevato", "medio", "basso", "pericolo_residuo", "non_in_pericolo"],
    ),
}
# The survey area and the hazard indication areas, drawn as outlines
OUTLINES = {
    "de": ("erhebungsgebiet", "gefahrenhinweisgebiet"),
    "fr": ("zone_de_releve_de_la_cartographie_des_dangers", "secteur_de_danger_indicatif"),
    "it": ("area_di_rivelamento_della_cartografia_dei_pericoli", "area_indicativa_di_pericolo"),
}  # fmt: skip
HAZARDS = [
    "Substantial hazard",
    "Moderate hazard",
    "Low hazard",
    "Residual hazard",
    None,
]


def write_table(path: str, table: str, geometry: str, fields, rows) -> QgsVectorLayer:
    """A table of a GeoPackage, its fields text, a geometry and the values of
    each row"""
    memory = QgsVectorLayer(f"{geometry}?crs=EPSG:2056", table, "memory")
    memory.dataProvider().addAttributes(
        [QgsField(name, QMetaType.Type.QString) for name in fields]
    )
    memory.updateFields()
    features = []
    for shape, values in rows:
        feature = QgsFeature(memory.fields())
        feature.setGeometry(shape)
        feature.setAttributes(values)
        features.append(feature)
    memory.dataProvider().addFeatures(features)
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.layerName = table
    if os.path.exists(path):
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
        )
    error = QgsVectorFileWriter.writeAsVectorFormatV3(
        memory, path, QgsCoordinateTransformContext(), options
    )
    if error[0] != QgsVectorFileWriter.WriterError.NoError:
        raise AssertionError(error)
    layer = QgsVectorLayer(f"{path}|layername={table}", table, "ogr")
    if not layer.isValid():
        raise AssertionError(f"{path}|layername={table} is not valid")
    return layer


def rules_of(layer: QgsVectorLayer) -> list[str | None]:
    """The title of the rule that draws each feature, None if none does"""
    rules = layer.renderer().rootRule().children()
    titles = []
    for feature in layer.getFeatures():
        context = QgsExpressionContext(
            QgsExpressionContextUtils.globalProjectLayerScopes(layer)
        )
        context.setFeature(feature)
        # Without a filter, a rule draws every feature
        matching = [
            rule.label()
            for rule in rules
            if not rule.filterExpression()
            or QgsExpression(rule.filterExpression()).evaluate(context)
        ]
        if len(matching) > 1:
            raise AssertionError(matching)
        titles.append(matching[0] if matching else None)
    return titles


class TestSpecs(unittest.TestCase):
    def test_specs_of_geodienste(self):
        self.assertEqual(
            sorted(all_specs()),
            [("geodienste", "fixpunkte"), ("geodienste", "gefahrenkarten")],
        )

    def test_names_in_each_language(self):
        """Every table, field and value a spec reads has its name in the
        French and Italian files"""
        for spec in all_specs().values():
            for language in DATA_LANGUAGES:
                names = spec.translations[language]
                for table, layer in spec.layers.items():
                    with self.subTest(spec=spec.collection, language=language):
                        self.assertIn(table, names.tables)
                        self.assertLessEqual(layer.fields(), set(names.fields))
                        self.assertLessEqual(layer.values(), set(names.values))

    def test_mistakes_refused(self):
        def valid():
            return {
                "catalog": "geodienste",
                "collection": "fixpunkte",
                "layers": {
                    "fixpunkt": {
                        "field": "art",
                        "categories": [
                            {
                                "value": "LFP2",
                                "title": {"de": "", "fr": "", "it": "", "en": ""},
                                "symbol": {
                                    "type": "marker",
                                    "layers": [
                                        {"kind": "simple_marker", "color": "#000000"}
                                    ],
                                },
                            }
                        ],
                    }
                },
            }

        StyleSpec.parse(valid(), "valid")

        def category(data):
            return data["layers"]["fixpunkt"]["categories"][0]

        def symbol_layer(data):
            return category(data)["symbol"]["layers"][0]

        mistakes = {
            "unknown key": lambda d: symbol_layer(d).update(colour="#000000"),
            "colour by name": lambda d: symbol_layer(d).update(color="black"),
            "unknown kind": lambda d: symbol_layer(d).update(kind="svg_marker"),
            "title missing a language": lambda d: category(d)["title"].pop("en"),
            "no reference scale": lambda d: d["layers"]["fixpunkt"].update(
                smallest_at=2500
            ),
            "unknown language": lambda d: d.update(translations={"rm": {}}),
        }
        for name, mistake in mistakes.items():
            data = valid()
            mistake(data)
            with self.subTest(name):
                self.assertRaises(SpecError, StyleSpec.parse, data, "x")

    def test_a_rule_for_every_feature(self):
        """A rule without where draws every feature, alone: the rules are
        exclusive"""

        def spec(*rules):
            return {
                "catalog": "geodienste",
                "collection": "gefahrenkarten",
                "layers": {"erhebungsgebiet": {"rules": list(rules)}},
            }

        every = {
            "title": {"de": "", "fr": "", "it": "", "en": ""},
            "symbol": {
                "type": "fill",
                "layers": [{"kind": "simple_fill", "color": "#00000000"}],
            },
        }
        some = {**every, "where": {"art": "LFP2"}}
        layer = StyleSpec.parse(spec(every), "x").layers["erhebungsgebiet"]
        self.assertEqual(layer.rules[0].where, {})
        self.assertEqual(layer.fields(), set())
        self.assertRaises(SpecError, StyleSpec.parse, spec(every, some), "x")
        self.assertRaises(SpecError, StyleSpec.parse, spec({**every, "where": {}}), "x")

    def test_named_after_its_path(self):
        with tempfile.TemporaryDirectory() as folder:
            os.mkdir(os.path.join(folder, "geodienste"))
            path = Path(folder, "geodienste", "wildruhezonen.yaml")
            path.write_text("catalog: geodienste\ncollection: fixpunkte\nlayers: {}\n")
            self.assertRaises(SpecError, load_spec, path)


class TestFonts(unittest.TestCase):
    def test_registered_once(self):
        self.assertIn("Regular", font_styles("Cadastra"))
        self.assertIn("Regular", font_styles("CadastraSymbol"))
        self.assertIn("Mask", font_styles("CadastraSymbol"))
        # Not again, e.g. when the plugin is reloaded
        self.assertEqual(register_fonts(), [])
        # Shipped under its licence
        self.assertTrue((FONTS_DIR / "Cadastra_EULA.pdf").exists())


class TestFixpunkte(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def layer(self, language: str, fields=None) -> QgsVectorLayer:
        table, names, kinds, access = FIXPUNKTE[language]
        rows = [
            (QgsGeometry.fromPointXY(POINT), [kinds[0], access[0], "10473118"]),
            (QgsGeometry.fromPointXY(POINT), [kinds[0], access[1], "10473169"]),
            (QgsGeometry.fromPointXY(POINT), [kinds[1], access[0], "10474001"]),
        ]
        path = os.path.join(self.tmp.name, f"fixpunkte_{language}.gpkg")
        return write_table(path, table, "Point", fields or names, rows)

    def test_each_language(self):
        """The files of geodienste.ch in German, French or Italian"""
        for language in ("de", "fr", "it"):
            with self.subTest(language=language):
                layer = self.layer(language)
                self.assertEqual(table_name(layer), FIXPUNKTE[language][0])
                self.assertTrue(style_layer(layer, "geodienste", "fixpunkte", "en"))
                self.assertIsInstance(layer.renderer(), QgsRuleBasedRenderer)
                self.assertEqual(
                    rules_of(layer),
                    ["LFP2, accessible", "LFP2, not accessible", "HFP2"],
                )
                self.assertTrue(layer.labelsEnabled())
                settings = layer.labeling().settings()
                self.assertEqual(settings.fieldName, FIXPUNKTE[language][1][2])

    def test_legend_in_the_language_of_the_plugin(self):
        layer = self.layer("de")
        style_layer(layer, "geodienste", "fixpunkte", "fr")
        self.assertEqual(
            rules_of(layer), ["PFP2, accessible", "PFP2, inaccessible", "PFA2"]
        )

    def test_symbols_of_cadastra(self):
        """20 pt at 1:1000, the size of the plan, as metres on the ground
        which keep that size zoomed out, and grow up to twice it"""
        layer = self.layer("de")
        style_layer(layer, "geodienste", "fixpunkte", "en")
        drawn = []
        for rule in layer.renderer().rootRule().children():
            symbol = rule.symbol()
            layers = [symbol.symbolLayer(i) for i in range(symbol.symbolLayerCount())]
            for symbol_layer in layers:
                self.assertIsInstance(symbol_layer, QgsFontMarkerSymbolLayer)
                self.assertEqual(symbol_layer.fontFamily(), "CadastraSymbol")
                self.assertEqual(
                    symbol_layer.sizeUnit(), Qgis.RenderUnit.MetersInMapUnits
                )
                mm = 20 * 25.4 / 72
                self.assertAlmostEqual(symbol_layer.size(), mm)
                scale = symbol_layer.sizeMapUnitScale()
                self.assertAlmostEqual(scale.minSizeMM, mm)
                self.assertAlmostEqual(scale.maxSizeMM, 2 * mm)
            # Each over its white mask
            drawn.append(
                [
                    (layer.fontStyle(), layer.character(), layer.color().name())
                    for layer in layers
                ]
            )
        self.assertEqual(
            drawn,
            [
                [("Mask", c, "#ffffff"), ("Regular", c, "#000000")]
                for c in ("A", "B", "C")
            ],
        )
        labels = layer.labeling().settings()
        self.assertEqual(labels.format().font().family(), "Cadastra")
        self.assertTrue(labels.scaleVisibility)
        self.assertEqual(labels.minimumScale, 2500)

    def test_drawn_at_the_size_of_the_plan(self):
        """The glyph is drawn, as large zoomed out as at 1:1000, twice as large
        zoomed in to 1:250"""
        layer = self.layer("de")
        style_layer(layer, "geodienste", "fixpunkte", "en")
        layer.setSubsetString("\"art\" = 'HFP2'")
        widths = {}
        for scale in (100000, 1000, 250):
            image = render(layer, scale)
            dark = [
                (x, y)
                for y in range(image.height())
                for x in range(image.width())
                if QColor(image.pixel(x, y)).lightness() < 128
            ]
            self.assertTrue(dark, scale)
            xs = [x for x, _ in dark]
            ys = [y for _, y in dark]
            widths[scale] = max(xs) - min(xs) + 1
            # On the point, the middle of the image
            self.assertLessEqual(min(xs), 100)
            self.assertGreaterEqual(max(xs), 100)
            self.assertLessEqual(min(ys), 101)
            self.assertGreaterEqual(max(ys), 99)
        self.assertEqual(widths[100000], widths[1000])
        self.assertAlmostEqual(widths[250] / widths[1000], 2, delta=0.3)

    def test_not_styled(self):
        layer = self.layer("de")
        # Another collection, another catalog
        self.assertFalse(style_layer(layer, "geodienste", "wildruhezonen"))
        self.assertFalse(style_layer(layer, "viageo", "fixpunkte"))
        # The fields of a Shapefile, shortened
        shapefile = self.layer("de", ["art", "begehbark", "nummer"])
        self.assertFalse(style_layer(shapefile, "geodienste", "fixpunkte"))
        self.assertIsInstance(shapefile.renderer(), QgsSingleSymbolRenderer)


def render(layer: QgsVectorLayer, scale: float):
    """200 x 200 pixels, at 96 dpi, centred on POINT"""
    settings = QgsMapSettings()
    settings.setLayers([layer])
    settings.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2056"))
    settings.setOutputSize(QSize(200, 200))
    settings.setOutputDpi(96)
    settings.setBackgroundColor(QColor("white"))
    # 200 pixels at 96 dpi, in metres at that scale
    half = 100 / 96 * 0.0254 * scale
    settings.setExtent(
        QgsRectangle(
            POINT.x() - half, POINT.y() - half, POINT.x() + half, POINT.y() + half
        )
    )
    settings.setFlag(Qgis.MapSettingsFlag.DrawLabeling, False)
    job = QgsMapRendererSequentialJob(settings)
    job.start()
    job.waitForFinished()
    return job.renderedImage()


class TestGefahrenkarten(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def layers(self, language: str) -> list[QgsVectorLayer]:
        synoptic, synoptic_field, by_process, field, levels = GEFAHRENKARTEN[language]
        path = os.path.join(self.tmp.name, f"gefahrenkarten_{language}.gpkg")
        square = QgsGeometry.fromRect(QgsRectangle(2611000, 1267000, 2611100, 1267100))
        rows = [(square, [level]) for level in levels]
        return [
            write_table(path, synoptic, "Polygon", [synoptic_field], rows),
            write_table(path, by_process, "Polygon", [field], rows),
        ]

    def test_levels_in_each_language(self):
        for language in ("de", "fr", "it"):
            for layer in self.layers(language):
                with self.subTest(language=language, table=layer.name()):
                    self.assertTrue(
                        style_layer(layer, "geodienste", "gefahrenkarten", "en")
                    )
                    # Not exposed: not drawn
                    self.assertEqual(rules_of(layer), HAZARDS)
                    self.assertEqual(layer.opacity(), 0.6)

    def test_colours(self):
        """Red, blue, yellow, yellow-white hatched, the higher over the lower"""
        layer = self.layers("de")[0]
        style_layer(layer, "geodienste", "gefahrenkarten", "en")
        renderer = layer.renderer()
        self.assertTrue(renderer.usingSymbolLevels())
        rules = renderer.rootRule().children()
        self.assertEqual(
            [rule.symbol().symbolLayer(0).color().name() for rule in rules],
            ["#ff0000", "#0000ff", "#ffff00", "#ffffff"],
        )
        self.assertEqual(
            [rule.symbol().symbolLayer(0).renderingPass() for rule in rules],
            [4, 3, 2, 1],
        )
        hatch = rules[3].symbol().symbolLayer(1)
        self.assertIsInstance(hatch, QgsLinePatternFillSymbolLayer)
        self.assertEqual(hatch.subSymbol().color().name(), "#ffff00")
        self.assertEqual(hatch.lineAngle(), 45)

    def test_outlines_in_each_language(self):
        """The survey area and the hazard indication areas: their outline,
        over the map and under the levels"""
        square = QgsGeometry.fromRect(QgsRectangle(2611000, 1267000, 2611100, 1267100))
        for language, tables in OUTLINES.items():
            path = os.path.join(self.tmp.name, f"outlines_{language}.gpkg")
            for table, title, colour in zip(
                tables,
                ["Survey area", "Hazard indication area"],
                ["#4d4d4d", "#8e44ad"],
                strict=True,
            ):
                layer = write_table(path, table, "Polygon", ["t_id"], [(square, ["1"])])
                with self.subTest(language=language, table=table):
                    self.assertTrue(
                        style_layer(layer, "geodienste", "gefahrenkarten", "en")
                    )
                    self.assertEqual(rules_of(layer), [title])
                    fill = layer.renderer().rootRule().children()[0].symbol()
                    self.assertEqual(fill.symbolLayer(0).color().alpha(), 0)
                    self.assertEqual(fill.symbolLayer(0).strokeColor().name(), colour)

    def test_other_tables_hollow(self):
        """A table the spec does not style, e.g. an intensity, drawn hollow:
        its fill would hide the levels. Points are left as they are."""
        square = QgsGeometry.fromRect(QgsRectangle(2611000, 1267000, 2611100, 1267100))
        path = os.path.join(self.tmp.name, "intensities.gpkg")
        layer = write_table(
            path,
            "intensitaet_pro_prozessquelle",
            "Polygon",
            ["t_id"],
            [(square, ["1"])],
        )
        colour = layer.renderer().symbol().color().name()
        self.assertFalse(style_layer(layer, "geodienste", "gefahrenkarten", "en"))
        fill = layer.renderer().symbol().symbolLayer(0)
        self.assertEqual(fill.brushStyle(), Qt.BrushStyle.NoBrush)
        self.assertEqual(fill.strokeColor().name(), colour)
        points = write_table(
            path, "punkte", "Point", ["t_id"], [(QgsGeometry.fromPointXY(POINT), ["1"])]
        )
        symbol = points.renderer().symbol().clone()
        self.assertFalse(style_layer(points, "geodienste", "gefahrenkarten", "en"))
        self.assertEqual(points.renderer().symbol().color(), symbol.color())
        # Not for a collection without a spec
        other = write_table(path, "other", "Polygon", ["t_id"], [(square, ["1"])])
        self.assertFalse(style_layer(other, "geodienste", "wildruhezonen", "en"))
        self.assertNotEqual(
            other.renderer().symbol().symbolLayer(0).brushStyle(),
            Qt.BrushStyle.NoBrush,
        )


class TestStyledWhenAdded(unittest.TestCase):
    """The layers of a file downloaded are styled from the style of its
    collection, in the main thread"""

    def test_geodienste_geopackage(self):
        with tempfile.TemporaryDirectory() as folder:
            gpkg = os.path.join(folder, "fixpunkte_v1_1_BS_2056.gpkg")
            table, names, kinds, access = FIXPUNKTE["de"]
            write_table(
                gpkg,
                table,
                "Point",
                names,
                [(QgsGeometry.fromPointXY(POINT), [kinds[0], access[0], "1"])],
            )
            path = os.path.join(folder, "fixpunkte_v1_1_BS_gpkg_lv95.zip")
            with zipfile.ZipFile(path, "w") as zf:
                zf.write(gpkg, "geopackage/fixpunkte_v1_1_BS_2056.gpkg")
                zf.writestr("README_de.txt", "Fixpunkte")
            mediaType = ApiGeodienste().mediaType("geopackage_zip", "application/zip")
            asset = SgdAsset(
                "geopackage_zip",
                QgsStacAsset(
                    f"https://x/BS/deu/{os.path.basename(path)}", "", "", mediaType, []
                ),
            )
            asset.path = path
            asset.catalogId = "geodienste"
            asset.collectionId = "fixpunkte"

            task = QgisLayerCreatorTask("test", [asset])
            self.assertTrue(task.run())
            task.finished(True)
            (layer,) = task.layerList
            self.assertIsInstance(layer.renderer(), QgsRuleBasedRenderer)
            self.assertEqual(layer.thread(), QThread.currentThread())

    def test_empty_tables_left_out(self):
        """Most of the twelve tables of the hazard maps of a canton are empty:
        no layer for them"""
        with tempfile.TemporaryDirectory() as folder:
            gpkg = os.path.join(folder, "gefahrenkarten_v1_3_AI_2056.gpkg")
            square = QgsGeometry.fromRect(
                QgsRectangle(2611000, 1267000, 2611100, 1267100)
            )
            write_table(gpkg, "erhebungsgebiet", "Polygon", ["t_id"], [])
            write_table(
                gpkg,
                "synoptisches_gefahrengebiet",
                "Polygon",
                ["maximale_gefahrenstufe"],
                [(square, ["mittel"])],
            )
            write_table(gpkg, "intensitaet_pro_prozessquelle", "Polygon", ["t_id"], [])
            path = os.path.join(folder, "gefahrenkarten_v1_3_AI_gpkg_lv95.zip")
            with zipfile.ZipFile(path, "w") as zf:
                zf.write(gpkg, "geopackage/gefahrenkarten_v1_3_AI_2056.gpkg")
            mediaType = ApiGeodienste().mediaType("geopackage_zip", "application/zip")
            asset = SgdAsset(
                "geopackage_zip",
                QgsStacAsset(
                    f"https://x/AI/deu/{os.path.basename(path)}", "", "", mediaType, []
                ),
            )
            asset.path = path
            asset.catalogId = "geodienste"
            asset.collectionId = "gefahrenkarten"

            task = QgisLayerCreatorTask("test", [asset])
            self.assertTrue(task.run())
            task.finished(True)
            self.assertEqual(
                [layer.name() for layer in task.layerList],
                ["synoptisches_gefahrengebiet"],
            )

    def test_added_unstyled_when_the_style_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "points.geojson")
            with open(path, "w") as f:
                f.write(
                    '{"type": "FeatureCollection", "features": [{"type": "Feature",'
                    ' "properties": {}, "geometry": {"type": "Point",'
                    ' "coordinates": [7.5, 47.5]}}]}'
                )
            asset = SgdAsset(
                "points",
                QgsStacAsset(
                    "https://x/points.geojson", "", "", "application/geo+json", []
                ),
            )
            asset.path = path
            asset.catalogId = "geodienste"
            asset.collectionId = "fixpunkte"
            task = QgisLayerCreatorTask("test", [asset])
            self.assertTrue(task.run())
            with mock.patch(
                "swiss_locator.swissgeodownloader.utils.qgis_layer_creator_task"
                ".style_layer",
                side_effect=SpecError("broken"),
            ):
                task.finished(True)
            self.assertEqual(len(task.layerList), 1)

    def test_locator_results_know_their_collection(self):
        result = STACResult(
            "fixpunkte", "Fixpunkte", "a.zip", "", "t", "h", catalog_id="geodienste"
        )
        self.assertEqual(
            (result.catalogId, result.collectionId), ("geodienste", "fixpunkte")
        )
        restored = STACResult.from_dict(json.loads(result.as_definition()))
        self.assertEqual(restored.catalogId, "geodienste")


if __name__ == "__main__":
    unittest.main()
