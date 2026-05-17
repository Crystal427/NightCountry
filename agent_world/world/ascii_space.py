from __future__ import annotations

import string
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Coordinate:
    row: int
    col: int


class AsciiSpace:
    def __init__(self, rows: list[str]) -> None:
        if not rows:
            raise ValueError("ASCII map requires at least one row")
        widths = {len(row) for row in rows}
        if len(widths) != 1:
            raise ValueError("ASCII map rows must be equal width")
        self.rows = rows
        self.width = len(rows[0])
        self.height = len(rows)

    def parse_coordinate(self, value: str) -> Coordinate:
        if len(value) < 2 or value[0].upper() not in string.ascii_uppercase:
            raise ValueError(f"Invalid coordinate: {value}")
        row = string.ascii_uppercase.index(value[0].upper())
        # The spec labels compact map columns as 00, 02, 04... while the stored
        # JSON rows are dense strings. Convert the public coordinate label to
        # the dense string index.
        col = int(value[1:]) // 2
        if row >= self.height or col >= self.width:
            raise ValueError(f"Coordinate out of bounds: {value}")
        return Coordinate(row=row, col=col)

    def render(
        self,
        overlays: dict[tuple[int, int], str],
        hidden_coordinates: Iterable[Coordinate] = (),
    ) -> str:
        grid = [list(row) for row in self.rows]
        for coord in hidden_coordinates:
            if 0 <= coord.row < self.height and 0 <= coord.col < self.width and grid[coord.row][coord.col] == "?":
                grid[coord.row][coord.col] = "^"
        priority = {"c": 1, "n": 2, "N": 3, "@": 4, "*": 5, "!": 5}
        applied: dict[tuple[int, int], str] = {}
        for point, symbol in overlays.items():
            if point not in applied or priority.get(symbol, 0) >= priority.get(applied[point], 0):
                applied[point] = symbol
        for (row, col), symbol in applied.items():
            if 0 <= row < self.height and 0 <= col < self.width:
                grid[row][col] = symbol
        return "\n".join("".join(row) for row in grid)


def format_legend(overlaps: dict[str, list[str]]) -> list[str]:
    lines = []
    for coordinate, labels in sorted(overlaps.items()):
        if len(labels) > 1:
            lines.append(f"{coordinate}: {', '.join(labels)}")
    return lines
