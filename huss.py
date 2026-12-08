
import cv2
import mediapipe as mp
import time
import math
import random
from pathlib import Path

import pygame

# ==========================================
# DAB TRACKING - RECREATION OF THE REEL
# ==========================================

CAMERA_WIDTH = 960
CAMERA_HEIGHT = 600

SWIPE_THRESHOLD = 4.0
COOLDOWN = 0.35

# Colours (BGR format)
GREEN = (90, 255, 150)
PURPLE = (220, 110, 255)
YELLOW = (0, 220, 255)
WHITE = (245, 245, 245)
BLACK = (15, 15, 15)

HUSS_COLOURS = [
    (0, 220, 255),
    (80, 255, 120),
    (255, 220, 100),
    (200, 130, 255),
    (100, 240, 255)
]

# ==========================================
# HUSS SOUND
# ==========================================

# Keep huss-huss-huss.mp3 in the same folder as this file.
AUDIO_PATH = Path(__file__).resolve().parent / "huss-huss-huss.mp3"

huss_sound = None
huss_channel = None

try:
    # Initialise the mixer before starting the camera loop.
    if not pygame.mixer.get_init():
        pygame.mixer.init()

    if AUDIO_PATH.is_file():
        huss_sound = pygame.mixer.Sound(str(AUDIO_PATH))
        huss_sound.set_volume(1.0)
        huss_channel = pygame.mixer.Channel(0)
        print(f"HUSS sound loaded: {AUDIO_PATH.name}")
    else:
        print(
            f"Audio file not found: {AUDIO_PATH}. "
            "Put huss-huss-huss.mp3 beside huss.py."
        )
except pygame.error as audio_error:
    print(f"Audio could not be started: {audio_error}")
    print("The app will run without sound.")

# ==========================================
# MEDIAPIPE SETUP
# ==========================================

mp_pose = mp.solutions.pose

pose = mp_pose.Pose(
    model_complexity=1,
    smooth_landmarks=True,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
)

# ==========================================
# CAMERA SETUP
# ==========================================

camera = cv2.VideoCapture(0)

camera.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
camera.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)

if not camera.isOpened():
    pose.close()
    raise RuntimeError(
        "Camera not available. Close other camera apps and try again."
    )

window_name = "Dab Tracking"

cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
cv2.resizeWindow(window_name, 960, 600)

# ==========================================
# TRACKING DATA
# ==========================================

previous = {}
last_hit = {"Left": 0, "Right": 0}

dabs = 0
best_speed = 0.0
current_speed = 0.0

# Every accepted swipe adds one sound to this queue.
# Sounds play one after another, so none are cut off or lost.
pending_huss_sounds = 0

popup_until = 0
popup_position = (450, 330)
popup_colour = random.choice(HUSS_COLOURS)

start_time = time.time()

# HALF is provisionally displayed as one unit
# for every two detected swipes. Its exact
# meaning in the original reel is not clear.

# ==========================================
# DRAWING FUNCTIONS
# ==========================================

