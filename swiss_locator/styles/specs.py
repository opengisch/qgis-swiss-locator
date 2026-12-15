"""
The styles of the files downloaded from the STAC catalogs: a YAML file per
collection, styles/<catalog>/<collection>.yaml, read here without QGIS.
styling.py builds the renderer and the labels of a layer from it.

A spec names the tables of the files of its collection, their fields and their
values as the German files name them, and how the French and Italian files
name them: the catalogs of the cantons serve their files in the language of
the user.

    catalog: geodienste
    collection: fixpunkte
    translations:
      fr:
        tables: {fixpunkt: points_fixes}
        fields: {art: genre}
        values: {LFP2: PFP2}
    layers:
      fixpunkt:                   # a table of the files
        opacity: 1                # of the layer
        reference_scale: 1000     # the sizes in mm and point are at this scale,
        smallest_at: 3000         # no smaller than at this one, zoomed out,
        largest_at: 500           # no larger than at this one, zoomed in
        rules:                    # exclusive: a feature matches one rule
          - title: {de: LFP2, fr: PFP2, it: PFP2, en: LFP2}
            where: {art: LFP2, begehbarkeit: [begehbar]}
            z: 1                  # drawn above the rules of a lower z
            symbol: {type: marker, layers: [{kind: font_marker, ...}]}
        labels: {field: nummer, font: Cadastra, size: 8, visible_from: 5000}

`field` and `categories`, each with a `value` instead of `where`, write the
rules of a single field. A single rule without `where` draws every feature,
e.g. the outline of a perimeter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import yaml

STYLES_DIR = Path(__file__).parent

# The languages of the titles of the rules, the legend of the layer
TITLE_LANGUAGES = ("de", "fr", "it", "en")
# The languages of the files besides German, the language of the specs
DATA_LANGUAGES = ("fr", "it")

SYMBOL_TYPES = ("marker", "line", "fill")
UNITS = ("mm", "point", "pixel", "map_unit", "meters")
# The keys of each kind of symbol layer: a key styling.py does not read would
#  leave the style silently wrong
SYMBOL_LAYER_KEYS = {
    "simple_marker": {
        "shape",
        "size",
        "size_unit",
        "color",
        "stroke_color",
        "stroke_width",
        "stroke_width_unit",
    },
    "font_marker": {"font", "style", "character", "size", "size_unit", "color"},
    "simple_line": {"color", "width", "width_unit"},
    "simple_fill": {"color", "stroke_color", "stroke_width", "stroke_width_unit"},
    "line_pattern_fill": {
        "color",
        "angle",
        "distance",
        "distance_unit",
        "width",
        "width_unit",
    },
}
LABEL_KEYS = {"field", "font", "size", "color", "buffer", "visible_from"}
LAYER_KEYS = {
    "opacity",
    "reference_scale",
    "smallest_at",
    "largest_at",
    "rules",
    "field",
    "categories",
    "labels",
}

_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


class SpecError(ValueError):
    """A spec is malformed"""


def _check_keys(data, known: set[str], where: str):
    if not isinstance(data, dict):
        raise SpecError(f"{where}: a mapping is expected")
    unknown = set(data) - known
    if unknown:
        raise SpecError(
            f"{where}: unknown keys {sorted(unknown)}, known: {sorted(known)}"
        )


def _require(data: dict, key: str, where: str):
    if key not in data:
        raise SpecError(f"{where}: '{key}' is missing")
    return data[key]


def _check_color(value, where: str) -> str:
    if not isinstance(value, str) or not _COLOR.match(value):
        raise SpecError(f"{where}: {value!r} is not a colour, #rrggbb or #rrggbbaa")
    return value


@dataclass
class SymbolLayer:
    kind: str
    properties: dict

    @classmethod
    def parse(cls, data, where: str) -> SymbolLayer:
        kind = _require(data, "kind", where)
        if kind not in SYMBOL_LAYER_KEYS:
            raise SpecError(f"{where}: unknown kind {kind!r}")
        _check_keys(data, SYMBOL_LAYER_KEYS[kind] | {"kind"}, where)
        properties = {key: value for key, value in data.items() if key != "kind"}
        for key, value in properties.items():
            if key.endswith("color"):
                _check_color(value, f"{where}.{key}")
            if key.endswith("_unit") and value not in UNITS:
                raise SpecError(f"{where}.{key}: {value!r} is not one of {UNITS}")
        return cls(kind, properties)


@dataclass
class Symbol:
    type: str
    layers: list[SymbolLayer]

    @classmethod
    def parse(cls, data, where: str) -> Symbol:
        _check_keys(data, {"type", "layers"}, where)
        symbol_type = _require(data, "type", where)
        if symbol_type not in SYMBOL_TYPES:
            raise SpecError(
                f"{where}: type {symbol_type!r} is not one of {SYMBOL_TYPES}"
            )
        layers = _require(data, "layers", where)
        if not layers:
            raise SpecError(f"{where}: no layers")
        return cls(
            symbol_type,
            [
                SymbolLayer.parse(layer, f"{where}.layers[{i}]")
                for i, layer in enumerate(layers)
            ],
        )


@dataclass
class Rule:
    title: dict[str, str]
    # Field: its values, as the German files name them
    where: dict[str, list[str]]
    symbol: Symbol
    z: int | None = None

    @classmethod
    def parse(cls, data, where: str, field_name: str | None = None) -> Rule:
        if field_name is None:
            _check_keys(data, {"title", "where", "symbol", "z"}, where)
            # Without where, every feature: LayerSpec allows it alone only
            conditions = data.get("where", {})
            if not isinstance(conditions, dict) or ("where" in data and not conditions):
                raise SpecError(f"{where}.where: a mapping of fields to values")
        else:
            _check_keys(data, {"title", "value", "symbol", "z"}, where)
            conditions = {field_name: _require(data, "value", where)}
        title = _require(data, "title", where)
        if not isinstance(title, dict) or set(title) != set(TITLE_LANGUAGES):
            raise SpecError(f"{where}.title: one in each of {TITLE_LANGUAGES}")
        return cls(
            title,
            {
                str(name): [
                    str(v) for v in (values if isinstance(values, list) else [values])
                ]
                for name, values in conditions.items()
            },
            Symbol.parse(_require(data, "symbol", where), f"{where}.symbol"),
            data.get("z"),
        )


@dataclass
class Labels:
    field: str
    font: str
    size: float
    color: str = "#000000"
    # mm, white
    buffer: float = 0
    visible_from: int | None = None

    @classmethod
    def parse(cls, data, where: str) -> Labels:
        _check_keys(data, LABEL_KEYS, where)
        return cls(
            str(_require(data, "field", where)),
            str(_require(data, "font", where)),
            float(_require(data, "size", where)),
            _check_color(data.get("color", "#000000"), f"{where}.color"),
            float(data.get("buffer", 0)),
            data.get("visible_from"),
        )


@dataclass
class LayerSpec:
    table: str
    rules: list[Rule]
    labels: Labels | None = None
    opacity: float = 1.0
    reference_scale: int | None = None
    smallest_at: int | None = None
    largest_at: int | None = None

    @classmethod
    def parse(cls, table: str, data, where: str) -> LayerSpec:
        _check_keys(data, LAYER_KEYS, where)
        if "rules" in data:
            if "categories" in data or "field" in data:
                raise SpecError(f"{where}: rules, or field and categories")
            rules = [
                Rule.parse(rule, f"{where}.rules[{i}]")
                for i, rule in enumerate(data["rules"])
            ]
            # The rules are exclusive: one for every feature is the only one
            if len(rules) > 1 and any(not rule.where for rule in rules):
                raise SpecError(f"{where}.rules: a rule without where is the only one")
        else:
            field_name = str(_require(data, "field", where))
            rules = [
                Rule.parse(category, f"{where}.categories[{i}]", field_name)
                for i, category in enumerate(_require(data, "categories", where))
            ]
        if not data.get("reference_scale") and (
            data.get("smallest_at") or data.get("largest_at")
        ):
            raise SpecError(f"{where}: smallest_at and largest_at need reference_scale")
        labels = data.get("labels")
        return cls(
            table,
            rules,
            Labels.parse(labels, f"{where}.labels") if labels else None,
            float(data.get("opacity", 1.0)),
            data.get("reference_scale"),
            data.get("smallest_at"),
            data.get("largest_at"),
        )

    def fields(self) -> set[str]:
        """The fields it reads, as the German files name them"""
        names = {name for rule in self.rules for name in rule.where}
        if self.labels:
            names.add(self.labels.field)
        return names

    def values(self) -> set[str]:
        return {
            value
            for rule in self.rules
            for values in rule.where.values()
            for value in values
        }


@dataclass
class Names:
    """How the files of a language name the tables, fields and values of the
    German files"""

    tables: dict[str, str] = field(default_factory=dict)
    fields: dict[str, str] = field(default_factory=dict)
    values: dict[str, str] = field(default_factory=dict)

    @classmethod
    def parse(cls, data, where: str) -> Names:
        _check_keys(data, {"tables", "fields", "values"}, where)
        return cls(
            dict(data.get("tables", {})),
            dict(data.get("fields", {})),
            {str(k): str(v) for k, v in data.get("values", {}).items()},
        )

    def table(self, name: str) -> str:
        return self.tables.get(name, name)

    def field(self, name: str) -> str:
        return self.fields.get(name, name)

    def value(self, value: str) -> str:
        return self.values.get(value, value)


@dataclass
class StyleSpec:
    catalog: str
    collection: str
    layers: dict[str, LayerSpec]
    translations: dict[str, Names]
    path: Path | None = None

    @classmethod
    def parse(cls, data, where: str) -> StyleSpec:
        _check_keys(data, {"catalog", "collection", "translations", "layers"}, where)
        translations = data.get("translations", {})
        unknown = set(translations) - set(DATA_LANGUAGES)
        if unknown:
            raise SpecError(f"{where}.translations: languages {sorted(unknown)}")
        return cls(
            str(_require(data, "catalog", where)),
            str(_require(data, "collection", where)),
            {
                str(table): LayerSpec.parse(str(table), layer, f"{where}.{table}")
                for table, layer in _require(data, "layers", where).items()
            },
            {
                language: Names.parse(names, f"{where}.translations.{language}")
                for language, names in translations.items()
            },
        )

    def names(self, language: str) -> Names:
        """Those of the files in a language, German by default"""
        return self.translations.get(language, Names())

    def layer_of_table(self, table: str) -> tuple[LayerSpec, Names] | None:
        """The style of a table of the files, named in any language, and the
        names of its language"""
        for language in ("de", *DATA_LANGUAGES):
            names = self.names(language)
            for german, layer in self.layers.items():
                if names.table(german) == table:
                    return layer, names
        return None


def load_spec(path: Path) -> StyleSpec:
    with open(path, encoding="utf-8") as f:
        spec = StyleSpec.parse(yaml.safe_load(f), path.name)
    spec.path = path
    if (spec.catalog, spec.collection) != (path.parent.name, path.stem):
        raise SpecError(
            f"{path.name}: catalog and collection should be those of its path, "
            f"{path.parent.name}/{path.stem}"
        )
    return spec


@cache
def all_specs() -> dict[tuple[str, str], StyleSpec]:
    """The specs of styles/, by catalog and collection"""
    specs = [load_spec(path) for path in sorted(STYLES_DIR.glob("*/*.yaml"))]
    return {(spec.catalog, spec.collection): spec for spec in specs}


def spec_for(catalog_id: str, collection_id: str) -> StyleSpec | None:
    return all_specs().get((catalog_id, collection_id))
