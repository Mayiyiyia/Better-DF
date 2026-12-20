"""启动器登录页共享视觉逻辑：输入框检测、截图遮挡、错误横幅识别。

executor（填 QQ/等密码回填）与 state_machine（登录前校验/失败截图）
共用这一份实现，避免两处阈值不一致。

背景（2026-12-20 AutoMAS 实测）：启动器动态亮背景下右侧面板灰度
153-162、输入框约 196。旧阈值 150 把面板和输入框连成一个大轮廓，
被尺寸过滤后 0 候选；阈值 170/160 能精确分离。因此按
170 → 160 → 150 回退，取第一个找到两个输入框的阈值结果。

本模块只依赖 numpy（cv2 可用时加速），便于离线合成图单测。
不读取、不记录密码内容；QQ 只在截图遮挡时整块涂黑。
"""

from __future__ import annotations

import re

# 多阈值回退顺序：先高后低，亮背景下先分离输入框与面板。
INPUT_BOX_THRESHOLDS = (170, 160, 150)

# 失败截图无条件遮挡的相对区域（x0, y0, x1, y1，比例）：
# 启动器右侧登录面板的 QQ/密码输入区。即使输入框检测 0 候选，
# 也必须涂黑，QQ 明文不得进入截图文件。
CREDENTIAL_MASK_RECT = (0.55, 0.28, 0.99, 0.72)

# 登录失败/错误横幅关键词（OCR 文本命中即判定登录已失败）。
# 注意不要包含“请输入密码/密码登录”等正常登录页文案。
LOGIN_ERROR_MARKERS = (
    "错误码",
    "异常错误",
    "登录失败",
    "验证失败",
    "密码错误",
    "密码不正确",
    "账号或密码",
    "账号不存在",
    "网络异常",
    "连接失败",
    "保存密码失败",
    "登录超时",
    "账号已被冻结",
    "账号已被封禁",
)

_ERROR_CODE_RE = re.compile(r"(?:错误码|异常)[^0-9]{0,6}([0-9]{4,})")


def _gray(frame):
    """BGR 帧转灰度；无 cv2 时用 numpy 亮度近似。"""
    import numpy as np

    arr = np.asarray(frame)
    if arr.ndim == 2:
        return arr
    try:
        import cv2

        return cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    except Exception:
        # BGR 权重近似（与 cv2 灰度足够接近，阈值留有余量）。
        return (
            arr[..., 0].astype(np.float32) * 0.114
            + arr[..., 1].astype(np.float32) * 0.587
            + arr[..., 2].astype(np.float32) * 0.299
        ).astype(np.uint8)


def _components(mask):
    """二值掩膜连通域，返回 [(x, y, w, h, area)]。cv2 优先，numpy 回退。"""
    try:
        import cv2
        import numpy as np

        contours, _ = cv2.findContours(
            (mask.astype(np.uint8) * 255), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        result = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            result.append((int(x), int(y), int(w), int(h), float(cv2.contourArea(contour))))
        return result
    except Exception:
        return _components_runs(mask)


def _components_runs(mask):
    """游程连通域标注（8 连通），无 cv2 环境的回退实现。"""
    import numpy as np

    height, width = mask.shape[:2]
    parent: list[int] = []
    stats: list[list[int]] = []  # x0, y0, x1, y1, area

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a: int, b: int) -> int:
        ra, rb = find(a), find(b)
        if ra == rb:
            return ra
        parent[rb] = ra
        sa, sb = stats[ra], stats[rb]
        sa[0] = min(sa[0], sb[0])
        sa[1] = min(sa[1], sb[1])
        sa[2] = max(sa[2], sb[2])
        sa[3] = max(sa[3], sb[3])
        sa[4] += sb[4]
        return ra

    prev_runs: list[tuple[int, int, int]] = []  # (x0, x1, label)
    for y in range(height):
        row = mask[y]
        runs: list[tuple[int, int, int]] = []
        x = 0
        while x < width:
            if not row[x]:
                x += 1
                continue
            x0 = x
            while x < width and row[x]:
                x += 1
            x1 = x - 1
            label = len(parent)
            parent.append(label)
            stats.append([x0, y, x1, y, x1 - x0 + 1])
            for px0, px1, plabel in prev_runs:
                if px0 <= x1 + 1 and x0 <= px1 + 1:  # 8 连通重叠
                    label = union(label, plabel)
            runs.append((x0, x1, find(label)))
        prev_runs = runs
    result = []
    seen = set()
    for i in range(len(parent)):
        root = find(i)
        if root in seen:
            continue
        seen.add(root)
        x0, y0, x1, y1, area = stats[root]
        result.append((x0, y0, x1 - x0 + 1, y1 - y0 + 1, float(area)))
    return result


