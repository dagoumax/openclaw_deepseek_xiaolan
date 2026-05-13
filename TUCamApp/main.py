#!/usr/bin/env python
# coding: utf-8
"""
TUCam Camera Control Application
PyQt5 GUI with live image display and settings control.
Robust handling of USB disconnect / unexpected camera loss.
"""

import sys
import os
import time
import traceback

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QTabWidget,
    QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox,
    QLabel, QPushButton, QDoubleSpinBox, QFileDialog,
    QComboBox, QCheckBox, QStatusBar, QMessageBox,
    QTextEdit, QSizePolicy
)
from PyQt5.QtCore import Qt, QTimer, QThread, QEvent, pyqtSignal
from PyQt5.QtGui import QImage, QPixmap, QFont, QMouseEvent, QPainter, QPen, QColor

import numpy as np

from camera_controller import CameraController, CameraDisconnectedError


# =========================================================================
# Frame grabber worker thread
# =========================================================================
class GrabberThread(QThread):
    frame_ready = pyqtSignal(object)   # numpy array
    disconnected = pyqtSignal()        # camera was physically disconnected
    error_msg = pyqtSignal(str)        # other errors

    def __init__(self, camera: CameraController, parent=None):
        super().__init__(parent)
        self._cam = camera
        self._running = False

    def run(self):
        self._running = True
        while self._running:
            try:
                img = self._cam.grab_frame(timeout_ms=2000)
                if img is not None:
                    self.frame_ready.emit(img)
            except CameraDisconnectedError:
                self.disconnected.emit()
                break
            except TimeoutError:
                continue  # normal timeout, keep polling
            except Exception as e:
                if self._running:
                    self.error_msg.emit(str(e))
                break

    def stop(self):
        self._running = False


