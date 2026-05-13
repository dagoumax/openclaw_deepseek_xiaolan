#!/usr/bin/env python
# coding: utf-8
"""
CameraController - High-level wrapper around TUCam SDK
Provides simple API with robust error handling for unexpected disconnection.
"""

import ctypes
import numpy as np
from TUCam import *


# Error codes that indicate the camera was physically disconnected
_DISCONNECT_ERRORS = {
    TUCAMRET.TUCAMRET_FAIL_READ_CAMERA,
    TUCAMRET.TUCAMRET_FAIL_WRITE_CAMERA,
    TUCAMRET.TUCAMRET_OPTICS_UNPLUGGED,
}


class CameraDisconnectedError(RuntimeError):
    """Raised when the camera is physically disconnected (USB pull, etc.)."""
    pass


class CameraController:
    """Manages TUCam camera lifecycle and provides simplified control API."""

    def __init__(self, config_path: str = "./"):
        self._init_params = TUCAM_INIT(0, config_path.encode("utf-8"))
        self._open_params = TUCAM_OPEN(0, 0)
        self._frame = TUCAM_FRAME()
        self._is_capturing = False
        self._is_open = False
        # Track unexpected disconnect for graceful degradation
        self._disconnected = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def init_sdk(self, timeout_ms: int = 5000) -> int:
        """Initialize SDK, enumerate cameras. Returns camera count."""
        ret = TUCAM_Api_Init(pointer(self._init_params), timeout_ms)
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            raise RuntimeError(f"TUCAM_Api_Init failed: {ret}")
        return self._init_params.uiCamCount

    def open(self, idx: int = 0):
        """Open camera by index."""
        if idx >= self._init_params.uiCamCount:
            raise IndexError(
                f"Camera index {idx} out of range (count={self._init_params.uiCamCount})"
            )
        self._open_params = TUCAM_OPEN(idx, 0)
        ret = TUCAM_Dev_Open(pointer(self._open_params))
        if ret != TUCAMRET.TUCAMRET_SUCCESS or self._open_params.hIdxTUCam == 0:
            raise RuntimeError(f"TUCAM_Dev_Open failed: {ret}")
        self._is_open = True
        self._disconnected = False

    def close(self):
        """Close camera. Safe to call even if already disconnected."""
        if self._is_open:
            self._stop_capture_internal()
            try:
                TUCAM_Dev_Close(self._open_params.hIdxTUCam)
            except Exception:
                pass  # Tolerate if already disconnected
            self._is_open = False

    def uninit_sdk(self):
        """Safe to call even after unexpected disconnect."""
        try:
            TUCAM_Api_Uninit()
        except Exception:
            pass

    @property
    def handle(self):
        return self._open_params.hIdxTUCam

    @property
    def is_open(self) -> bool:
        return self._is_open

    @property
    def is_capturing(self) -> bool:
        return self._is_capturing

    @property
    def was_disconnected(self) -> bool:
        """True if the camera was lost unexpectedly (e.g. USB pulled)."""
        return self._disconnected

    def check_connection(self) -> bool:
        """Quick health-check by reading camera model.
        Returns True if camera responds, False otherwise.
        """
        try:
            self._check_open()
            # Light-weight call to verify connection
            val = c_int32(0)
            ret = TUCAM_Capa_GetValue(
                self.handle, TUCAM_IDCAPA.TUIDC_RESOLUTION.value, byref(val)
            )
            if ret in _DISCONNECT_ERRORS:
                self._mark_disconnected()
                return False
            return ret == TUCAMRET.TUCAMRET_SUCCESS
        except CameraDisconnectedError:
            return False
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Capture
    # ------------------------------------------------------------------
    def start_capture(self, mode: int = None):
        """Start capturing. mode: TUCCM_SEQUENCE (0) or trigger modes."""
        self._check_open()
        if mode is None:
            mode = TUCAM_CAPTURE_MODES.TUCCM_SEQUENCE.value

        # Allocate buffer
        self._frame = TUCAM_FRAME()
        self._frame.pBuffer = 0
        self._frame.ucFormatGet = TUFRM_FORMATS.TUFRM_FMT_USUAl.value
        self._frame.uiRsdSize = 1

        ret = TUCAM_Buf_Alloc(self.handle, pointer(self._frame))
        self._check_ret(ret, "TUCAM_Buf_Alloc")

        ret = TUCAM_Cap_Start(self.handle, mode)
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            self._safe_release_buf()
            self._check_ret(ret, "TUCAM_Cap_Start")
            raise RuntimeError(f"TUCAM_Cap_Start failed: {ret}")
        self._is_capturing = True

    def grab_frame(self, timeout_ms: int = 3000) -> np.ndarray:
        """Wait for a frame and return it as a numpy array.
        Raises TimeoutError on timeout, CameraDisconnectedError on USB pull.
        """
        self._check_open()
        if not self._is_capturing:
            raise RuntimeError("Capture not started")

        ret = TUCAM_Buf_WaitForFrame(
            self.handle, pointer(self._frame), timeout_ms
        )
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            if ret == TUCAMRET.TUCAMRET_TIMEOUT:
                raise TimeoutError("Frame grab timeout")
            self._check_ret(ret, "TUCAM_Buf_WaitForFrame")
            raise RuntimeError(f"TUCAM_Buf_WaitForFrame failed: {ret}")

        # Copy frame data to our buffer
        ret = TUCAM_Buf_CopyFrame(self.handle, pointer(self._frame))
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            self._check_ret(ret, "TUCAM_Buf_CopyFrame")
            raise RuntimeError(f"TUCAM_Buf_CopyFrame failed: {ret}")

        return self._frame_to_numpy()

    def stop_capture(self):
        """Stop capture and release buffers. Safe to call after disconnect."""
        if self._is_capturing:
            self._stop_capture_internal()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _check_open(self):
        if self._disconnected:
            raise CameraDisconnectedError(
                "Camera was disconnected. Please reconnect."
            )
        if not self._is_open:
            raise RuntimeError("Camera not open. Call open() first.")

    def _check_ret(self, ret, context: str):
        """Check return value; raise specific errors for disconnection."""
        if ret in _DISCONNECT_ERRORS:
            self._mark_disconnected()
            raise CameraDisconnectedError(
                f"{context}: camera disconnected (USB pull?) [{ret}]"
            )

    def _mark_disconnected(self):
        self._disconnected = True
        self._is_open = False
        self._is_capturing = False

    def _stop_capture_internal(self):
        """Stop capture, tolerating SDK errors."""
        try:
            TUCAM_Buf_AbortWait(self.handle)
        except Exception:
            pass
        try:
            TUCAM_Cap_Stop(self.handle)
        except Exception:
            pass
        try:
            TUCAM_Buf_Release(self.handle)
        except Exception:
            pass
        self._is_capturing = False

    def _safe_release_buf(self):
        try:
            TUCAM_Buf_Release(self.handle)
        except Exception:
            pass

    def _frame_to_numpy(self) -> np.ndarray:
        """Convert TUCAM_FRAME.pBuffer to a numpy array."""
        w = int(self._frame.usWidth)
        h = int(self._frame.usHeight)
        ch = int(self._frame.ucChannels)
        depth = int(self._frame.ucDepth)
        elem_bytes = int(self._frame.ucElemBytes) or (depth // 8)

        buf_size = self._frame.uiImgSize
        if buf_size == 0 or self._frame.pBuffer is None:
            raise RuntimeError("No image data in frame")

        # Read raw data
        raw = np.ctypeslib.as_array(
            (ctypes.c_ubyte * buf_size).from_address(self._frame.pBuffer),
            shape=(buf_size,)
        ).copy()

        # Reshape based on channel count & element size
        if elem_bytes == 2 and ch == 1:
            img = raw.view(dtype=np.uint16).reshape((h, w))
        elif ch >= 1:
            expected = h * w * ch * elem_bytes
            if buf_size >= expected:
                if elem_bytes == 2:
                    img = raw.view(dtype=np.uint16).reshape((h, w, ch))
                    if ch == 1:
                        img = img[:, :, 0]
                else:
                    img = raw.reshape((h, w, ch))
                    if ch == 1:
                        img = img[:, :, 0]
                    elif ch >= 3:
                        img = img[:, :, :3]
            else:
                img = raw.view(
                    dtype=np.uint16 if elem_bytes == 2 else np.uint8
                ).reshape((h, w))
        else:
            img = raw.view(dtype=np.uint8).reshape((h, w))

        return img

    # ------------------------------------------------------------------
    # Property controls (exposure, temperature, gain, etc.)
    # ------------------------------------------------------------------
    def get_prop(self, prop_id: int) -> float:
        self._check_open()
        val = c_double(0)
        ret = TUCAM_Prop_GetValue(self.handle, prop_id, byref(val), 0)
        self._check_ret(ret, f"TUCAM_Prop_GetValue({prop_id:#x})")
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            raise RuntimeError(f"TUCAM_Prop_GetValue({prop_id:#x}) failed: {ret}")
        return val.value

    def set_prop(self, prop_id: int, value: float):
        self._check_open()
        ret = TUCAM_Prop_SetValue(self.handle, prop_id, c_double(value), 0)
        self._check_ret(ret, f"TUCAM_Prop_SetValue({prop_id:#x})")
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            raise RuntimeError(f"TUCAM_Prop_SetValue({prop_id:#x}) failed: {ret}")

    def get_exposure(self) -> float:
        return self.get_prop(TUCAM_IDPROP.TUIDP_EXPOSURETM.value)

    def set_exposure(self, us: float):
        self.set_prop(TUCAM_IDPROP.TUIDP_EXPOSURETM.value, us)

    def get_temperature(self) -> float:
        return self.get_prop(TUCAM_IDPROP.TUIDP_TEMPERATURE.value)

    def get_target_temperature(self) -> float:
        return self.get_prop(TUCAM_IDPROP.TUIDP_TEMPERATURE_TARGET.value)

    def set_target_temperature(self, celsius: float):
        self.set_prop(TUCAM_IDPROP.TUIDP_TEMPERATURE_TARGET.value, celsius)

    def get_gain(self) -> float:
        return self.get_prop(TUCAM_IDPROP.TUIDP_GLOBALGAIN.value)

    def set_gain(self, value: float):
        self.set_prop(TUCAM_IDPROP.TUIDP_GLOBALGAIN.value, value)

    # ------------------------------------------------------------------
    # Capability controls (fan, TEC, etc.)
    # ------------------------------------------------------------------
    def get_capa(self, capa_id: int) -> int:
        self._check_open()
        val = c_int32(0)
        ret = TUCAM_Capa_GetValue(self.handle, capa_id, byref(val))
        self._check_ret(ret, f"TUCAM_Capa_GetValue({capa_id:#x})")
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            raise RuntimeError(f"TUCAM_Capa_GetValue({capa_id:#x}) failed: {ret}")
        return val.value

    def set_capa(self, capa_id: int, value: int):
        self._check_open()
        ret = TUCAM_Capa_SetValue(self.handle, capa_id, value)
        self._check_ret(ret, f"TUCAM_Capa_SetValue({capa_id:#x})")
        if ret != TUCAMRET.TUCAMRET_SUCCESS:
            raise RuntimeError(f"TUCAM_Capa_SetValue({capa_id:#x}) failed: {ret}")

    def get_fan_gear(self) -> int:
        return self.get_capa(TUCAM_IDCAPA.TUIDC_FAN_GEAR.value)

    def set_fan_gear(self, gear: int):
        self.set_capa(TUCAM_IDCAPA.TUIDC_FAN_GEAR.value, gear)

    def get_tec_enabled(self) -> bool:
        return bool(self.get_capa(TUCAM_IDCAPA.TUIDC_ENABLETEC.value))

    def set_tec_enabled(self, enabled: bool):
        self.set_capa(TUCAM_IDCAPA.TUIDC_ENABLETEC.value, int(enabled))

    def enable_cooling(self, target_temp: float = -10.0, fan_gear: int = 2):
        """Enable cooling system: TEC + fan at sensible levels.
        Called automatically on camera connection.
        """
        try:
            # Enable TEC cooling
            self.set_tec_enabled(True)
            # Set target temperature
            self.set_target_temperature(target_temp)
            # Set fan to reasonable level (2=medium)
            self.set_fan_gear(fan_gear)
        except CameraDisconnectedError:
            raise
        except Exception as e:
            # Some cameras may not support all cooling features
            pass

    def get_fan_speed_rpm(self) -> int:
        """Read actual fan speed. Returns -1 if unavailable/disconnected."""
        try:
            self._check_open()
            info = TUCAM_VALUE_INFO()
            info.nID = TUCAM_IDINFO.TUIDI_FAN_SPEED.value
            info.pText = ctypes.create_string_buffer(64)
            info.nTextSize = 64
            ret = TUCAM_Dev_GetInfo(self.handle, pointer(info))
            if ret in _DISCONNECT_ERRORS:
                self._mark_disconnected()
                return -1
            return info.nValue if ret == TUCAMRET.TUCAMRET_SUCCESS else -1
        except Exception:
            return -1

    # ------------------------------------------------------------------
    # Device info
    # ------------------------------------------------------------------
    def get_info_str(self, info_id: int) -> str:
        buf = ctypes.create_string_buffer(256)
        info = TUCAM_VALUE_INFO()
        info.nID = info_id
        info.pText = buf
        info.nTextSize = 256
        try:
            ret = TUCAM_Dev_GetInfo(self.handle, pointer(info))
            if ret in _DISCONNECT_ERRORS:
                self._mark_disconnected()
                return "N/A"
            if ret != TUCAMRET.TUCAMRET_SUCCESS:
                return "N/A"
            return buf.value.decode("utf-8", errors="replace")
        except Exception:
            return "N/A"

    @property
    def camera_model(self) -> str:
        return self.get_info_str(TUCAM_IDINFO.TUIDI_CAMERA_MODEL.value)

    @property
    def camera_vendor(self) -> str:
        return self.get_info_str(TUCAM_IDINFO.TUIDI_VENDOR.value)

    @property
    def camera_sn(self) -> str:
        return self.get_info_str(TUCAM_IDINFO.TUIDI_PRODUCT.value)

    # ------------------------------------------------------------------
    # Cleanup via context manager
    # ------------------------------------------------------------------
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.stop_capture()
        self.close()
        self.uninit_sdk()
