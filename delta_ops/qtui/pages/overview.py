"""总览页：四部门制造 + 账号队列。"""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QMimeData, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    PrimaryPushButton,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
    SwitchButton,
    TableWidget,
    getFont,
)

from delta_ops.admin import is_admin, relaunch_as_admin
from delta_ops.hotkeys import HotkeyMonitor
from delta_ops.crafting import DEPARTMENTS, DEPARTMENT_NAMES, format_timer
from delta_ops.crafting.queue import consume, next_item
from delta_ops.launcher_finder import find_launcher, is_valid_launcher
from delta_ops.models import Account
from delta_ops.runner import runnable_accounts

from ..dialogs import AccountEditDialog, BulkImportDialog, ItemSelectDialog
from ..worker import RunnerWorker


def reorder_accounts(accounts: list, source: int, target: int) -> int:
    """把 source 行移动到 target 插入点；返回新索引，-1 表示无变化。"""
    if not (0 <= source < len(accounts)):
        return -1
    target = max(0, min(target, len(accounts)))
    if target in (source, source + 1):
        return -1
    account = accounts.pop(source)
    if target > source:
        target -= 1
    target = max(0, min(target, len(accounts)))
    accounts.insert(target, account)
    return target


def _section_title(text: str) -> SubtitleLabel:
    label = SubtitleLabel(text)
    label.setFont(getFont(26, QFont.DemiBold))
    return label


class StationCard(CardWidget):
    """单个制造台：选择该部门要制造的物品。"""

    def __init__(self, department: str, item: str, on_edit, parent=None):
        super().__init__(parent)
        self.department = department
        self.setMinimumHeight(160)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)
        name = StrongBodyLabel(DEPARTMENT_NAMES[department])
        name.setFont(getFont(18, QFont.DemiBold))
        layout.addWidget(name)
        self.summary_label = BodyLabel("")
        self.summary_label.setWordWrap(True)
        self.summary_label.setFont(getFont(12))
        layout.addWidget(self.summary_label)
        edit = PushButton("选择物品")
        edit.clicked.connect(on_edit)
        layout.addWidget(edit)
        layout.addStretch(1)
        self.set_item(item)

    def set_item(self, item: str) -> None:
        self.summary_label.setText(
            f"当前物品：{item}" if item else "未选择"
        )