def draw_tag(frame, x, y, text, accent=None):
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = 0.43
    thickness = 1

    (tw, th), baseline = cv2.getTextSize(
        text, font, scale, thickness
    )

    padding = 9

    x1 = max(0, x)
    y1 = max(0, y)
    x2 = min(frame.shape[1], x + tw + padding * 2)
    y2 = min(frame.shape[0], y + th + padding * 2 + baseline)

    cv2.rectangle(frame, (x1, y1), (x2, y2), BLACK, -1)

    if accent:
        cv2.rectangle(
            frame,
            (x1, y1),
            (x1 + 3, y2),
            accent,
            -1
        )

    cv2.putText(
        frame,
        text,
        (x1 + padding, y1 + th + padding // 2),
        font,
        scale,
        WHITE,
        thickness,
        cv2.LINE_AA
    )


def draw_wrist_box(frame, x, y, side, colour, size):
    height, width, _ = frame.shape

    half = size // 2

    x1 = max(2, x - half)
    y1 = max(2, y - half)

    x2 = min(width - 2, x + half)
    y2 = min(height - 2, y + half)

    # Wrist tracking rectangle
    cv2.rectangle(
        frame,
        (x1, y1),
        (x2, y2),
        colour,
        2
    )

    # Small centre marker
    cv2.circle(
        frame,
        (x, y),
        4,
        colour,
        -1
    )

    # Side label
    label_y = max(25, y1 - 28)

    draw_tag(
        frame,
        x1,
        label_y,
        side,
        colour
    )


def draw_huss(frame, now):
    if now >= popup_until:
        return

    remaining = popup_until - now

    # Small pop animation
    scale = 1.5 + 0.2 * math.sin(now * 18)

    text = "HUSS!"

    font = cv2.FONT_HERSHEY_COMPLEX
    thickness = 5

    (tw, th), _ = cv2.getTextSize(
        text,
        font,
        scale,
        thickness
    )

    x, y = popup_position

    x = max(10, min(x - tw // 2, frame.shape[1] - tw - 10))
    y = max(th + 15, min(y, frame.shape[0] - 20))

    # Dark outline
    cv2.putText(
        frame,
        text,
        (x, y),
        font,
        scale,
        BLACK,
        12,
        cv2.LINE_AA
    )

    # Colourful text
    cv2.putText(
        frame,
        text,
        (x, y),
        font,
        scale,
        popup_colour,
        thickness,
        cv2.LINE_AA
    )


def draw_speed_meter(frame, speed):
    height, width, _ = frame.shape

    x = 25
    y = height - 58

    bar_width = 245
    bar_height = 12

    draw_tag(
        frame,
        x,
        y - 35,
        "WRIST SPEED",
        GREEN
    )

    # Background bar
    cv2.rectangle(
        frame,
        (x, y),
        (x + bar_width, y + bar_height),
        BLACK,
        -1
    )

    # Speed fill
    ratio = min(speed / 10.0, 1.0)
    fill_width = int(bar_width * ratio)

    if fill_width > 0:
        cv2.rectangle(
            frame,
            (x, y),
            (x + fill_width, y + bar_height),
            YELLOW,
            -1
        )

    # White speed marker
    marker_x = x + fill_width

    cv2.line(
        frame,
        (marker_x, y - 3),
        (marker_x, y + bar_height + 3),
        WHITE,
        2
    )

    draw_tag(
        frame,
        x + bar_width + 18,
        y - 7,
        "READY  /  Q TO EXIT",
        GREEN
    )


# ==========================================
# MAIN TRACKING LOOP
# ==========================================

try:
    while camera.isOpened():

        success, frame = camera.read()

        if not success:
            print("Could not read camera frame.")
            break

        # Mirror image
        frame = cv2.flip(frame, 1)

        height, width, _ = frame.shape
        now = time.time()

        # MediaPipe pose processing
        rgb = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        results = pose.process(rgb)

        current_speed = 0.0

        if results.pose_landmarks:

            points = results.pose_landmarks.landmark

            # Shoulder landmarks
            left_shoulder = points[11]
            right_shoulder = points[12]

            shoulder_width = math.hypot(
                (left_shoulder.x - right_shoulder.x) * width,
                (left_shoulder.y - right_shoulder.y) * height
            )

            if shoulder_width > 1:

                wrist_indices = {
                    "Left": 15,
                    "Right": 16
                }

                for side, index in wrist_indices.items():

                    wrist = points[index]

                    if wrist.visibility < 0.5:
                        previous.pop(side, None)
                        continue

                    x = int(wrist.x * width)
                    y = int(wrist.y * height)

                    # Different colour for each wrist
                    colour = GREEN if side == "Left" else PURPLE

                    box_size = int(shoulder_width * 0.65)
                    box_size = max(90, min(box_size, 170))

                    draw_wrist_box(
                        frame,
                        x,
                        y,
                        side,
                        colour,
                        box_size
                    )

                    # Calculate wrist speed
                    if side in previous:

                        old_x, old_y, old_time = previous[side]

                        dt = now - old_time

                        if 0.01 < dt < 0.30:

                            distance = math.hypot(
                                x - old_x,
                                y - old_y
                            )

                            speed = distance / shoulder_width / dt

                            current_speed = max(
                                current_speed,
                                speed
                            )

                            # Detect swipe
                            if (
                                speed > SWIPE_THRESHOLD
                                and now - last_hit[side] > COOLDOWN
                            ):

                                dabs += 1
                                best_speed = max(best_speed, speed)

                                last_hit[side] = now

                                # One sound for EVERY accepted swipe / HUSS event.
                                # If several events happen close together, queue them
                                # so every sound plays once, without overlapping.
                                if huss_sound is not None and huss_channel is not None:
                                    pending_huss_sounds += 1
                                    print(
                                        f"HUSS event #{dabs}: "
                                        f"sound queued ({pending_huss_sounds} waiting)."
                                    )
                                else:
                                    print(
                                        f"HUSS event #{dabs}, but no sound is loaded."
                                    )

                                popup_until = now + 0.8
                                popup_position = (
                                    x,
                                    max(100, y + 80)
                                )

                                popup_colour = random.choice(
                                    HUSS_COLOURS
                                )

                                # Approximate metres per second
                                estimated_mps = speed * 0.42

                                print(
                                    f"{side.lower()} swipe / "
                                    f"{speed:.1f} shoulders/s / "
                                    f"~{estimated_mps:.1f} m/s"
                                )

                    previous[side] = (x, y, now)

        else:
            previous.clear()

        # Play one queued sound for each accepted swipe / HUSS event.
        # A sound already playing is allowed to finish before the next starts.
        if (
            pending_huss_sounds > 0
            and huss_sound is not None
            and huss_channel is not None
            and not huss_channel.get_busy()
        ):
            huss_channel.play(huss_sound)
            pending_huss_sounds -= 1
            print(
                "HUSS sound playing. "
                f"Queued sounds remaining: {pending_huss_sounds}"
            )

        # ==================================
        # TOP INFORMATION
        # ==================================

        draw_tag(
            frame,
            20,
            18,
            "DAB TRACKING",
            GREEN
        )

        half_count = dabs // 2

        stats = (
            f"DABS {dabs:02d}   /   "
            f"HALF {half_count:02d}   /   "
            f"BEST {best_speed:.1f} SHOULDERS/S"
        )

        draw_tag(
            frame,
            20,
            65,
            stats
        )

        # ==================================
        # HUSS EFFECT
        # ==================================

        draw_huss(frame, now)

        # ==================================
        # BOTTOM SPEED METER
        # ==================================

        draw_speed_meter(
            frame,
            current_speed
        )

        # ==================================
        # DISPLAY
        # ==================================

        cv2.imshow(window_name, frame)

        key = cv2.waitKey(1) & 0xFF

        if key == ord("q"):
            break

finally:
    camera.release()
    pose.close()
    cv2.destroyAllWindows()

    if pygame.mixer.get_init():
        pygame.mixer.quit()

    print("\nHUSSHUSS closed.")
