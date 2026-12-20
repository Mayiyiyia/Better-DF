"""通用对话框：批量导入 QQ、账号编辑、部门物品选择。

全部使用 qfluentwidgets 的 MessageBoxBase，和主界面保持同一套 Fluent 风格：
无原生标题栏、深色/浅色跟随主题、按钮风格统一。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    LineEdit,
    ListWidget,
    MessageBoxBase,
    PushButton,
    SubtitleLabel,
    TextEdit,
)

from delta_ops.account_import import parse_bulk_accounts
from delta_ops.crafting.delta_flow import load_item_names
from delta_ops.models import Account


def _error_label() -> QLabel:
    label = QLabel("")
    label.setStyleSheet("color:#E35D6E;font-size:12px;")
    label.setWordWrap(True)
    return label


class BulkImportDialog(MessageBoxBase):
    """批量导入 QQ。"""

    def __init__(self, parent, existing_qqs: set[str]):
        super().__init__(parent)
        self.existing_qqs = existing_qqs
        self.accounts: list = []
        self.widget.setMinimumSize(620, 460)
        self.yesButton.setText("导入")
        self.cancelButton.setText("取消")

        title = SubtitleLabel("账号批量导入", self)
        self.viewLayout.addWidget(title)
        self.viewLayout.addWidget(
            CaptionLabel("每行一个账号：账号名,QQ；也可以只写 QQ。不支持密码。", self)
        )
        self.text = TextEdit(self)
        self.text.setPlaceholderText("账号 01,123456789\n账号 02,987654321")
        self.text.setMinimumHeight(260)
        self.viewLayout.addWidget(self.text, 1)
        self.error = _error_label()
        self.viewLayout.addWidget(self.error)

    def validate(self) -> bool:
        result = parse_bulk_accounts(self.text.toPlainText(), self.existing_qqs)
        if not result.accounts:
            self.error.setText("；".join(result.errors) or "没有可导入的账号")
            return False
        self.accounts = result.accounts
        return True


class AccountEditDialog(MessageBoxBase):
    """账号编辑：只保存名称/QQ/启用状态，不保存密码。"""

    def __init__(self, parent, account: Account, *, is_new: bool = False):
        super().__init__(parent)
        self.values: dict = {}
        self.setWindowTitle("新增账号" if is_new else "编辑账号")
        self.widget.setMinimumSize(540, 360)
        self.yesButton.setText("保存")
        self.cancelButton.setText("取消")

        self.viewLayout.addWidget(SubtitleLabel(self.windowTitle(), self))
        self.viewLayout.addWidget(
            CaptionLabel("仅保存 QQ 用于启动器登录；程序不保存/不输入密码。", self)
        )

        form = QGridLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(12)
        form.addWidget(BodyLabel("账号名称"), 0, 0)
        self.name_edit = LineEdit(self)
        self.name_edit.setText(account.name)
        self.name_edit.setPlaceholderText("例如：大号 / 小号")
        form.addWidget(self.name_edit, 0, 1)
        form.addWidget(BodyLabel("QQ 号"), 1, 0)
        self.qq_edit = LineEdit(self)
        self.qq_edit.setText(account.identity if account.identity.isdigit() else "")
        self.qq_edit.setPlaceholderText("例如 123456789")
        form.addWidget(self.qq_edit, 1, 1)
        form.setColumnStretch(1, 1)
        self.viewLayout.addLayout(form)
        self.error = _error_label()
        self.viewLayout.addWidget(self.error)

    def validate(self) -> bool:
        qq = self.qq_edit.text().strip()
        name = self.name_edit.text().strip()
        if not name:
            self.error.setText("账号名称不能为空")
            return False
        if not qq.isdigit() or not (5 <= len(qq) <= 12):
            self.error.setText("QQ 号必须是 5–12 位数字")
            return False
        self.values = {"name": name, "qq": qq}
        return True


class ItemSelectDialog(MessageBoxBase):
    """选择该部门要制造的物品；不选则使用顶置物品。"""

    def __init__(self, parent, department: str, display_name: str, current: str = ""):
        super().__init__(parent)
        self.department = department
        self.item: str | None = None
        self.widget.setMinimumSize(580, 620)
        self.yesButton.setText("保存")
        self.cancelButton.setText("取消")

        self.names = load_item_names(department)
        self.viewLayout.addWidget(SubtitleLabel(f"选择物品 · {display_name}", self))
        self.viewLayout.addWidget(
            CaptionLabel("选择该部门要制造的物品；不选则使用顶置物品（已解锁第一个）。", self)
        )

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search = LineEdit(self)
        self.search.setPlaceholderText("搜索物品…")
        search_row.addWidget(self.search, 1)
        top_button = PushButton("使用顶置物品", self)
        top_button.clicked.connect(self._use_top)
        search_row.addWidget(top_button)
        self.viewLayout.addLayout(search_row)

        self.list = ListWidget(self)
        self.list.addItems(self.names)
        self.list.setSelectionMode(ListWidget.SingleSelection)
        self.list.setMinimumHeight(340)
        self.viewLayout.addWidget(self.list, 1)
        self.search.textChanged.connect(self._filter)
        self.list.itemDoubleClicked.connect(lambda _item: self._choose())

        self.caption = CaptionLabel(f"共 {len(self.names)} 个可选物品", self)
        self.viewLayout.addWidget(self.caption)

        if current:
            matches = self.list.findItems(current, Qt.MatchExactly)
            if matches:
                self.list.setCurrentItem(matches[0])
                self.list.scrollToItem(matches[0])

    def _filter(self, text: str) -> None:
        query = (text or "").strip().lower()
        for index in range(self.list.count()):
            item = self.list.item(index)
            hidden = bool(query) and query not in item.text().lower()
            item.setHidden(hidden)

    def _use_top(self) -> None:
        self.item = ""
        self.accept()

    def _choose(self) -> None:
        current = self.list.currentItem()
        self.item = current.text() if current is not None else ""
        self.accept()

    def validate(self) -> bool:
        current = self.list.currentItem()
        self.item = current.text() if current is not None else ""
        return True
