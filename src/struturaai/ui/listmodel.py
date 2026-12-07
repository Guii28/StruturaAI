"""Modelo de lista genérico (lista de dicionários) exposto ao QML, com atualização incremental."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QPersistentModelIndex,
    Qt,
    Signal,
)


class DictListModel(QAbstractListModel):
    countChanged = Signal()

    def __init__(self, roles: list[str], key: str = "id", parent=None) -> None:
        super().__init__(parent)
        self._roles = roles
        self._role_ids = {Qt.ItemDataRole.UserRole + 1 + i: r for i, r in enumerate(roles)}
        self._key = key
        self._items: list[dict[str, Any]] = []

    # --- API Qt -----------------------------------------------------------
    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._items)):
            return None
        name = self._role_ids.get(role)
        return self._items[index.row()].get(name) if name else None

    def roleNames(self) -> dict[int, QByteArray]:
        return {k: QByteArray(v.encode()) for k, v in self._role_ids.items()}

    def _count(self) -> int:
        return len(self._items)

    count = Property(int, _count, notify=countChanged)

    # --- API Python -------------------------------------------------------
    @property
    def items(self) -> list[dict[str, Any]]:
        return self._items

    def index_of(self, key: Any) -> int:
        for i, it in enumerate(self._items):
            if it.get(self._key) == key:
                return i
        return -1

    def get(self, key: Any) -> dict[str, Any] | None:
        i = self.index_of(key)
        return self._items[i] if i >= 0 else None

    def set_items(self, items: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self._items = [dict(i) for i in items]
        self.endResetModel()
        self.countChanged.emit()

    def append(self, item: dict[str, Any]) -> None:
        self.beginInsertRows(QModelIndex(), len(self._items), len(self._items))
        self._items.append(dict(item))
        self.endInsertRows()
        self.countChanged.emit()

    def insert(self, row: int, item: dict[str, Any]) -> None:
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.insert(row, dict(item))
        self.endInsertRows()
        self.countChanged.emit()

    def update(self, key: Any, changes: dict[str, Any]) -> bool:
        i = self.index_of(key)
        if i < 0:
            return False
        self._items[i].update(changes)
        roles = [r for r, n in self._role_ids.items() if n in changes]
        idx = self.index(i)
        self.dataChanged.emit(idx, idx, roles)
        return True

    def move(self, src: int, dst: int) -> None:
        if src == dst:
            return
        self.beginMoveRows(QModelIndex(), src, src, QModelIndex(), dst if dst < src else dst + 1)
        self._items.insert(dst, self._items.pop(src))
        self.endMoveRows()

    def remove(self, key: Any) -> bool:
        i = self.index_of(key)
        if i < 0:
            return False
        self.beginRemoveRows(QModelIndex(), i, i)
        self._items.pop(i)
        self.endRemoveRows()
        self.countChanged.emit()
        return True
