"""
/***************************************************************************
 SwissGeoDownloader
                                 A QGIS plugin
 This plugin lets you comfortably download swiss geo data.
                             -------------------
        begin                : 2021-03-14
        copyright            : (C) 2025 by Patricia Moll
        email                : pimoll.dev@gmail.com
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

import re
from datetime import datetime, timezone

from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import Qgis, QgsMessageLog

from swiss_locator.swissgeodownloader import DEBUG

MESSAGE_CATEGORY = "Swiss Geo Downloader"

# A date and time of RFC 3339, as STAC gives them, in the parts that
# datetime.fromisoformat refuses before Python 3.11: a fraction of a second of
# other than 3 or 6 digits, Z, an offset without colon
ISO_DATETIME = re.compile(
    r"(?P<date>\d{4}-\d\d-\d\d)"
    r"(?:[Tt ](?P<time>\d\d:\d\d(?::\d\d)?)(?:[.,](?P<fraction>\d+))?"
    r"(?P<offset>[Zz]|[+-]\d\d:?\d\d)?)?"
)


def translate(context, message):
    """Get the translation for a string using Qt translation API.
    We implement this ourselves since we do not inherit QObject.
    """
    return QCoreApplication.translate(context, message)


def formatCoordinate(number):
    """Format big numbers with thousand separator, swiss-style"""
    if number is None:
        return ""
    # Format big numbers with thousand separator
    elif number >= 1000:
        return f"{number:,.0f}".replace(",", "'")
    else:
        return f"{number:,.6f}"


def castToNum(formattedNum):
    """Casts formatted numbers back to floats"""
    if type(formattedNum) in [int, float]:
        return formattedNum
    try:
        num = float(formattedNum.replace("'", ""))
    except (ValueError, AttributeError):
        num = None
    return num


def filesizeFormatter(num, suffix="B"):
    """Formats data sizes to human readable units"""
    for unit in ["", "K", "M", "G", "T", "P", "E", "Z"]:
        if abs(num) < 1024.0:
            return f"{num:3.1f} {unit}{suffix}"
        num /= 1024.0
    return f"{num:.1f} Yi{suffix}"


def parseIsoDatetime(isoString: str) -> datetime:
    """Parse an ISO 8601 date and time as datetime.fromisoformat does from
    Python 3.11 on, also on Python 3.10. Raises ValueError.

    Once the plugin requires Python 3.11, drop it and ISO_DATETIME for
    datetime.fromisoformat."""
    match = ISO_DATETIME.fullmatch(isoString.strip())
    if not match:
        return datetime.fromisoformat(isoString)
    normalized = match["date"]
    if match["time"]:
        normalized += f"T{match['time']}"
    if match["fraction"]:
        normalized += f".{match['fraction'][:6]:0<6}"
    offset = match["offset"]
    if offset:
        if offset in ("Z", "z"):
            offset = "+00:00"
        elif ":" not in offset:
            offset = f"{offset[:3]}:{offset[3:]}"
        normalized += offset
    return datetime.fromisoformat(normalized)


def getDateFromIsoString(isoString, formatted=True):
    """Translate an ISO date string to the date as written, or to a naive
    datetime in UTC: with an offset or without, the datetimes compare."""
    dt = parseIsoDatetime(isoString)
    if formatted:
        return dt.strftime("%Y-%m-%d")
    if dt.tzinfo:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def log(msg, level=Qgis.MessageLevel.Info, debugMsg=False):
    if debugMsg:
        if not DEBUG:
            return
        msg = f"DEBUG {msg}"
    QgsMessageLog.logMessage(str(msg), MESSAGE_CATEGORY, level)
