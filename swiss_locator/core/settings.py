# -----------------------------------------------------------
#
# QGIS Swiss Locator Plugin
# Copyright (C) 2018 Denis Rouzaud
#
# -----------------------------------------------------------
#
# licensed under the terms of GNU GPL 2
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this program; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# ---------------------------------------------------------------------

from qgis.core import (
    QgsLocatorFilter,
    QgsSettingsTree,
    QgsSettingsEntryBool,
    QgsSettingsEntryEnumFlag,
    QgsSettingsEntryString,
    QgsSettingsEntryInteger,
    QgsSettingsEntryStringList,
)

from swiss_locator.core.filters.filter_type import FilterType

PLUGIN_NAME = "swiss_locator_plugin"


class Settings:
    instance = None

    def __new__(cls):
        if cls.instance is None:
            cls.instance = super().__new__(cls)

            settings_node = QgsSettingsTree.createPluginTreeNode(pluginName=PLUGIN_NAME)

            cls.lang = QgsSettingsEntryString("lang", settings_node, "")
            cls.show_map_tip = QgsSettingsEntryBool(
                "show_map_tip", settings_node, False
            )
            cls.feature_search_restrict = QgsSettingsEntryBool(
                "feature_search_restrict", settings_node, False
            )
            cls.layers_include_opendataswiss = QgsSettingsEntryBool(
                "layers_include_opendataswiss", settings_node, True
            )
            cls.feature_search_layers_list = QgsSettingsEntryStringList(
                "feature_search_layers_list", settings_node, []
            )
            # The ids of the local STAC catalogs searched, see LOCAL_STAC_CATALOGS
            cls.stac_local_catalogs = QgsSettingsEntryStringList(
                "stac_local_catalogs", settings_node, []
            )
            # The version of the welcome dialog last shown, see WelcomeDialog
            cls.welcome_dialog_version = QgsSettingsEntryInteger(
                "welcome_dialog_version", settings_node, 0
            )

            filters = {
                FilterType.Location.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.Location.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.Highest,
                    ),
                    "limit": QgsSettingsEntryInteger(
                        f"{FilterType.Location.value}_limit", settings_node, 8
                    ),
                },
                FilterType.WMTS.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.WMTS.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.Medium,
                    ),
                    "limit": QgsSettingsEntryInteger(
                        f"{FilterType.WMTS.value}_limit", settings_node, 8
                    ),
                },
                FilterType.VectorTiles.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.VectorTiles.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.Highest,
                    ),
                    "limit": QgsSettingsEntryInteger(
                        f"{FilterType.VectorTiles.value}_limit", settings_node, 8
                    ),
                },
                FilterType.Scene3D.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.Scene3D.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.Medium,
                    ),
                },
                FilterType.Feature.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.Feature.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.High,
                    ),
                    "limit": QgsSettingsEntryInteger(
                        f"{FilterType.Feature.value}_limit", settings_node, 8
                    ),
                },
                FilterType.Layers.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.Layers.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.High,
                    ),
                    "limit": QgsSettingsEntryInteger(
                        f"{FilterType.Layers.value}_limit", settings_node, 5
                    ),
                },
                FilterType.STAC.value: {
                    "priority": QgsSettingsEntryEnumFlag(
                        f"{FilterType.STAC.value}_priority",
                        settings_node,
                        QgsLocatorFilter.Priority.Low,
                    ),
                    "limit": QgsSettingsEntryInteger(
                        f"{FilterType.STAC.value}_limit", settings_node, 5
                    ),
                    "limit_files_per_result": QgsSettingsEntryInteger(
                        f"{FilterType.STAC.value}_limit_files_per_result",
                        settings_node,
                        5,
                    ),
                    # The raster files of the map extent streamed from the
                    #  right-click menu of a collection, as a single layer
                    "stream_as_virtual_raster": QgsSettingsEntryBool(
                        f"{FilterType.STAC.value}_stream_as_virtual_raster",
                        settings_node,
                        True,
                    ),
                    # That virtual raster saved next to the project without
                    #  asking, once the project is saved
                    "virtual_raster_next_to_project": QgsSettingsEntryBool(
                        f"{FilterType.STAC.value}_virtual_raster_next_to_project",
                        settings_node,
                        True,
                    ),
                },
            }
            cls.filters = filters

        return cls.instance
