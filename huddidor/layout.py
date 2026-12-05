"""Pure HUD geometry: where the frame goes on screen and where its parts sit inside it."""

# Cropped frame height / width (assets/health_frame.png, measured by tools/prepare_assets.py).
FRAME_ASPECT = 695 / 2123
WIDTH_FRACTION = 0.20
MIN_FRAME_W = 120

# Trough rect in frame-normalised coords (x0, y0, x1, y1), and the fill/trail rect inside it
# (trough-normalised). Measured from the prepared assets; see tools/prepare_assets.py.
BAR_BOUNDS = (172 / 2123, 349 / 695, 1948 / 2123, 546 / 695)
FILL_INSET = (38 / 1945, 22 / 216, 1907 / 1945, 186 / 216)

WARNING_GAP = 0.05  # warning text bottom sits this fraction of the frame height above the frame


def frame_rect(client, scale, x, y):
    """Screen (left, top, w, h) of the health frame, or None if the client is too small for it.

    client is (left, top, width, height) of the game's client area.
    """
    cx, cy, cw, ch = client
    if cw < MIN_FRAME_W or ch <= 0:
        return None
    w = min(max(round(cw * WIDTH_FRACTION * scale), MIN_FRAME_W), cw)
    h = round(w * FRAME_ASPECT)
    if h > ch:
        return None
    left = round(cx + cw * x - w / 2)
    top = round(cy + ch * y)
    left = max(cx, min(left, cx + cw - w))
    top = max(cy, min(top, cy + ch - h))
    return left, top, w, h


def sub_rect(w, h, bounds):
    """Integer (x0, y0, x1, y1) in local pixels of normalised bounds inside a w x h area."""
    x0, y0, x1, y1 = bounds
    return round(w * x0), round(h * y0), round(w * x1), round(h * y1)


def warning_position(frame, warn_w, warn_h, client, margin_y):
    """Top-left of the warning image: centred on the frame, text bottom just above the frame.

    margin_y is the glow margin above and below the text in the warning image. Only the TEXT top
    is kept inside the client; the glow above it may extend past the client edge (a layered
    window can), so the text is never pushed down onto the frame.
    """
    fx, fy, fw, fh = frame
    x = fx + fw // 2 - warn_w // 2
    y = fy - round(WARNING_GAP * fh) - (warn_h - margin_y)
    return x, max(y, client[1] - margin_y)
