from PySide6.QtGui import QColor


class Theme:
    # 窗口尺寸与模式
    FULL_SIZE = (340, 412)
    MINI_SIZE = (136, 124)

    # 窗口与投影
    SHADOW_COLOR = QColor(0, 0, 0, 95)
    SHADOW_SOFT = QColor(0, 0, 0, 46)
    WINDOW_RADIUS = 26.0
    INNER_RADIUS = 20.0
    MINI_RADIUS = 28.0

    # 拉丝金属外框渐变
    FRAME_TOP = QColor("#8791A3")
    FRAME_UPPER_MID = QColor("#4B5567")
    FRAME_LOWER_MID = QColor("#29303D")
    FRAME_BOTTOM = QColor("#161A22")
    FRAME_BORDER = QColor("#AEBACF")
    FRAME_HIGHLIGHT = QColor(255, 255, 255, 48)
    FRAME_INSET_SHADOW = QColor(0, 0, 0, 72)

    # 内部磨砂暗色面板
    PANEL_TOP = QColor("#242A35")
    PANEL_MID = QColor("#191E27")
    PANEL_BOTTOM = QColor("#12151C")
    PANEL_INSET_DARK = QColor(0, 0, 0, 96)
    PANEL_INSET_LIGHT = QColor(255, 255, 255, 16)

    # 拉丝纹理与硬件细节
    BRUSH_LINE = QColor(255, 255, 255, 9)
    SCREW_FACE_TOP = QColor("#647085")
    SCREW_FACE_BOT = QColor("#262D3A")
    SCREW_RING = QColor("#11151C")
    SCREW_SLOT = QColor("#131720")
    ROLLER_DARK = QColor("#1C222D")
    ROLLER_LIGHT = QColor("#4A5568")
    BLADE_TOOTH = QColor("#CBD5E1")

    # LED 状态指示灯
    LED_IDLE = QColor("#34D399")
    LED_HOVER = QColor("#FBBF24")
    LED_SHREDDING = QColor("#F87171")

    # 进纸槽与液晶显示窗
    SLOT_DARK_TOP = QColor("#06070A")
    SLOT_DARK_MID = QColor("#0E1218")
    SLOT_LIP = QColor("#3B4454")
    SLOT_HOVER_TOP = QColor("#7C2D12")
    SLOT_HOVER_BOTTOM = QColor("#F59E0B")

    LCD_TOP = QColor("#0A0E14")
    LCD_BOTTOM = QColor("#151D26")
    LCD_BORDER = QColor("#334155")
    LCD_GLARE = QColor(255, 255, 255, 18)

    # 出纸托盘与碎纸屑色板
    TRAY_TOP = QColor("#10131A")
    TRAY_BOTTOM = QColor("#1A202C")
    TRAY_BORDER = QColor("#2D3748")
    TRAY_SHADOW = QColor(0, 0, 0, 110)

    PAPER_TOP = QColor("#FFFFFF")
    PAPER_BOTTOM = QColor("#E2E8F0")
    PAPER_BORDER = QColor("#94A3B8")
    PAPER_TEXT = QColor("#1E293B")

    SUCCESS_STRIPS = [
        QColor("#F8FAFC"),
        QColor("#E2E8F0"),
        QColor("#CBD5E1"),
        QColor("#FDE68A"),
    ]
    WARN_STRIPS = [
        QColor("#FCA5A5"),
        QColor("#F87171"),
    ]
