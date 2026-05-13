# TUCam Camera Control

信图科技 Dhyana 系列相机 PyQt5 控制软件。

## 功能

- 实时图像采集与显示
- 曝光时间 / 增益调节
- 制冷控制（TEC + 风扇）
- 鼠标悬停查看像素灰度值
- 保存图片（支持 TIFF 16-bit / PNG / JPEG / NPY）

## 依赖

- Python 3.8+
- PyQt5 + numpy + opencv 或 pillow（图像保存）
- **TUCam SDK**（信图科技相机驱动）

## 部署方式

### 方式 1：源码运行

```bash
# 1. 安装 TUCam SDK（得到 TUCam.dll）
#    官网下载安装，或拷贝 TUCam.dll 到 C:\Windows\System32\

# 2. 安装 Python 依赖
pip install -r requirements.txt

# 3. 运行
python main.py
```

或用一键脚本：`双击 setup.bat`

### 方式 2：打包为独立 exe

```bash
双击 build_exe.bat
```

输出：`dist\TUCamControl.exe`，目标设备无须安装 Python，但需要 `TUCam.dll`。

### 方式 3：模拟模式（无相机预览用）

如果只想看 UI 布局、不需要连相机，可以加一个模拟模式（TODO）。

## TUCam.dll 搜索路径

| 优先级 | 位置 |
|--------|------|
| 1 | 系统 PATH（如 C:\Windows\System32） |
| 2 | 环境变量 `TUCAM_SDK_DIR` |
| 3 | `C:\Program Files\TUCam_SDK` |
| 4 | `C:\Program Files\Tucam Camera Driver` |

## 文件结构

```
TUCamApp/
├── main.py              # 主程序（PyQt5 GUI）
├── camera_controller.py # 相机控制封装
├── TUCam.py             # TUCam SDK Python 绑定
├── requirements.txt     # Python 依赖清单
├── setup.bat            # 一键安装脚本
├── build_exe.bat        # PyInstaller 打包脚本
└── README.md            # 本文件
```
