from abc import ABC, abstractmethod

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter

TRAY_CORNER_RADIUS: float = 10.0


class TrayEffect(ABC):
    """底部托盘解压效果统一接口"""

    mode_id: str = ""
    short_label: str = ""
    full_name: str = ""

    @abstractmethod
    def clear(self) -> None:
        """清空当前效果状态与残留物"""

    @abstractmethod
    def on_file_fed(self, tray: QRectF, count: int = 1) -> None:
        """当文件进入吞噬/销毁阶段时触发"""

    @abstractmethod
    def sustain(self, tray: QRectF, now_ms: int) -> None:
        """持续销毁期间的周期性补给"""

    @abstractmethod
    def step(self, tray: QRectF, dt: float) -> bool:
        """推进动画与物理模拟，返回是否需要重绘"""

    @abstractmethod
    def draw(self, painter: QPainter, tray: QRectF) -> None:
        """在托盘区域内绘制拟物效果"""
