"""总览页：四部门制造 + 账号队列。"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CardWidget,
    InfoBar,
    InfoBarPosition,
    PrimaryPushButton,
    PushButton,
    TableWidget,
)

from delta_ops.crafting import DEFAULT_ITEMS, DEPARTMENTS, DEPARTMENT_NAMES, format_timer
from delta_ops.models import Account
from delta_ops.queue_control import request as queue_request

from ..dialogs import AccountEditDialog, BulkImportDialog


class StationCard(CardWidget):
    """单个制造台：只负责“选择要制造的物品”。"""

    def __init__(self, department: str, item: str, on_change, parent=None):
        super().__init__(parent)
        self.department = department
        self.setMinimumHeight(150)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(7)
        name = QLabel(DEPARTMENT_NAMES[department])
        name.setStyleSheet("font-size:18px;font-weight:600;")
        layout.addWidget(name)
        caption = QLabel("制造物品（手动输入游戏内名称）")
        caption.setStyleSheet("font-size:11px;color:#8B9BB0;")
        layout.addWidget(caption)
        self.edit = QLineEdit(item or DEFAULT_ITEMS[department])
        self.edit.setPlaceholderText("输入游戏里显示的物品名称")
        self.edit.setClearButtonEnabled(True)
        self.edit.setMinimumHeight(34)
        self.edit.setStyleSheet("font-size:13px;padding:4px 8px;")
        self.edit.editingFinished.connect(lambda: on_change(self.edit.text().strip()))
        layout.addWidget(self.edit)
        hint = QLabel("输入后点空白处自动保存；OCR 会用这段文字找物品")
        hint.setStyleSheet("font-size:10px;color:#7F8EA3;")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch(1)

    def set_item(self, item: str) -> None:
        if self.edit.hasFocus():
            return
        self.edit.blockSignals(True)
        self.edit.setText(item or DEFAULT_ITEMS[self.department])
        self.edit.blockSignals(False)


class OverviewPage(QWidget):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.store = app.craft_store
        self.setObjectName("overviewPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(12)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("总览")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = QLabel("四部门制造 · 账号队列 · 自动模式")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles, 1)
        root.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.cards: dict[str, StationCard] = {}
        for key in DEPARTMENTS:
            card = StationCard(
                key,
                DEFAULT_ITEMS[key],
                lambda text, department=key: self._save_item(department, text),
            )
            cards.addWidget(card, 1)
            self.cards[key] = card
        root.addLayout(cards)

        table_row = QHBoxLayout()
        label = QLabel("账号与任务")
        label.setObjectName("sectionTitle")
        table_row.addWidget(label, 1)
        for text, slot in (
            ("批量导入 QQ", self.bulk_import),
            ("新增", self.add_account),
            ("编辑", self.edit_account),
            ("启停", self.toggle_account),
            ("删除", self.delete_account),
            ("流程编辑", lambda: self.app.switchTo(self.app.flow_editor)),
        ):
            button = PrimaryPushButton(text) if text == "批量导入 QQ" else PushButton(text)
            button.clicked.connect(slot)
            table_row.addWidget(button)
        root.addLayout(table_row)

        self.table = TableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels(
            ["账号", "QQ", "技术中心", "工作台", "制药台", "防具台", "状态", "下次处理"]
        )
        self.table.setBorderVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(300)
        self.table.doubleClicked.connect(lambda _index: self.edit_account())
        root.addWidget(self.table, 1)

        controls = QHBoxLayout()
        start = PrimaryPushButton("▶  开始运行脚本")
        start.setObjectName("startButton")
        start.clicked.connect(self.start_run)
        pause = PushButton("Ⅱ  暂停")
        pause.clicked.connect(self.pause_run)
        stop = PushButton("■  结束运行脚本")
        stop.clicked.connect(self.stop_run)
        for button in (start, pause, stop):
            button.setMinimumHeight(42)
            controls.addWidget(button, 1)
        root.addLayout(controls)

        self.refresh()
        self.append_log("Qt 总览已启动；等待账号配置与运行队列。")

    def _accounts(self):
        """所有账号，停用账号也显示，避免首页和账号管理不一致。"""
        return [(account, self.store.load(account.name)) for account in self.app.data.accounts]

    def refresh(self) -> None:
        rows = self._accounts()
        enabled = [state for account, state in rows if account.enabled]
        selected = enabled[0] if enabled else (rows[0][1] if rows else None)
        if selected is not None:
            for key in DEPARTMENTS:
                spec = selected.plan.specs.get(key)
                self.cards[key].set_item(spec.item if spec else DEFAULT_ITEMS[key])
        self.table.setRowCount(len(rows))
        status_labels = {"crafting": "制造中", "idle": "空闲", "completed": "待领取", "unknown": "未运行"}
        for row, (account, state) in enumerate(rows):
            values = [account.name, account.identity or "—"]
            for key in DEPARTMENTS:
                department = state.get(key)
                values.append(
                    format_timer(department.remaining_seconds)
                    if department.remaining_seconds is not None
                    else status_labels.get(department.status, "未运行")
                )
            values.append(
                status_labels.get(state.get("tech").status, "未运行")
                if account.enabled
                else "停用"
            )
            due = next((state.get(key).due_at for key in DEPARTMENTS if state.get(key).due_at), None)
            values.append(due.strftime("%m-%d %H:%M") if due else "—")
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(str(value)))

    def _selected_account(self) -> Account | None:
        row = self.table.currentRow()
        return self.app.data.accounts[row] if 0 <= row < len(self.app.data.accounts) else None

    def _after_account_change(self) -> None:
        self.app.save_data()
        self.refresh()
        self.append_log("账号配置已更新")

    def add_account(self) -> None:
        account = Account(name="新账号", identity="", task_id=self.app.data.selected_task_id)
        dialog = AccountEditDialog(self, account, is_new=True)
        if dialog.exec() != QDialog.Accepted:
            return
        account.name = dialog.values["name"]
        account.identity = dialog.values["qq"]
        account.priority = dialog.values["priority"]
        account.enabled = dialog.values["enabled"]
        self.app.data.accounts.append(account)
        self._after_account_change()

    def edit_account(self) -> None:
        account = self._selected_account()
        if account is None:
            self._info("请先选择一个账号")
            return
        dialog = AccountEditDialog(self, account)
        if dialog.exec() != QDialog.Accepted:
            return
        account.name = dialog.values["name"]
        account.identity = dialog.values["qq"]
        account.priority = dialog.values["priority"]
        account.enabled = dialog.values["enabled"]
        self._after_account_change()

    def toggle_account(self) -> None:
        account = self._selected_account()
        if account is None:
            self._info("请先选择一个账号")
            return
        account.enabled = not account.enabled
        self._after_account_change()

    def delete_account(self) -> None:
        account = self._selected_account()
        if account is None:
            self._info("请先选择一个账号")
            return
        if QMessageBox.question(self, "删除账号", f"确定删除 {account.name}？") != QMessageBox.Yes:
            return
        self.app.data.accounts.remove(account)
        self._after_account_change()

    def _save_item(self, department: str, item: str) -> None:
        rows = self._accounts()
        enabled = [(account, state) for account, state in rows if account.enabled]
        if not enabled and not rows:
            return
        account, state = (enabled or rows)[0]
        spec = state.plan.specs.get(department)
        if spec is None:
            return
        spec.item = item
        self.store.save(account.name, state)

    def _info(self, message: str) -> None:
        InfoBar.info("提示", message, parent=self, position=InfoBarPosition.TOP, duration=2600)

    def bulk_import(self) -> None:
        existing = {account.identity for account in self.app.data.accounts if account.identity.isdigit()}
        dialog = BulkImportDialog(self, existing)
        if dialog.exec() != QDialog.Accepted:
            return
        for item in dialog.accounts:
            self.app.data.accounts.append(
                Account(name=item.name, identity=item.qq, task_id=self.app.data.selected_task_id)
            )
        self.app.save_data()
        self.refresh()
        InfoBar.success("导入完成", f"已导入 {len(dialog.accounts)} 个账号", parent=self, duration=2600)

    def start_run(self) -> None:
        candidates = [
            Path.home() / "OneDrive" / "Desktop" / "一键运行五账号.bat",
            Path.home() / "Desktop" / "一键运行五账号.bat",
        ]
        target = next((path for path in candidates if path.exists()), None)
        if target is None:
            self._info("找不到一键运行五账号.bat")
            return
        queue_request("run")
        self.append_log("启动五账号队列，请在弹出的 UAC 点“是”。")
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def pause_run(self) -> None:
        queue_request("pause")
        self.append_log("已发送暂停请求：当前账号完成后暂停")
        self._info("已暂停：当前账号完成后停止进入下一个")

    def stop_run(self) -> None:
        queue_request("stop")
        self.append_log("已发送结束请求：当前账号完成后结束")
        self._info("已结束：当前账号完成后停止队列")

    def append_log(self, text: str) -> None:
        logs = getattr(self.app, "logs", None)
        if logs is not None:
            logs.append_log(text)
