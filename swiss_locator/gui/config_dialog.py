"""
/***************************************************************************

                                 QgisLocator

                             -------------------
        begin                : 2018-05-03
        copyright            : (C) 2018 by Denis Rouzaud
        email                : denis@opengis.ch
        git sha              : $Format:%H$
 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""

import os

from qgis.PyQt.QtCore import Qt, pyqtSlot
from qgis.PyQt.QtWidgets import (
    QDialog,
    QTableWidgetItem,
    QAbstractItemView,
    QComboBox,
    QSpinBox,
    QWidget,
)
from qgis.PyQt.uic import loadUiType
from qgis.core import Qgis, QgsLocatorFilter
from qgis.gui import (
    QgsSettingsStringComboBoxWrapper,
    QgsSettingsBoolCheckBoxWrapper,
    QgsSettingsEnumEditorWidgetWrapper,
    QgsSettingsEditorWidgetWrapper,
    QgsSettingsIntegerSpinBoxWrapper,
)

from .local_catalogs_widget import LocalCatalogsWidget
from .qtwebkit_conf import with_qt_web_kit
from ..core.filters.filter_type import FilterType
from ..core.language import get_language
from ..core.parameters import AVAILABLE_LANGUAGES
from ..core.settings import Settings
from ..map_geo_admin.layers import searchable_layers

DialogUi, _ = loadUiType(os.path.join(os.path.dirname(__file__), "../ui/config.ui"))


class ConfigDialog(QDialog, DialogUi):
    def accept(self):
        for wrapper in self.wrappers:
            wrapper.setSettingFromWidget()

        # feature_search_restrict is a checkable QGroupBox, not a QCheckBox,
        # so it cannot use QgsSettingsBoolCheckBoxWrapper on QGIS < 4.0
        if Qgis.QGIS_VERSION_INT < 39900:
            self.settings.feature_search_restrict.setValue(
                self.feature_search_restrict.isChecked()
            )

        layers_list = []
        for r in range(self.feature_search_layers_list.rowCount()):
            item = self.feature_search_layers_list.item(r, 0)
            if item.checkState() == Qt.CheckState.Checked:
                layers_list.append(item.text())
        self.settings.feature_search_layers_list.setValue(layers_list)
        self.settings.stac_local_catalogs.setValue(self.local_catalogs.catalog_ids())
        super().accept()

    def __init__(self, parent=None):
        self.settings = Settings()
        QDialog.__init__(self, parent)
        self.setupUi(self)
        self.wrappers: [QgsSettingsEditorWidgetWrapper] = []

        self.lang.addItem(
            self.tr("use the application locale, defaults to English"), ""
        )
        for key, val in AVAILABLE_LANGUAGES.items():
            self.lang.addItem(key, val)

        self.wrappers.append(
            QgsSettingsStringComboBoxWrapper(
                self.lang,
                self.settings.lang,
                QgsSettingsStringComboBoxWrapper.Mode.Data,
            )
        )

        self.wrappers.append(
            QgsSettingsBoolCheckBoxWrapper(
                self.layers_include_opendataswiss,
                self.settings.layers_include_opendataswiss,
            )
        )
        # feature_search_restrict is a checkable QGroupBox, not a QCheckBox.
        # QgsSettingsBoolGroupBoxWrapper is available from QGIS 4.0 onwards.
        if Qgis.QGIS_VERSION_INT >= 39900:
            from qgis.gui import QgsSettingsBoolGroupBoxWrapper

            self.wrappers.append(
                QgsSettingsBoolGroupBoxWrapper(
                    self.feature_search_restrict,
                    self.settings.feature_search_restrict,
                )
            )
        else:
            self.feature_search_restrict.setChecked(
                self.settings.feature_search_restrict.value()
            )

        display_strings = {
            QgsLocatorFilter.Priority.Highest: self.tr("Highest"),
            QgsLocatorFilter.Priority.High: self.tr("High"),
            QgsLocatorFilter.Priority.Medium: self.tr("Medium"),
            QgsLocatorFilter.Priority.Low: self.tr("Low"),
            QgsLocatorFilter.Priority.Lowest: self.tr("Lowest"),
        }

        for filter_type in FilterType:
            cb = self.findChild(QComboBox, f"{filter_type.value}_priority")
            if cb is not None:  # Some filters might not have a config dialog
                ew = QgsSettingsEnumEditorWidgetWrapper(
                    editor=cb,
                    setting=self.settings.filters[filter_type.value]["priority"],
                    displayStrings=display_strings,
                )
                self.wrappers.append(ew)

            sb = self.findChild(QSpinBox, f"{filter_type.value}_limit")
            if sb is not None:
                sbw = QgsSettingsIntegerSpinBoxWrapper(
                    sb, self.settings.filters[filter_type.value]["limit"]
                )
                self.wrappers.append(sbw)

        sb_stac = self.findChild(QSpinBox, "stac_limit_files_per_result")
        if sb_stac is not None:
            sbw_stac = QgsSettingsIntegerSpinBoxWrapper(
                sb_stac,
                self.settings.filters[FilterType.STAC.value]["limit_files_per_result"],
            )
            self.wrappers.append(sbw_stac)
        stac_settings = self.settings.filters[FilterType.STAC.value]
        self.wrappers.append(
            QgsSettingsBoolCheckBoxWrapper(
                self.stac_stream_as_virtual_raster,
                stac_settings["stream_as_virtual_raster"],
            )
        )
        self.wrappers.append(
            QgsSettingsBoolCheckBoxWrapper(
                self.stac_virtual_raster_next_to_project,
                stac_settings["virtual_raster_next_to_project"],
            )
        )
        # Where the virtual raster is saved, if there is one
        self.stac_virtual_raster_next_to_project.setEnabled(
            self.stac_stream_as_virtual_raster.isChecked()
        )
        self.stac_stream_as_virtual_raster.toggled.connect(
            self.stac_virtual_raster_next_to_project.setEnabled
        )

        self.local_catalogs = LocalCatalogsWidget(self.stac_local_catalogs_group)
        self.local_catalogs.set_catalog_ids(self.settings.stac_local_catalogs.value())
        self.stac_local_catalogs_layout.addWidget(self.local_catalogs)

        self.search_line_edit.textChanged.connect(self.filter_rows)
        self.select_all_button.pressed.connect(self.select_all)
        self.unselect_all_button.pressed.connect(lambda: self.select_all(False))

        lang = get_language()
        layers = searchable_layers(lang)
        self.feature_search_layers_list.setRowCount(len(layers))
        self.feature_search_layers_list.setColumnCount(2)
        self.feature_search_layers_list.setHorizontalHeaderLabels(
            (self.tr("Layer"), self.tr("Description"))
        )
        self.feature_search_layers_list.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.feature_search_layers_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        r = 0
        layers_list = self.settings.feature_search_layers_list.value()
        for layer, description in layers.items():
            item = QTableWidgetItem(layer)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            checked = layer in layers_list
            item.setCheckState(
                Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            )
            self.feature_search_layers_list.setItem(r, 0, item)
            self.feature_search_layers_list.setItem(r, 1, QTableWidgetItem(description))
            r += 1
        self.feature_search_layers_list.horizontalHeader().setStretchLastSection(True)
        self.feature_search_layers_list.resizeColumnsToContents()

        if not with_qt_web_kit():
            self.show_map_tip.setEnabled(False)
            self.show_map_tip.setToolTip(
                self.tr("You need to install QtWebKit to use map tips.")
            )
        else:
            self.wrappers.append(
                QgsSettingsBoolCheckBoxWrapper(
                    self.show_map_tip, self.settings.show_map_tip
                )
            )

    def set_current_tab(self, filter_type: FilterType):
        self.tabWidget.setCurrentWidget(
            self.tabWidget.findChild(QWidget, filter_type.value)
        )

    def select_all(self, select: bool = True):
        for r in range(self.feature_search_layers_list.rowCount()):
            item = self.feature_search_layers_list.item(r, 0)
            item.setCheckState(
                Qt.CheckState.Checked if select else Qt.CheckState.Unchecked
            )

    @pyqtSlot(str)
    def filter_rows(self, text: str):
        if text:
            items = self.feature_search_layers_list.findItems(
                text, Qt.MatchFlag.MatchContains
            )
            print(text)
            print(len(items))
            shown_rows = []
            for item in items:
                shown_rows.append(item.row())
            shown_rows = list(set(shown_rows))
            for r in range(self.feature_search_layers_list.rowCount()):
                self.feature_search_layers_list.setRowHidden(r, r not in shown_rows)
        else:
            for r in range(self.feature_search_layers_list.rowCount()):
                self.feature_search_layers_list.setRowHidden(r, False)
