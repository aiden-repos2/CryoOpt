"""Keep host colors, correcting only unreadable selected-text foregrounds."""

from PySide6.QtGui import QColor, QPalette


def _luminance(color: QColor) -> float:
    channels = (color.redF(), color.greenF(), color.blueF())
    linear = tuple(
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    )
    return sum(
        weight * value
        for weight, value in zip((0.2126, 0.7152, 0.0722), linear, strict=True)
    )


def readable_selection(palette: QPalette) -> QPalette:
    corrected = QPalette(palette)
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        background = _luminance(palette.color(group, QPalette.ColorRole.Highlight))
        foreground = _luminance(
            palette.color(group, QPalette.ColorRole.HighlightedText)
        )
        low, high = sorted((background, foreground))
        if (high + 0.05) / (low + 0.05) < 4.5:
            color = "#000000" if background > 0.179 else "#ffffff"
            corrected.setColor(group, QPalette.ColorRole.HighlightedText, QColor(color))
    return corrected