class AccountTable(TableWidget):
    """账号表：按住行上下拖动排序。"""

    rowMoveRequested = Signal(int, int)
    MIME = "application/x-betterdf-account-row"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_row = -1
        self._drop_target = None
        self._press_pos = None
        self._drag_enabled = True
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setDragDropOverwriteMode(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setAutoScroll(True)

    def set_drag_enabled(self, enabled: bool) -> None:
        self._drag_enabled = bool(enabled)
        self.setDragEnabled(self._drag_enabled)
        self.setAcceptDrops(self._drag_enabled)
        if not self._drag_enabled:
            self._drag_row = -1
            self._drop_target = None
            self.setState(QAbstractItemView.State.NoState)
            self.viewport().update()

    def mousePressEvent(self, event):  # noqa: N802
        self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def startDrag(self, supported_actions):  # noqa: N802
        if not self._drag_enabled:
            return
        row = self.currentRow()
        if row < 0 or row >= self.rowCount():
            return
        self._drag_row = row
        rect = self.visualRect(self.model().index(row, 0))
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(self.MIME, str(row).encode("ascii"))
        drag.setMimeData(mime)
        if rect.isValid():
            row_rect = QRect(0, rect.top(), self.viewport().width(), rect.height())
            drag.setPixmap(self.viewport().grab(row_rect))
            if self._press_pos is not None:
                drag.setHotSpot(self._press_pos - row_rect.topLeft())
        try:
            drag.exec(Qt.MoveAction)
        finally:
            # 取消/完成拖拽后一定复位，否则表格会卡在拖动状态。
            self._drag_row = -1
            self._drop_target = None
            self.setState(QAbstractItemView.State.NoState)
            self.viewport().update()

    def dragEnterEvent(self, event):  # noqa: N802
        if self._drag_enabled and event.source() is self and event.mimeData().hasFormat(self.MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def _drop_index(self, pos) -> int:
        row = self.rowAt(pos.y())
        if row < 0:
            # 空白区：上半区插到最前，下半区插到最后。
            return 0 if pos.y() < self.viewport().rect().center().y() else self.rowCount()
        rect = self.visualRect(self.model().index(row, 0))
        return row + (1 if pos.y() > rect.center().y() else 0)

    def _drop_y(self, target: int) -> int:
        if target >= self.rowCount():
            if self.rowCount() == 0:
                return self.viewport().height() // 2
            last = self.visualRect(self.model().index(self.rowCount() - 1, 0))
            return last.bottom() + 1
        return self.visualRect(self.model().index(target, 0)).top()

    def dragMoveEvent(self, event):  # noqa: N802
        if not self._drag_enabled or event.source() is not self:
            event.ignore()
            return
        try:
            pos = event.position().toPoint()
        except AttributeError:
            pos = event.pos()
        self._drop_target = self._drop_index(pos)
        self.viewport().update()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):  # noqa: N802
        self._drop_target = None
        self.viewport().update()
        super().dragLeaveEvent(event)

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self._drag_row < 0 or self._drop_target is None:
            return
        if self._drop_target in (self._drag_row, self._drag_row + 1):
            return  # 没有实际位移时不画线。
        painter = QPainter(self.viewport())
        pen = QPen(QColor("#F38CB4"))
        pen.setWidth(2)
        painter.setPen(pen)
        y = self._drop_y(self._drop_target)
        painter.drawLine(8, y, self.viewport().width() - 8, y)
        painter.end()

    def dropEvent(self, event):  # noqa: N802
        if not self._drag_enabled or event.source() is not self:
            event.ignore()
            return
        source = self._drag_row
        if source < 0 or source >= self.rowCount():
            event.ignore()
            return
        try:
            pos = event.position().toPoint()
        except AttributeError:
            pos = event.pos()
        target = self._drop_index(pos)

        # 先复位，再离开 drop 事件栈；不在当前事件里重建表格/cellWidget。
        self._drag_row = -1
        self._drop_target = None
        self.setState(QAbstractItemView.State.NoState)
        self.viewport().update()
        event.acceptProposedAction()

        if target in (source, source + 1):
            return
        QTimer.singleShot(0, lambda: self.rowMoveRequested.emit(source, target))


class OverviewPage(QWidget):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.store = app.craft_store
        self.worker: RunnerWorker | None = None
        self._live_status: dict[str, str] = {}
        self._progress_refresh_pending = False
        self.setObjectName("overviewPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(_section_title("四部门制造"), 0, Qt.AlignVCenter)
        head.addStretch(1)
        root.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        self.cards: dict[str, StationCard] = {}
        for key in DEPARTMENTS:
            card = StationCard(
                key,
                self._item(key),
                lambda _checked=False, department=key: self._select_item(department),
            )
            cards.addWidget(card, 1)
            self.cards[key] = card
        root.addLayout(cards)

        table_row = QHBoxLayout()
        table_row.setSpacing(12)
        table_row.addWidget(_section_title("账号与任务"), 0, Qt.AlignVCenter)
        table_row.addStretch(1)
        for text, slot in (
            ("批量导入 QQ", self.bulk_import),
            ("编辑", self.edit_account),
            ("新增", self.add_account),
            ("删除", self.delete_account),
        ):
            button = PrimaryPushButton(text) if text == "批量导入 QQ" else PushButton(text)
            button.clicked.connect(slot)
            table_row.addWidget(button, 0, Qt.AlignVCenter)
        root.addLayout(table_row)

        self.table = AccountTable()
        self.table.rowMoveRequested.connect(self._move_account)
        self.table.setColumnCount(9)
        self.table.setHorizontalHeaderLabels(
            ["账号", "QQ", "技术中心", "工作台", "制药台", "防具台", "状态", "下次处理", "启用"]
        )
        self.table.setBorderVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(7, QHeaderView.Stretch)
        header.setSectionResizeMode(8, QHeaderView.Fixed)
        self.table.setColumnWidth(8, 92)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setMinimumHeight(240)
        self.table.doubleClicked.connect(lambda _index: self.edit_account())
        root.addWidget(self.table, 1)

        options = QHBoxLayout()
        hint = CaptionLabel(
            "按住账号行上下拖动可调整顺序；账号从上到下执行；"
            "遇到停用账号或没有下一个账号时，整个任务结束。"
        )
        hint.setFont(getFont(12))
        hint.setTextColor("#5E6C80", "#8B9BB0")
        hint.setWordWrap(True)
        options.addWidget(hint, 1)
        root.addLayout(options)

        controls = QHBoxLayout()
        self.start_button = PrimaryPushButton("▶  开始运行脚本")
        self.start_button.setObjectName("startButton")
        self.start_button.clicked.connect(self.start_run)
        self.pause_button = PushButton("Ⅱ  暂停（F11）")
        self.pause_button.clicked.connect(self.pause_run)
        self.stop_button = PushButton("■  结束运行脚本（F12）")
        self.stop_button.clicked.connect(self.stop_run)
        for button in (self.start_button, self.pause_button, self.stop_button):
            button.setMinimumHeight(42)
            controls.addWidget(button, 1)
        root.addLayout(controls)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh)
        self._last_paused = False
        self._last_info_message = ""
        self._last_info_at = 0.0
        # 独立 50ms 线程监听 F11/F12，避免界面定时器被节流。
        self.hotkeys = HotkeyMonitor(parent=self)
        self.hotkeys.pauseRequested.connect(self.pause_run)
        self.hotkeys.stopRequested.connect(self._on_hotkey_stop)
        self.hotkeys.start()
        # 暂停徽章/按钮状态仍每 150ms 同步一次。
        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.timeout.connect(self._poll_hotkeys)
        self._hotkey_timer.start(150)
        self._set_running(False)
        self.refresh()
        self.append_log("BetterDF 已启动；请配置账号与制造物品后开始运行。")

    # ---------------------------------------------------------------- data
    def _queue(self, department: str) -> list[dict]:
        return self.app.data.settings.department_queues.get(department) or []

    def _item(self, department: str) -> str:
        return next_item(self._queue(department))

    def _consume_item(self, department: str) -> None:
        # 由后台线程调用：只改数据 + 存盘，不碰 Qt 控件。
        queue = self._queue(department)
        if consume(queue):
            # 同步旧字段，保证无界面/AUTO-MAS 兼容。
            self.app.data.settings.department_items[department] = (
                [next_item(queue)] if next_item(queue) else []
            )
            self.app.save_data()

    def _accounts(self):
        return [(account, self.store.load(account.name)) for account in self.app.data.accounts]

    def refresh(self) -> None:
        for key in DEPARTMENTS:
            self.cards[key].set_item(self._item(key))
        rows = self._accounts()
        selected_row = self.table.currentRow()
        self.table.setRowCount(len(rows))
        status_labels = {
            "crafting": "制造中",
            "idle": "空闲",
            "completed": "待领取",
            "locked": "未解锁",
            "unknown": "未运行",
        }
        for row, (account, state) in enumerate(rows):
            values = [account.name, account.identity or "—"]
            for key in DEPARTMENTS:
                department = state.get(key)
                values.append(
                    format_timer(department.remaining_seconds)
                    if department.remaining_seconds is not None
                    else status_labels.get(department.status, "未运行")
                )
            live = self._live_status.get(account.id)
            if not account.enabled:
                values.append("停用")
            elif live:
                values.append(live)
            else:
                values.append(status_labels.get(state.get("tech").status, "未运行"))
            due = next((state.get(key).due_at for key in DEPARTMENTS if state.get(key).due_at), None)
            values.append(due.strftime("%m-%d %H:%M") if due else "—")
            for column, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if column == 0:
                    item.setData(Qt.UserRole, account.id)
                self.table.setItem(row, column, item)
            switch = self.table.cellWidget(row, 8)
            if not isinstance(switch, SwitchButton):
                switch = SwitchButton(self.table)
                switch.setOnText("启用")
                switch.setOffText("停用")
                switch.setFixedWidth(78)
                switch.setToolTip("停用后不会进入队列；运行中停用会在下一个账号生效")
                switch.setChecked(account.enabled)
                switch.checkedChanged.connect(
                    lambda checked, widget=switch: self._on_switch_changed(widget, bool(checked))
                )
                self.table.setCellWidget(row, 8, switch)
            else:
                # 复用原开关，避免整张表重建时全部闪一下。
                switch.blockSignals(True)
                switch.setChecked(account.enabled)
                switch.blockSignals(False)
        if 0 <= selected_row < len(rows):
            self.table.selectRow(selected_row)

    def _selected_account(self) -> Account | None:
        row = self.table.currentRow()
        return self.app.data.accounts[row] if 0 <= row < len(self.app.data.accounts) else None

    def _after_account_change(self) -> None:
        self.app.save_data()
        self.refresh()
        self.append_log("账号配置已更新")

    # ---------------------------------------------------------------- accounts
    def add_account(self) -> None:
        account = Account(name="新账号", identity="")
        dialog = AccountEditDialog(self.window(), account, is_new=True)
        if dialog.exec() != QDialog.Accepted:
            return
        account.name = dialog.values["name"]
        account.identity = dialog.values["qq"]
        if account.name in ("", "新账号") and account.identity:
            account.name = f"账号 {account.identity[:3]}"
        self.app.data.accounts.append(account)
        self._after_account_change()

    def edit_account(self) -> None:
        account = self._selected_account()
        if account is None:
            self._info("请先选择一个账号")
            return
        dialog = AccountEditDialog(self.window(), account)
        if dialog.exec() != QDialog.Accepted:
            return
        account.name = dialog.values["name"]
        account.identity = dialog.values["qq"]
        self._after_account_change()

    def _account_for_switch(self, switch) -> Account | None:
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row, 8) is not switch:
                continue
            item = self.table.item(row, 0)
            account_id = item.data(Qt.UserRole) if item is not None else None
            return next(
                (account for account in self.app.data.accounts if account.id == account_id),
                None,
            )
        return None

    def _on_switch_changed(self, switch, checked: bool) -> None:
        account = self._account_for_switch(switch)
        if account is not None:
            self._set_enabled(account, checked)

    def _set_enabled(self, account: Account, enabled: bool) -> None:
        if account.enabled == enabled:
            return
        account.enabled = enabled
        self.app.save_data()
        self.append_log(f"{account.name} 已{'启用' if enabled else '停用'}")
        # 只更新这一行的状态文字；不要重建整张表/所有开关。
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is None or item.data(Qt.UserRole) != account.id:
                continue
            status = self.table.item(row, 6)
            if status is None:
                continue
            if not enabled:
                status.setText("停用")
            else:
                live = self._live_status.get(account.id)
                if live:
                    status.setText(live)
                else:
                    state = self.store.load(account.name)
                    labels = {
                        "crafting": "制造中",
                        "idle": "空闲",
                        "completed": "待领取",
                        "locked": "未解锁",
                        "unknown": "未运行",
                    }
                    status.setText(labels.get(state.get("tech").status, "未运行"))
            break

    def _sync_order_from_table(self) -> None:
        """开始运行前，以表格当前行顺序为准同步账号列表。"""
        by_id = {account.id: account for account in self.app.data.accounts}
        order = []
        seen = set()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            account_id = item.data(Qt.UserRole) if item is not None else None
            account = by_id.get(account_id)
            if account is not None and account.id not in seen:
                order.append(account)
                seen.add(account.id)
        if len(order) == len(self.app.data.accounts) and order != self.app.data.accounts:
            self.app.data.accounts = order
            self.app.save_data()

    def _move_account(self, source: int, target: int) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        accounts = self.app.data.accounts
        if not (0 <= source < len(accounts)):
            return
        account = accounts[source]
        index = reorder_accounts(accounts, source, target)
        if index < 0:
            return
        self.app.save_data()
        self.refresh()
        if 0 <= index < self.table.rowCount():
            self.table.selectRow(index)
            item = self.table.item(index, 0)
            if item is not None:
                self.table.scrollToItem(item)
        self.append_log(f"账号顺序已调整：{account.name}")

    def delete_account(self) -> None:
        account = self._selected_account()
        if account is None:
            self._info("请先选择一个账号")
            return
        if MessageBox("删除账号", f"确定删除 {account.name}？", self.window()).exec() != QDialog.Accepted:
            return
        self.app.data.accounts.remove(account)
        self._after_account_change()

    def _select_item(self, department: str) -> None:
        dialog = ItemSelectDialog(
            self.window(),
            department,
            DEPARTMENT_NAMES[department],
            self._item(department),
        )
        if dialog.exec() != QDialog.Accepted or dialog.item is None:
            return
        item = dialog.item.strip()
        queue = [{"name": item, "count": -1}] if item else []
        self.app.data.settings.department_queues[department] = queue
        self.app.data.settings.department_items[department] = [item] if item else []
        self.app.save_data()
        self.refresh()
        if item:
            self.append_log(f"{DEPARTMENT_NAMES[department]}制造物品：{item}")
        else:
            self.append_log(
                f"{DEPARTMENT_NAMES[department]}未选择物品，使用顶置物品"
            )

    def _info(self, message: str) -> None:
        now = time.monotonic()
        # 连点“开始”时同样的提示不叠三四个。
        if message == self._last_info_message and now - self._last_info_at < 3.0:
            return
        self._last_info_message = message
        self._last_info_at = now
        InfoBar.info("提示", message, parent=self, position=InfoBarPosition.TOP, duration=2600)

    def bulk_import(self) -> None:
        existing = {account.identity for account in self.app.data.accounts if account.identity.isdigit()}
        dialog = BulkImportDialog(self.window(), existing)
        if dialog.exec() != QDialog.Accepted:
            return
        for item in dialog.accounts:
            self.app.data.accounts.append(Account(name=item.name, identity=item.qq))
        self.app.save_data()
        self.refresh()
        InfoBar.success("导入完成", f"已导入 {len(dialog.accounts)} 个账号", parent=self, duration=2600)

    # ---------------------------------------------------------------- run control
    def start_run(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self._info("脚本正在运行")
            return
        # 先以表格当前行顺序为准，再判断“从顶部开始连续启用”的账号。
        self._sync_order_from_table()
        enabled = runnable_accounts(self.app.data)
        if not enabled:
            self._info("列表顶部没有可运行账号：请启用第一个账号，或把要运行的账号移到顶部")
            return
        launcher = (self.app.data.settings.launcher_path or "").strip()
        if not is_valid_launcher(launcher):
            found = find_launcher(launcher)
            if found:
                launcher = str(found)
                self.app.data.settings.launcher_path = launcher
            else:
                self._info("没找到三角洲官方启动器，请先在设置页自动查找或手动选择 exe")
                return
        self.app.save_data()
        if not is_admin():
            box = MessageBox(
                "需要管理员权限",
                "自动化点击需要管理员权限，否则会被 Windows 拦截。\n现在以管理员身份重启 BetterDF 吗？",
                self.window(),
            )
            if box.exec() != QDialog.Accepted:
                return
            args = ["--autostart"]
            data_dir = os.environ.get("DELTA_OPS_DATA")
            if data_dir:
                args += ["--data-dir", data_dir]
            if relaunch_as_admin(args):
                QApplication.quit()
            else:
                self._info("管理员授权已取消")
            return

        worker = RunnerWorker(
            self.app.data,
            self.app.craft_store,
            launcher,
            self._item,
            self,
            loop=False,
            item_consumer=self._consume_item,
            windows_notifier=getattr(self.app, "show_windows_notification", None),
        )
        self.worker = worker
        self._live_status.clear()
        self._last_paused = False
        worker.statusChanged.connect(self._on_status)
        worker.progress.connect(self._on_progress)
        worker.runFinished.connect(self._on_finished)
        worker.finished.connect(lambda w=worker: self._on_thread_finished(w))
        self._set_running(True)
        self.app.overlay.set_paused(False)
        self.app.overlay.set_running(True)
        self.append_log("开始运行账号队列")
        worker.start()

    def _poll_hotkeys(self) -> None:
        """每 150ms 同步真实暂停状态；F11/F12 由 HotkeyMonitor 独立线程处理。"""
        running = self.worker is not None and self.worker.isRunning()
        if not running:
            if self._last_paused:
                self._last_paused = False
                self.app.overlay.set_paused(False)
            return
        paused = bool(self.worker.paused)
        if paused != self._last_paused:
            self._last_paused = paused
            self.pause_button.setText("▶  继续（F11）" if paused else "Ⅱ  暂停（F11）")
            self.app.overlay.set_paused(paused)
            if paused:
                self.append_log("暂停指令已发送，脚本将在下一步操作前停下…")
            else:
                self.append_log("继续指令已发送，脚本即将恢复执行…")

    def _on_hotkey_stop(self) -> None:
        self.append_log("检测到 F12，结束运行")
        self.stop_run()

    def pause_run(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            self._info("当前没有正在运行的脚本")
            return
        if self.worker.paused:
            self.worker.resume()
            self.pause_button.setText("Ⅱ  暂停（F11）")
            self._info("已继续")
        else:
            self.worker.pause()
            self.pause_button.setText("▶  继续（F11）")
            self._info("已暂停")

    def stop_run(self) -> None:
        if self.worker is None or not self.worker.isRunning():
            self._info("当前没有正在运行的脚本")
            return
        self.worker.stop()
        self._last_paused = False
        self.app.overlay.set_paused(False)
        self.append_log("正在结束运行…")
        self._info("正在结束：当前动作结束后停止并退出游戏")

    def _on_status(self, level: str, message: str) -> None:
        self.app.logs.set_status(message)

    def _on_progress(self, account_id: str, phase: str, message: str) -> None:
        self._live_status[account_id] = message
        if not self._progress_refresh_pending:
            self._progress_refresh_pending = True
            QTimer.singleShot(120, self._flush_progress)

    def _flush_progress(self) -> None:
        self._progress_refresh_pending = False
        self.refresh()

    def _on_finished(self, ok: bool, summary: str) -> None:
        self.append_log(summary, "INFO" if ok else "WARNING")
        self._last_paused = False
        self.app.overlay.set_paused(False)
        self.app.overlay.set_running(False)
        self._live_status.clear()
        self._set_running(False)
        self.refresh()

    def _on_thread_finished(self, worker: RunnerWorker) -> None:
        worker.deleteLater()
        if self.worker is worker:
            self.worker = None

    def _set_running(self, running: bool) -> None:
        self.start_button.setEnabled(not running)
        self.pause_button.setEnabled(running)
        self.stop_button.setEnabled(running)
        if not running:
            self.pause_button.setText("Ⅱ  暂停（F11）")
        # 运行中禁止拖动排序：当前这轮账号序列已固定，改顺序会与“下一个账号”判断不一致。
        self.table.set_drag_enabled(not running)
        self.table.setToolTip(
            "运行中不能调整顺序"
            if running
            else "按住行上下拖动排序；顺序即运行顺序"
        )
        if running:
            self._refresh_timer.start(2000)
        else:
            self._refresh_timer.stop()

    def shutdown_worker(self) -> None:
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        if self.worker is not None and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(5000)

    def append_log(self, text: str, level: str = "INFO") -> None:
        self.app.append_log(text, level)