"""Small original line icons, rendered once per theme rather than per frame."""
from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageDraw


@lru_cache(maxsize=64)
def _raster(name: str, color: str) -> Image.Image:
    image = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(image)
    width = 5
    if name == "power":
        draw.arc((10, 10, 54, 56), 310, 590, fill=color, width=width)
        draw.line((32, 6, 32, 31), fill=color, width=width)
    elif name == "startup":
        draw.rounded_rectangle((9, 12, 55, 53), radius=7, outline=color, width=width)
        draw.line((11, 24, 53, 24), fill=color, width=4)
        draw.line((25, 45, 39, 36, 25, 28), fill=color, width=width, joint="curve")
    elif name == "settings":
        for y, x in ((15, 24), (32, 43), (49, 20)):
            draw.line((9, y, 55, y), fill=color, width=4)
            draw.ellipse((x - 6, y - 6, x + 6, y + 6), fill=color)
    else:
        raise ValueError(f"Unknown desktop icon: {name}")
    return image


def icon_image(name: str, color: str, size: int = 14) -> ctk.CTkImage:
    # CTkImage owns root-specific PhotoImages, so only the PIL raster is cached.
    return ctk.CTkImage(light_image=_raster(name, color), size=(size, size))