def _candidates_at(gray, threshold: int) -> list[tuple[int, int, int, int]]:
    height, width = gray.shape[:2]
    candidates = []
    for x, y, cw, ch, area in _components(gray > threshold):
        if cw < width * 0.15 or cw > width * 0.40:
            continue
        if ch < height * 0.025 or ch > height * 0.09:
            continue
        if x < width * 0.55 or y < height * 0.30 or y > height * 0.92:
            continue
        if area / float(max(1, cw * ch)) < 0.55:
            continue
        candidates.append((y, x, cw, ch))
    candidates.sort()
    return [(x, y, cw, ch) for y, x, cw, ch in candidates]


def detect_input_boxes(frame, thresholds=INPUT_BOX_THRESHOLDS) -> list[tuple[int, int, int, int]]:
    """启动器右侧浅色输入框（上=QQ，下=密码），返回帧内坐标列表。

    多阈值回退：取第一个找到 >=2 个候选的阈值；都不足 2 个时
    返回候选最多的一次（同数取先试的高阈值）。
    """
    if frame is None or getattr(frame, "size", 0) == 0:
        return []
    try:
        gray = _gray(frame)
    except Exception:
        return []
    if gray is None or gray.size == 0:
        return []
    best: list[tuple[int, int, int, int]] = []
    for threshold in thresholds:
        boxes = _candidates_at(gray, int(threshold))
        if len(boxes) >= 2:
            return boxes
        if len(boxes) > len(best):
            best = boxes
    return best


def mask_login_credentials(frame, boxes=None):
    """返回涂黑 QQ/密码区域的帧副本（无条件遮挡）。

    先按相对区域整块涂黑右侧登录输入区，再把检测到的每个输入框
    外扩涂黑。原帧不修改。检测 0 候选时相对区域仍被遮挡，
    QQ 明文不会进入失败截图。
    """
    import numpy as np

    arr = np.asarray(frame)
    if arr.size == 0:
        return arr.copy()
    masked = arr.copy()
    height, width = masked.shape[:2]
    x0, y0, x1, y1 = CREDENTIAL_MASK_RECT
    masked[int(height * y0):int(height * y1), int(width * x0):int(width * x1)] = 0
    for x, y, w, h in boxes or []:
        pad_x, pad_y = max(4, w // 20), max(4, h // 4)
        xa, ya = max(0, x - pad_x), max(0, y - pad_y)
        xb, yb = min(width, x + w + pad_x), min(height, y + h + pad_y)
        masked[ya:yb, xa:xb] = 0
    return masked


def login_error_reason(texts) -> str | None:
    """OCR 文本命中登录失败/错误横幅时返回原因，否则 None。

    只报告错误类型与错误码，不回显整行 OCR（避免带出账号信息）。
    """
    joined = " ".join(str(text) for text in texts or [])
    plain = "".join(joined.split())
    if not plain:
        return None
    for marker in LOGIN_ERROR_MARKERS:
        if marker in plain:
            code = _ERROR_CODE_RE.search(plain)
            if code:
                return f"启动器登录异常（错误码 {code.group(1)}），保存密码/登录已被启动器拒绝"
            return f"启动器提示登录失败（命中“{marker}”）"
    return None
