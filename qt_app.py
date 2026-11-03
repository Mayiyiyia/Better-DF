"""BetterDF Qt 界面（PySide6 + Fluent Widgets）。

保留原 Tkinter 界面；本文件是新的主界面迁移入口。
启动：python qt_app.py
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# PyInstaller --windowed 下 stdout/stderr 为 None；部分依赖仍会 print。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from PySide6.QtCore import QRect, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    CardWidget,
    ComboBox,
    FluentIcon,
    FluentWindow,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    NavigationItemPosition,
    isDarkTheme,
    PrimaryPushButton,
    PushButton,
    SwitchButton,
    TableWidget,
    TextEdit,
    Theme,
    setTheme,
    setThemeColor,
)

from delta_ops.account_import import parse_bulk_accounts
from delta_ops.constants import ACTION_FIELDS, ACTION_LABELS, TEMPLATE_DIR
from delta_ops.engine import AutomationEngine
from delta_ops.events import EventBus
from delta_ops.vision import TemplateMatcher
from delta_ops.crafting import DEFAULT_ITEMS, DEPARTMENTS, DEPARTMENT_NAMES, format_timer
from delta_ops.crafting.store import CraftStateStore
from delta_ops.models import Account, TaskProfile, TaskStep, new_id, new_task
from delta_ops.queue_control import request as queue_request
from delta_ops.scenario import load_bundle, validate_bundle
from delta_ops.storage import Store

THEME_MAP = {"light": Theme.LIGHT, "dark": Theme.DARK, "system": Theme.AUTO}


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


class TaskStepDialog(QDialog):
    """任务步骤编辑对话框：按动作动态生成参数。"""

    def __init__(self, app, parent, step: TaskStep | None = None):
        super().__init__(parent)
        self.app = app
        self.step = step or TaskStep()
        self.values = {}
        self.fields = {}
        self.setWindowTitle("编辑步骤" if step else "添加步骤")
        self.resize(580, 640)
        self.setModal(True)
        dark = isDarkTheme()
        bg = "#20242B" if dark else "#F7F9FC"
        fg = "#EAF2FC" if dark else "#25344A"
        self.setStyleSheet(f"QDialog{{background:{bg};color:{fg};}} QLabel{{color:{fg};}}")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)
        title = QLabel(self.windowTitle())
        title.setStyleSheet("font-size:20px;font-weight:600;")
        layout.addWidget(title)
        hint = QLabel("选择动作后填写参数；模板下拉来自本机模板库。")
        hint.setStyleSheet(f"color:{'#9AA8BA' if dark else '#6B7C93'};font-size:11px;")
        layout.addWidget(hint)

        action_row = QHBoxLayout()
        action_row.addWidget(QLabel("动作"))
        self.action_box = QComboBox()
        for action, label in ACTION_LABELS.items():
            if action in ACTION_FIELDS:
                self.action_box.addItem(label, action)
        index = self.action_box.findData(self.step.action)
        self.action_box.setCurrentIndex(max(0, index))
        self.action_box.currentIndexChanged.connect(lambda _index: self._rebuild())
        action_row.addWidget(self.action_box, 1)
        layout.addLayout(action_row)

        self.field_box = QWidget()
        self.field_layout = QVBoxLayout(self.field_box)
        self.field_layout.setContentsMargins(0, 4, 0, 4)
        self.field_layout.setSpacing(6)
        layout.addWidget(self.field_box, 1)

        condition = self.step.condition or {}
        self.condition_check = QCheckBox("仅当识别到条件时执行（否则跳过）")
        self.condition_check.setChecked(bool(condition))
        self.condition_check.toggled.connect(lambda checked: self.condition_box.setEnabled(checked))
        layout.addWidget(self.condition_check)
        self.condition_box = QWidget()
        condition_form = QFormLayout(self.condition_box)
        condition_form.setContentsMargins(0, 2, 0, 2)
        condition_form.setVerticalSpacing(5)
        self.condition_type = QComboBox()
        self.condition_type.addItem("图片模板", "template")
        self.condition_type.addItem("屏幕文字", "text")
        index = self.condition_type.findData(str(condition.get("type", "template")))
        self.condition_type.setCurrentIndex(max(0, index))
        self.condition_type.currentIndexChanged.connect(lambda _i: self._update_condition_widgets())
        condition_form.addRow("条件类型", self.condition_type)
        self.condition_template = QComboBox()
        self.condition_template.setEditable(True)
        names = [path.name for path in self.app.store.list_templates()]
        current_template = str(condition.get("template", ""))
        if current_template and current_template not in names:
            names.insert(0, current_template)
        self.condition_template.addItems(names)
        self.condition_template.setCurrentText(current_template)
        condition_form.addRow("条件模板", self.condition_template)
        self.condition_text = QLineEdit(str(condition.get("text", "")))
        self.condition_text.setPlaceholderText("例如：开始游戏")
        condition_form.addRow("条件文字", self.condition_text)
        self.condition_threshold = QDoubleSpinBox()
        self.condition_threshold.setRange(0.01, 1.0)
        self.condition_threshold.setDecimals(2)
        self.condition_threshold.setSingleStep(0.01)
        self.condition_threshold.setValue(float(condition.get("threshold", 0.86)))
        condition_form.addRow("模板阈值", self.condition_threshold)
        self.condition_timeout = QDoubleSpinBox()
        self.condition_timeout.setRange(0.0, 120.0)
        self.condition_timeout.setDecimals(1)
        self.condition_timeout.setSuffix(" 秒")
        self.condition_timeout.setValue(float(condition.get("timeout", 0.0)))
        condition_form.addRow("条件等待", self.condition_timeout)
        self.condition_negate = QCheckBox("条件相反（未识别到时执行）")
        self.condition_negate.setChecked(bool(condition.get("negate", False)))
        condition_form.addRow("", self.condition_negate)
        self.condition_box.setEnabled(self.condition_check.isChecked())
        layout.addWidget(self.condition_box)
        self._update_condition_widgets()

        self.enabled_check = QCheckBox("启用此步骤")
        self.enabled_check.setChecked(self.step.enabled)
        layout.addWidget(self.enabled_check)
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
        self._rebuild()

    def _current_action(self) -> str:
        return self.action_box.currentData() or "wait"

    def _rebuild(self) -> None:
        while self.field_layout.count():
            item = self.field_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.fields = {}
        action = self._current_action()
        form = QFormLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(7)
        for spec in ACTION_FIELDS.get(action, []):
            key = spec["key"]
            value = self.step.params.get(key, spec.get("default"))
            kind = spec.get("type")
            if kind == "bool":
                widget = QCheckBox()
                widget.setChecked(bool(value))
            elif kind == "choice":
                widget = QComboBox()
                widget.addItems(spec.get("choices") or [])
                if value in (spec.get("choices") or []):
                    widget.setCurrentText(str(value))
            elif kind == "template":
                widget = QComboBox()
                widget.setEditable(True)
                names = [path.name for path in self.app.store.list_templates()]
                if value and str(value) not in names:
                    names.insert(0, str(value))
                widget.addItems(names)
                widget.setCurrentText(str(value or ""))
            elif kind == "int":
                widget = QSpinBox()
                widget.setRange(-100000, 100000)
                widget.setValue(int(value or 0))
            elif kind == "float":
                widget = QDoubleSpinBox()
                widget.setRange(-100000, 100000)
                widget.setDecimals(3)
                widget.setValue(float(value or 0))
            else:
                widget = QLineEdit(str(value or ""))
            self.fields[key] = (kind, widget)
            form.addRow(spec.get("label", key), widget)
        self.field_layout.addLayout(form)

    def _update_condition_widgets(self) -> None:
        kind = self.condition_type.currentData()
        self.condition_template.setEnabled(kind == "template")
        self.condition_threshold.setEnabled(kind == "template")
        self.condition_text.setEnabled(kind == "text")

    def _confirm(self) -> None:
        params = {}
        for key, (kind, widget) in self.fields.items():
            if kind == "bool":
                params[key] = widget.isChecked()
            elif kind == "choice":
                params[key] = widget.currentText()
            elif kind in {"int", "float"}:
                params[key] = widget.value()
            else:
                params[key] = widget.text()
        condition = {}
        if self.condition_check.isChecked():
            condition = {
                "type": self.condition_type.currentData() or "template",
                "template": self.condition_template.currentText().strip(),
                "text": self.condition_text.text().strip(),
                "threshold": self.condition_threshold.value(),
                "timeout": self.condition_timeout.value(),
                "negate": self.condition_negate.isChecked(),
            }
        self.values = {
            "action": self._current_action(),
            "params": params,
            "condition": condition,
            "enabled": self.enabled_check.isChecked(),
        }
        self.accept()


class TasksPage(QWidget):
    """Qt 任务方案页：方案列表、步骤预览、复制/设为当前。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.rows: list[TaskProfile] = []
        self.engine: AutomationEngine | None = None
        self.setObjectName("tasksPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("任务方案")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = QLabel("Tasks · 方案与步骤预览")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        layout.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        add = PrimaryPushButton("新增方案")
        add.clicked.connect(self.add_task)
        toolbar.addWidget(add)
        copy = PushButton("复制方案")
        copy.clicked.connect(self.copy_task)
        toolbar.addWidget(copy)
        current = PushButton("设为当前")
        current.clicked.connect(self.set_current)
        toolbar.addWidget(current)
        delete = PushButton("删除")
        delete.clicked.connect(self.delete_task)
        toolbar.addWidget(delete)
        self.run_btn = PushButton("执行方案")
        self.run_btn.clicked.connect(self.run_task)
        toolbar.addWidget(self.run_btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.table = TableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["方案", "步骤", "循环", "间隔(s)"])
        self.table.setBorderVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.currentCellChanged.connect(lambda *_args: self._show_steps())
        body.addWidget(self.table, 3)

        right = CardWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 12, 14, 12)
        self.detail_title = QLabel("步骤")
        self.detail_title.setStyleSheet("font-size:14px;font-weight:600;")
        right_layout.addWidget(self.detail_title)
        stepbar = QHBoxLayout()
        stepbar.setSpacing(5)
        for text, slot in (
            ("添加", self.add_step),
            ("编辑", self.edit_step),
            ("删除", self.delete_step),
            ("上移", lambda: self.move_step(-1)),
            ("下移", lambda: self.move_step(1)),
        ):
            button = PushButton(text)
            button.clicked.connect(slot)
            stepbar.addWidget(button)
        right_layout.addLayout(stepbar)
        self.steps = TableWidget()
        self.steps.setColumnCount(4)
        self.steps.setHorizontalHeaderLabels(["#", "动作", "参数", "条件"])
        self.steps.setBorderVisible(False)
        self.steps.verticalHeader().setVisible(False)
        self.steps.horizontalHeader().setStretchLastSection(True)
        self.steps.doubleClicked.connect(lambda _index: self.edit_step())
        right_layout.addWidget(self.steps, 1)
        body.addWidget(right, 2)
        layout.addLayout(body, 1)
        self.refresh()

    def refresh(self) -> None:
        self.rows = list(self.app.data.tasks)
        selected = self.table.currentRow()
        self.table.setRowCount(len(self.rows))
        for row, task in enumerate(self.rows):
            values = [task.name, str(len(task.steps)), str(task.loop_count), f"{task.step_interval:g}"]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        if self.rows:
            self.table.selectRow(max(0, min(selected, len(self.rows) - 1)))
        else:
            self.steps.setRowCount(0)
            self.detail_title.setText("步骤")

    def _selected(self) -> TaskProfile | None:
        row = self.table.currentRow()
        return self.rows[row] if 0 <= row < len(self.rows) else None

    def _show_steps(self) -> None:
        task = self._selected()
        if task is None:
            return
        self.detail_title.setText(f"步骤 · {task.name}")
        self.steps.setRowCount(len(task.steps))
        for row, step in enumerate(task.steps):
            condition = step.condition or {}
            if condition:
                kind = "图片" if condition.get("type", "template") == "template" else "文字"
                target = condition.get("template") or condition.get("text") or ""
                condition_text = f"{kind}: {target}"
                if condition.get("negate"):
                    condition_text += "（相反）"
            else:
                condition_text = "—"
            values = [str(row + 1), step.display_label(), step.params_summary(), condition_text]
            for column, value in enumerate(values):
                self.steps.setItem(row, column, QTableWidgetItem(value))

    def _selected_step(self) -> TaskStep | None:
        task = self._selected()
        if task is None:
            return None
        row = self.steps.currentRow()
        return task.steps[row] if 0 <= row < len(task.steps) else None

    def _save_steps(self) -> None:
        self.app.save_data()
        self.refresh()
        self._show_steps()
        self.app.overview.refresh()

    def add_step(self) -> None:
        task = self._selected()
        if task is None:
            return
        dialog = TaskStepDialog(self.app, self)
        if dialog.exec() != QDialog.Accepted:
            return
        task.steps.append(
            TaskStep(
                action=dialog.values["action"],
                params=dialog.values["params"],
                condition=dialog.values["condition"],
                enabled=dialog.values["enabled"],
            )
        )
        self._save_steps()

    def edit_step(self) -> None:
        task = self._selected()
        step = self._selected_step()
        if task is None or step is None:
            InfoBar.info("提示", "请先选择一个步骤", parent=self, duration=2000)
            return
        dialog = TaskStepDialog(self.app, self, step)
        if dialog.exec() != QDialog.Accepted:
            return
        step.action = dialog.values["action"]
        step.params = dialog.values["params"]
        step.condition = dialog.values["condition"]
        step.enabled = dialog.values["enabled"]
        self._save_steps()

    def delete_step(self) -> None:
        task = self._selected()
        step = self._selected_step()
        if task is None or step is None:
            return
        task.steps.remove(step)
        self._save_steps()

    def move_step(self, delta: int) -> None:
        task = self._selected()
        step = self._selected_step()
        if task is None or step is None:
            return
        index = task.steps.index(step)
        target = index + delta
        if 0 <= target < len(task.steps):
            task.steps[index], task.steps[target] = task.steps[target], task.steps[index]
            self._save_steps()
            self.steps.selectRow(target)

    def _save(self) -> None:
        self.app.save_data()
        self.refresh()
        self.app.overview.refresh()

    def add_task(self) -> None:
        task = new_task(self.app.data.tasks)
        self.app.data.tasks.append(task)
        self.app.data.selected_task_id = task.id
        self._save()

    def copy_task(self) -> None:
        task = self._selected()
        if task is None:
            return
        clone = task.clone()
        self.app.data.tasks.append(clone)
        self._save()

    def set_current(self) -> None:
        task = self._selected()
        if task is None:
            return
        self.app.data.selected_task_id = task.id
        self._save()
        InfoBar.success("已设为当前", task.name, parent=self, duration=2000)

    def delete_task(self) -> None:
        task = self._selected()
        if task is None or len(self.app.data.tasks) <= 1:
            InfoBar.info("提示", "至少保留一个任务方案", parent=self, duration=2000)
            return
        if QMessageBox.question(self, "删除方案", f"确定删除 {task.name}？") != QMessageBox.Yes:
            return
        self.app.data.tasks.remove(task)
        if self.app.data.selected_task_id == task.id:
            self.app.data.selected_task_id = self.app.data.tasks[0].id
        self._save()

    def run_task(self) -> None:
        if self.engine is not None and self.engine.is_running:
            self.engine.stop("用户从任务页停止")
            self.run_btn.setText("停止中…")
            return
        task = self._selected()
        if task is None:
            InfoBar.info("提示", "请先选择一个任务方案", parent=self, duration=2200)
            return
        account = next((a for a in self.app.data.accounts if a.enabled), None)
        if account is None:
            InfoBar.info("提示", "没有启用的账号", parent=self, duration=2200)
            return
        answer = QMessageBox.question(
            self,
            "执行任务方案",
            f"将对账号「{account.name}」真实执行方案「{task.name}」。\n继续？",
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.engine = AutomationEngine(EventBus(), TemplateMatcher(TEMPLATE_DIR))
            self.engine.start(
                [account],
                [task],
                self.app.data.settings,
                selected_task_id=task.id,
            )
        except Exception as exc:
            InfoBar.error("启动失败", str(exc), parent=self, duration=3000)
            return
        self.run_btn.setText("停止执行")
        if not hasattr(self, "_run_timer"):
            self._run_timer = QTimer(self)
            self._run_timer.timeout.connect(self._poll_task)
        self._run_timer.start(500)
        InfoBar.success("已启动", f"{account.name} · {task.name}", parent=self, duration=2200)

    def _poll_task(self) -> None:
        if self.engine is not None and self.engine.is_running:
            return
        self._run_timer.stop()
        self.run_btn.setText("执行方案")
        InfoBar.success("执行结束", "任务方案已结束", parent=self, duration=2500)


class CaptureOverlay(QDialog):
    """全屏框选截图：拖拽选区后返回 QPixmap。"""

    def __init__(self, on_done):
        super().__init__(None)
        self.on_done = on_done
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setCursor(Qt.CrossCursor)
        screen = QGuiApplication.primaryScreen()
        self.screen_geometry = screen.geometry()
        self.pixmap = screen.grabWindow(0)
        self.start = None
        self.end = None
        self._finished = False
        self.setGeometry(self.screen_geometry)

    def _finish(self, pixmap) -> None:
        if self._finished:
            return
        self._finished = True
        self.close()
        self.on_done(pixmap)

    def closeEvent(self, event) -> None:
        if not self._finished:
            self._finished = True
            self.on_done(None)
        super().closeEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self.pixmap)
        if self.start is not None and self.end is not None:
            rect = QRect(self.start, self.end).normalized()
            painter.setBrush(QColor(0, 0, 0, 100))
            painter.setPen(Qt.NoPen)
            outer = QRect(0, 0, self.width(), self.height())
            painter.drawRect(outer)
            painter.drawPixmap(rect, self.pixmap, self._source_rect(rect))
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor("#F38CB4"), 2))
            painter.drawRect(rect)

    def _source_rect(self, rect: QRect) -> QRect:
        sx = self.pixmap.width() / max(1, self.width())
        sy = self.pixmap.height() / max(1, self.height())
        return QRect(
            int(rect.x() * sx),
            int(rect.y() * sy),
            int(rect.width() * sx),
            int(rect.height() * sy),
        )

    def mousePressEvent(self, event) -> None:
        self.start = event.position().toPoint()
        self.end = self.start
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self.start is not None:
            self.end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self.start is None:
            return
        self.end = event.position().toPoint()
        rect = QRect(self.start, self.end).normalized()
        if rect.width() < 8 or rect.height() < 8:
            self.start = self.end = None
            self.update()
            return
        crop = self.pixmap.copy(self._source_rect(rect))
        self._finish(crop)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self._finish(None)
            return
        super().keyPressEvent(event)


