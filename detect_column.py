import cv2
import numpy as np

def detect_column(img):
    game_hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)

    lower = np.array([33, 150, 50])
    upper = np.array([53, 255, 255])

    mask = cv2.inRange(game_hsv, lower, upper)

    kernel = np.ones((12, 1), np.uint8)

    mask = cv2.dilate(mask, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        area = cv2.contourArea(c)

        aspect = w / h
        if area > 600:
            if 0.1 < aspect < 0.3:
                column_y = y + h / 2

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
                    (x - 10, int(column_y)),
                    (x + w + 10, int(column_y)),
                    (255, 0, 0),
                    2
                )
                return column_y
    return -1.0