"""The queue control: the queue's name, the position ``n / N``, previous and next, and a search box.

The control only shows the position and asks for a new one with ``positionRequested``; the window
decides what moving to a song means (for example, asking about unsaved changes, once editing exists).
"""

from PySide6.QtCore import QModelIndex, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFont, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QCompleter, QHBoxLayout, QLabel, QLineEdit, QStyle, QToolButton, QVBoxLayout, QWidget

from itunes_tools.common.widgets.icons import text_colored_icon
from itunes_tools.librarian.song_queue import SongQueue, entry_artist, entry_title

PositionRole = Qt.ItemDataRole.UserRole
"""Search entries carry their song's position in the queue (0-based) in this role."""

SEARCH_BOX_WIDTH = 320
MAX_VISIBLE_SEARCH_RESULTS = 15


class QueueControl(QWidget):
    """Shows where the user is in the queue and lets them move to the previous, next or a searched song."""

    positionRequested = Signal(int)
    """The user asked to show the song at this 0-based position."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._song_count = 0
        self._position = 0

        self._name_label = QLabel()
        self._name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_font = QFont(self._name_label.font())
        name_font.setBold(True)
        name_font.setPointSizeF(name_font.pointSizeF() * 1.2)
        self._name_label.setFont(name_font)

        self._previous_button = self._create_button("Previous song", QStyle.StandardPixmap.SP_ArrowBack)
        self._previous_button.clicked.connect(self._on_previous_clicked)
        self._next_button = self._create_button("Next song", QStyle.StandardPixmap.SP_ArrowForward)
        self._next_button.clicked.connect(self._on_next_clicked)
        self._position_label = QLabel()

        # The search box offers matching songs as the user types; choosing one jumps to it.
        self._search_model = QStandardItemModel(self)
        completer = QCompleter(self._search_model, self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setMaxVisibleItems(MAX_VISIBLE_SEARCH_RESULTS)
        # activated is overloaded (str and QModelIndex); the index carries the song's position.
        completer.activated[QModelIndex].connect(self._on_search_result_activated)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("Jump to song…")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.setFixedWidth(SEARCH_BOX_WIDTH)
        self._search_edit.setCompleter(completer)

        navigation = QHBoxLayout()
        navigation.addStretch()
        navigation.addWidget(self._previous_button)
        navigation.addWidget(self._position_label)
        navigation.addWidget(self._search_edit)
        navigation.addWidget(self._next_button)
        navigation.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(self._name_label)
        layout.addLayout(navigation)

        self.set_queue(None)

    def set_queue(self, queue: SongQueue | None) -> None:
        """Show a new queue at its first song, or an empty control when ``queue`` is ``None``."""
        self._search_model.clear()
        self._search_edit.clear()
        if queue is None:
            self._name_label.setText("No queue loaded")
            self._song_count = 0
        else:
            self._name_label.setText(f"{queue.name} ({queue.kind})")
            self._song_count = len(queue.songs)
            for position, entry in enumerate(queue.songs):
                item = QStandardItem(f"{position + 1}. {entry_title(entry)} – {entry_artist(entry)}")
                item.setData(position, PositionRole)
                self._search_model.appendRow(item)
        self._search_edit.setEnabled(self._song_count > 0)
        self.set_position(0)

    def set_position(self, position: int) -> None:
        """Show that the song at 0-based ``position`` is the current one."""
        self._position = position
        if self._song_count == 0:
            self._position_label.setText("0 / 0")
        else:
            self._position_label.setText(f"{position + 1} / {self._song_count}")
        self._previous_button.setEnabled(position > 0)
        self._next_button.setEnabled(position < self._song_count - 1)

    def _create_button(self, tooltip: str, icon: QStyle.StandardPixmap) -> QToolButton:
        button = QToolButton()
        button.setIcon(text_colored_icon(self.style(), self.palette(), icon))
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        return button

    @Slot()
    def _on_previous_clicked(self) -> None:
        self.positionRequested.emit(self._position - 1)

    @Slot()
    def _on_next_clicked(self) -> None:
        self.positionRequested.emit(self._position + 1)

    @Slot(QModelIndex)
    def _on_search_result_activated(self, index: QModelIndex) -> None:
        # The completer puts the chosen text into the box after this signal; clear it afterwards.
        QTimer.singleShot(0, self._search_edit.clear)
        self.positionRequested.emit(index.data(PositionRole))
