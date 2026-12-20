"""通知页：任务开始/结束/账号失败时推送报告（Windows/Webhook/飞书/OneBot）。

默认全部关闭。密钥（飞书签名密钥、OneBot Token、Webhook 地址）明文保存在
本机 data/config.json，不要把配置文件发给别人；日志与通知正文不会带出密钥，
QQ 号打码，不带截图、不含任何密码信息。

界面为折叠卡片：总开关卡在最上，四渠道各一张卡。折叠时一行
（图标 + 名称 + 一句说明 + 开关 + 展开按钮），已启用的卡默认展开；
展开区只有标题 + 一句小说明 + 右侧短输入框，没有大段说明文字。
改动实时保存（防抖写盘），没有保存按钮。
"""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    CardWidget,
    FluentIcon,
    IconWidget,
    InfoBar,
    LineEdit,
    PushButton,
    ScrollArea,
    StrongBodyLabel,
    SwitchButton,
)

try:  # qfluentwidgets 标准组件；缺失时回退普通输入框（密码回显模式）
    from qfluentwidgets import PasswordLineEdit
except ImportError:  # pragma: no cover
    PasswordLineEdit = None

try:
    from qfluentwidgets import ComboBox
except ImportError:  # pragma: no cover
    from PySide6.QtWidgets import QComboBox as ComboBox

try:  # 展开/收起用透明按钮，不抢开关的视觉；缺失时回退普通按钮
    from qfluentwidgets import TransparentPushButton as _ExpandButton
except ImportError:  # pragma: no cover
    _ExpandButton = PushButton

from delta_ops.notifications import (
    CHANNEL_LABELS,
    FeishuNotifyConfig,
    NotificationService,
    NotificationSettings,
    OneBotNotifyConfig,
    WebhookNotifyConfig,
    WindowsNotifyConfig,
    validate_channel,
)

logger = logging.getLogger(__name__)

# 布局规范：卡片间距与展开区行间距宽松，输入框为右侧短框，不再全宽长条。
CARD_SPACING = 14
ROW_SPACING = 14
INPUT_WIDTH = 260


def _icon(name: str):
    return getattr(FluentIcon, name, FluentIcon.INFO)


def _password_edit(parent) -> QWidget:
    if PasswordLineEdit is not None:
        return PasswordLineEdit(parent)
    edit = LineEdit(parent)
    edit.setEchoMode(QLineEdit.Password)
    return edit


