"""Draw Shotgun's icon (a glass window and pill) into web/public/: shotgun.svg for the page
and shotgun.ico for the Windows window and taskbar. Needs Pillow (requirements-optional.txt).
Run after changing the design, then rebuild the page."""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "web" / "public"

# the design, on a 64 x 64 canvas
TILE_RADIUS = 15
TOP, BOTTOM = (0x55, 0x65, 0xB8), (0x14, 0x1A, 0x3A)    # background, top left to bottom right
PILL = (39, 18, 16, 28, 8)                              # x, y, width, height, radius
PANE = (9, 13, 36, 38, 12)
BLUR = 3.5
FROST = (0.42, 0.12)                                    # white over the pane, start to end
RIM = 1.3
SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]
SS = 1024                                               # draw large, then scale down


def svg() -> str:
    def rect(r, extra=""):
        x, y, w, h, rx = r
        return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"{extra}/>'

    top, bottom = ("#%02x%02x%02x" % c for c in (TOP, BOTTOM))
    tile = rect((0, 0, 64, 64, TILE_RADIUS))
    bg = '<rect width="64" height="64" fill="url(#bg)"/>'
    stops = lambda *s: "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in s)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">{stops((0, top, 1), (1, bottom, 1))}</linearGradient>
<linearGradient id="frost" gradientUnits="userSpaceOnUse" x1="10" y1="12" x2="48" y2="56">{stops((0, "#fff", FROST[0]), (1, "#fff", FROST[1]))}</linearGradient>
<linearGradient id="rim" gradientUnits="userSpaceOnUse" x1="10" y1="12" x2="50" y2="56">{stops((0, "#fff", .95), (.5, "#fff", .25), (1, "#fff", .7))}</linearGradient>
<filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="{BLUR}"/></filter>
<clipPath id="tile">{tile}</clipPath>
<mask id="pane" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64">{rect(PANE, ' fill="#fff"')}</mask>
</defs>
<g clip-path="url(#tile)">
{bg}
{rect(PILL, ' fill="#fff"')}
<g mask="url(#pane)">{bg}{rect(PILL, ' fill="#fff" filter="url(#blur)"')}<rect width="64" height="64" fill="url(#frost)"/></g>
{rect(PANE, f' fill="none" stroke="url(#rim)" stroke-width="{RIM}"')}
</g>
</svg>
"""


def draw() -> Image.Image:
    k = SS / 64

    def mask(rect, grow=0.0):
        x, y, w, h, r = rect
        m = Image.new("L", (SS, SS), 0)
        ImageDraw.Draw(m).rounded_rectangle(
            [(x - grow) * k, (y - grow) * k, (x + w + grow) * k - 1, (y + h + grow) * k - 1],
            radius=(r + grow) * k, fill=255)
        return m

    def ramp(start, end, stops):
        """A gradient along start->end; stops are (offset, value 0..255)."""
        n = 128
        (x0, y0), (x1, y1) = start, end
        dx, dy = x1 - x0, y1 - y0
        small = Image.new("L", (n, n))
        px = small.load()
        for j in range(n):
            for i in range(n):
                t = (((i + .5) * 64 / n - x0) * dx + ((j + .5) * 64 / n - y0) * dy) / (dx * dx + dy * dy)
                t = min(1.0, max(0.0, t))
                for (a, va), (b, vb) in zip(stops, stops[1:]):
                    if t <= b:
                        px[i, j] = round(va + (vb - va) * (t - a) / (b - a))
                        break
        return small.resize((SS, SS), Image.BILINEAR)

    white = Image.new("RGB", (SS, SS), "white")
    bg = Image.composite(Image.new("RGB", (SS, SS), BOTTOM), Image.new("RGB", (SS, SS), TOP),
                         ramp((0, 0), (64, 64), [(0, 0), (1, 255)]))
    img = Image.composite(white, bg, mask(PILL))
    frosted = Image.composite(white, bg, mask(PILL).filter(ImageFilter.GaussianBlur(BLUR * k)))
    frosted = Image.composite(white, frosted, ramp((10, 12), (48, 56), [(0, FROST[0] * 255), (1, FROST[1] * 255)]))
    img = Image.composite(frosted, img, mask(PANE))
    ring = ImageChops.subtract(mask(PANE, RIM / 2), mask(PANE, -RIM / 2))
    ring = ImageChops.multiply(ring, ramp((10, 12), (50, 56), [(0, 242), (.5, 64), (1, 178)]))
    img = Image.composite(white, img, ring)
    img.putalpha(mask((0, 0, 64, 64, TILE_RADIUS)))
    return img


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "shotgun.svg").write_text(svg(), "utf-8", newline="\n")
    big = draw()
    images = [big.resize((s, s), Image.LANCZOS) for s in SIZES]
    images[-1].save(OUT / "shotgun.ico", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    print(f"wrote {OUT / 'shotgun.svg'} and {OUT / 'shotgun.ico'}")


if __name__ == "__main__":
    main()
