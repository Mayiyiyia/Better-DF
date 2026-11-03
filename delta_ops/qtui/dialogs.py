"""通用对话框：批量导入 QQ、账号编辑。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
)
from qfluentwidgets import PrimaryPushButton, PushButton, TextEdit, isDarkTheme

from delta_ops.account_import import parse_bulk_accounts
from delta_ops.models import Account


class BulkImportDialog(QDialog):
    """BetterGI 风格批量导入对话框。"""

    def __init__(self, parent, existing_qqs: set[str]):
        super().__init__(parent)
        self.existing_qqs = existing_qqs
        self.accounts = []
        self.setWindowTitle("批量导入 QQ")
        self.resize(620, 440)
        self.setModal(True)
        dark = isDarkTheme()
        bg = "#20242B" if dark else "#F7F9FC"
        fg = "#EAF2FC" if dark else "#25344A"
        muted = "#9AA8BA" if dark else "#6B7C93"
        self.setStyleSheet(f"QDialog{{background:{bg};color:{fg};}} QLabel{{color:{fg};}}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)
        title = QLabel("账号批量导入")
        title.setStyleSheet("font-size:20px;font-weight:600;")
        layout.addWidget(title)
        hint = QLabel("每行一个账号：账号名,QQ；也可以只写 QQ。不支持密码。")
        hint.setStyleSheet(f"color:{muted};font-size:11px;")
        layout.addWidget(hint)
        self.text = TextEdit()
        self.text.setPlaceholderText("账号 01,123456789\n账号 02,987654321")
        self.text.setStyleSheet(
            f"QTextEdit{{background:{'#171C24' if dark else '#FFFFFF'};color:{fg};"
            f"border:1px solid {'#3A424D' if dark else '#D8E2EF'};border-radius:6px;"
            "font-family:'Cascadia Mono';font-size:12px;padding:8px;}"
        )
        layout.addWidget(self.text, 1)
        self.error = QLabel("")
        self.error.setStyleSheet("color:#E35D6E;font-size:11px;")
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        confirm = PrimaryPushButton("导入")
        confirm.clicked.connect(self._confirm)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

    def _confirm(self) -> None:
        result = parse_bulk_accounts(self.text.toPlainText(), self.existing_qqs)
        if not result.accounts:
            self.error.setText("；".join(result.errors) or "没有可导入的账号")
            return
        self.accounts = result.accounts
        self.accept()


class AccountEditDialog(QDialog):
    """账号编辑：只保存名称/QQ/优先级，不保存密码。"""

    def __init__(self, parent, account: Account, *, is_new: bool = False):
        super().__init__(parent)
        self.values = {}
        self.setWindowTitle("新增账号" if is_new else "编辑账号")
        self.resize(520, 330)
        self.setModal(True)
        dark = isDarkTheme()
        bg = "#20242B" if dark else "#F7F9FC"
        fg = "#EAF2FC" if dark else "#25344A"
        muted = "#9AA8BA" if dark else "#6B7C93"
        self.setStyleSheet(f"QDialog{{background:{bg};color:{fg};}} QLabel{{color:{fg};}}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)
        title = QLabel(self.windowTitle())
        title.setStyleSheet("font-size:20px;font-weight:600;")
        layout.addWidget(title)
        hint = QLabel("仅保存 QQ 用于启动器登录；程序不保存/不输入密码。")
        hint.setStyleSheet(f"color:{muted};font-size:11px;")
        layout.addWidget(hint)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)
        form.addWidget(QLabel("账号名称"), 0, 0)
        self.name_edit = QLineEdit(account.name)
        form.addWidget(self.name_edit, 0, 1)
        form.addWidget(QLabel("QQ 号"), 1, 0)
        self.qq_edit = QLineEdit(account.identity if account.identity.isdigit() else "")
        self.qq_edit.setPlaceholderText("例如 123456789")
        form.addWidget(self.qq_edit, 1, 1)
        form.addWidget(QLabel("队列优先级"), 2, 0)
        self.priority_spin = QSpinBox()
        self.priority_spin.setRange(0, 999)
        self.priority_spin.setValue(account.priority)
        form.addWidget(self.priority_spin, 2, 1)
        form.addWidget(QLabel("启用"), 3, 0)
        self.enabled_check = QCheckBox("加入自动队列")
        self.enabled_check.setChecked(account.enabled)
        form.addWidget(self.enabled_check, 3, 1)
        layout.addLayout(form)

        self.error = QLabel("")
        self.error.setStyleSheet("color:#E35D6E;font-size:11px;")
        layout.addWidget(self.error)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = PushButton("取消")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        confirm = PrimaryPushButton("保存")
        confirm.clicked.connect(self._confirm)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

    def _confirm(self) -> None:
        qq = self.qq_edit.text().strip()
        name = self.name_edit.text().strip()
        if not name:
            self.error.setText("账号名称不能为空")
            return
        if not qq.isdigit() or not (5 <= len(qq) <= 12):
            self.error.setText("QQ 号必须是 5–12 位数字")
            return
        self.values = {
            "name": name,
            "qq": qq,
            "priority": self.priority_spin.value(),
            "enabled": self.enabled_check.isChecked(),
        }
        self.accept()
