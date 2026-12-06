from PySide6.QtGui import QColor


class Theme:
    # 窗口尺寸与模式
    FULL_SIZE = (340, 412)
    MINI_SIZE = (136, 124)

    # 统一外壳圆角（缩小与放大后四个角圆角大小一致）
    SHELL_RADIUS = 22.0
    INNER_RADIUS = 14.0
    FRAME_WIDTH = 10.0
    MINI_FRAME_WIDTH = 6.0

    # 窗口与投影
    SHADOW_COLOR = QColor(0, 0, 0, 95)
    SHADOW_SOFT = QColor(0, 0, 0, 46)
    WINDOW_RADIUS = 22.0
    MINI_RADIUS = 22.0

    # 多巴胺风格外框渐变（热粉 -> 活力橙 -> 柠檬黄 -> 电光紫/青）
    FRAME_TOP = QColor("#FF3B9A")
    FRAME_UPPER_MID = QColor("#FF7A1A")
    FRAME_LOWER_MID = QColor("#9B5DE5")
    FRAME_BOTTOM = QColor("#00BBF9")
    FRAME_BORDER = QColor("#FFE600")
    FRAME_HOVER_BORDER = QColor("#00F5D4")
    FRAME_HIGHLIGHT = QColor(255, 255, 255, 70)
    FRAME_INSET_SHADOW = QColor(0, 0, 0, 72)

    # 明亮饱满的多巴胺内嵌面板与控件色系
    PANEL_TOP = QColor("#231942")
    PANEL_MID = QColor("#1B263B")
    PANEL_BOTTOM = QColor("#132A4A")
    PANEL_INSET_DARK = QColor(0, 0, 0, 96)
    PANEL_INSET_LIGHT = QColor(255, 255, 255, 24)

    # 多巴胺顶栏按钮与模式长条框配色
    BTN_MODE_TOP = QColor("#00BBF9")
    BTN_MODE_BOT = QColor("#0077B6")
    BTN_MODE_HOVER_TOP = QColor("#00F5D4")
    BTN_MODE_HOVER_BOT = QColor("#00BBF9")
    BTN_MODE_BORDER = QColor("#90E0EF")

    BTN_CLOSE_TOP = QColor("#FF3B9A")
    BTN_CLOSE_BOT = QColor("#D90429")
    BTN_CLOSE_HOVER_TOP = QColor("#FF70B5")
    BTN_CLOSE_HOVER_BOT = QColor("#FF2A6D")
    BTN_CLOSE_BORDER = QColor("#FFC2E2")

    SELECTOR_BAR_TOP = QColor("#18102E")
    SELECTOR_BAR_BOT = QColor("#251647")
    SELECTOR_BAR_BORDER = QColor("#FF6EC7")
    SELECTOR_ACTIVE_TOP = QColor("#FFBE0B")
    SELECTOR_ACTIVE_BOT = QColor("#FF5400")
    SELECTOR_ACTIVE_BORDER = QColor("#FFF3B0")

    # 拉丝纹理与硬件细节
    BRUSH_LINE = QColor(255, 255, 255, 11)
    SCREW_FACE_TOP = QColor("#647085")
    SCREW_FACE_BOT = QColor("#262D3A")
    SCREW_RING = QColor("#11151C")
    SCREW_SLOT = QColor("#131720")
    ROLLER_DARK = QColor("#3A0CA3")
    ROLLER_LIGHT = QColor("#00F5D4")
    BLADE_TOOTH = QColor("#FFE600")

    # LED 状态指示灯
    LED_IDLE = QColor("#00F5D4")
    LED_HOVER = QColor("#FFE600")
    LED_SHREDDING = QColor("#FF3B9A")

    # 进纸槽与液晶显示窗
    SLOT_DARK_TOP = QColor("#120824")
    SLOT_DARK_MID = QColor("#241042")
    SLOT_LIP = QColor("#FF5400")
    SLOT_HOVER_TOP = QColor("#FF3B9A")
    SLOT_HOVER_BOTTOM = QColor("#FFE600")

    LCD_TOP = QColor("#14102B")
    LCD_BOTTOM = QColor("#1F1842")
    LCD_BORDER = QColor("#00BBF9")
    LCD_GLARE = QColor(255, 255, 255, 22)

    # 出纸托盘与多巴胺碎纸屑色板
    TRAY_TOP = QColor("#120D26")
    TRAY_BOTTOM = QColor("#1C1438")
    TRAY_BORDER = QColor("#9B5DE5")
    TRAY_SHADOW = QColor(0, 0, 0, 110)

    PAPER_TOP = QColor("#FFFDF7")
    PAPER_BOTTOM = QColor("#FFE8F3")
    PAPER_BORDER = QColor("#FF5400")
    PAPER_TEXT = QColor("#1E1035")

    SUCCESS_STRIPS = [
        QColor("#FF3B9A"),
        QColor("#FFE600"),
        QColor("#00F5D4"),
        QColor("#00BBF9"),
        QColor("#FF7A1A"),
        QColor("#C77DFF"),
    ]
    WARN_STRIPS = [
        QColor("#FF2A6D"),
        QColor("#FF9E00"),
    ]