# =========================================================================
# Image Display Tab
# =========================================================================
class ImageTab(QWidget):
    connection_lost = pyqtSignal()  # emitted when camera disconnects unexpectedly

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

        self._camera = None
        self._grabber = None
        self._current_frame = None

        # FPS tracking
        self._frame_count = 0
        self._fps_start = time.time()

        # Connect save button
        self.btn_save.clicked.connect(self._save_image)

        # Health-check timer (checks connection in background)
        self._health_timer = QTimer(self)
        self._health_timer.timeout.connect(self._health_check)
        self._health_timer.setInterval(3000)  # every 3s

    def _setup_ui(self):
        layout = QVBoxLayout(self)

        # Control bar
        ctrl_layout = QHBoxLayout()

        self.btn_connect = QPushButton("🔌 连接相机")
        self.btn_connect.setMinimumWidth(120)

        self.btn_start = QPushButton("▶ 开始采集")
        self.btn_start.setEnabled(False)
        self.btn_start.setMinimumWidth(120)

        self.lbl_status = QLabel("未连接")
        self.lbl_status.setStyleSheet(
            "color: gray; font-weight: bold; padding: 2px 8px;"
        )

        self.lbl_info = QLabel("")
        self.lbl_info.setMinimumWidth(200)

        self.lbl_conn_indicator = QLabel("●")
        self.lbl_conn_indicator.setStyleSheet("color: #666; font-size: 16px;")
        self.lbl_conn_indicator.setToolTip("连接状态")

        self.btn_save = QPushButton("💾 保存图片")
        self.btn_save.setEnabled(False)

        ctrl_layout.addWidget(self.btn_connect)
        ctrl_layout.addWidget(self.btn_start)
        ctrl_layout.addWidget(self.btn_save)
        ctrl_layout.addSpacing(10)
        ctrl_layout.addWidget(self.lbl_conn_indicator)
        ctrl_layout.addWidget(self.lbl_status)
        ctrl_layout.addStretch()
        ctrl_layout.addWidget(self.lbl_info)
        layout.addLayout(ctrl_layout)

        # Image display
        self.lbl_image = QLabel()
        self.lbl_image.setAlignment(Qt.AlignCenter)
        self.lbl_image.setMinimumSize(640, 480)
        self.lbl_image.setStyleSheet(
            "background-color: #1a1a1a; border: 1px solid #555;"
        )
        self.lbl_image.setSizePolicy(
            QSizePolicy.Expanding, QSizePolicy.Expanding
        )
        layout.addWidget(self.lbl_image, stretch=1)

        # Status overlay
        self.lbl_overlay = QLabel("等待连接相机...", self.lbl_image)
        self.lbl_overlay.setAlignment(Qt.AlignCenter)
        self.lbl_overlay.setStyleSheet(
            "color: #888; font-size: 20px; background: transparent;"
        )

        # Pixel info bar (below image)
        self.lbl_pixel_info = QLabel("🖱️ 鼠标悬停在图像上查看像素信息")
        self.lbl_pixel_info.setAlignment(Qt.AlignCenter)
        self.lbl_pixel_info.setStyleSheet(
            "color: #888; font-style: italic; padding: 3px 8px;"
            "background-color: #2d2d2d; border-radius: 3px;"
        )
        self.lbl_pixel_info.setFixedHeight(28)
        layout.addWidget(self.lbl_pixel_info)

        # Enable mouse tracking on image label
        self.lbl_image.setMouseTracking(True)
        self.lbl_image.installEventFilter(self)
        self._mouse_on_image = False

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------
    @property
    def camera(self):
        return self._camera

    @camera.setter
    def camera(self, cam):
        self._camera = cam

    def connect_camera(self) -> bool:
        """Attempt to connect camera. Returns True on success."""
        if self._camera is None:
            return False

        try:
            count = self._camera.init_sdk()
            if count == 0:
                QMessageBox.warning(self, "提示", "未检测到相机\n请确认相机已连接并安装驱动。")
                return False

            self._camera.open(0)
            model = self._camera.camera_model
            sn = self._camera.camera_sn

            # Auto-enable cooling (TEC + fan + target temp -10°C)
            try:
                self._camera.enable_cooling(target_temp=10.0, fan_gear=2)
            except Exception:
                pass  # non-critical, continue

            self._set_connected_ui(model, sn)
            QMessageBox.information(
                self, "连接成功",
                f"相机: {model}\n序列号: {sn}\n\n制冷已自动开启 (目标 -10°C)"
            )
            return True

        except Exception as e:
            # Cleanup partial init if open failed
            self._camera.uninit_sdk()
            QMessageBox.critical(self, "连接失败", str(e))
            traceback.print_exc()
            return False

    def disconnect_camera(self):
        """Safely disconnect and clean up."""
        self._stop_grabber()
        self._health_timer.stop()

        self._current_frame = None
        if self._camera:
            try:
                self._camera.close()
            except Exception:
                pass
            try:
                self._camera.uninit_sdk()
            except Exception:
                pass

        self._set_disconnected_ui()

    def unexpected_disconnect(self):
        """Handle camera disconnect during capture (USB pull, etc.)."""
        self._stop_grabber()
        self._health_timer.stop()

        self._current_frame = None
        self._set_disconnected_ui()
        self.connection_lost.emit()

        QMessageBox.warning(
            self, "连接断开",
            "相机连接意外中断！\n"
            "可能原因：USB线缆松动、相机断电。\n"
            "请检查连接后重新点击「连接相机」。"
        )

    # ------------------------------------------------------------------
    # Capture control
    # ------------------------------------------------------------------
    def start_capture(self):
        if self._camera is None or not self._camera.is_open:
            return
        try:
            self._camera.start_capture()

            self._frame_count = 0
            self._fps_start = time.time()

            self._grabber = GrabberThread(self._camera)
            self._grabber.frame_ready.connect(self._on_frame)
            self._grabber.disconnected.connect(self.unexpected_disconnect)
            self._grabber.error_msg.connect(self._on_grab_error)
            self._grabber.start()

            self.btn_start.setText("⏹ 停止采集")
            self._set_status("采集中...", "#2e7d32")
            self.lbl_overlay.hide()

            # Start health monitor
            self._health_timer.start()

        except CameraDisconnectedError:
            self.unexpected_disconnect()
        except Exception as e:
            QMessageBox.critical(self, "启动采集失败", str(e))

    def stop_capture(self):
        self._stop_grabber()
        self._health_timer.stop()
        self.btn_start.setText("▶ 开始采集")
        self._set_status("已停止", "#e65100")

    def _stop_grabber(self):
        if self._grabber:
            self._grabber.stop()
            self._grabber.wait(2000)
            self._grabber.deleteLater()
            self._grabber = None
        if self._camera:
            try:
                self._camera.stop_capture()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Health monitor
    # ------------------------------------------------------------------
    def _health_check(self):
        """Periodic connection check. Runs only when capturing."""
        if self._camera is None:
            return
        if not self._camera.check_connection():
            # Camera was lost
            self.unexpected_disconnect()

    # ------------------------------------------------------------------
    # Frame display
    # ------------------------------------------------------------------
    def _on_frame(self, img: np.ndarray):
        self._frame_count += 1
        self._current_frame = img
        self.btn_save.setEnabled(True)

        h, w = img.shape[:2]
        if img.ndim == 2:
            # Grayscale
            if img.dtype == np.uint16:
                img_8 = (img >> 8).astype(np.uint8)
            else:
                img_8 = img
            qimg = QImage(img_8.data, w, h, w, QImage.Format_Grayscale8)
        elif img.ndim == 3 and img.shape[2] >= 3:
            if img.dtype == np.uint16:
                img_8 = (img >> 8).astype(np.uint8)
            else:
                img_8 = img
            rgb = img_8[:, :, :3]
            qimg = QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888)
        else:
            return

        pix = QPixmap.fromImage(qimg)
        scaled = pix.scaled(
            self.lbl_image.size(),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )
        self.lbl_image.setPixmap(scaled)

        # Update FPS every 30 frames
        if self._frame_count % 30 == 0:
            elapsed = time.time() - self._fps_start
            fps = self._frame_count / elapsed if elapsed > 0 else 0
            self.lbl_info.setText(
                f"FPS: {fps:.1f}  |  帧数: {self._frame_count}"
                f"  |  {w}×{h}"
            )

    def _on_grab_error(self, msg: str):
        self.stop_capture()
        self._set_status("采集出错", "#c62828")
        QMessageBox.warning(self, "采集错误", msg)

    # ------------------------------------------------------------------
    # UI helpers
    # ------------------------------------------------------------------
    def _set_connected_ui(self, model: str, sn: str):
        self.btn_connect.setText("🔌 断开连接")
        self.btn_start.setEnabled(True)
        self.lbl_conn_indicator.setStyleSheet("color: #4caf50; font-size: 16px;")
        self._set_status(f"已连接: {model}  SN: {sn}", "#2e7d32")

    def _set_disconnected_ui(self):
        self.btn_connect.setText("🔌 连接相机")
        self.btn_start.setText("▶ 开始采集")
        self.btn_start.setEnabled(False)
        self.btn_save.setEnabled(False)
        self.lbl_conn_indicator.setStyleSheet("color: #666; font-size: 16px;")
        self._set_status("未连接", "gray")
        self.lbl_info.setText("")
        self.lbl_image.clear()
        self.lbl_overlay.setText("等待连接相机...")
        self.lbl_overlay.show()
        self.lbl_pixel_info.setText("🖱️ 鼠标悬停在图像上查看像素信息")
        self.lbl_pixel_info.setStyleSheet(
            "color: #888; font-style: italic; padding: 3px 8px;"
            "background-color: #2d2d2d; border-radius: 3px;"
        )

    def _set_status(self, text: str, color: str = "gray"):
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(
            f"color: {color}; font-weight: bold; padding: 2px 8px;"
        )

    def resizeEvent(self, event):
        """Keep overlay centered when image area resizes."""
        super().resizeEvent(event)
        self.lbl_overlay.setGeometry(self.lbl_image.rect())

    # ------------------------------------------------------------------
    # Pixel inspection (mouse hover)
    # ------------------------------------------------------------------
    def eventFilter(self, obj, event):
        if obj == self.lbl_image:
            if event.type() == QEvent.MouseMove:
                self._on_image_mouse_move(event)
                return False
            elif event.type() == QEvent.Leave:
                self._on_image_mouse_leave()
                return False
        return super().eventFilter(obj, event)

    def _on_image_mouse_move(self, event):
        """Show pixel grayscale value and coordinates under cursor."""
        if self._current_frame is None:
            self.lbl_pixel_info.setText("")
            return

        img = self._current_frame
        h, w = img.shape[:2]

        label_size = self.lbl_image.size()
        pixmap = self.lbl_image.pixmap()
        if pixmap is None:
            return

        pix_size = pixmap.size()

        # Compute offset (centered) and scale for the displayed pixmap
        ox = (label_size.width() - pix_size.width()) / 2
        oy = (label_size.height() - pix_size.height()) / 2
        sx = pix_size.width() / w
        sy = pix_size.height() / h

        # Mouse position relative to label
        mx = event.pos().x()
        my = event.pos().y()

        # Map to image pixel coordinates
        px = int((mx - ox) / sx)
        py = int((my - oy) / sy)

        if 0 <= px < w and 0 <= py < h:
            self._mouse_on_image = True
            if img.ndim == 2:
                val = int(img[py, px])
                bit_str = "16-bit" if img.dtype == np.uint16 else "8-bit"
                self.lbl_pixel_info.setText(
                    f"📍 像素: ({px}, {py})  |  "
                    f"灰度值: {val} ({bit_str})"
                )
            elif img.ndim == 3 and img.shape[2] >= 3:
                r, g, b = int(img[py, px, 0]), int(img[py, px, 1]), int(img[py, px, 2])
                self.lbl_pixel_info.setText(
                    f"📍 像素: ({px}, {py})  |  "
                    f"RGB: ({r}, {g}, {b})"
                )
            self.lbl_pixel_info.setStyleSheet(
                "color: #e0e0e0; padding: 3px 8px;"
                "background-color: #3a3a3a; border-radius: 3px;"
            )
        else:
            self._on_image_mouse_leave()

    def _on_image_mouse_leave(self):
        """Reset pixel info when mouse leaves image."""
        self._mouse_on_image = False
        self.lbl_pixel_info.setText("🖱️ 鼠标悬停在图像上查看像素信息")
        self.lbl_pixel_info.setStyleSheet(
            "color: #888; font-style: italic; padding: 3px 8px;"
            "background-color: #2d2d2d; border-radius: 3px;"
        )

    # ------------------------------------------------------------------
    # Save image
    # ------------------------------------------------------------------
    def _save_image(self):
        """Save current frame to file with automatic format detection."""
        if self._current_frame is None:
            QMessageBox.warning(self, "提示", "没有可保存的图像。\n请先开始采集。")
            return

        default_name = f"capture_{time.strftime('%Y%m%d_%H%M%S')}"
        fpath, _ = QFileDialog.getSaveFileName(
            self, "保存图片", default_name,
            "TIFF 16-bit (*.tiff *.tif);;"
            "PNG (*.png);;"
            "JPEG (*.jpg *.jpeg);;"
            "BMP (*.bmp);;"
            "NumPy 数组 (*.npy)"
        )
        if not fpath:
            return

        img = self._current_frame
        ext = os.path.splitext(fpath)[1].lower()

        try:
            if ext == '.npy':
                np.save(fpath, img)
            elif ext in ('.tiff', '.tif'):
                self._save_with_backend(fpath, img, preserve_16bit=True)
            else:
                if img.dtype == np.uint16:
                    save_img = (img >> 8).astype(np.uint8)
                else:
                    save_img = img
                self._save_with_backend(fpath, save_img, preserve_16bit=False)

            size_kb = os.path.getsize(fpath) / 1024
            filesize_str = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb/1024:.1f} MB"
            try:
                self.window().statusBar().showMessage(
                    f"✅ 已保存: {os.path.basename(fpath)} ({filesize_str})"
                )
            except Exception:
                pass
            QMessageBox.information(
                self, "保存成功",
                f"✅ 图片已保存\n\n"
                f"文件: {fpath}\n"
                f"大小: {filesize_str}\n"
                f"尺寸: {img.shape[1]}×{img.shape[0]}"
            )
        except Exception as e:
            QMessageBox.critical(self, "保存失败", f"无法保存图片:\n{e}")

    def _save_with_backend(self, fpath, img, preserve_16bit=False):
        """Try multiple image libraries to save."""
        saved = False

        # Backend 1: imageio (best for 16-bit TIFF)
        if not saved:
            try:
                import imageio
                imageio.imwrite(fpath, img)
                saved = True
            except ImportError:
                pass

        # Backend 2: OpenCV
        if not saved:
            try:
                import cv2
                if preserve_16bit:
                    cv2.imwrite(fpath, img)
                else:
                    cv2.imwrite(fpath, img)
                saved = True
            except ImportError:
                pass

        # Backend 3: Pillow
        if not saved:
            try:
                from PIL import Image
                if preserve_16bit and img.dtype == np.uint16:
                    pil_img = Image.fromarray(img, mode='I;16')
                elif img.ndim == 2:
                    pil_img = Image.fromarray(img)
                elif img.ndim == 3:
                    pil_img = Image.fromarray(img[:, :, :3])
                else:
                    pil_img = Image.fromarray(img)
                pil_img.save(fpath)
                saved = True
            except ImportError:
                pass

        if not saved:
            raise RuntimeError(
                "没有找到可用的图像保存库。\n"
                "请安装其一: pip install imageio\n"
                "               或 pip install opencv-python\n"
                "               或 pip install Pillow"
            )


