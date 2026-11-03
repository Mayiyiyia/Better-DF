"""流程编辑页：简单模式 + 高级 YAML。"""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QTabWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    ComboBox,
    InfoBar,
    PrimaryPushButton,
    PushButton,
    TableWidget,
    TextEdit,
    isDarkTheme,
)

from delta_ops.constants import ROOT, TEMPLATE_DIR
from delta_ops.models import new_id
from delta_ops.scenario import load_bundle, validate_bundle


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
        try:
            import yaml

            raw = path.read_text(encoding="utf-8")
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
