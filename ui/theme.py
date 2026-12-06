from PySide6.QtGui import QColor


class Theme:
    # 窗口尺寸与模式
    FULL_SIZE = (340, 412)
    MINI_SIZE = (136, 124)
    BALL_SIZE = (64, 64)
    EDGE_SNAP_MARGIN = 6

    # 统一外壳圆角与边框宽度
    SHELL_RADIUS = 22.0
    INNER_RADIUS = 14.0
    FRAME_WIDTH = 10.0
    MINI_FRAME_WIDTH = 6.0

    # 窗口与投影
    SHADOW_COLOR = QColor(0, 0, 0, 80)
    SHADOW_SOFT = QColor(0, 0, 0, 38)
    WINDOW_RADIUS = 22.0
    MINI_RADIUS = 22.0

    # 多巴胺外框渐变（热粉 -> 活力橙 -> 电光紫 -> 天蓝/青，降低刺眼感）
    FRAME_TOP = QColor("#F45B9A")
    FRAME_UPPER_MID = QColor("#F58231")
    FRAME_LOWER_MID = QColor("#8B5CF6")
    FRAME_BOTTOM = QColor("#22A6E5")
    FRAME_BORDER = QColor("#F7D060")
    FRAME_HOVER_BORDER = QColor("#38E8C6")
    FRAME_HIGHLIGHT = QColor(255, 255, 255, 42)
    FRAME_INSET_SHADOW = QColor(0, 0, 0, 76)

    # 克制深色内嵌面板（托住多巴胺元素，不抢视线）
    PANEL_TOP = QColor("#1D1633")
    PANEL_MID = QColor("#182036")
    PANEL_BOTTOM = QColor("#132238")
    PANEL_INSET_DARK = QColor(0, 0, 0, 92)
    PANEL_INSET_LIGHT = QColor(255, 255, 255, 16)

    # 顶栏按钮：保留鲜明多巴胺区分，降低过亮描边与泛白感
    BTN_MODE_TOP = QColor("#2596D8")
    BTN_MODE_BOT = QColor("#1B6CA8")
    BTN_MODE_HOVER_TOP = QColor("#36B5E8")
    BTN_MODE_HOVER_BOT = QColor("#2186C4")
    BTN_MODE_BORDER = QColor("#8ECAE6")

    BTN_CLOSE_TOP = QColor("#E84A8A")
    BTN_CLOSE_BOT = QColor("#B8294A")
    BTN_CLOSE_HOVER_TOP = QColor("#F26CA2")
    BTN_CLOSE_HOVER_BOT = QColor("#CE3558")
    BTN_CLOSE_BORDER = QColor("#F4B8D0")

    # 模式切换条：深色低噪底槽 + 暖橙金选中滑块
    SELECTOR_BAR_TOP = QColor("#151026")
    SELECTOR_BAR_BOT = QColor("#1D1433")
    SELECTOR_BAR_BORDER = QColor("#6D4C9E")
    SELECTOR_ACTIVE_TOP = QColor("#F7B538")
    SELECTOR_ACTIVE_BOT = QColor("#E86A2C")
    SELECTOR_ACTIVE_BORDER = QColor("#FFE599")

    # 拉丝纹理与硬件细节
    BRUSH_LINE = QColor(255, 255, 255, 8)
    SCREW_FACE_TOP = QColor("#5A657A")
    SCREW_FACE_BOT = QColor("#242B38")
    SCREW_RING = QColor("#11151C")
    SCREW_SLOT = QColor("#131720")
    ROLLER_DARK = QColor("#2E1A5E")
    ROLLER_LIGHT = QColor("#38D6BE")
    BLADE_TOOTH = QColor("#F2C94C")

    # LED 状态指示灯
    LED_IDLE = QColor("#34D9BE")
    LED_HOVER = QColor("#F7C948")
    LED_SHREDDING = QColor("#F25292")

    # 进纸槽与液晶显示窗
    SLOT_DARK_TOP = QColor("#100A1F")
    SLOT_DARK_MID = QColor("#1D1236")
    SLOT_LIP = QColor("#C95B38")
    SLOT_HOVER_TOP = QColor("#E85D96")
    SLOT_HOVER_BOTTOM = QColor("#F2B84B")

    LCD_TOP = QColor("#131026")
    LCD_BOTTOM = QColor("#191533")
    LCD_BORDER = QColor("#4A6FA5")
    LCD_GLARE = QColor(255, 255, 255, 12)

    # 出纸托盘与纸张卡片
    TRAY_TOP = QColor("#110D22")
    TRAY_BOTTOM = QColor("#18122E")
    TRAY_BORDER = QColor("#5B438A")
    TRAY_SHADOW = QColor(0, 0, 0, 100)

    PAPER_TOP = QColor("#FAF6EE")
    PAPER_BOTTOM = QColor("#F7E4EC")
    PAPER_BORDER = QColor("#D96B43")
    PAPER_TEXT = QColor("#221538")

    # 多巴胺碎纸屑色板（保留丰富色调，去掉荧光刺眼感）
    SUCCESS_STRIPS = [
        QColor("#F25292"),
        QColor("#F7C948"),
        QColor("#34D9BE"),
        QColor("#38A3E8"),
        QColor("#F27D3B"),
        QColor("#B37FEB"),
    ]
    WARN_STRIPS = [
        QColor("#E6486E"),
        QColor("#E89638"),
    ]
