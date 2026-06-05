import cv2
import numpy as np


def detect_fish(img):
    fish_hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    # 95
    lower = np.array([90, 80, 120])
    upper = np.array([105, 255, 255])

    mask = cv2.inRange(fish_hsv, lower, upper)

    # morphology
    kernel = np.ones((3, 3), np.uint8)

    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.dilate(mask, kernel, iterations=1)

    # 找轮廓
    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    for c in contours:
        area = cv2.contourArea(c)

        if area > 400:
            x, y, w, h = cv2.boundingRect(c)

            aspect = w / h

            # 鱼通常不是UI那种极端长方形
            if 0.8 <= aspect <= 1.2:
                fish_y = y + h / 2

                # 保留绘画
                cv2.rectangle(
                    img,
                    (x, y),
                    (x + w, y + h),
                    (255, 255, 0),
                    2
                )

                cv2.line(
                    img,
                    (x - 10, int(fish_y)),
                    (x + w + 10, int(fish_y)),
                    (0, 0, 0),
                    2
                )
                return fish_y
    return -1.0