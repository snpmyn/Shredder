from PySide6.QtGui import QColor


class Theme:
    # 窗口尺寸与模式（上下分体机箱 + 底部独立托盘）
    FULL_SIZE = (352, 468)
    BALL_SIZE = (64, 64)
    EDGE_SNAP_MARGIN = 6

    # 统一外壳圆角与边框宽度
    SHELL_RADIUS = 16.0
    INNER_RADIUS = 12.0
    TRAY_RADIUS = 12.0
    FRAME_WIDTH = 8.0

    # 深色拟物外壳与内嵌面板
    FRAME_TOP = QColor("#2A2C33")
    FRAME_UPPER_MID = QColor("#212329")
    FRAME_LOWER_MID = QColor("#1A1C21")
    FRAME_BOTTOM = QColor("#14161A")
    FRAME_BORDER = QColor("#464A56")
    FRAME_HOVER_BORDER = QColor("#F59E0B")
    FRAME_HIGHLIGHT = QColor(255, 255, 255, 26)

    PANEL_TOP = QColor("#181A1F")
    PANEL_MID = QColor("#14161B")
    PANEL_BOTTOM = QColor("#101216")
    PANEL_INSET_LIGHT = QColor(255, 255, 255, 14)

    # 顶栏与功能按钮
    BTN_MODE_TOP = QColor("#323642")
    BTN_MODE_BOT = QColor("#23262F")
    BTN_MODE_HOVER_TOP = QColor("#3E4352")
    BTN_MODE_HOVER_BOT = QColor("#2B2F3B")
    BTN_MODE_BORDER = QColor("#686F82")

    BTN_CLOSE_TOP = QColor("#9E2A3B")
    BTN_CLOSE_BOT = QColor("#731B29")
    BTN_CLOSE_HOVER_TOP = QColor("#C4374D")
    BTN_CLOSE_HOVER_BOT = QColor("#8F2233")
    BTN_CLOSE_BORDER = QColor("#E07A88")

    BTN_PICK_TOP = QColor("#2C303B")
    BTN_PICK_BOT = QColor("#1E2129")
    BTN_PICK_HOVER_TOP = QColor("#3A3F4E")
    BTN_PICK_HOVER_BOT = QColor("#272B36")
    BTN_PICK_BORDER = QColor("#666D80")

    # 模式切换条：深色低噪底槽 + 暖琥珀橙选中态
    SELECTOR_BAR_TOP = QColor("#121419")
    SELECTOR_BAR_BOT = QColor("#171920")
    SELECTOR_BAR_BORDER = QColor("#363B48")
    SELECTOR_ACTIVE_TOP = QColor("#F59E0B")
    SELECTOR_ACTIVE_BOT = QColor("#D97706")
    SELECTOR_ACTIVE_BORDER = QColor("#FDE68A")

    # 拉丝纹理与进纸滚轮/齿刃
    BRUSH_LINE = QColor(255, 255, 255, 7)
    ROLLER_DARK = QColor("#1F222B")
    ROLLER_LIGHT = QColor("#52586A")
    BLADE_TOOTH = QColor("#F59E0B")

    # LED 状态指示灯
    LED_IDLE = QColor("#34D9BE")
    LED_HOVER = QColor("#F7C948")
    LED_SHREDDING = QColor("#F59E0B")

    # 顶部进纸槽与状态显示区
    SLOT_DARK_TOP = QColor("#0B0C0F")
    SLOT_DARK_MID = QColor("#14171D")
    SLOT_LIP = QColor("#4A5060")
    SLOT_HOVER_TOP = QColor("#3B280C")
    SLOT_HOVER_BOTTOM = QColor("#6B440E")

    LCD_TOP = QColor("#111318")
    LCD_BOTTOM = QColor("#15181F")
    LCD_BORDER = QColor("#2E3340")
    LCD_GLARE = QColor(255, 255, 255, 10)

    # 底部独立出纸托盘与纸张卡片
    TRAY_TOP = QColor("#101216")
    TRAY_BOTTOM = QColor("#171A21")
    TRAY_BORDER = QColor("#3E4352")

    PAPER_TOP = QColor("#FFFBEB")
    PAPER_BOTTOM = QColor("#FDE68A")
    PAPER_BORDER = QColor("#D97706")
    PAPER_TEXT = QColor("#1F1608")

    # 碎屑色板
    SUCCESS_STRIPS = [
        QColor("#F25292"),
        QColor("#F7C948"),
        QColor("#34D9BE"),
        QColor("#38A3E8"),
        QColor("#F27D3B"),
        QColor("#B37FEB"),
    ]
