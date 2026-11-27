"""Draws penguin.ico (the app/taskbar icon) with plain shapes. Run once after changing the drawing."""
from PIL import Image, ImageDraw

S = 1024  # draw big, scale down smooth


def penguin():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((40, 40, S - 40, S - 40), fill="#2b78e4")  # round blue badge
    d.ellipse((290, 330, 734, 920), fill="#1f2328")  # body
    d.ellipse((330, 150, 694, 500), fill="#1f2328")  # head
    d.ellipse((360, 440, 664, 890), fill="#ffffff")  # belly
    d.ellipse((380, 250, 520, 420), fill="#ffffff")  # face
    d.ellipse((504, 250, 644, 420), fill="#ffffff")
    d.ellipse((428, 300, 478, 356), fill="#1f2328")  # eyes
    d.ellipse((546, 300, 596, 356), fill="#1f2328")
    d.polygon([(470, 380), (554, 380), (512, 440)], fill="#f5a623")  # beak
    d.ellipse((360, 870, 490, 930), fill="#f5a623")  # feet
    d.ellipse((534, 870, 664, 930), fill="#f5a623")
    d.rounded_rectangle((640, 520, 700, 820), 30, fill="#8b5a2b")  # broom handle: the janitor part
    d.polygon([(600, 800), (740, 800), (780, 930), (560, 930)], fill="#f2c94c")  # broom head
    return img


if __name__ == "__main__":
    penguin().resize((256, 256), Image.LANCZOS).save(
        "penguin.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    penguin().resize((256, 256), Image.LANCZOS).save("docs/icon.png")
