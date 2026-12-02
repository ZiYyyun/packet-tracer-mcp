"""Generate the animated README topology banner.

Usage:
    .venv\\Scripts\\python.exe scripts\\make_readme_animation.py

Output: docs/assets/topology-demo.gif
The animation is intentionally self-contained (no external image service).
"""

from __future__ import annotations

import math
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

WIDTH, HEIGHT = 1000, 300
SCALE = 2
S = lambda value: int(value * SCALE)  # noqa: E731
FRAMES = 30
DURATION_MS = 100

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "assets" / "topology-demo.gif"

BG_TOP = (8, 14, 26)
BG_BOTTOM = (15, 27, 45)
CARD = (17, 30, 49)
CARD_BORDER = (35, 62, 92)
TEXT = (226, 232, 240)
MUTED = (100, 116, 139)
CYAN = (56, 189, 248)
GREEN = (52, 211, 153)
AMBER = (251, 191, 36)


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "C:/Windows/Fonts/seguisb.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, S(size))
    return ImageFont.load_default()


def gradient_background() -> Image.Image:
    image = Image.new("RGB", (S(WIDTH), S(HEIGHT)), BG_TOP)
    draw = ImageDraw.Draw(image)
    for y in range(S(HEIGHT)):
        t = y / max(1, S(HEIGHT) - 1)
        color = tuple(
            int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3)
        )
        draw.line([(0, y), (S(WIDTH), y)], fill=color)
    return image.convert("RGBA")


def rounded_card(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    *,
    fill: tuple[int, int, int] = CARD,
    outline: tuple[int, int, int] = CARD_BORDER,
    radius: float = 14,
    width: int = 2,
) -> None:
    draw.rounded_rectangle(
        [S(box[0]), S(box[1]), S(box[2]), S(box[3])],
        radius=S(radius),
        fill=fill,
        outline=outline,
        width=S(width),
    )