# =========================================================================
# Settings Tab
# =========================================================================
class SettingsTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._camera = None
        self._monitor_timer = QTimer(self)
        self._monitor_timer.timeout.connect(self._update_monitor)
        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)

        # -- Device Info Section --
        info_group = QGroupBox("📋 设备信息")
        info_grid = QGridLayout(info_group)

        info_grid.addWidget(QLabel("型号:"), 0, 0)
        self.lbl_model = QLabel("--")
        self.lbl_model.setStyleSheet("font-weight: bold;")
        info_grid.addWidget(self.lbl_model, 0, 1)

        info_grid.addWidget(QLabel("序列号:"), 0, 2)
        self.lbl_sn = QLabel("--")
        self.lbl_sn.setStyleSheet("font-weight: bold;")
        info_grid.addWidget(self.lbl_sn, 0, 3)

        info_grid.addWidget(QLabel("固件版本:"), 1, 0)
        self.lbl_fw = QLabel("--")
        info_grid.addWidget(self.lbl_fw, 1, 1)

        info_grid.addWidget(QLabel("FPGA版本:"), 1, 2)
        self.lbl_fpga = QLabel("--")
        info_grid.addWidget(self.lbl_fpga, 1, 3)

        info_grid.addWidget(QLabel("传输接口:"), 2, 0)
        self.lbl_bus = QLabel("--")
        info_grid.addWidget(self.lbl_bus, 2, 1)

        info_grid.addWidget(QLabel("运行时间:"), 2, 2)
        self.lbl_uptime = QLabel("--")
        info_grid.addWidget(self.lbl_uptime, 2, 3)

        main_layout.addWidget(info_group)

        # -- Exposure Section --
        exp_group = QGroupBox("📸 曝光设置")
        exp_grid = QGridLayout(exp_group)
        exp_grid.addWidget(QLabel("曝光时间 (ms):"), 0, 0)
        self.spin_exposure = QDoubleSpinBox()
        self.spin_exposure.setRange(0.001, 1e6)
        self.spin_exposure.setValue(100)
        self.spin_exposure.setDecimals(1)
        self.spin_exposure.setSingleStep(10)
        self.spin_exposure.setSuffix(" ms")
        exp_grid.addWidget(self.spin_exposure, 0, 1)

        self.btn_apply_exposure = QPushButton("应用")
        self.btn_apply_exposure.clicked.connect(self._apply_exposure)
        exp_grid.addWidget(self.btn_apply_exposure, 0, 2)

        exp_grid.addWidget(QLabel("增益:"), 1, 0)
        self.spin_gain = QDoubleSpinBox()
        self.spin_gain.setRange(0, 100)
        self.spin_gain.setDecimals(1)
        self.spin_gain.setSingleStep(1)
        self.spin_gain.setValue(0)
        exp_grid.addWidget(self.spin_gain, 1, 1)

        self.btn_apply_gain = QPushButton("应用")
        self.btn_apply_gain.clicked.connect(self._apply_gain)
        exp_grid.addWidget(self.btn_apply_gain, 1, 2)
        main_layout.addWidget(exp_group)

        # -- Temperature + Fan Section --
        cool_group = QGroupBox("🌡️ 制冷控制")
        cool_grid = QGridLayout(cool_group)

        # Row 0: Current temp + TEC status
        cool_grid.addWidget(QLabel("传感器温度:"), 0, 0)
        self.lbl_cur_temp = QLabel("-- °C")
        self.lbl_cur_temp.setStyleSheet("font-weight: bold; font-size: 16px;")
        cool_grid.addWidget(self.lbl_cur_temp, 0, 1)

        self.lbl_tec_status = QLabel("")
        cool_grid.addWidget(self.lbl_tec_status, 0, 2)

        # Row 1: Target temp
        cool_grid.addWidget(QLabel("目标温度:"), 1, 0)
        self.spin_target_temp = QDoubleSpinBox()
        self.spin_target_temp.setRange(-50, 50)
        self.spin_target_temp.setDecimals(1)
        self.spin_target_temp.setSingleStep(1)
        self.spin_target_temp.setValue(-10)
        self.spin_target_temp.setSuffix(" °C")
        cool_grid.addWidget(self.spin_target_temp, 1, 1)

        self.btn_apply_temp = QPushButton("应用")
        self.btn_apply_temp.clicked.connect(self._apply_target_temp)
        cool_grid.addWidget(self.btn_apply_temp, 1, 2)

        # Row 2: Fan gear
        cool_grid.addWidget(QLabel("风扇档位:"), 2, 0)
        self.combo_fan = QComboBox()
        self.combo_fan.addItems(["关闭 (0)", "低 (1)", "中 (2)", "高 (3)"])
        cool_grid.addWidget(self.combo_fan, 2, 1)

        self.btn_apply_fan = QPushButton("应用")
        self.btn_apply_fan.clicked.connect(self._apply_fan)
        cool_grid.addWidget(self.btn_apply_fan, 2, 2)

        cool_grid.addWidget(QLabel("当前转速:"), 3, 0)
        self.lbl_fan_rpm = QLabel("-- RPM")
        self.lbl_fan_rpm.setStyleSheet("font-weight: bold;")
        cool_grid.addWidget(self.lbl_fan_rpm, 3, 1)

        main_layout.addWidget(cool_group)

        main_layout.addStretch()

        # Log area
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumHeight(120)
        self.txt_log.setPlaceholderText("操作日志...")
        main_layout.addWidget(QLabel("📋 操作日志:"))
        main_layout.addWidget(self.txt_log)

    # ------------------------------------------------------------------
    # Camera binding
    # ------------------------------------------------------------------
    @property
    def camera(self):
        return self._camera

    @camera.setter
    def camera(self, cam):
        self._camera = cam
        if cam is not None and cam.is_open:
            self._load_device_info()
            self._load_current_settings()
            self._start_monitor()

    def _load_device_info(self):
        """Load static device information."""
        if self._camera is None:
            return
        try:
            self.lbl_model.setText(self._camera.camera_model or "--")
            self.lbl_sn.setText(self._camera.camera_sn or "--")

            # Get firmware / FPGA / bus info
            self.lbl_fw.setText(self._camera.get_info_str_from_id(0x05) or "--")
            self.lbl_fpga.setText(self._camera.get_info_str_from_id(0x06) or "--")
            self.lbl_bus.setText(self._camera.get_info_str_from_id(0x01) or "--")

            # Working time (seconds -> hh:mm:ss)
            wt = self._camera.get_working_time()
            if wt > 0:
                h, r = divmod(wt, 3600)
                m, s = divmod(r, 60)
                self.lbl_uptime.setText(f"{h:.0f}h {m:.0f}m")
            else:
                self.lbl_uptime.setText("--")
        except Exception:
            pass

    def _load_current_settings(self):
        if self._camera is None:
            return
        try:
            # SDK uses μs; UI shows ms
            exp_us = self._camera.get_exposure()
            self.spin_exposure.setValue(exp_us / 1000.0)

            gain = self._camera.get_gain()
            self.spin_gain.setValue(gain)

            fan = self._camera.get_fan_gear()
            self.combo_fan.setCurrentIndex(min(fan, 3))

            temp = self._camera.get_target_temperature()
            self.spin_target_temp.setValue(temp)

            cur_temp = self._camera.get_temperature()
            self._update_temp_display(cur_temp)

            self._log("✅ 已加载相机当前参数")

        except CameraDisconnectedError:
            self._on_disconnect()
        except Exception as e:
            self._log(f"⚠️ 加载参数失败: {e}")

    # ------------------------------------------------------------------
    # Monitor (periodic updates)
    # ------------------------------------------------------------------
    def _start_monitor(self):
        self._monitor_timer.start(2000)

    def _stop_monitor(self):
        self._monitor_timer.stop()

    def _reset_display(self):
        self._stop_monitor()
        self.lbl_cur_temp.setText("-- °C")
        self.lbl_tec_status.setText("")
        self.lbl_fan_rpm.setText("-- RPM")
        self.lbl_model.setText("--")
        self.lbl_sn.setText("--")
        self.lbl_fw.setText("--")
        self.lbl_fpga.setText("--")
        self.lbl_bus.setText("--")
        self.lbl_uptime.setText("--")

    def _update_monitor(self):
        """Periodic temp/fan/status update."""
        if self._camera is None or not self._camera.is_open:
            return
        try:
            temp = self._camera.get_temperature()
            self._update_temp_display(temp)

            tec = self._camera.get_tec_enabled()
            self._update_tec_status(tec)

            rpm = self._camera.get_fan_speed_rpm()
            if rpm >= 0:
                self.lbl_fan_rpm.setText(f"{rpm} RPM")
        except CameraDisconnectedError:
            self._on_disconnect()
        except Exception:
            pass

    def _update_temp_display(self, temp_c: float):
        """Color-code temperature display."""
        color = "#4caf50"  # green = good
        if temp_c > 25:
            color = "#ff9800"  # orange = warm
        elif temp_c < -30:
            color = "#2196f3"  # blue = very cold
        self.lbl_cur_temp.setText(f"{temp_c:.1f} °C")
        self.lbl_cur_temp.setStyleSheet(
            f"font-weight: bold; font-size: 16px; color: {color};"
        )

    def _update_tec_status(self, enabled: bool):
        if enabled:
            self.lbl_tec_status.setText("🧊 制冷中")
            self.lbl_tec_status.setStyleSheet("color: #1565c0; font-weight: bold;")
        else:
            self.lbl_tec_status.setText("❄️ 未制冷")
            self.lbl_tec_status.setStyleSheet("color: #666;")

    def _on_disconnect(self):
        self._reset_display()
        self._log("⚠️ 相机连接已断开")

    # ------------------------------------------------------------------
    # Parameter apply handlers (with safety checks)
    # ------------------------------------------------------------------
    def _apply_exposure(self):
        if self._camera is None or not self._camera.is_open:
            QMessageBox.warning(self, "提示", "请先连接相机")
            return
        try:
            val_ms = self.spin_exposure.value()
            val_us = val_ms * 1000.0
            self._camera.set_exposure(val_us)
            self._log(f"✅ 曝光时间: {val_ms:.1f} ms ({val_us:.0f} μs)")
        except CameraDisconnectedError:
            self._on_disconnect()
        except Exception as e:
            self._log(f"❌ 设置曝光失败: {e}")

    def _apply_gain(self):
        if self._camera is None or not self._camera.is_open:
            QMessageBox.warning(self, "提示", "请先连接相机")
            return
        try:
            val = self.spin_gain.value()
            self._camera.set_gain(val)
            self._log(f"✅ 增益已设置: {val:.1f}")
        except CameraDisconnectedError:
            self._on_disconnect()
        except Exception as e:
            self._log(f"❌ 设置增益失败: {e}")

    def _apply_target_temp(self):
        if self._camera is None or not self._camera.is_open:
            QMessageBox.warning(self, "提示", "请先连接相机")
            return
        try:
            val = self.spin_target_temp.value()

            # Safety: ensure fan is at least level 1 when cooling is active
            if self.combo_fan.currentIndex() == 0:
                reply = QMessageBox.question(
                    self, "安全提示",
                    "风扇当前为关闭状态。\n"
                    "启用制冷时，风扇需要至少设为低档以散热。\n"
                    "是否自动将风扇设为低档？",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes
                )
                if reply == QMessageBox.Yes:
                    self.combo_fan.setCurrentIndex(1)
                    self._camera.set_fan_gear(1)
                else:
                    self._log("⚠️ 已取消：风扇关闭时无法安全制冷")
                    return

            self._camera.enable_cooling(target_temp=val)
            self._log(f"✅ 制冷已开启，目标温度: {val:.1f} °C")
        except CameraDisconnectedError:
            self._on_disconnect()
        except Exception as e:
            self._log(f"❌ 设置制冷失败: {e}")

    def _apply_fan(self):
        if self._camera is None or not self._camera.is_open:
            QMessageBox.warning(self, "提示", "请先连接相机")
            return
        try:
            gear = self.combo_fan.currentIndex()

            # Safety: warn if turning off fan while TEC is active
            if gear == 0:
                tec_on = self._camera.get_tec_enabled()
                if tec_on:
                    reply = QMessageBox.warning(
                        self, "⚠️ 安全警告",
                        "TEC 制冷当前处于开启状态！\n\n"
                        "关闭风扇可能导致 TEC 散热不足而损坏设备！\n"
                        "如果使用水冷，请确保水循环已开启。\n\n"
                        "确定要关闭风扇吗？",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.No
                    )
                    if reply != QMessageBox.Yes:
                        self.combo_fan.setCurrentIndex(
                            self._camera.get_fan_gear()
                        )
                        return

            self._camera.set_fan_gear(gear)
            self._log(f"✅ 风扇已设为档位 {gear}")
        except CameraDisconnectedError:
            self._on_disconnect()
        except Exception as e:
            self._log(f"❌ 设置风扇失败: {e}")

    def _log(self, msg: str):
        timestamp = time.strftime("%H:%M:%S")
        self.txt_log.append(f"[{timestamp}] {msg}")


