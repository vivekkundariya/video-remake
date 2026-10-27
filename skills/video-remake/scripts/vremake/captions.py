"""Caption overlays: rounded "pill" boxes rendered to a transparent PNG."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .media import load_font


def render_overlay(captions: list[dict], style: dict, width: int, height: int, out: Path) -> Path:
    """`captions` = [{"text": "...", "y": 0.36}, ...]; y is the vertical centre as a fraction
    of the height. A caption may override style keys (e.g. {"bg": "#fff"})."""
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for caption in captions:
        s = {**style, **{k: v for k, v in caption.items() if k not in ("text", "y")}}
        size = round(s["font_scale"] * width)
        font = load_font(s.get("font"), size)
        pad_x, pad_y = round(s["pad_x"] * width), round(s["pad_y"] * width)
        radius, gap = round(s["radius"] * width), round(s["line_gap"] * width)

        lines = caption["text"].split("\n")
        boxes = [draw.textbbox((0, 0), line, font=font) for line in lines]
        line_h = size + gap
        block_w = max(b[2] - b[0] for b in boxes)
        block_h = line_h * len(lines) - gap
        top = round(caption["y"] * height - block_h / 2)
        draw.rounded_rectangle(((width - block_w) // 2 - pad_x, top - pad_y,
                                (width + block_w) // 2 + pad_x, top + block_h + pad_y),
                               radius=radius, fill=s["bg"])
        for i, (line, box) in enumerate(zip(lines, boxes)):
            x = (width - (box[2] - box[0])) // 2 - box[0]
            y = top + i * line_h + (size - (box[3] + box[1])) // 2
            draw.text((x, y), line, font=font, fill=s["fg"])
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out