class TemplatesPage(QWidget):
    """Qt 模板库页：列表、预览、导入、重命名、删除。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.rows: list[Path] = []
        self.setObjectName("templatesPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("模板库")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = QLabel("Templates · 本机模板文件")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        layout.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        capture_btn = PrimaryPushButton("截图采集")
        capture_btn.clicked.connect(self.capture_template)
        toolbar.addWidget(capture_btn)
        import_btn = PushButton("导入图片")
        import_btn.clicked.connect(self.import_image)
        toolbar.addWidget(import_btn)
        open_btn = PushButton("打开目录")
        open_btn.clicked.connect(self.open_folder)
        toolbar.addWidget(open_btn)
        rename_btn = PushButton("重命名")
        rename_btn.clicked.connect(self.rename_template)
        toolbar.addWidget(rename_btn)
        delete_btn = PushButton("删除")
        delete_btn.clicked.connect(self.delete_template)
        toolbar.addWidget(delete_btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.table = TableWidget()
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["模板", "大小"])
        self.table.setBorderVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.currentCellChanged.connect(lambda *_args: self.show_preview())
        body.addWidget(self.table, 2)

        preview_card = CardWidget()
        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setContentsMargins(14, 12, 14, 12)
        self.preview_title = QLabel("预览")
        self.preview_title.setStyleSheet("font-size:14px;font-weight:600;")
        preview_layout.addWidget(self.preview_title)
        self.preview = QLabel("选择一个模板查看预览")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setStyleSheet("background:#171C24;color:#8B9BB0;border-radius:6px;")
        preview_layout.addWidget(self.preview, 1)
        body.addWidget(preview_card, 3)
        layout.addLayout(body, 1)
        self.refresh()

    def refresh(self) -> None:
        self.rows = self.app.store.list_templates()
        self.table.setRowCount(len(self.rows))
        for row, path in enumerate(self.rows):
            self.table.setItem(row, 0, QTableWidgetItem(path.name))
            self.table.setItem(row, 1, QTableWidgetItem(f"{path.stat().st_size / 1024:.1f} KB"))
        if self.rows:
            self.table.selectRow(0)
            self.show_preview()
        else:
            self.preview.setText("暂无模板")

    def _selected(self) -> Path | None:
        row = self.table.currentRow()
        return self.rows[row] if 0 <= row < len(self.rows) else None

    def show_preview(self) -> None:
        path = self._selected()
        if path is None:
            return
        pix = QPixmap(str(path))
        if pix.isNull():
            self.preview.setText("无法预览")
            return
        self.preview.setPixmap(pix.scaled(520, 360, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.preview_title.setText(f"预览 · {path.name}")

    def capture_template(self) -> None:
        self.window().hide()
        QTest.qWait(250)
        overlay = CaptureOverlay(self._save_capture)
        overlay.showFullScreen()

    def _save_capture(self, pixmap: QPixmap | None) -> None:
        try:
            if pixmap is not None and not pixmap.isNull():
                from datetime import datetime

                name = f"capture_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                target = self.app.store.template_path(name)
                index = 2
                while target.exists():
                    target = self.app.store.template_path(f"capture_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{index}.png")
                    index += 1
                pixmap.save(str(target), "PNG")
        finally:
            self.window().show()
            self.refresh()

    def import_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入模板", "", "图片 (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        source = Path(path)
        target = self.app.store.template_path(source.name)
        index = 2
        while target.exists():
            target = self.app.store.template_path(f"{source.stem}_{index}{source.suffix}")
            index += 1
        shutil.copy2(source, target)
        self.refresh()

    def open_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.app.store.template_dir)))

    def rename_template(self) -> None:
        path = self._selected()
        if path is None:
            return
        name, ok = QInputDialog.getText(self, "重命名模板", "新文件名", text=path.name)
        if not ok or not name.strip() or name.strip() == path.name:
            return
        target = self.app.store.template_path(name.strip())
        if target.exists():
            InfoBar.warning("重命名失败", "目标文件已存在", parent=self, duration=2200)
            return
        path.rename(target)
        self.refresh()

    def delete_template(self) -> None:
        path = self._selected()
        if path is None:
            return
        if QMessageBox.question(self, "删除模板", f"确定删除 {path.name}？") != QMessageBox.Yes:
            return
        path.unlink()
        self.refresh()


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
        from datetime import datetime

        logs = getattr(self.app, "logs", None)
        if logs is not None:
            logs.append_log(text)


class LogPage(QWidget):
    """March7th / BetterGI 风格任务日志页。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("logPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("运行日志")
        title.setObjectName("pageTitle")
        self.status_label = QLabel("等待任务…")
        self.status_label.setObjectName("pageSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(self.status_label)
        header.addLayout(title_box, 1)
        layout.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        stop = PushButton("停止任务 (F12)")
        stop.clicked.connect(lambda: self._info("请按 F12 或在队列窗口停止"))
        pause = PushButton("暂停任务 (F10)")
        pause.clicked.connect(lambda: self._info("队列实时暂停将在下一阶段接入"))
        toolbar.addWidget(stop)
        toolbar.addWidget(pause)
        toolbar.addWidget(QLabel("在游戏内显示日志"))
        self.show_in_game = SwitchButton()
        self.show_in_game.setChecked(False)
        self.show_in_game.checkedChanged.connect(
            lambda checked: self._info("游戏内日志开关：开" if checked else "游戏内日志开关：关")
        )
        toolbar.addWidget(self.show_in_game)
        schedule = PushButton("配置定时任务")
        schedule.clicked.connect(lambda: self._info("定时任务尚未配置"))
        toolbar.addWidget(schedule)
        pending = QLabel("尚未配置定时任务")
        pending.setStyleSheet("color:#8B9BB0;font-size:11px;")
        toolbar.addWidget(pending)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self.text = TextEdit()
        self.text.setReadOnly(True)
        self.text.setPlaceholderText("暂无运行日志")
        self.text.setStyleSheet(
            "QTextEdit{background:#30353D;color:#E6EDF6;border:1px solid #414852;"
            "border-radius:6px;font-family:'Cascadia Mono';font-size:12px;padding:10px;}"
        )
        layout.addWidget(self.text, 1)

    def _info(self, message: str) -> None:
        InfoBar.info("提示", message, parent=self, position=InfoBarPosition.TOP, duration=2200)

    def append_log(self, message: str) -> None:
        from datetime import datetime

        self.text.append(f"[{datetime.now().strftime('%H:%M:%S')}] {message}")
        self.status_label.setText("任务日志")


class SimpleStepDialog(QDialog):
    """面向非程序的流程步骤编辑：选动作、填目标，不直接看 YAML。"""

    ACTIONS = [
        ("launch", "启动程序"),
        ("close_process", "关闭程序"),
        ("wait_window", "等待窗口"),
        ("focus_window", "激活窗口"),
        ("wait", "等待几秒"),
        ("type_text", "输入文字"),
        ("click", "点击固定位置/区域"),
        ("click_image", "识别图片并点击"),
        ("wait_image", "等待图片出现"),
        ("ocr_click", "识别文字并点击"),
        ("wait_text", "等待文字出现"),
        ("press", "按键"),
        ("screenshot", "保存截图"),
        ("log", "写日志"),
        ("wait_password_filled", "等待密码回填"),
    ]
    TARGETS = {
        "launch": ("path", "程序路径", "例如 E:\\Tencent\\Delta Force\\launcher\\delta_force_launcher.exe"),
        "close_process": ("name", "进程名", "例如 delta_force_launcher.exe"),
        "wait_window": ("title", "窗口标题", "例如 三角洲行动"),
        "focus_window": ("title", "窗口标题", "例如 三角洲行动"),
        "wait": ("seconds", "等待秒数", "例如 1.5"),
        "type_text": ("text", "输入文字", "要输入的文字"),
        "click": ("region", "点击区域", "例如 official_launcher.login_button"),
        "click_image": ("template", "模板文件", "例如 login_consent_button.png"),
        "wait_image": ("template", "模板文件", "例如 login_consent_button.png"),
        "ocr_click": ("text", "要找的文字", "例如 阅读并同意"),
        "wait_text": ("text", "要找的文字", "例如 开始游戏"),
        "press": ("keys", "按键", "例如 enter 或 ctrl,1"),
        "screenshot": ("prefix", "文件名前缀", "例如 capture"),
        "log": ("message", "日志内容", ""),
        "wait_password_filled": ("region", "密码框区域", "例如 official_launcher.password_field"),
    }

    def __init__(self, parent, step: dict, is_new: bool = False):
        super().__init__(parent)
        self.step = step
        self.values = None
        self.setWindowTitle("添加流程步骤" if is_new else "编辑流程步骤")
        self.resize(560, 360)
        self.setModal(True)
        dark = isDarkTheme()
        bg = "#20242B" if dark else "#F7F9FC"
        fg = "#EAF2FC" if dark else "#25344A"
        self.setStyleSheet(f"QDialog{{background:{bg};color:{fg};}} QLabel{{color:{fg};}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(8)
        title = QLabel(self.windowTitle())
        title.setStyleSheet("font-size:20px;font-weight:600;")
        layout.addWidget(title)
        hint = QLabel("不用写 YAML：选动作，填目标即可。保存后自动转换成流程脚本。")
        hint.setStyleSheet(f"color:{'#9AA8BA' if dark else '#6B7C93'};font-size:11px;")
        layout.addWidget(hint)

        form = QFormLayout()
        form.setVerticalSpacing(7)
        self.label_edit = QLineEdit(str(step.get("label", "")))
        form.addRow("步骤说明", self.label_edit)
        self.action_box = QComboBox()
        for action, label in self.ACTIONS:
            self.action_box.addItem(label, action)
        index = self.action_box.findData(str(step.get("action", "wait")))
        self.action_box.setCurrentIndex(max(0, index))
        self.action_box.currentIndexChanged.connect(lambda _index: self._sync_target())
        form.addRow("动作", self.action_box)
        self.target_label = QLabel("目标")
        self.target_edit = QLineEdit()
        form.addRow(self.target_label, self.target_edit)
        self.timeout_spin = QDoubleSpinBox()
        self.timeout_spin.setRange(0.0, 300.0)
        self.timeout_spin.setDecimals(1)
        self.timeout_spin.setSuffix(" 秒")
        try:
            timeout_value = float(step.get("with", {}).get("timeout", 10.0))
        except (TypeError, ValueError):
            timeout_value = 0.0
        self.timeout_spin.setValue(timeout_value)
        form.addRow("超时", self.timeout_spin)
        self.optional_check = QCheckBox("找不到时继续（不报错）")
        self.optional_check.setChecked(bool(step.get("with", {}).get("optional", False)))
        form.addRow("", self.optional_check)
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
        self._sync_target(initial=True)

    def _action(self) -> str:
        return self.action_box.currentData() or "wait"

    def _sync_target(self, initial: bool = False) -> None:
        key, label, placeholder = self.TARGETS.get(self._action(), ("text", "目标", ""))
        self.target_label.setText(label)
        self.target_edit.setPlaceholderText(placeholder)
        if initial or not self.target_edit.text():
            value = self.step.get("with", {}).get(key, "")
            self.target_edit.setText(str(value))

    def _confirm(self) -> None:
        action = self._action()
        key, _label, _placeholder = self.TARGETS.get(action, ("text", "目标", ""))
        label = self.label_edit.text().strip() or self.action_box.currentText()
        target = self.target_edit.text().strip()
        if action not in {"screenshot", "log"} and not target:
            self.error.setText("请填写目标（路径/名称/文字/区域/模板）")
            return
        old_with = self.step.get("with", {})
        new_with = dict(old_with) if self.step.get("action") == action else {}
        if action == "wait":
            try:
                new_with[key] = float(target)
            except ValueError:
                self.error.setText("等待秒数必须是数字")
                return
        else:
            new_with[key] = target
        if self.timeout_spin.value() > 0:
            new_with["timeout"] = self.timeout_spin.value()
        elif "timeout" in old_with:
            # 保留 ${params.xxx} 这类变量超时，不强行改成数字
            new_with["timeout"] = old_with["timeout"]
        if self.optional_check.isChecked():
            new_with["optional"] = True
        else:
            new_with.pop("optional", None)
        self.values = {
            "action": action,
            "label": label,
            "with": new_with,
        }
        self.accept()


class FlowEditorPage(QWidget):
    """简单模式编辑流程：表格 + 表单，不要求用户看懂 YAML。"""

    ACTION_NAMES = {key: label for key, label in SimpleStepDialog.ACTIONS}

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.files: list[Path] = []
        self.current_file: Path | None = None
        self.data: dict = {}
        self.setObjectName("flowEditorPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("流程编辑")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = QLabel("简单模式 · 选动作、填目标，不用写代码")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        layout.addLayout(header)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.file_box = ComboBox()
        self.file_box.setMinimumWidth(360)
        self.file_box.currentIndexChanged.connect(lambda _index: self.load_file())
        toolbar.addWidget(self.file_box)
        save = PrimaryPushButton("保存")
        save.clicked.connect(self.save_current)
        toolbar.addWidget(save)
        check = PushButton("校验")
        check.clicked.connect(self.validate_file)
        toolbar.addWidget(check)
        reload_btn = PushButton("重新加载")
        reload_btn.clicked.connect(self.load_file)
        toolbar.addWidget(reload_btn)
        folder = PushButton("打开目录")
        folder.clicked.connect(self.open_folder)
        toolbar.addWidget(folder)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        self.tabs = QTabWidget()
        simple = QWidget()
        simple_layout = QVBoxLayout(simple)
        simple_layout.setContentsMargins(4, 6, 4, 4)
        simple_bar = QHBoxLayout()
        for text, slot in (
            ("添加步骤", self.add_step),
            ("编辑步骤", self.edit_step),
            ("删除步骤", self.delete_step),
            ("上移", lambda: self.move_step(-1)),
            ("下移", lambda: self.move_step(1)),
        ):
            button = PushButton(text)
            button.clicked.connect(slot)
            simple_bar.addWidget(button)
        simple_bar.addStretch(1)
        simple_layout.addLayout(simple_bar)
        self.table = TableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["说明", "动作", "目标", "超时"])
        self.table.setBorderVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.doubleClicked.connect(lambda _index: self.edit_step())
        simple_layout.addWidget(self.table, 1)
        hint = QLabel("这里的每一步就是登录/制造流程；不需要直接编辑 YAML。")
        hint.setStyleSheet("color:#8B9BB0;font-size:11px;")
        simple_layout.addWidget(hint)
        self.tabs.addTab(simple, "简单模式")

        raw = QWidget()
        raw_layout = QVBoxLayout(raw)
        raw_layout.setContentsMargins(4, 6, 4, 4)
        self.editor = TextEdit()
        self.editor.setPlaceholderText("高级模式：直接编辑 YAML")
        self.editor.setStyleSheet(
            "QTextEdit{background:#171C24;color:#DCE7F5;border:1px solid #3A424D;"
            "border-radius:6px;font-family:'Cascadia Mono';font-size:12px;padding:10px;}"
        )
        raw_layout.addWidget(self.editor, 1)
        raw_bar = QHBoxLayout()
        raw_save = PushButton("保存 YAML")
        raw_save.clicked.connect(self.save_raw)
        raw_bar.addWidget(raw_save)
        raw_bar.addStretch(1)
        raw_layout.addLayout(raw_bar)
        self.tabs.addTab(raw, "高级 YAML")
        layout.addWidget(self.tabs, 1)

        self.status = QLabel("")
        self.status.setStyleSheet("color:#8B9BB0;font-size:11px;")
        layout.addWidget(self.status)
        self.refresh_files()

    def refresh_files(self) -> None:
        root = ROOT / "scenarios" / "scripts"
        self.files = sorted(root.rglob("*.yaml")) if root.exists() else []
        self.file_box.blockSignals(True)
        self.file_box.clear()
        default_index = 0
        for index, path in enumerate(self.files):
            self.file_box.addItem(path.relative_to(ROOT / "scenarios").as_posix())
            if path.name == "login.yaml":
                default_index = index
        self.file_box.blockSignals(False)
        if self.files:
            self.file_box.setCurrentIndex(default_index)
            self.load_file()

    def _current_path(self) -> Path | None:
        index = self.file_box.currentIndex()
        return self.files[index] if 0 <= index < len(self.files) else None

    def load_file(self) -> None:
        path = self._current_path()
        if path is None or not path.exists():
            return
        import yaml

        raw = path.read_text(encoding="utf-8")
        try:
            data = yaml.safe_load(raw)
            if not isinstance(data, dict):
                raise ValueError("流程文件格式不正确")
        except Exception as exc:
            InfoBar.error("读取失败", str(exc), parent=self, duration=4000)
            return
        self.current_file = path
        self.data = data
        self.editor.setPlainText(raw)
        self.refresh_table()
        self.status.setText(str(path))

    def refresh_table(self) -> None:
        steps = self.data.get("steps", [])
        self.table.setRowCount(len(steps))
        for row, step in enumerate(steps):
            action = str(step.get("action", ""))
            with_params = step.get("with", {}) if isinstance(step.get("with"), dict) else {}
            key = SimpleStepDialog.TARGETS.get(action, ("text", "", ""))[0]
            target = with_params.get(key, "")
            if not target:
                target = with_params.get("region") or with_params.get("text") or with_params.get("template") or ""
            timeout = with_params.get("timeout", "")
            label = str(step.get("label", "")) or str(step.get("id", ""))
            values = [
                label,
                self.ACTION_NAMES.get(action, action),
                str(target),
                f"{timeout}s" if timeout != "" else "",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))

    def _selected_step(self) -> dict | None:
        steps = self.data.get("steps", [])
        row = self.table.currentRow()
        return steps[row] if 0 <= row < len(steps) else None

    def add_step(self) -> None:
        step = {"id": new_id("step_"), "action": "wait", "label": "", "with": {"seconds": 1.0}}
        dialog = SimpleStepDialog(self, step, is_new=True)
        if dialog.exec() != QDialog.Accepted:
            return
        step.update(dialog.values)
        self.data.setdefault("steps", []).append(step)
        self.refresh_table()
        self.table.selectRow(len(self.data["steps"]) - 1)

    def edit_step(self) -> None:
        step = self._selected_step()
        if step is None:
            return
        dialog = SimpleStepDialog(self, step)
        if dialog.exec() != QDialog.Accepted:
            return
        step.update(dialog.values)
        self.refresh_table()

    def delete_step(self) -> None:
        step = self._selected_step()
        steps = self.data.get("steps", [])
        if step is None or len(steps) <= 1:
            return
        steps.remove(step)
        self.refresh_table()

    def move_step(self, delta: int) -> None:
        step = self._selected_step()
        steps = self.data.get("steps", [])
        if step is None:
            return
        index = steps.index(step)
        target = index + delta
        if 0 <= target < len(steps):
            steps[index], steps[target] = steps[target], steps[index]
            self.refresh_table()
            self.table.selectRow(target)

    def _serialize(self) -> str:
        import yaml

        return yaml.safe_dump(self.data, allow_unicode=True, sort_keys=False, default_flow_style=False)

    def _write_and_validate(self, raw: str) -> bool:
        path = self.current_file
        if path is None:
            return False
        backup = path.with_suffix(path.suffix + ".bak")
        try:
            shutil.copy2(path, backup)
            path.write_text(raw, encoding="utf-8")
            report = validate_bundle(load_bundle(ROOT / "scenarios"), TEMPLATE_DIR)
            if not report.ok:
                shutil.copy2(backup, path)
                messages = "\n".join(str(issue) for issue in report.errors[:4])
                InfoBar.error("保存被拒绝，已恢复备份", messages, parent=self, duration=5000)
                return False
        except Exception as exc:
            if backup.exists():
                shutil.copy2(backup, path)
            InfoBar.error("保存失败", str(exc), parent=self, duration=4000)
            return False
        self.editor.setPlainText(raw)
        self.status.setText(f"已保存并校验：{path}")
        InfoBar.success("已保存", path.name, parent=self, duration=2500)
        return True

    def save_current(self) -> None:
        if self.tabs.currentIndex() == 0:
            self._write_and_validate(self._serialize())
        else:
            self.save_raw()

    def save_raw(self) -> None:
        raw = self.editor.toPlainText()
        try:
            import yaml

            data = yaml.safe_load(raw)
            if not isinstance(data, dict):
                raise ValueError("YAML 顶层必须是对象")
        except Exception as exc:
            InfoBar.error("YAML 错误", str(exc), parent=self, duration=4000)
            return
        if self._write_and_validate(raw):
            self.data = data
            self.refresh_table()

    def validate_file(self) -> None:
        try:
            report = validate_bundle(load_bundle(ROOT / "scenarios"), TEMPLATE_DIR)
        except Exception as exc:
            InfoBar.error("校验失败", str(exc), parent=self, duration=4000)
            return
        if report.ok:
            InfoBar.success("校验通过", f"{len(report.warnings)} 个警告", parent=self, duration=2500)
        else:
            messages = "\n".join(str(issue) for issue in report.errors[:4])
            InfoBar.error("场景有错误", messages, parent=self, duration=5000)

    def open_folder(self) -> None:
        path = self.current_file
        if path is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


class SettingsPage(QWidget):
    """BetterGI 风格：标题 + 全宽设置卡片，左侧图标、右侧控件。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("settingsPage")
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("软件设置")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Settings")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        save = PrimaryPushButton("保存并应用")
        save.clicked.connect(self.save)
        header.addWidget(save)
        root.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        content = QWidget()
        self.cards = QVBoxLayout(content)
        self.cards.setContentsMargins(2, 4, 10, 4)
        self.cards.setSpacing(10)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        self.theme_box = ComboBox()
        self.theme_box.addItems(["system", "light", "dark"])
        self.theme_box.setCurrentText(app.data.settings.theme_mode)
        self._card(
            FluentIcon.SETTING,
            "软件UI主题",
            "Theme",
            "跟随 Windows 或强制浅色/深色；Qt 界面立即生效",
            self.theme_box,
        )

        self.wegame_edit = QLineEdit(app.data.settings.wegame_path)
        self.wegame_edit.setMinimumWidth(320)
        self._card(
            FluentIcon.GAME,
            "WeGame 启动路径",
            "WeGame Launcher",
            "目前只记录路径；WeGame 登录流程后续接入",
            self._path_control(self.wegame_edit),
        )

        self.launcher_edit = QLineEdit(app.data.settings.launcher_path)
        self.launcher_edit.setMinimumWidth(320)
        self._card(
            FluentIcon.FOLDER,
            "三角洲启动路径",
            "Delta Force Launcher",
            "五账号一键运行使用此路径启动官方启动器",
            self._path_control(self.launcher_edit),
        )

        self.auto_switch = SwitchButton()
        self.auto_switch.setChecked(app.data.settings.auto_mode)
        auto_box = QWidget()
        auto_layout = QVBoxLayout(auto_box)
        auto_layout.setContentsMargins(0, 0, 0, 0)
        auto_layout.setSpacing(5)
        auto_top = QHBoxLayout()
        auto_top.addWidget(QLabel("到点自动上号"))
        auto_top.addStretch(1)
        auto_top.addWidget(self.auto_switch)
        auto_layout.addLayout(auto_top)
        auto_grid = QGridLayout()
        auto_grid.setHorizontalSpacing(8)
        auto_grid.setVerticalSpacing(4)
        self.wake_spin = self._minute_spin(app.data.settings.wake_buffer_minutes)
        self.merge_spin = self._minute_spin(app.data.settings.merge_window_minutes)
        self.retry_spin = self._minute_spin(app.data.settings.retry_minutes)
        self.check_spin = self._minute_spin(app.data.settings.check_period_minutes)
        for index, (label, spin) in enumerate(
            (("唤醒缓冲", self.wake_spin), ("合并窗口", self.merge_spin), ("异常重试", self.retry_spin), ("检查周期", self.check_spin))
        ):
            auto_grid.addWidget(QLabel(label), index // 2, (index % 2) * 2)
            auto_grid.addWidget(spin, index // 2, (index % 2) * 2 + 1)
        auto_layout.addLayout(auto_grid)
        self._card(
            FluentIcon.SYNC,
            "自动模式",
            "Auto Mode",
            "到点自动上号与队列检查参数",
            auto_box,
        )

        self._card(
            FluentIcon.INFO,
            "关于 BetterDF",
            "About",
            "版本 1.1.0 · PySide6 + Fluent Widgets · 只做屏幕识别与常规键鼠输入",
            None,
        )
        self.cards.addStretch(1)

    def _card(self, icon, title: str, english: str, description: str, control: QWidget | None) -> None:
        card = CardWidget()
        card.setMinimumHeight(86)
        row = QHBoxLayout(card)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(14)
        icon_widget = IconWidget(icon)
        icon_widget.setFixedSize(26, 26)
        row.addWidget(icon_widget)
        text = QVBoxLayout()
        text.setSpacing(1)
        heading = QLabel(title)
        heading.setStyleSheet("font-size:14px;font-weight:600;")
        subtitle = QLabel(english)
        subtitle.setStyleSheet("font-size:10px;color:#8B9BB0;")
        description_label = QLabel(description)
        description_label.setStyleSheet("font-size:10px;color:#8B9BB0;")
        description_label.setWordWrap(True)
        text.addWidget(heading)
        text.addWidget(subtitle)
        text.addWidget(description_label)
        row.addLayout(text, 1)
        if control is not None:
            row.addWidget(control)
        self.cards.addWidget(card)

    def _minute_spin(self, value: float) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(0.0, 120.0)
        spin.setDecimals(1)
        spin.setSingleStep(0.5)
        spin.setSuffix(" 分")
        spin.setValue(float(value))
        spin.setMinimumWidth(88)
        return spin

    def _path_control(self, edit: QLineEdit) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(edit, 1)
        browse = PushButton("选择")
        browse.clicked.connect(lambda _checked=False, target=edit: self._browse(target))
        row.addWidget(browse)
        return box

    def _browse(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择 exe", target.text(), "可执行文件 (*.exe)")
        if path:
            target.setText(path)

    def save(self) -> None:
        mode = self.theme_box.currentText()
        self.app.data.settings.theme_mode = mode
        self.app.data.settings.wegame_path = self.wegame_edit.text().strip()
        self.app.data.settings.launcher_path = self.launcher_edit.text().strip()
        self.app.data.settings.auto_mode = self.auto_switch.isChecked()
        self.app.data.settings.wake_buffer_minutes = self.wake_spin.value()
        self.app.data.settings.merge_window_minutes = self.merge_spin.value()
        self.app.data.settings.retry_minutes = self.retry_spin.value()
        self.app.data.settings.check_period_minutes = self.check_spin.value()
        self.app.save_data()
        setTheme(THEME_MAP.get(mode, Theme.AUTO))
        InfoBar.success("已保存", "设置已保存", parent=self, duration=2200)


class QtApp(FluentWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("BetterDF · 特勤处制造助手")
        self.resize(1120, 720)
        self.setMinimumSize(1000, 640)
        self.store = Store()
        self.data = self.store.load()
        self.craft_store = CraftStateStore(self.store.config_file.with_name("craft_state.json"))
        setThemeColor("#F38CB4")
        setTheme(THEME_MAP.get(self.data.settings.theme_mode, Theme.AUTO))

        self.overview = OverviewPage(self)
        self.flow_editor = FlowEditorPage(self)
        self.logs = LogPage()
        self.settings_page = SettingsPage(self)
        self.addSubInterface(self.overview, FluentIcon.HOME, "总览")
        self.addSubInterface(self.flow_editor, FluentIcon.EDIT, "流程编辑")
        self.addSubInterface(self.logs, FluentIcon.HISTORY, "运行日志")
        self.addSubInterface(self.settings_page, FluentIcon.SETTING, "设置", NavigationItemPosition.BOTTOM)
        self.navigationInterface.setExpandWidth(160)
        self.navigationInterface.expand(useAni=False)
        self._center()

    def _center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center() - self.rect().center())

    def save_data(self) -> None:
        try:
            self.store.save(self.data)
        except OSError:
            pass


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = QtApp()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
