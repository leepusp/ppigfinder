"""Width-adaptive toolbars for the classic protocol views.

Keep controls and their signals intact. A narrow panel wraps whole logical
groups rather than squeezing individual widget captions. At wider sizes the
groups return to the original left-to-right order.
"""

try:
    from PyQt6.QtCore import Qt, QSize, QRect, QPoint, QEvent, QTimer
    from PyQt6.QtWidgets import QLayout, QHBoxLayout, QWidget, QSizePolicy
except ImportError:
    from PyQt5.QtCore import Qt, QSize, QRect, QPoint, QEvent, QTimer
    from PyQt5.QtWidgets import QLayout, QHBoxLayout, QWidget, QSizePolicy


class WrappingLayout(QLayout):
    """A left-aligned flow of indivisible control groups, with height for width."""

    def __init__(self, parent=None, spacing=4):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < self.count() else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < self.count() else None

    def expandingDirections(self):
        return Qt.Orientation(0) if hasattr(Qt, "Orientation") else Qt.Orientations()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, True)

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.sizeHint())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(),
                            margins.top() + margins.bottom())

    def sizeHint(self):
        items = [i.sizeHint() for i in self._items if not i.isEmpty()]
        if not items:
            return QSize()
        margins = self.contentsMargins()
        return QSize(sum(i.width() for i in items) + self.spacing() * (len(items) - 1)
                     + margins.left() + margins.right(),
                     max(i.height() for i in items) + margins.top() + margins.bottom())

    def _arrange(self, rect, apply):
        m = self.contentsMargins()
        inner = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y = inner.x(), inner.y()
        row_height = 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint().expandedTo(item.minimumSize())
            if x > inner.x() and x + hint.width() > inner.x() + inner.width():
                x = inner.x()
                y += row_height + self.spacing()
                row_height = 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.spacing()
            row_height = max(row_height, hint.height())
        return y - rect.y() + row_height + m.bottom()


class WrappingToolbar(QWidget):
    """Reserve the wrapped height even when embedded in a QSplitter."""

    def __init__(self, spacing=4):
        super().__init__()
        self.flow = WrappingLayout(self, spacing)
        policy_type = getattr(QSizePolicy, "Policy", QSizePolicy)
        policy = QSizePolicy(policy_type.Expanding, policy_type.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _reserve_height(self):
        # Retain full control heights at the current pane width rather than
        # letting a vertical splitter compress them into overlapping rows.
        height = self.flow.heightForWidth(max(1, self.width()))
        if self.minimumHeight() != height:
            self.setMinimumHeight(height)
            self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reserve_height()

    def event(self, event):
        try:
            result = super().event(event)
            if hasattr(self, "flow") and event.type() == getattr(QEvent, "Type", QEvent).LayoutRequest:
                self._reserve_height()
            return result
        except RuntimeError:
            # A late event can reach the toolbar after Qt already deleted its
            # C++ object (window closing). PyQt would abort the whole program
            # on an exception inside an event handler, so ignore it.
            return False


def wrap_toolbar(row, groups=None):
    """Transfer a not-yet-installed QHBoxLayout into a wrapping toolbar.

    Group sizes count real controls, excluding spacer/stretch items. Nested
    layouts (e.g. legend swatch + label) are also supported as one item.
    """
    spacing = max(2, row.spacing())
    items = []
    while row.count():
        item = row.takeAt(0)
        if item.widget() is not None or item.layout() is not None:
            items.append(item)

    groups = tuple(groups) if groups is not None else (1,) * len(items)
    if sum(groups) != len(items) or any(size < 1 for size in groups):
        raise ValueError("Toolbar groups must cover every control exactly once")

    toolbar = WrappingToolbar(spacing)
    cursor = 0
    for size in groups:
        entries = items[cursor:cursor + size]
        cursor += size
        if size == 1 and entries[0].widget() is not None:
            toolbar.flow.addWidget(entries[0].widget())
            continue
        group = QWidget()
        layout = QHBoxLayout(group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(spacing)
        for entry in entries:
            if entry.widget() is not None:
                layout.addWidget(entry.widget())
            else:
                layout.addLayout(entry.layout())
        toolbar.flow.addWidget(group)
    return toolbar


def keep_header_captions_visible(table, preferred_widths):
    """Keep user-resizable columns and sorting; size initial widths for headers."""
    widths = tuple(preferred_widths)

    def apply_initial_widths():
        # Recheck once after application fonts/styles have been polished. Never
        # resize to cell contents (which would scan every scientific result).
        try:
            table.ensurePolished()
            header = table.horizontalHeader()
            header.ensurePolished()
            for index, width in enumerate(widths):
                table.setColumnWidth(index, max(
                    width, header.sectionSizeHint(index) + 16,
                    table.columnWidth(index),
                ))
        except RuntimeError:
            # The window may have closed before a queued initial resize.
            return

    apply_initial_widths()
    QTimer.singleShot(0, apply_initial_widths)
