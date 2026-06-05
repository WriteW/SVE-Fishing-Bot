import time
import cv2
import numpy as np
from mss import mss
import win32gui
import win32con
import ctypes

# 假设这两个是你写好的检测方法，返回值为中心点的 Y 坐标像素值（如果找不到返回 -1）
from detect_column import detect_column
from detect_fish import detect_fish

# =========================
# 底层鼠标控制 (解决游戏内不响应的问题)
# =========================
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
_is_mouse_pressed = False


def set_mouse_state(down: bool):
    """设置鼠标左键状态，避免重复发送指令导致卡顿"""
    global _is_mouse_pressed
    if down and not _is_mouse_pressed:
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        _is_mouse_pressed = True
    elif not down and _is_mouse_pressed:
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        _is_mouse_pressed = False


def release_mouse_safety():
    """安全释放鼠标"""
    if _is_mouse_pressed:
        ctypes.windll.user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


# =========================
# 窗口设置初始化 (修复比例拉伸Bug)
# =========================
window_name = "Fishing Bot"
# 使用 WINDOW_AUTOSIZE 保持图像原始/我们指定的比例，不让窗口被强行拉伸
cv2.namedWindow(window_name, cv2.WINDOW_AUTOSIZE)

# 确保在寻找句柄前先 imshow 一次，否则有些系统下 FindWindow 会找不到还没渲染的窗口
cv2.imshow(window_name, np.zeros((100, 100, 3), dtype=np.uint8))

hwnd = win32gui.FindWindow(None, window_name)
if hwnd:
    win32gui.SetWindowPos(
        hwnd, win32con.HWND_TOPMOST,
        0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE
    )

sct = mss()
# 保存一下全局的默认 monitor 配置，以便在重置时恢复
default_monitor = sct.monitors[1]
monitor = default_monitor
is_grab_game = False

# 物理状态变量
prev_fish_y = None
prev_column_y = None

# 超时检测变量 (新增)
last_valid_time = 0

# =========================
# 控制器调参区 (根据实际效果微调)
# =========================
Kp = 0.76  # 比例系数 (数值越大，追鱼越猛)
Kd = 4  # 微分系数 (数值越大，刹车越稳，防止绿条反复震荡)
LookAhead = 3  # 预判帧数 (应对猛冲型鱼类的提前量)

print("等待进入钓鱼小游戏界面...")

try:
    while True:
        # 1. 截图与预处理
        img = np.array(sct.grab(monitor))
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        height = img.shape[0]
        width = img.shape[1]

        # 2. 寻找游戏UI (只执行一次)
        if not is_grab_game:
            hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
            lower = np.array([5, 80, 30])
            upper = np.array([20, 255, 120])
            mask = cv2.inRange(hsv, lower, upper)
            mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=1)

            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            if contours:
                c = max(contours, key=cv2.contourArea)
                x, y, w, h = cv2.boundingRect(c)
                aspect = w / h

                # 识别到钓鱼条 UI
                if h >= 300 and 0.05 < aspect < 0.4:
                    print(f"找到钓鱼条 UI! 尺寸: {w}x{h}")
                    is_grab_game = True
                    monitor = {"top": y, "left": x, "width": w, "height": h}
                    # 【新增】刚找到 UI 时，初始化有效时间，防止一进去就超时
                    last_valid_time = time.time()
                    continue  # 重新抓取精准区域

            cv2.imshow(window_name, cv2.resize(img, (400, int(400 * height / img.shape[1]))))

        # 3. 开始钓鱼追踪
        if is_grab_game:
            # 获取鱼和绿条的绝对像素 Y 坐标 (0 是顶部，H 是底部)
            fish_y = detect_fish(img)
            column_y = detect_column(img)

            # 绘制辅助线看状态
            if fish_y != -1:
                cv2.circle(img, (img.shape[1] // 2, int(fish_y)), 5, (0, 0, 255), -1)
            if column_y != -1:
                cv2.rectangle(img, (0, int(column_y) - 10), (img.shape[1], int(column_y) + 10), (0, 255, 0), 2)

            if fish_y != -1 and column_y != -1:
                # 【新增】更新有效时间
                last_valid_time = time.time()

                if prev_fish_y is None:
                    prev_fish_y = fish_y
                    prev_column_y = column_y
                    continue

                # =========================
                # 物理计算 (像素/帧)
                # =========================
                fish_v = fish_y - prev_fish_y
                column_v = column_y - prev_column_y

                prev_fish_y = fish_y
                prev_column_y = column_y

                # =========================
                # PD 控制器核心逻辑
                # =========================
                # 1. 预判鱼的未来位置 (应对“猛冲型”和加速度)
                predicted_fish_y = fish_y + fish_v * LookAhead

                # 限制预判不能超出游戏框范围
                predicted_fish_y = max(0, min(height, predicted_fish_y))

                # 2. 计算误差 Error (正数代表绿条在鱼的下方，需要向上拉)
                error = column_y - predicted_fish_y

                # 3. 计算控制信号：Kp拉力 - Kd阻尼(防止绿条往上冲得太快)
                # 注意：往上移动时 column_v 是负数。
                control_signal = (error * Kp) + (column_v * Kd)

                # 4. 执行输出
                if control_signal > 0:
                    # 绿条在鱼下方，或者绿条正在急速坠落需要刹车 -> 按下鼠标提供向上的加速度
                    set_mouse_state(True)
                else:
                    # 绿条在鱼上方，或者已经有足够的向上速度滑行 -> 松开鼠标让重力起效
                    set_mouse_state(False)

                # 防触底反弹保护 (当接近最底部时稍微点一下防止重重砸到底部弹飞)
                if column_y > height * 0.9 and column_v > 0 and error > -20:
                    set_mouse_state(True)

            else:
                # 【新增】超时重置逻辑
                if time.time() - last_valid_time > 2.0:
                    print("钓鱼结束！超过2秒未检测到有效坐标，重置状态寻找钓鱼条...")
                    is_grab_game = False
                    monitor = default_monitor  # 恢复全屏/主屏幕抓取
                    prev_fish_y = None  # 清空历史状态，防止下一次刚进去速度计算异常
                    prev_column_y = None
                    release_mouse_safety()  # 重点！钓鱼结束后强行松开鼠标防止卡死

            if _is_mouse_pressed:
                cv2.rectangle(img, (width - 15, 0), (width, 15), (0, 0, 255), -1)
            cv2.imshow(window_name, img)

        # 保持循环高速运行，按 Q 退出
        if cv2.waitKey(1) & 0xFF == ord('q'):
            print("退出程序")
            break

finally:
    # 发生异常或退出时，务必松开鼠标，否则鼠标会一直处于按住状态！
    release_mouse_safety()
    cv2.destroyAllWindows()