"""The on-screen Kompanion HUD (voice orb + overlay window)."""
import math
import time

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QGraphicsOpacityEffect, QWidget

from . import config


class VoiceOrbWidget(QWidget):
    _STATE_CFG = {
        "listening":  {"interval": 0.88, "duration": 1.7, "max_r": 32 if config.HUD_STYLE == "pill" else 54, "color": QColor(74, 220, 198)},
        "processing": {"interval": 0.46, "duration": 1.0, "max_r": 32 if config.HUD_STYLE == "pill" else 54, "color": QColor(91, 167, 245)},
        "success":    {"interval": 999,  "duration": 1.4, "max_r": 32 if config.HUD_STYLE == "pill" else 54, "color": QColor(79, 190, 135)},
        "error":      {"interval": 999,  "duration": 1.4, "max_r": 32 if config.HUD_STYLE == "pill" else 54, "color": QColor(232, 109, 105)},
        "session":    {"interval": 2.8,  "duration": 3.0, "max_r": 22 if config.HUD_STYLE == "pill" else 38, "color": QColor(118, 203, 176)},
    }
    _ORB_COLORS = {
        "listening":  QColor(98, 226, 205, 235),
        "processing": QColor(98, 169, 245, 235),
        "success":    QColor(82, 196, 142, 240),
        "error":      QColor(232, 109, 105, 240),
        "session":    QColor(118, 203, 176, 185),
    }
    _STATE_LABEL = {
        "listening":  "Listening",
        "processing": "Thinking",
        "success":    "Done",
        "error":      "Oops",
        "session":    "Ready",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = "listening"
        self.text = ""
        self.rings = []
        self.last_spawn = 0.0
        self.start_time = time.time()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)

    def set_state(self, state, text=""):
        self.state = state
        self.text = text
        if state in ("success", "error"):
            now = time.time()
            self.rings = [now, now - 0.18, now - 0.36]

    def _body_text(self) -> str:
        if not self.text:
            return ""
        body = self.text.splitlines()[-1] if "\n" in self.text else self.text
        body = body.strip()
        label = self._STATE_LABEL.get(self.state, "").strip().lower()
        normalized = body.lower().strip(".! ")
        if label and normalized == label:
            return ""
        if self.state == "processing" and normalized in {"processing", "thinking", "understanding audio"}:
            return ""
        return body

    def _tick(self):
        now = time.time()
        cfg = self._STATE_CFG.get(self.state, self._STATE_CFG["listening"])
        if now - self.last_spawn > cfg["interval"]:
            self.rings.append(now)
            self.last_spawn = now
        self.rings = [r for r in self.rings if now - r < cfg["duration"]]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if config.HUD_STYLE == "pill":
            self._paint_pill(painter)
        elif config.HUD_STYLE == "kompanion":
            self._paint_kompanion(painter)
        else:
            self._paint_mini(painter)

    def _draw_orb(self, painter, cx, cy, orb_r):
        """Draw pulsing rings and orb core at the given center."""
        now = time.time()
        cfg = self._STATE_CFG.get(self.state, self._STATE_CFG["listening"])
        ring_col = cfg["color"]

        for birth in self.rings:
            age = now - birth
            progress = min(age / cfg["duration"], 1.0)
            eased = 1.0 - (1.0 - progress) ** 2
            radius = orb_r + (cfg["max_r"] - orb_r) * eased
            alpha = int(170 * (1.0 - progress) ** 1.4)
            stroke = max(0.5, 2.0 * (1.0 - progress))
            c = QColor(ring_col)
            c.setAlpha(alpha)
            painter.setPen(QPen(c, stroke))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        outer = QColor(ring_col)
        outer.setAlpha(28)
        painter.setPen(QPen(outer, 1.2))
        painter.drawEllipse(QPointF(cx, cy), orb_r + 5, orb_r + 5)

        # Deep shadow background
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(4, 4, 10, 255)))
        painter.drawEllipse(QPointF(cx, cy), orb_r + 1, orb_r + 1)

        # 3D sphere: radial gradient, light source top-left
        orb_col = self._ORB_COLORS.get(self.state, self._ORB_COLORS["listening"])
        r, g, b = orb_col.red(), orb_col.green(), orb_col.blue()
        fl_x = cx - orb_r * 0.3
        fl_y = cy - orb_r * 0.3
        sphere_grad = QRadialGradient(cx, cy, orb_r, fl_x, fl_y)
        sphere_grad.setColorAt(0.0,  QColor(min(255, r + 95), min(255, g + 95), min(255, b + 95), 255))
        sphere_grad.setColorAt(0.45, QColor(r, g, b, 245))
        sphere_grad.setColorAt(1.0,  QColor(max(0, r - 75), max(0, g - 75), max(0, b - 75), 255))
        painter.setBrush(QBrush(sphere_grad))
        painter.drawEllipse(QPointF(cx, cy), orb_r, orb_r)

        # Specular highlight (white glint, top-left)
        spec_r = orb_r * 0.42
        spec_grad = QRadialGradient(fl_x, fl_y, spec_r)
        spec_grad.setColorAt(0.0, QColor(255, 255, 255, 155))
        spec_grad.setColorAt(0.55, QColor(255, 255, 255, 30))
        spec_grad.setColorAt(1.0,  QColor(255, 255, 255, 0))
        painter.setBrush(QBrush(spec_grad))
        painter.drawEllipse(QPointF(cx, cy), orb_r, orb_r)

        if self.state == "processing":
            elapsed = time.time() - self.start_time
            angle = (elapsed * 280) % 360
            arc_pen = QPen(QColor(255, 255, 255, 170), 2.0)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            inner_r = orb_r - 3
            rect = QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2)
            painter.drawArc(rect, int(angle * 16), 100 * 16)

    def _paint_energy_orb_unused(self, painter, cx, cy, orb_r):
        now = time.time()
        orb_col = self._ORB_COLORS.get(self.state, self._ORB_COLORS["listening"])
        r, g, b = orb_col.red(), orb_col.green(), orb_col.blue()
        speed_mul = {"listening": 0.8, "processing": 2.2, "success": 0.5, "error": 0.3}.get(self.state, 0.8)

        painter.setPen(Qt.PenStyle.NoPen)

        # Outer aura glow (3 soft gradient layers)
        for scale, alpha in ((1.9, 9), (1.5, 22), (1.2, 42)):
            ag = QRadialGradient(cx, cy, orb_r * scale)
            ag.setColorAt(0.0, QColor(r, g, b, alpha))
            ag.setColorAt(1.0, QColor(0, 0, 0, 0))
            painter.setBrush(QBrush(ag))
            painter.drawEllipse(QPointF(cx, cy), orb_r * scale, orb_r * scale)

        # Animated orbital rings: radius_factor, tilt_ratio, base_speed.
        orbitals = [
            (1.48, 0.18,  0.55),
            (1.38, 0.42, -0.38),
            (1.55, 0.12,  0.22),
            (1.32, 0.60, -0.50),
        ]
        for rad_f, tilt, base_speed in orbitals:
            ring_a = orb_r * rad_f
            ring_b = ring_a * tilt
            angle  = math.degrees(now * base_speed * speed_mul)
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(angle)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(r, g, b, 35), 3.5))
            painter.drawEllipse(QPointF(0, 0), ring_a, ring_b)
            painter.setPen(QPen(QColor(min(255, r+40), min(255, g+40), min(255, b+40), 165), 1.0))
            painter.drawEllipse(QPointF(0, 0), ring_a, ring_b)
            painter.restore()

        # 3D core sphere
        fl_x = cx - orb_r * 0.3
        fl_y = cy - orb_r * 0.3
        sphere_grad = QRadialGradient(cx, cy, orb_r, fl_x, fl_y)
        sphere_grad.setColorAt(0.0,  QColor(min(255, r+110), min(255, g+110), min(255, b+110), 255))
        sphere_grad.setColorAt(0.4,  QColor(r, g, b, 248))
        sphere_grad.setColorAt(1.0,  QColor(max(0, r-70),  max(0, g-70),  max(0, b-70),  255))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(sphere_grad))
        painter.drawEllipse(QPointF(cx, cy), orb_r, orb_r)

        # Specular highlight
        spec_grad = QRadialGradient(fl_x, fl_y, orb_r * 0.42)
        spec_grad.setColorAt(0.0,  QColor(255, 255, 255, 180))
        spec_grad.setColorAt(0.55, QColor(255, 255, 255, 30))
        spec_grad.setColorAt(1.0,  QColor(255, 255, 255, 0))
        painter.setBrush(QBrush(spec_grad))
        painter.drawEllipse(QPointF(cx, cy), orb_r, orb_r)

        # Inner bloom (bright core glow)
        bloom = QRadialGradient(cx, cy, orb_r * 0.38)
        bloom.setColorAt(0.0,  QColor(255, 255, 255, 210))
        bloom.setColorAt(0.4,  QColor(min(255, r+80), min(255, g+80), min(255, b+80), 90))
        bloom.setColorAt(1.0,  QColor(r, g, b, 0))
        painter.setBrush(QBrush(bloom))
        painter.drawEllipse(QPointF(cx, cy), orb_r * 0.38, orb_r * 0.38)

        # Processing arc on top
        if self.state == "processing":
            elapsed = time.time() - self.start_time
            angle = (elapsed * 280) % 360
            arc_pen = QPen(QColor(255, 255, 255, 170), 2.0)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            inner_r = orb_r - 3
            rect = QRectF(cx - inner_r, cy - inner_r, inner_r * 2, inner_r * 2)
            painter.drawArc(rect, int(angle * 16), 100 * 16)

    def _draw_k_mark(self, painter, cx, cy, mark_r):
        """Draw a simple status-colored K mark for the pill HUD."""
        ring_col = self._STATE_CFG.get(self.state, self._STATE_CFG["listening"])["color"]
        r, g, b = ring_col.red(), ring_col.green(), ring_col.blue()
        mark_col = QColor(r, g, b, 205)

        font = QFont("Inter, Segoe UI, sans-serif", 25)
        font.setWeight(QFont.Weight.Black)
        painter.setFont(font)
        painter.setPen(QPen(mark_col, 1))
        painter.drawText(
            QRectF(cx - mark_r, cy - mark_r - 1, mark_r * 2, mark_r * 2),
            Qt.AlignmentFlag.AlignCenter,
            "K",
        )

    def _paint_pill(self, painter):
        w, h = self.width(), self.height()
        cy = h / 2.0
        cx = 36.0
        orb_r = 20

        cfg = self._STATE_CFG.get(self.state, self._STATE_CFG["listening"])
        ring_col = cfg["color"]

        # Dark pill background
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(12, 12, 22, 225)))
        painter.drawRoundedRect(QRectF(0, 0, w, h), 36, 36)

        # State-colored border
        border_col = QColor(ring_col)
        border_col.setAlpha(72)
        painter.setPen(QPen(border_col, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), 35.4, 35.4)

        # Vertical separator between orb and text
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.0))
        painter.drawLine(72, 10, 72, h - 10)

        # K mark (status-colored)
        self._draw_k_mark(painter, cx, cy, orb_r)

        # Text area (right side)
        text_x = 82.0
        text_w = w - text_x - 12.0
        state_label = self._STATE_LABEL.get(self.state, "")
        font = QFont("Inter, Segoe UI, sans-serif", 9)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        label_col = QColor(ring_col)
        label_col.setAlpha(200)
        painter.setPen(QPen(label_col, 1))

        body = self._body_text()
        if body:
            # State label upper half, body text lower half
            painter.drawText(
                QRectF(text_x, cy - 20, text_w, 20),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                state_label,
            )
            body_font = QFont("Inter, Segoe UI, sans-serif", 9)
            painter.setFont(body_font)
            painter.setPen(QPen(QColor(210, 210, 210, 185), 1))
            fm = painter.fontMetrics()
            elided = fm.elidedText(body, Qt.TextElideMode.ElideRight, int(text_w))
            painter.drawText(
                QRectF(text_x, cy + 2, text_w, 18),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided,
            )
        else:
            # No body text: center state label vertically
            painter.drawText(
                QRectF(text_x, 0, text_w, h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                state_label,
            )

    def _paint_mini(self, painter):
        w, h = self.width(), self.height()
        cx = w / 2.0
        cy = h / 2.0 - 18

        now      = time.time()
        orb_col  = self._ORB_COLORS.get(self.state, self._ORB_COLORS["listening"])
        r, g, b  = orb_col.red(), orb_col.green(), orb_col.blue()
        cfg      = self._STATE_CFG.get(self.state, self._STATE_CFG["listening"])
        ring_col = cfg["color"]
        speed    = {"listening": 0.72, "processing": 1.95, "success": 0.42, "error": 1.35}.get(self.state, 0.72)
        pulse    = 0.5 + 0.5 * math.sin(now * speed * 2.2)
        R        = min(w, h - 30) * 0.34
        wave_amp = 4.2 + pulse * 2.0

        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setPen(Qt.PenStyle.NoPen)

        # The Sketchfab piece is a paid/no-AI 3D model, so the HUD renders a
        # procedural look-alike: luminous spherical strings, nodes and bloom.
        for scale, alpha in ((1.65, 12), (1.28, 26), (1.04, 44)):
            glow = QRadialGradient(cx, cy, R * scale)
            glow.setColorAt(0.0, QColor(min(255, r + 50), min(255, g + 50), min(255, b + 50), alpha))
            glow.setColorAt(0.52, QColor(r, g, b, alpha))
            glow.setColorAt(1.0, QColor(r, g, b, 0))
            painter.setBrush(QBrush(glow))
            painter.drawEllipse(QPointF(cx, cy), R * scale, R * scale)

        core = QRadialGradient(cx, cy, R * 0.95, cx - R * 0.35, cy - R * 0.45)
        core.setColorAt(0.00, QColor(245, 255, 255, 92))
        core.setColorAt(0.20, QColor(min(255, r + 80), min(255, g + 80), min(255, b + 80), 72))
        core.setColorAt(0.58, QColor(r, g, b, 24))
        core.setColorAt(1.00, QColor(0, 0, 0, 0))
        painter.setBrush(QBrush(core))
        painter.drawEllipse(QPointF(cx, cy), R * 0.92, R * 0.92)

        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)

        def project(phi, lam, radius=R, phase=0.0):
            spin = now * speed * 0.82 + phase
            lam2 = lam + spin
            wobble = wave_amp * math.sin(4.0 * lam + 3.0 * phi - now * speed * 2.7 + phase)
            rr = radius + wobble
            x3 = rr * math.cos(phi) * math.cos(lam2)
            y3 = rr * math.sin(phi)
            z3 = rr * math.cos(phi) * math.sin(lam2)
            tilt = -0.44
            y2 = y3 * math.cos(tilt) - z3 * math.sin(tilt)
            z2 = y3 * math.sin(tilt) + z3 * math.cos(tilt)
            perspective = 1.0 / (1.0 + z2 / (R * 3.1))
            return cx + x3 * perspective, cy - y2 * perspective, z2

        samples = 92
        for k, phi in enumerate((-1.05, -0.78, -0.52, -0.27, 0.0, 0.27, 0.52, 0.78, 1.05)):
            path = QPainterPath()
            avg_depth = 0.0
            for j in range(samples + 1):
                lam = 2.0 * math.pi * j / samples
                sx, sy, depth = project(phi, lam, phase=k * 0.22)
                avg_depth += depth
                if j == 0:
                    path.moveTo(sx, sy)
                else:
                    path.lineTo(sx, sy)
            depth_t = max(0.0, min(1.0, 0.5 + avg_depth / (samples * R * 1.8)))
            painter.strokePath(path, QPen(QColor(r, g, b, int(58 + 125 * depth_t)), 1.0))

        for k, lam in enumerate([i * math.pi / 7 for i in range(14)]):
            path = QPainterPath()
            front = 0.0
            for i in range(samples + 1):
                phi = -math.pi / 2 + math.pi * i / samples
                sx, sy, depth = project(phi, lam, phase=-k * 0.16)
                front += depth
                if i == 0:
                    path.moveTo(sx, sy)
                else:
                    path.lineTo(sx, sy)
            depth_t = max(0.0, min(1.0, 0.5 + front / (samples * R * 1.8)))
            painter.strokePath(path, QPen(QColor(min(255, r + 38), min(255, g + 38), min(255, b + 38), int(42 + 112 * depth_t)), 0.82))

        for idx, (tilt, squeeze, phase, width) in enumerate((
            (-28, 0.22, 0.0, 1.8),
            (18, 0.36, 1.7, 1.2),
            (64, 0.18, 3.1, 1.0),
            (-68, 0.48, 4.4, 0.9),
        )):
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(tilt + math.degrees(now * speed * (0.13 + idx * 0.04)))
            path = QPainterPath()
            orbit_r = R * (1.02 + idx * 0.045)
            for j in range(samples + 1):
                a = 2.0 * math.pi * j / samples
                ripple = math.sin(a * 5.0 - now * speed * 3.0 + phase) * 2.2
                x = (orbit_r + ripple) * math.cos(a)
                y = (orbit_r * squeeze + ripple * 0.35) * math.sin(a)
                if j == 0:
                    path.moveTo(x, y)
                else:
                    path.lineTo(x, y)
            painter.strokePath(path, QPen(QColor(min(255, r + 70), min(255, g + 70), min(255, b + 70), 120), width))
            painter.restore()

        painter.setPen(Qt.PenStyle.NoPen)
        for idx in range(54):
            phi = -1.25 + (idx % 9) * (2.5 / 8.0)
            lam = (idx * 2.399963 + now * speed * (0.32 + (idx % 5) * 0.035)) % (2.0 * math.pi)
            sx, sy, depth = project(phi, lam, radius=R * (0.93 + (idx % 4) * 0.025), phase=idx * 0.13)
            if depth < -R * 0.72:
                continue
            t = max(0.0, min(1.0, 0.54 + depth / (R * 1.65)))
            spark_r = 0.8 + 1.25 * t + (0.35 * pulse if idx % 7 == 0 else 0.0)
            painter.setBrush(QBrush(QColor(min(255, r + 82), min(255, g + 82), min(255, b + 82), int(70 + 175 * t))))
            painter.drawEllipse(QPointF(sx, sy), spark_r, spark_r)

        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        glass = QRadialGradient(cx, cy, R * 0.52, cx - R * 0.22, cy - R * 0.30)
        glass.setColorAt(0.0, QColor(255, 255, 255, 70))
        glass.setColorAt(0.42, QColor(255, 255, 255, 8))
        glass.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(QBrush(glass))
        painter.drawEllipse(QPointF(cx, cy), R * 0.72, R * 0.72)

        # State label
        state_label = self._STATE_LABEL.get(self.state, "")
        font = QFont("Inter, Segoe UI, sans-serif", 9)
        painter.setFont(font)
        lc = QColor(ring_col)
        lc.setAlpha(190)
        painter.setPen(QPen(lc, 1))
        text_y = cy + R + wave_amp + 8
        painter.drawText(
            QRectF(4, text_y, w - 8, 16),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            state_label,
        )
        body = self._body_text()
        if body:
            body_font = QFont("Inter, Segoe UI, sans-serif", 8)
            painter.setFont(body_font)
            painter.setPen(QPen(QColor(188, 202, 200, 150), 1))
            fm = painter.fontMetrics()
            elided = fm.elidedText(body, Qt.TextElideMode.ElideRight, w - 18)
            painter.drawText(
                QRectF(9, text_y + 16, w - 18, 15),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                elided,
            )

    def _paint_kompanion(self, painter):
        w, h = self.width(), self.height()
        now = time.time()
        cfg = self._STATE_CFG.get(self.state, self._STATE_CFG["listening"])
        state_col = QColor(cfg["color"])
        orb_col = self._ORB_COLORS.get(self.state, self._ORB_COLORS["listening"])
        r, g, b = orb_col.red(), orb_col.green(), orb_col.blue()
        pulse_speed = {
            "listening": 1.7,
            "processing": 3.4,
            "success": 1.1,
            "error": 1.2,
            "session": 0.8,
        }.get(self.state, 1.3)
        pulse = 0.5 + 0.5 * math.sin(now * pulse_speed)

        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        painter.setPen(Qt.PenStyle.NoPen)

        # Soft compact panel.
        panel = QRectF(8, 8, w - 16, h - 16)
        painter.setBrush(QBrush(QColor(11, 14, 20, 216)))
        painter.drawRoundedRect(panel, 18, 18)

        border = QColor(state_col)
        border.setAlpha(60 + int(28 * pulse))
        painter.setPen(QPen(border, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(panel.adjusted(0.8, 0.8, -0.8, -0.8), 17, 17)

        cx = w / 2.0
        face_w = 56.0
        face_h = 48.0
        face = QRectF(cx - face_w / 2.0, 22, face_w, face_h)

        for birth in self.rings:
            age = now - birth
            progress = min(age / cfg["duration"], 1.0)
            eased = 1.0 - (1.0 - progress) ** 2
            glow_r = 30 + 24 * eased
            c = QColor(state_col)
            c.setAlpha(int(72 * (1.0 - progress) ** 1.35))
            painter.setPen(QPen(c, max(0.7, 1.8 * (1.0 - progress))))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, face.center().y()), glow_r, glow_r * 0.82)

        painter.setPen(Qt.PenStyle.NoPen)
        glow = QRadialGradient(cx, face.center().y(), 56)
        glow.setColorAt(0.0, QColor(r, g, b, 52))
        glow.setColorAt(0.62, QColor(r, g, b, 16))
        glow.setColorAt(1.0, QColor(r, g, b, 0))
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(QPointF(cx, face.center().y()), 50, 42)

        face_grad = QRadialGradient(face.center().x(), face.center().y(), 42, face.left() + 17, face.top() + 12)
        face_grad.setColorAt(0.0, QColor(min(255, r + 78), min(255, g + 78), min(255, b + 78), 245))
        face_grad.setColorAt(0.48, QColor(r, g, b, 235))
        face_grad.setColorAt(1.0, QColor(max(0, r - 48), max(0, g - 48), max(0, b - 48), 235))
        painter.setBrush(QBrush(face_grad))
        painter.drawRoundedRect(face, 16, 16)

        painter.setPen(QPen(QColor(255, 255, 255, 70), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(face.adjusted(0.8, 0.8, -0.8, -0.8), 15, 15)

        # K-shaped antenna: a tiny character mark rather than a logo badge.
        antenna_alpha = 175 + int(60 * pulse)
        antenna_pen = QPen(QColor(226, 255, 247, antenna_alpha), 2.2)
        antenna_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        antenna_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(antenna_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        stem_x = cx - 2.0
        stem_top = face.top() - 14.0
        stem_mid = face.top() + 2.0
        sway = math.sin(now * pulse_speed * 0.85) * (1.2 if self.state == "processing" else 0.55)
        painter.drawLine(QPointF(stem_x, stem_mid), QPointF(stem_x + sway, stem_top))
        painter.drawLine(QPointF(stem_x + 0.2, stem_mid - 1.0), QPointF(stem_x + 11.0 + sway, stem_top - 2.5))
        painter.drawLine(QPointF(stem_x + 0.2, stem_mid + 0.2), QPointF(stem_x + 10.5 - sway * 0.4, face.top() + 8.0))

        node_col = QColor(r, g, b, 92 + int(46 * pulse))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(node_col))
        painter.drawEllipse(QPointF(stem_x + 11.0 + sway, stem_top - 2.5), 2.8, 2.8)

        # Face details.
        eye_y = face.top() + 20
        left_eye_x = face.left() + 19
        right_eye_x = face.right() - 19
        eye_col = QColor(7, 17, 21, 210)
        if self.state == "processing":
            eye_w = 6.4
            eye_h = 3.0
        else:
            eye_w = 5.0
            eye_h = 6.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(eye_col))
        painter.drawEllipse(QPointF(left_eye_x, eye_y), eye_w, eye_h)
        painter.drawEllipse(QPointF(right_eye_x, eye_y), eye_w, eye_h)

        cheek = QColor(255, 255, 255, 44 if self.state != "error" else 30)
        painter.setBrush(QBrush(cheek))
        painter.drawEllipse(QPointF(face.left() + 13, face.top() + 31), 4.8, 2.1)
        painter.drawEllipse(QPointF(face.right() - 13, face.top() + 31), 4.8, 2.1)

        mouth_pen = QPen(QColor(8, 20, 24, 190), 1.8)
        mouth_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(mouth_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        mouth = QRectF(cx - 9, face.top() + 28, 18, 9)
        if self.state == "error":
            painter.drawArc(mouth, 25 * 16, 130 * 16)
        elif self.state == "processing":
            painter.drawLine(QPointF(cx - 6, face.top() + 33), QPointF(cx + 6, face.top() + 33))
        else:
            painter.drawArc(mouth, 200 * 16, 140 * 16)

        if self.state == "processing":
            dot_col = QColor(238, 255, 252, 180)
            painter.setPen(Qt.PenStyle.NoPen)
            for idx in range(3):
                a = now * 3.6 + idx * (2.0 * math.pi / 3.0)
                painter.setBrush(QBrush(dot_col))
                painter.drawEllipse(QPointF(cx + math.cos(a) * 40, face.center().y() + math.sin(a) * 30), 2.2, 2.2)

        label = self._STATE_LABEL.get(self.state, "")
        label_font = QFont("Inter, Segoe UI, sans-serif", 10)
        label_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(label_font)
        label_col = QColor(236, 244, 242, 230)
        painter.setPen(QPen(label_col, 1))
        painter.drawText(QRectF(10, 78, w - 20, 19), Qt.AlignmentFlag.AlignHCenter, label)

        body = self._body_text()
        if body:
            body_font = QFont("Inter, Segoe UI, sans-serif", 8)
            painter.setFont(body_font)
            painter.setPen(QPen(QColor(188, 202, 200, 165), 1))
            fm = painter.fontMetrics()
            elided = fm.elidedText(body, Qt.TextElideMode.ElideRight, w - 26)
            painter.drawText(QRectF(13, 98, w - 26, 18), Qt.AlignmentFlag.AlignHCenter, elided)


class OverlayWindow(QWidget):
    _MARGIN = 30

    def __init__(self):
        super().__init__()
        if config.HUD_STYLE == "pill":
            self._WIN_W, self._WIN_H = 380, 72
        elif config.HUD_STYLE == "kompanion":
            self._WIN_W, self._WIN_H = 156, 128
        else:
            self._WIN_W, self._WIN_H = 140, 126
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(self._WIN_W, self._WIN_H)

        self.orb = VoiceOrbWidget(self)
        self.orb.setGeometry(0, 0, self._WIN_W, self._WIN_H)

        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.opacity_effect)
        self.opacity_effect.setOpacity(0.0)

        self.fade_anim = QPropertyAnimation(self.opacity_effect, b"opacity")
        self.fade_anim.setDuration(300)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.fade_anim.finished.connect(self._on_fade_done)

        self.close_timer = QTimer(self)
        self.close_timer.setSingleShot(True)
        self.close_timer.timeout.connect(self.hide_overlay)

        # Wayland: reapply position after compositor maps the window
        self._pos_timer = QTimer(self)
        self._pos_timer.setSingleShot(True)
        self._pos_timer.timeout.connect(self._reapply_pos)

    def _get_pos(self):
        screen = QGuiApplication.primaryScreen().geometry()
        sw, sh = screen.width(), screen.height()
        m = self._MARGIN
        p = config.HUD_POSITION
        cx = (sw - self._WIN_W) // 2
        cy = (sh - self._WIN_H) // 2
        positions = {
            "bottom-right":  (sw - self._WIN_W - m, sh - self._WIN_H - m),
            "bottom-left":   (m,                    sh - self._WIN_H - m),
            "top-right":     (sw - self._WIN_W - m, m),
            "top-left":      (m,                    m),
            "bottom-center": (cx,                   sh - self._WIN_H - m),
            "top-center":    (cx,                   m),
            "center":        (cx,                   cy),
            "center-left":   (m,                    cy),
            "center-right":  (sw - self._WIN_W - m, cy),
        }
        return positions.get(p, positions["bottom-right"])

    def _reapply_pos(self):
        x, y = self._get_pos()
        self.move(x, y)

    def show_overlay(self, state="listening", text=""):
        self.close_timer.stop()
        self.orb.set_state(state, text)
        x, y = self._get_pos()
        self.setGeometry(x, y, self._WIN_W, self._WIN_H)
        self.fade_anim.stop()
        self.show()
        self.fade_anim.setStartValue(self.opacity_effect.opacity())
        self.fade_anim.setEndValue(1.0)
        self.fade_anim.start()
        self._pos_timer.start(180)

    def update_state(self, state, text=""):
        self.orb.set_state(state, text)

    def show_result(self, success, text, duration=6500):
        self.update_state("success" if success else "error", text)
        self.close_timer.start(duration)

    def hide_overlay(self):
        self.fade_anim.stop()
        self.fade_anim.setStartValue(self.opacity_effect.opacity())
        self.fade_anim.setEndValue(0.0)
        self.fade_anim.start()

    def _on_fade_done(self):
        if self.opacity_effect.opacity() < 0.01:
            self.hide()
