from PySide6.QtCore import QAbstractListModel, QModelIndex, Qt


class TrackModel(QAbstractListModel):
    KEYS = ("title", "artist", "dur", "art", "explicit", "cached")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []

    def rowCount(self, parent=None):
        return 0 if parent and parent.isValid() else len(self.rows)

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + i: key.encode() for i, key in enumerate(self.KEYS)}

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        key = role - Qt.ItemDataRole.UserRole
        return self.rows[index.row()][self.KEYS[key]] if index.isValid() and 0 <= key < len(self.KEYS) else None

    def set_row(self, i: int, row: dict):
        self.rows[i] = row
        self.dataChanged.emit(self.index(i), self.index(i))

    def update(self, rows: list[dict]):
        old, new = len(self.rows), len(rows)
        if new < old:
            self.beginRemoveRows(QModelIndex(), new, old - 1)
            del self.rows[new:]
            self.endRemoveRows()
        for i, row in enumerate(rows[:len(self.rows)]):
            if row != self.rows[i]:
                self.rows[i] = row
                self.dataChanged.emit(self.index(i), self.index(i))
        if new > old:
            self.beginInsertRows(QModelIndex(), old, new - 1)
            self.rows.extend(rows[old:])
            self.endInsertRows()