class _HeaderArea(QWidget):
    """卡片头部的标题区：点它展开/收起（开关与展开按钮不在此区域内）。"""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("点击展开/收起")

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class NotificationsPage(QWidget):
    """折叠卡片式通知设置：总开关卡 + 四渠道卡，开关在卡片头行。"""

    testFinished = Signal(str, bool, str)  # channel, ok, error

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.setObjectName("notificationsPage")
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._save_now)
        self._test_buttons: dict[str, PushButton] = {}
        self._card_bodies: dict[str, QWidget] = {}
        self._expand_buttons: dict[str, PushButton] = {}
        self.testFinished.connect(self._on_test_finished)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("通知")
        title.setObjectName("pageTitle")
        title.setStyleSheet("font-size:26px;font-weight:600;")
        subtitle = CaptionLabel("Notifications")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        root.addLayout(header)

        scroll = ScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        content = QWidget()
        self.cards = QVBoxLayout(content)
        self.cards.setContentsMargins(2, 4, 10, 4)
        self.cards.setSpacing(CARD_SPACING)
        scroll.setWidget(content)
        scroll.enableTransparentBackground()
        root.addWidget(scroll, 1)

        settings = app.data.settings.notifications
        self._build_master_card(settings)
        self._build_windows_card(settings)
        self._build_webhook_card(settings)
        self._build_feishu_card(settings)
        self._build_onebot_card(settings)
        self.cards.addStretch(1)
        self._connect_realtime_save()

    def _connect_realtime_save(self) -> None:
        """改了就实时保存：开关/下拉立即排队，输入框防抖 600ms 写盘。"""
        for switch in (
            self.enabled_switch, self.on_start_switch, self.on_finish_switch,
            self.on_failure_switch, self.include_accounts_switch,
            self.include_departments_switch, self.windows_switch,
            self.webhook_switch, self.feishu_switch, self.onebot_switch,
        ):
            switch.checkedChanged.connect(lambda _checked=False: self._schedule_save())
        for edit in (
            self.webhook_url, self.webhook_send_to, self.feishu_url,
            self.feishu_secret, self.feishu_keyword, self.onebot_url,
            self.onebot_token, self.onebot_user_id, self.onebot_group_id,
        ):
            edit.textChanged.connect(lambda _text="": self._schedule_save())
        self.onebot_type.currentIndexChanged.connect(
            lambda _index=0: self._schedule_save()
        )

    def _schedule_save(self) -> None:
        self._save_timer.start()

    def _save_now(self) -> None:
        try:
            self.app.data.settings.notifications = self.collect()
            self.app.save_data()
        except Exception as exc:  # 实时保存失败只记日志，不打断填写
            logger.warning("通知设置实时保存失败：%s", exc)

    # ------------------------------------------------------------------ 卡片骨架
    def _expandable_card(
        self,
        key: str,
        icon,
        title: str,
        summary: str,
        *,
        checked: bool,
        expanded: bool,
        switch_tip: str,
    ):
        """建一张折叠卡，返回 (展开区布局, 头行开关)。

        折叠时只剩一行：图标 + 名称/一句说明 + 开关 + 展开按钮。
        展开区只放设置行（标题 + 一句小说明 + 右侧输入框）。
        """
        card = CardWidget()
        outer = QVBoxLayout(card)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(14)
        icon_widget = IconWidget(icon)
        icon_widget.setFixedSize(26, 26)
        head.addWidget(icon_widget, 0, Qt.AlignVCenter)

        header_area = _HeaderArea()
        text = QVBoxLayout(header_area)
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        text.addWidget(StrongBodyLabel(title))
        summary_label = CaptionLabel(summary)
        summary_label.setWordWrap(True)
        text.addWidget(summary_label)
        head.addWidget(header_area, 1)

        switch = SwitchButton()
        switch.setChecked(bool(checked))
        switch.setToolTip(switch_tip)
        head.addWidget(switch, 0, Qt.AlignVCenter)

        expand_button = _ExpandButton("收起 ▲" if expanded else "展开 ▼")
        expand_button.setToolTip("展开/收起这张卡片的设置")
        head.addWidget(expand_button, 0, Qt.AlignVCenter)
        outer.addLayout(head)

        divider = QFrame()
        divider.setFrameShape(QFrame.HLine)
        divider.setFrameShadow(QFrame.Sunken)
        outer.addWidget(divider)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        # 左侧缩进对齐标题文字（图标 26 + 间距 14），设置行不再贴卡片边。
        body_layout.setContentsMargins(40, 0, 0, 0)
        body_layout.setSpacing(ROW_SPACING)
        outer.addWidget(body)

        def set_expanded(value: bool) -> None:
            body.setVisible(value)
            divider.setVisible(value)
            expand_button.setText("收起 ▲" if value else "展开 ▼")

        def toggle() -> None:
            set_expanded(not body.isVisible())

        header_area.clicked.connect(toggle)
        expand_button.clicked.connect(lambda _checked=False: toggle())
        set_expanded(bool(expanded))

        self.cards.addWidget(card)
        self._card_bodies[key] = body
        self._expand_buttons[key] = expand_button
        return body_layout, switch

    @staticmethod
    def _row_text(title: str, description: str) -> QVBoxLayout:
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(BodyLabel(title))
        desc = CaptionLabel(description)
        desc.setWordWrap(True)
        text.addWidget(desc)
        return text

    @classmethod
    def _switch_row(cls, layout, title: str, description: str, checked: bool) -> SwitchButton:
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addLayout(cls._row_text(title, description), 1)
        switch = SwitchButton()
        switch.setChecked(bool(checked))
        row.addWidget(switch, 0, Qt.AlignVCenter)
        layout.addLayout(row)
        return switch

    @classmethod
    def _field_row(cls, layout, title: str, description: str, control: QWidget) -> QWidget:
        control.setFixedWidth(INPUT_WIDTH)
        row = QHBoxLayout()
        row.setSpacing(14)
        row.addLayout(cls._row_text(title, description), 1)
        row.addWidget(control, 0, Qt.AlignVCenter)
        layout.addLayout(row)
        return control

    def _test_row(self, layout, channel: str) -> None:
        row = QHBoxLayout()
        row.addStretch(1)
        button = PushButton("发送测试通知")
        button.clicked.connect(lambda _checked=False, c=channel: self._test(c))
        row.addWidget(button)
        layout.addLayout(row)
        self._test_buttons[channel] = button

    # ------------------------------------------------------------------ 各卡片
    def _build_master_card(self, settings: NotificationSettings) -> None:
        layout, self.enabled_switch = self._expandable_card(
            "master",
            FluentIcon.RINGER,
            "任务通知",
            "任务结束时推送完成报告，默认关闭",
            checked=settings.enabled,
            expanded=settings.enabled,
            switch_tip="启用通知（总开关）",
        )
        self.on_start_switch = self._switch_row(
            layout, "任务开始时通知", "开始运行时先发一条", settings.on_start
        )
        self.on_finish_switch = self._switch_row(
            layout, "任务结束时通知", "全部跑完后发送完成报告", settings.on_finish
        )
        self.on_failure_switch = self._switch_row(
            layout,
            "账号失败时立即通知",
            "账号失败时立即发一条",
            settings.on_account_failure,
        )
        self.include_accounts_switch = self._switch_row(
            layout,
            "报告包含每个账号明细",
            "列出每账号结果与用时",
            settings.include_accounts,
        )
        self.include_departments_switch = self._switch_row(
            layout,
            "报告包含四部门明细",
            "列出四部门领取/续造",
            settings.include_departments,
        )

    def _build_windows_card(self, settings: NotificationSettings) -> None:
        layout, self.windows_switch = self._expandable_card(
            "windows",
            _icon("MESSAGE"),
            "Windows 通知",
            "在本机右下角弹出系统通知",
            checked=settings.windows.enabled,
            expanded=settings.windows.enabled,
            switch_tip="启用 Windows 通知",
        )
        self._test_row(layout, "windows")

    def _build_webhook_card(self, settings: NotificationSettings) -> None:
        layout, self.webhook_switch = self._expandable_card(
            "webhook",
            _icon("LINK"),
            "Webhook",
            "向你自己的服务 POST JSON 报告",
            checked=settings.webhook.enabled,
            expanded=settings.webhook.enabled,
            switch_tip="启用 Webhook",
        )
        self.webhook_url = self._field_row(
            layout, "Webhook 地址", "接收 POST JSON 的地址", LineEdit(self)
        )
        self.webhook_url.setPlaceholderText("https://example.com/hook")
        self.webhook_url.setText(settings.webhook.url)
        self.webhook_send_to = self._field_row(
            layout, "接收标识 send_to", "可选，透传给你的服务", LineEdit(self)
        )
        self.webhook_send_to.setPlaceholderText("可选")
        self.webhook_send_to.setText(settings.webhook.send_to)
        self._test_row(layout, "webhook")

    def _build_feishu_card(self, settings: NotificationSettings) -> None:
        layout, self.feishu_switch = self._expandable_card(
            "feishu",
            _icon("CHAT"),
            "飞书",
            "推送到飞书群自定义机器人",
            checked=settings.feishu.enabled,
            expanded=settings.feishu.enabled,
            switch_tip="启用飞书",
        )
        self.feishu_url = self._field_row(
            layout, "Webhook 地址", "飞书群自定义机器人地址", LineEdit(self)
        )
        self.feishu_url.setPlaceholderText("https://open.feishu.cn/open-apis/bot/v2/hook/…")
        self.feishu_url.setText(settings.feishu.webhook_url)
        self.feishu_secret = self._field_row(
            layout, "签名密钥", "可选，开启签名校验时填", _password_edit(self)
        )
        self.feishu_secret.setPlaceholderText("可选")
        self.feishu_secret.setText(settings.feishu.secret)
        self.feishu_keyword = self._field_row(
            layout, "关键词", "可选，开启关键词校验时填", LineEdit(self)
        )
        self.feishu_keyword.setPlaceholderText("可选")
        self.feishu_keyword.setText(settings.feishu.keyword)
        self._test_row(layout, "feishu")

    def _build_onebot_card(self, settings: NotificationSettings) -> None:
        layout, self.onebot_switch = self._expandable_card(
            "onebot",
            _icon("PEOPLE"),
            "OneBot（QQ）",
            "通过 OneBot 服务推送到 QQ 私聊或群聊",
            checked=settings.onebot.enabled,
            expanded=settings.onebot.enabled,
            switch_tip="启用 OneBot",
        )
        self.onebot_url = self._field_row(
            layout, "服务地址", "OneBot HTTP 服务地址", LineEdit(self)
        )
        self.onebot_url.setPlaceholderText("http://127.0.0.1:3000")
        self.onebot_url.setText(settings.onebot.base_url)
        self.onebot_token = self._field_row(
            layout, "Token", "可选，服务访问令牌", _password_edit(self)
        )
        self.onebot_token.setPlaceholderText("可选")
        self.onebot_token.setText(settings.onebot.token)
        self.onebot_type = ComboBox(self)
        self.onebot_type.addItems(["私聊", "群聊"])
        self.onebot_type.setCurrentIndex(1 if settings.onebot.message_type == "group" else 0)
        self._field_row(layout, "发送到", "QQ 私聊或群聊", self.onebot_type)
        self.onebot_user_id = self._field_row(
            layout, "QQ 号", "私聊时填，纯数字", LineEdit(self)
        )
        self.onebot_user_id.setPlaceholderText("纯数字")
        self.onebot_user_id.setText(settings.onebot.user_id)
        self.onebot_group_id = self._field_row(
            layout, "群号", "群聊时填，纯数字", LineEdit(self)
        )
        self.onebot_group_id.setPlaceholderText("纯数字")
        self.onebot_group_id.setText(settings.onebot.group_id)
        self._test_row(layout, "onebot")

    # ------------------------------------------------------------------ 收集/测试
    def collect(self) -> NotificationSettings:
        return NotificationSettings(
            enabled=self.enabled_switch.isChecked(),
            on_start=self.on_start_switch.isChecked(),
            on_finish=self.on_finish_switch.isChecked(),
            on_account_failure=self.on_failure_switch.isChecked(),
            include_accounts=self.include_accounts_switch.isChecked(),
            include_departments=self.include_departments_switch.isChecked(),
            windows=WindowsNotifyConfig(enabled=self.windows_switch.isChecked()),
            webhook=WebhookNotifyConfig(
                enabled=self.webhook_switch.isChecked(),
                url=self.webhook_url.text().strip(),
                send_to=self.webhook_send_to.text().strip(),
            ),
            feishu=FeishuNotifyConfig(
                enabled=self.feishu_switch.isChecked(),
                webhook_url=self.feishu_url.text().strip(),
                secret=self.feishu_secret.text().strip(),
                keyword=self.feishu_keyword.text().strip(),
            ),
            onebot=OneBotNotifyConfig(
                enabled=self.onebot_switch.isChecked(),
                base_url=self.onebot_url.text().strip(),
                token=self.onebot_token.text().strip(),
                message_type="group" if self.onebot_type.currentIndex() == 1 else "private",
                user_id=self.onebot_user_id.text().strip(),
                group_id=self.onebot_group_id.text().strip(),
            ),
        )

    def _test(self, channel: str) -> None:
        settings = self.collect()
        error = validate_channel(channel, settings)
        if error:
            InfoBar.error(
                f"{CHANNEL_LABELS[channel]}配置有误", error, parent=self, duration=4000
            )
            return
        button = self._test_buttons.get(channel)
        if button is not None:
            button.setEnabled(False)
            button.setText("发送中…")
        service = NotificationService(
            settings,
            windows_notifier=getattr(self.app, "show_windows_notification", None),
        )

        def send() -> None:
            result = service.send_test(channel)
            self.testFinished.emit(channel, result.ok, result.error)

        threading.Thread(
            target=send, name=f"betterdf-notify-test-{channel}", daemon=True
        ).start()

    def _on_test_finished(self, channel: str, ok: bool, error: str) -> None:
        button = self._test_buttons.get(channel)
        if button is not None:
            button.setEnabled(True)
            button.setText("发送测试通知")
        label = CHANNEL_LABELS.get(channel, channel)
        if ok:
            InfoBar.success("测试成功", f"{label}已收到测试通知", parent=self, duration=3000)
        else:
            InfoBar.error("测试失败", f"{label}：{error}", parent=self, duration=5000)
