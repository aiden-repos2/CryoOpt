from PySide6.QtGui import QAccessible, QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget


def interface(widget: QWidget, role: QAccessible.Role) -> None:
    accessible = QAccessible.queryAccessibleInterface(widget)
    assert accessible is not None and accessible.isValid()
    assert accessible.role() == role
    assert accessible.text(QAccessible.Text.Name)
    assert bool(accessible.state().disabled) == (not widget.isEnabled())


def assert_palette_retained(actual: QPalette, expected: QPalette) -> None:
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for role in QPalette.ColorRole:
            if role not in (
                QPalette.ColorRole.HighlightedText,
                QPalette.ColorRole.NColorRoles,
            ):
                assert actual.color(group, role) == expected.color(group, role)


def contrast(first: QColor, second: QColor) -> float:
    def luminance(color: QColor) -> float:
        channels = (color.red() / 255, color.green() / 255, color.blue() / 255)
        linear = tuple(
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in channels
        )
        return sum(
            weight * value
            for weight, value in zip((0.2126, 0.7152, 0.0722), linear, strict=True)
        )

    values = sorted((luminance(first), luminance(second)))
    return (values[1] + 0.05) / (values[0] + 0.05)


def palette(theme: str) -> QPalette:
    result = QApplication.palette()
    if theme == "dark":
        for role, color in (
            (QPalette.ColorRole.Window, "#252525"),
            (QPalette.ColorRole.Base, "#1e1e1e"),
            (QPalette.ColorRole.AlternateBase, "#303030"),
            (QPalette.ColorRole.Button, "#333333"),
            (QPalette.ColorRole.WindowText, "#eeeeee"),
            (QPalette.ColorRole.Text, "#eeeeee"),
            (QPalette.ColorRole.ButtonText, "#eeeeee"),
            (QPalette.ColorRole.PlaceholderText, "#aaaaaa"),
            (QPalette.ColorRole.Highlight, "#365f99"),
            (QPalette.ColorRole.HighlightedText, "#ffffff"),
        ):
            result.setColor(role, QColor(color))
    return result