def draw_pc(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    draw.rounded_rectangle(
        [S(cx - 22), S(cy - 20), S(cx + 22), S(cy + 6)],
        radius=S(4),
        fill=(10, 24, 40),
        outline=CYAN,
        width=S(2),
    )
    draw.rectangle(
        [S(cx - 26), S(cy + 8), S(cx + 26), S(cy + 12)],
        fill=CYAN,
    )
    draw.line([S(cx - 6), S(cy + 12), S(cx - 8), S(cy + 18)], fill=CYAN, width=S(2))
    draw.line([S(cx + 6), S(cy + 12), S(cx + 8), S(cy + 18)], fill=CYAN, width=S(2))


def draw_switch(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    draw.rounded_rectangle(
        [S(cx - 28), S(cy - 16), S(cx + 28), S(cy + 14)],
        radius=S(5),
        fill=(10, 24, 40),
        outline=GREEN,
        width=S(2),
    )
    for i in range(4):
        x = cx - 20 + i * 12
        draw.rectangle(
            [S(x), S(cy + 2), S(x + 7), S(cy + 8)],
            fill=GREEN,
        )
    draw.line([S(cx - 18), S(cy - 6), S(cx + 18), S(cy - 6)], fill=GREEN, width=S(2))


def draw_router(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    draw.ellipse(
        [S(cx - 22), S(cy - 22), S(cx + 22), S(cy + 22)],
        outline=AMBER,
        width=S(2),
        fill=(10, 24, 40),
    )
    draw.line([S(cx - 12), S(cy), S(cx + 12), S(cy)], fill=AMBER, width=S(2))
    draw.line([S(cx), S(cy - 12), S(cx), S(cy + 12)], fill=AMBER, width=S(2))
    draw.polygon(
        [S(cx + 12), S(cy), S(cx + 7), S(cy - 4), S(cx + 7), S(cy + 4)],
        fill=AMBER,
    )
    draw.polygon(
        [S(cx), S(cy - 12), S(cx - 4), S(cy - 7), S(cx + 4), S(cy - 7)],
        fill=AMBER,
    )


def draw_cloud(draw: ImageDraw.ImageDraw, cx: float, cy: float) -> None:
    circles = [
        (cx - 24, cy - 6, 26),
        (cx - 8, cy - 14, 30),
        (cx + 12, cy - 6, 26),
        (cx + 4, cy + 6, 22),
        (cx - 16, cy + 6, 22),
    ]
    for x, y, r in circles:
        draw.ellipse(
            [S(x - r / 2), S(y - r / 2), S(x + r / 2), S(y + r / 2)],
            outline=CYAN,
            width=S(2),
            fill=(10, 24, 40),
        )
    draw.line([S(cx - 18), S(cy + 2), S(cx + 18), S(cy + 2)], fill=CYAN, width=S(2))


def node(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    title: str,
    subtitle: str,
    icon: str,
) -> None:
    box = (cx - 78, cy - 54, cx + 78, cy + 54)
    rounded_card(draw, box)
    if icon == "pc":
        draw_pc(draw, cx, cy - 20)
    elif icon == "switch":
        draw_switch(draw, cx, cy - 20)
    elif icon == "router":
        draw_router(draw, cx, cy - 20)
    else:
        draw_cloud(draw, cx, cy - 20)
    title_font = font(17, bold=True)
    sub_font = font(11)
    draw.text((S(cx), S(cy + 20)), title, font=title_font, fill=TEXT, anchor="mm")
    draw.text((S(cx), S(cy + 38)), subtitle, font=sub_font, fill=MUTED, anchor="mm")


def static_scene() -> Image.Image:
    image = gradient_background()
    draw = ImageDraw.Draw(image)

    # Subtle dot grid.
    for x in range(20, WIDTH, 40):
        for y in range(20, HEIGHT, 40):
            draw.ellipse([S(x), S(y), S(x + 2), S(y + 2)], fill=(22, 40, 62))

    # Header text.
    draw.text((S(28), S(24)), "Packet Tracer MCP", font=font(24, bold=True), fill=TEXT)
    draw.text(
        (S(29), S(58)),
        "live topology control",
        font=font(13),
        fill=MUTED,
    )

    # Status pill.
    rounded_card(
        draw,
        (WIDTH - 222, 26, WIDTH - 28, 62),
        fill=(12, 34, 30),
        outline=(31, 92, 71),
        radius=18,
    )
    draw.ellipse(
        [S(WIDTH - 204), S(40), S(WIDTH - 194), S(50)],
        fill=GREEN,
    )
    draw.text(
        (S(WIDTH - 184), S(44)),
        "connected",
        font=font(13, bold=True),
        fill=GREEN,
        anchor="lm",
    )

    # Links.
    links = [
        (225, 150, 332, 150),
        (488, 150, 582, 150),
        (738, 150, 826, 150),
    ]
    for x1, y1, x2, y2 in links:
        draw.line([S(x1), S(y1), S(x2), S(y2)], fill=(30, 58, 92), width=S(5))
        draw.line([S(x1), S(y1), S(x2), S(y2)], fill=(20, 42, 70), width=S(2))
        for fraction in (0.25, 0.5, 0.75):
            px = x1 + (x2 - x1) * fraction
            draw.ellipse(
                [S(px - 3), S(y1 - 3), S(px + 3), S(y1 + 3)],
                fill=(45, 78, 112),
            )

    # Devices.
    node(draw, 150, 150, "PC1", "192.168.1.10", "pc")
    node(draw, 410, 150, "SW1", "2960-24TT", "switch")
    node(draw, 660, 150, "R1", "2911 · OSPF", "router")
    node(draw, 880, 150, "Internet", "8.8.8.8", "cloud")

    # Footer.
    draw.text(
        (S(WIDTH / 2), S(264)),
        "topology   ·   IOS CLI   ·   ping / PDU   ·   .pkt / .pka",
        font=font(12),
        fill=(71, 85, 105),
        anchor="mm",
    )
    return image


def packet_pos(progress: float) -> tuple[float, float]:
    points = [(232, 150), (332, 150), (488, 150), (582, 150), (738, 150), (820, 150)]
    progress = max(0.0, min(1.0, progress))
    segment_lengths = [
        math.dist(points[i], points[i + 1]) for i in range(len(points) - 1)
    ]
    total = sum(segment_lengths)
    distance = progress * total
    for i, length in enumerate(segment_lengths):
        if distance <= length:
            ratio = distance / length if length else 0
            x1, y1 = points[i]
            x2, y2 = points[i + 1]
            return x1 + (x2 - x1) * ratio, y1 + (y2 - y1) * ratio
        distance -= length
    return points[-1]


def ease(value: float) -> float:
    return 0.5 - 0.5 * math.cos(math.pi * value)


def draw_packet(
    image: Image.Image,
    progress: float,
    *,
    color: tuple[int, int, int] = CYAN,
    radius: float = 6,
    alpha: int = 255,
) -> None:
    x, y = packet_pos(progress)
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for glow_radius, glow_alpha in ((18, 28), (11, 55), (radius + 2, 120)):
        draw.ellipse(
            [
                S(x - glow_radius),
                S(y - glow_radius),
                S(x + glow_radius),
                S(y + glow_radius),
            ],
            fill=(*color, min(alpha, glow_alpha)),
        )
    draw.ellipse(
        [S(x - radius), S(y - radius), S(x + radius), S(y + radius)],
        fill=(*color, alpha),
    )
    image.alpha_composite(overlay.filter(ImageFilter.GaussianBlur(S(4))))


def draw_pulses(image: Image.Image, frame: int) -> None:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for index, (x1, x2) in enumerate(((225, 332), (488, 582), (738, 826))):
        phase = (frame / FRAMES + index * 0.27) % 1.0
        x = x1 + (x2 - x1) * phase
        strength = int(70 + 60 * math.sin(phase * math.pi))
        draw.ellipse(
            [S(x - 2), S(148), S(x + 2), S(152)],
            fill=(*CYAN, strength),
        )
    image.alpha_composite(overlay.filter(ImageFilter.GaussianBlur(S(3))))


def draw_port_lights(image: Image.Image, frame: int) -> None:
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    pulse = 0.55 + 0.45 * math.sin(frame / FRAMES * math.tau)
    for x in (332, 488, 582, 738):
        draw.ellipse(
            [S(x - 4), S(146), S(x + 4), S(154)],
            fill=(*GREEN, int(80 + 100 * pulse)),
        )
    image.alpha_composite(overlay.filter(ImageFilter.GaussianBlur(S(3))))


def main() -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    base = static_scene()
    frames: list[Image.Image] = []
    for frame in range(FRAMES):
        image = base.copy()
        t = frame / FRAMES
        draw_pulses(image, frame)
        draw_port_lights(image, frame)
        draw_packet(image, ease(t), radius=6, alpha=255)
        draw_packet(image, ease((t + 0.52) % 1.0), radius=3.5, alpha=150)
        frames.append(image.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS))

    # One palette for every frame avoids color flicker between GIF frames.
    palette_source = frames[0].convert("RGB").quantize(
        colors=96, method=Image.Quantize.MEDIANCUT
    )
    palette_frames = [
        frame.convert("RGB").quantize(
            palette=palette_source, dither=Image.Dither.NONE
        )
        for frame in frames
    ]
    palette_frames[0].save(
        OUTPUT,
        save_all=True,
        append_images=palette_frames[1:],
        duration=DURATION_MS,
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
