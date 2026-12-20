"""流程编辑页：顶层任务顺序真实生效 + 登录脚本高级编辑。"""

from __future__ import annotations

import shutil

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    CaptionLabel,
    InfoBar,
    PrimaryPushButton,
    PushButton,
    SegmentedWidget,
    TableWidget,
    TextEdit,
    setCustomStyleSheet,
)

from delta_ops.constants import ROOT, TEMPLATE_DIR
from delta_ops.flow_steps import (
    DEFAULT_FLOW_STEPS,
    FLOW_STEP_DEFS,
    STEP_BY_KEY,
    normalize_flow_steps,
)
from delta_ops.scenario import load_bundle, validate_bundle

LOGIN_SCRIPT = ROOT / "scenarios" / "scripts" / "official_launcher" / "login.yaml"
MONO_QSS = (
    "TextEdit{font-family:'Cascadia Mono','Consolas','Microsoft YaHei UI';"
    "font-size:12px;padding:10px;}"
)


class FlowEditorPage(QWidget):
    """任务流程：勾选/排序后保存，运行器按这个顺序真实执行。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("flowEditorPage")
        self._rows: list[str] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel("流程编辑")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = CaptionLabel("勾选步骤、调整顺序；保存后下一次运行立即生效")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        layout.addLayout(header)

        hint = CaptionLabel(
            "这里的顺序就是运行器真实执行的顺序。停用的步骤不会执行；"
            "“登录/进游戏/进特勤处”负责导航，“四部门制造”使用 DeltaForceSS 流程。"
        )
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # 状态标签必须先创建：_build_login_tab() 里的 load_login() 会写它。
        self.status = CaptionLabel("")

        self.segment = SegmentedWidget(self)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_flow_tab())
        self.stack.addWidget(self._build_login_tab())
        self.segment.addItem("flow", "任务流程", lambda: self.stack.setCurrentIndex(0))
        self.segment.addItem("login", "高级：登录脚本", lambda: self.stack.setCurrentIndex(1))
        self.segment.setCurrentItem("flow")
        layout.addWidget(self.segment)
        layout.addWidget(self.stack, 1)
        layout.addWidget(self.status)

        self.refresh()

    # ---------------------------------------------------------------- flow tab
    def _build_flow_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 12, 4, 4)
        layout.setSpacing(12)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(12)
        for text, slot in (
            ("上移", lambda: self.move_row(-1)),
            ("下移", lambda: self.move_row(1)),
            ("启用/停用", self.toggle_row),
        ):
            button = PushButton(text)
            button.clicked.connect(slot)
            toolbar.addWidget(button)
        probe = PushButton("识别当前画面")
        probe.setToolTip("只读：识别四个部门的状态，不会点击游戏")
        probe.clicked.connect(self.probe_dashboard)
        toolbar.addWidget(probe)
        toolbar.addStretch(1)
        reset = PushButton("恢复默认")
        reset.clicked.connect(self.reset_default)
        toolbar.addWidget(reset)
        save = PrimaryPushButton("保存流程")
        save.clicked.connect(self.save_flow)
        toolbar.addWidget(save)
        layout.addLayout(toolbar)

        self.table = TableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["启用", "步骤", "说明"])
        self.table.setBorderVisible(False)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 60)
        self.table.setColumnWidth(1, 170)
        self.table.setSelectionBehavior(TableWidget.SelectRows)
        self.table.setSelectionMode(TableWidget.SingleSelection)
        self.table.doubleClicked.connect(lambda _index: self.toggle_row())
        layout.addWidget(self.table, 1)
        # 识别结果无结果时不占位：空文本且隐藏，有结果才显示。
        self.probe_label = CaptionLabel("")
        self.probe_label.setWordWrap(True)
        self.probe_label.hide()
        layout.addWidget(self.probe_label)
        return page

    def refresh(self) -> None:
        enabled = normalize_flow_steps(self.app.data.settings.flow_steps)
        self._rows = list(enabled)
        for step in FLOW_STEP_DEFS:
            if step.key not in self._rows:
                self._rows.append(step.key)
        self._render_table(enabled)

    def _render_table(self, enabled: list[str]) -> None:
        self.table.setRowCount(len(self._rows))
        enabled_set = set(enabled)
        for row, key in enumerate(self._rows):
            step = STEP_BY_KEY.get(key)
            name = step.name if step else key
            description = step.description if step else ""
            check = QTableWidgetItem("")
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            check.setCheckState(Qt.Checked if key in enabled_set else Qt.Unchecked)
            check.setData(Qt.UserRole, key)
            self.table.setItem(row, 0, check)
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.UserRole, key)
            self.table.setItem(row, 1, name_item)
            self.table.setItem(row, 2, QTableWidgetItem(description))
        self.status.setText("当前流程：" + " → ".join(enabled))

    def _enabled_keys(self) -> list[str]:
        values = []
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.checkState() == Qt.Checked:
                key = item.data(Qt.UserRole)
                if key in STEP_BY_KEY:
                    values.append(key)
        return values

    def move_row(self, delta: int) -> None:
        row = self.table.currentRow()
        target = row + delta
        if row < 0 or not (0 <= target < len(self._rows)):
            return
        self._rows[row], self._rows[target] = self._rows[target], self._rows[row]
        enabled = self._enabled_keys()
        self._render_table(enabled)
        self.table.selectRow(target)

    def toggle_row(self) -> None:
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if item is None:
            return
        item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)
        self._render_table(self._enabled_keys())

    def save_flow(self) -> None:
        steps = self._enabled_keys()
        if not steps:
            InfoBar.warning("流程为空", "至少启用一个步骤", parent=self, duration=2600)
            return
        self.app.data.settings.flow_steps = normalize_flow_steps(steps)
        self.app.save_data()
        self.status.setText("当前流程：" + " → ".join(self.app.data.settings.flow_steps))
        self.refresh()
        InfoBar.success("已保存", "下一次运行按新流程执行", parent=self, duration=2400)

    def reset_default(self) -> None:
        self.app.data.settings.flow_steps = list(DEFAULT_FLOW_STEPS)
        self.app.save_data()
        self.refresh()
        InfoBar.success("已恢复默认", "登录 → 进游戏 → 进特勤处 → 制造 → 退出", parent=self, duration=2400)

    def _set_probe_text(self, text: str) -> None:
        self.probe_label.setText(text)
        self.probe_label.setVisible(bool(text))

    def probe_dashboard(self) -> None:
        """只读识别当前特勤处总览，用于验证坐标/OCR，不点击任何东西。"""
        try:
            from delta_ops.crafting.delta_flow import DeltaCraftRunner

            runner = DeltaCraftRunner.from_desktop(dry_run=True)
        except Exception as exc:
            InfoBar.error("无法识别", f"请先进入游戏并停在特勤处制造总览。\n{exc}", parent=self, duration=5000)
            return
        try:
            frame = runner.frame_provider()
            if not runner.is_dashboard(frame):
                self._set_probe_text("当前画面不是特勤处制造总览（未识别到“技术中心”）。")
                InfoBar.warning("页面不对", "请停在特勤处制造总览再试", parent=self, duration=3000)
                return
            reads = runner.read_dashboard(frame)
            labels = {
                "idle": "空闲",
                "crafting": "制造中",
                "completed": "待领取",
                "locked": "未解锁",
                "unknown": "未知",
            }
            parts = []
            for key, read in reads.items():
                text = f"{read.name}：{labels.get(read.status, read.status)}"
                if read.remaining:
                    text += f"（{read.remaining // 3600}:{(read.remaining % 3600) // 60:02d}:{read.remaining % 60:02d}）"
                parts.append(text)
            self._set_probe_text("　".join(parts))
            InfoBar.success("识别完成", "已更新四个部门状态", parent=self, duration=2200)
        except Exception as exc:
            self._set_probe_text(f"识别失败：{exc}")
            InfoBar.error("识别失败", str(exc), parent=self, duration=4000)
        finally:
            runner.close()

    # ---------------------------------------------------------------- login tab
    def _build_login_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 12, 4, 4)
        layout.setSpacing(12)
        tip = CaptionLabel(
            "这里是登录流程实际使用的脚本。修改后保存并校验；校验失败会自动恢复备份。"
            "进游戏/特勤处/制造由程序内流程执行，不需要改 YAML。"
        )
        tip.setWordWrap(True)
        layout.addWidget(tip)
        self.editor = TextEdit()
        self.editor.setPlaceholderText("登录脚本 YAML")
        # 追加字体/内边距，不覆盖 Fluent 的主题背景与边框。
        setCustomStyleSheet(self.editor, MONO_QSS, MONO_QSS)
        layout.addWidget(self.editor, 1)
        bar = QHBoxLayout()
        bar.setSpacing(12)
        reload_btn = PushButton("重新加载")
        reload_btn.clicked.connect(self.load_login)
        bar.addWidget(reload_btn)
        validate_btn = PushButton("校验全部脚本")
        validate_btn.clicked.connect(self.validate_file)
        bar.addWidget(validate_btn)
        folder = PushButton("打开目录")
        folder.clicked.connect(self.open_folder)
        bar.addWidget(folder)
        bar.addStretch(1)
        save = PrimaryPushButton("保存登录脚本")
        save.clicked.connect(self.save_login)
        bar.addWidget(save)
        layout.addLayout(bar)
        self.load_login()
        return page

    def load_login(self) -> None:
        try:
            self.editor.setPlainText(LOGIN_SCRIPT.read_text(encoding="utf-8"))
            self.status.setText(str(LOGIN_SCRIPT))
        except Exception as exc:
            InfoBar.error("读取失败", str(exc), parent=self, duration=4000)

    def save_login(self) -> None:
        raw = self.editor.toPlainText()
        try:
            import yaml

            data = yaml.safe_load(raw)
            if not isinstance(data, dict):
                raise ValueError("YAML 顶层必须是对象")
        except Exception as exc:
            InfoBar.error("YAML 错误", str(exc), parent=self, duration=4000)
            return
        backup = LOGIN_SCRIPT.with_suffix(LOGIN_SCRIPT.suffix + ".bak")
        try:
            shutil.copy2(LOGIN_SCRIPT, backup)
            LOGIN_SCRIPT.write_text(raw, encoding="utf-8")
            report = validate_bundle(load_bundle(ROOT / "scenarios"), TEMPLATE_DIR)
            if not report.ok:
                shutil.copy2(backup, LOGIN_SCRIPT)
                messages = "\n".join(str(issue) for issue in report.errors[:4])
                InfoBar.error("保存被拒绝，已恢复备份", messages, parent=self, duration=5000)
                return
        except Exception as exc:
            if backup.exists():
                shutil.copy2(backup, LOGIN_SCRIPT)
            InfoBar.error("保存失败", str(exc), parent=self, duration=4000)
            return
        self.status.setText(f"已保存并校验：{LOGIN_SCRIPT}")
        InfoBar.success("已保存", LOGIN_SCRIPT.name, parent=self, duration=2500)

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
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOGIN_SCRIPT.parent)))