# =========================================================================
# Main Window
# =========================================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self._camera = CameraController()
        self._setup_ui()

    def _setup_ui(self):
        self.setWindowTitle("TUCam 相机控制 v1.0")
        self.setMinimumSize(960, 720)
        self.resize(1280, 900)

        # Tabs
        self.tabs = QTabWidget()
        self.tab_image = ImageTab()
        self.tab_settings = SettingsTab()

        self.tab_image.camera = self._camera
        self.tab_settings.camera = self._camera

        # Connect tab signals
        self.tab_image.connection_lost.connect(self._on_camera_lost)

        self.tabs.addTab(self.tab_image, "📷 图像显示")
        self.tabs.addTab(self.tab_settings, "⚙️ 参数设置")

        self.setCentralWidget(self.tabs)

        # Status bar
        self.statusBar().showMessage("就绪 — 请连接相机")

        # Connect buttons
        self.tab_image.btn_connect.clicked.connect(self._on_connect_clicked)
        self.tab_image.btn_start.clicked.connect(self.tab_image.start_capture)

    # ------------------------------------------------------------------
    # Connection orchestration
    # ------------------------------------------------------------------
    def _on_connect_clicked(self):
        if self._camera.is_open:
            self._disconnect_all()
        else:
            if self.tab_image.connect_camera():
                # Connection succeeded
                self.tab_settings.camera = self._camera
                self.statusBar().showMessage(
                    f"已连接: {self._camera.camera_model}"
                )

    def _disconnect_all(self):
        self.tab_settings._reset_display()
        self.tab_image.disconnect_camera()
        self.statusBar().showMessage("已断开连接")

    def _on_camera_lost(self):
        """Handle unexpected camera loss detected from image tab."""
        self.tab_settings._on_disconnect()
        self.tab_settings._reset_display()
        self.statusBar().showMessage("⚠️ 相机连接意外断开")

    # ------------------------------------------------------------------
    # Clean shutdown
    # ------------------------------------------------------------------
    def closeEvent(self, event):
        self.tab_image.disconnect_camera()
        event.accept()


# =========================================================================
# Entry point
# =========================================================================
def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    font = QFont("微软雅黑", 9)
    app.setFont(font)

    win = MainWindow()
    win.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
