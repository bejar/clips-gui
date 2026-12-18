#!/usr/bin/env python3
"""Render an SVG to a PNG using Qt (used for the AppImage icon)."""

from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(f"usage: {argv[0]} <input.svg> <output.png> <size>", file=sys.stderr)
        return 2
    source, target, size = argv[1], argv[2], int(argv[3])

    if QApplication.instance() is None:
        QApplication([])
    renderer = QSvgRenderer(source)
    if not renderer.isValid():
        print(f"could not read {source}", file=sys.stderr)
        return 1

    image = QImage(QSize(size, size), QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    if not image.save(target):
        print(f"could not write {target}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
