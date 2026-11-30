"""Draw the homepage pixel animation. Run with Python and Pillow from any directory."""
from math import pi, sin
from pathlib import Path
from random import Random

from PIL import Image, ImageDraw


ASSETS = Path(__file__).resolve().parents[2] / "frontend/src/assets"
WIDTH, HEIGHT = 240, 160
GRID = 8  # Eight frames per second, eight seconds per loop.
INK = "#15172c"
TIMBER = "#693e4e"
COPPER = "#c06c50"
GOLD = "#fbaa61"
CREAM = "#ffe4a0"


def background():
    image = Image.new("RGB", (WIDTH, HEIGHT), "#242244")
    draw = ImageDraw.Draw(image)
    # A limited dusk palette, broken up with little horizontal cloud streaks.
    for top, color in [(19, "#383053"), (37, "#594261"), (54, "#835568"),
                       (65, "#af6e72"), (76, "#de8c77"), (86, "#f6b380")]:
        draw.rectangle((0, top, WIDTH, HEIGHT), fill=color)
    rng = Random(7)
    for _ in range(41):
        x, y = rng.randrange(WIDTH), rng.randrange(2, 57)
        draw.line((x, y, x + rng.choice([0, 0, 1]), y), fill=rng.choice(["#938597", "#cdb7aa"]))
    draw.ellipse((47, 21, 82, 56), fill="#ffbf83")
    draw.ellipse((49, 22, 81, 50), fill="#ffdb9b")
    for x, y, length in [(34, 45, 31), (53, 49, 37), (46, 54, 23), (84, 42, 16)]:
        draw.line((x, y, x + length, y), fill="#976879")
    for x, y, w in [(0, 36, 28), (88, 19, 31), (149, 36, 48), (13, 62, 44), (104, 53, 28)]:
        draw.polygon([(x,y+4),(x+5,y+4),(x+5,y+2),(x+12,y+2),(x+12,y),
                      (x+w-10,y),(x+w-10,y+2),(x+w-4,y+2),(x+w-4,y+4),(x+w,y+4)],
                     fill="#8c7187" if y < 50 else "#ce8b89")
        draw.line((x+7,y+6,x+w-3,y+6), fill="#695771")
    # Foggy islands and the little light station sit behind the working pier.
    draw.polygon([(0,79),(11,75),(23,76),(37,70),(52,71),(70,63),(85,61),
                  (94,65),(103,65),(117,73),(143,76),(154,69),(172,68),
                  (180,63),(200,70),(224,73),(240,70),(240,99),(0,99)], fill="#71637a")
    draw.polygon([(0,76),(14,77),(27,71),(39,68),(50,70),(64,76),(75,77),
                  (86,83),(123,88),(155,83),(178,75),(192,78),(207,73),
                  (230,76),(240,74),(240,100),(0,100)], fill="#4b526c")
    draw.polygon([(26,70),(28,55),(31,55),(33,70)], fill="#dfc1a4")
    draw.rectangle((27,52,32,56), fill="#4a425b")
    draw.rectangle((28,53,31,55), fill=CREAM)
    draw.polygon([(26,52),(30,49),(33,52)], fill="#57475d")
    draw.rectangle((33,66,41,70), fill="#a3898d")
    draw.polygon([(31,66),(37,62),(43,66)], fill="#534861")
    draw.rectangle((0,88,239,159), fill="#527588")
    for y, color in [(96,"#3c657d"), (109,"#305970"), (122,"#245064"), (138,"#183f55")]:
        draw.rectangle((0,y,239,159), fill=color)
    for _ in range(112):
        x, y = rng.randrange(WIDTH), rng.randrange(89, HEIGHT)
        tint = rng.choice(["#678491", "#719596"]) if y < 110 else rng.choice(["#326476", "#447888"])
        draw.line((x,y,x+rng.randrange(2,11),y), fill=tint)
    return image


def pier(draw, left, right, y):
    """Riveted copper trusses, tidal pilings and a sunlit plank edge."""
    for x in range(left+9, right-3, 39):
        draw.polygon([(x,y+8),(x+8,y+8),(x+6,159),(x,159)], fill="#323246")
        draw.line((x+1,y+11,x+1,152), fill="#72545a", width=2)
        draw.line((x+5,y+9,x+26,y+31), fill="#414057", width=3)
        draw.line((x+5,y+10,x+26,y+32), fill="#72505c")
        draw.rectangle((x-1,y+17,x+8,y+19), fill="#323449")
    draw.rectangle((left,y,right,y+12), fill=INK)
    for x in range(left+2,right-10,14):
        draw.rectangle((x,y+4,x+12,y+10), fill="#59414e")
        draw.line((x,y+4,x+6,y+10,x+12,y+4), fill=COPPER, width=2)
        draw.point((x,y+4), fill=CREAM)
    draw.rectangle((left,y,right,y+2), fill=GOLD)
    for x in range(left+5,right,12):
        draw.line((x,y,x+1,y+2), fill=TIMBER)
    draw.line((left,y+3,right,y+3), fill=COPPER)
    draw.line((left,y+11,right,y+11), fill="#ad5d50")


def ladder(draw, x, top, bottom):
    for side in (x, x+9):
        draw.rectangle((side,top,side+2,bottom), fill=INK)
        draw.line((side,top,side,bottom), fill="#e2ad72")
    for y in range(top+2,bottom,5):
        draw.rectangle((x+2,y,x+8,y+1), fill="#bd8667")


def wharf(draw):
    # A derrick at the right frames the stage. The rope hangs over open water.
    draw.line((230,81,229,26,195,11,185,11), fill=INK, width=5)
    draw.line((229,73,218,23,194,14), fill=TIMBER, width=3)
    draw.line((227,66,228,25,194,10,185,10), fill=COPPER, width=2)
    draw.line((228,24,188,10), fill=GOLD)
    draw.ellipse((182,8,189,15), fill=INK)
    draw.rectangle((184,10,187,12), fill=COPPER)
    draw.line((185,15,185,29), fill="#bea784")
    draw.line((185,29,185,31,182,32,181,30), fill=GOLD)
    pier(draw, 128, 247, 78)
    pier(draw, -8, 143, 109)
    ladder(draw, 132, 77, 109)
    ladder(draw, 26, 108, 147)
    # Crab pot, salt-stained timber and a coiled line on the lower pier.
    draw.rectangle((2,97,18,108), fill=INK)
    draw.rectangle((3,98,17,106), fill=TIMBER)
    for x in (4,9,14):
        draw.line((x,98,x,106), fill=COPPER)
    draw.line((3,101,17,101), fill="#e1a478")
    draw.line((4,105,16,105), fill="#967261")
    for x, y in [(111,107),(116,105),(119,107)]:
        draw.arc((x-4,y-3,x+4,y+2), 180, 360, fill="#cf9761")
    # Two weathered lobster floats hang from the high wharf.
    for x, length, stripe in [(202,18,"#df8c70"),(207,14,"#6dbaaf")]:
        draw.line((x,90,x,90+length), fill="#ac8f84")
        draw.rectangle((x-1,90+length,x+1,94+length), fill=stripe)
        draw.line((x-1,92+length,x+1,92+length), fill="#e7c9a3")


def tidepool(draw, index):
    draw.polygon([(146,160),(146,155),(155,155),(159,151),(169,151),(175,144),
                  (185,144),(190,140),(201,140),(207,134),(220,134),(226,129),
                  (239,129),(239,159)], fill="#152e40")
    for x,y,w in [(153,155,8),(169,150,10),(177,144,9),(190,140,10),(208,134,12),(229,129,10),
                  (197,151,6),(221,146,8)]:
        draw.line((x,y,x+w,y), fill="#53787b")
        draw.line((x+2,y+2,x+w-1,y+2), fill="#314f5d")
    for x in (182,185,211,232,235):
        y = 142 if x < 200 else (132 if x < 225 else 127)
        draw.line((x,y+2,x-2,y-3), fill="#538477")
        draw.line((x,y+2,x+1,y-1), fill="#86a080")
    # A hermit crab ambles along the tide line.
    x = 197 + round(7*sin(2*pi*index/64))
    y = 147
    step = (index//3)%2
    draw.line((x-3,y+3,x+3,y+3), fill=INK)
    draw.ellipse((x-4,y-4,x+2,y+2), fill="#c5735b")
    draw.line((x-3,y-1,x-2,y-3,x,y-3), fill="#f3b37b")
    draw.point((x-1,y-1), fill="#784f59")
    draw.line((x+2,y+1,x+4,y+1,x+5,y-step), fill="#f68b64")
    draw.point((x+2,y+2+step), fill="#ec8e63")


# Original side-view sprites. The blue wing feathers, pale cheek and striped
# triangular bill keep the two birds legible against the distant islands.
PUFFIN = (
    "       xxxx        ",
    "     xxnnnnxx      ",
    "    xnnnnhnnnx     ",
    "   xnnnnhhwwwxx    ",
    "   xnnnhwwwwwwxrr  ",
    "   xnnnwwxwwwwxgor ",
    "   xnnnwwwwwwwxgorr",
    "   xnnnhwwwwwxrorr ",
    "    xnnnhwwwxxrr   ",
    "   xnnnnnwwwwx     ",
    "  xnhhnnnwwwwwx    ",
    "  xnhhhnnwwwwwx    ",
    " xnnnnhhnwwwwwx    ",
    " xnnnnnnhwwwwsx    ",
    "xnnnnnnhwwwssx     ",
    "xxxxnnnwwwssx      ",
    "    xxxxxxxx       ",
)
COLORS = {"x":INK, "n":"#28324c", "h":"#4a5d75", "w":"#fff1cd",
          "s":"#ddc8af", "r":"#ed6543", "o":"#ffae59", "g":"#607383"}


def bird_sprite(fisher, step, wing):
    sprite = Image.new("RGBA",(21,22))
    draw = ImageDraw.Draw(sprite)
    for y,row in enumerate(PUFFIN):
        for x,pixel in enumerate(row):
            if pixel != " ":
                draw.point((x+1,y+2), fill=COLORS[pixel])
    if wing:
        draw.polygon([(8,14),(6,11),(2,9),(0,9),(2,13),(6,16)], fill=INK)
        draw.line((1,10,6,13), fill="#62748a", width=2)
    for x, lift in [(7, step), (12, 1-step)]:
        draw.line((x,18,x,20-lift,x+2,20-lift), fill="#ff9a50")
    if fisher:
        draw.rectangle((6,3,13,4), fill="#c54743")
        draw.rectangle((8,1,12,2), fill="#e75c47")
        draw.line((6,4,14,4), fill="#853e4a")
    else:
        draw.line((6,11,13,11), fill="#53cab6")
        draw.line((5,12,3,13), fill="#38998f", width=2)
    scaled = sprite.resize((32,33), Image.Resampling.NEAREST)
    return scaled if fisher else scaled.transpose(Image.Transpose.FLIP_LEFT_RIGHT)


def silver_fish(draw, x, y, right):
    direction = 1 if right else -1
    def points(shape):
        return [(x+direction*dx,y+dy) for dx,dy in shape]
    draw.polygon(points([(-6,-2),(-3,0),(0,-2),(4,-2),(6,0),(4,2),(0,2),(-3,1),(-6,3)]), fill=INK)
    draw.polygon(points([(-5,-1),(-2,0),(1,-1),(4,-1),(5,0),(3,1),(-2,1),(-5,2)]), fill="#71d8d2")
    draw.line(points([(0,0),(3,0)]), fill="#eaffe1")
    draw.point((x+3*direction,y-1), fill=INK)


def hop(t):
    return max(0, 4*t*(1-t)) if 0 < t < 1 else 0


def build():
    back = background()
    sprites = {(f,s,w):bird_sprite(f,s,w) for f in (True,False)
               for s in (0,1) for w in (True,False)}
    sheet = Image.new("RGB",(WIDTH*GRID,HEIGHT*GRID))
    for index in range(GRID*GRID):
        t = index/(GRID*GRID)
        image = back.copy()
        draw = ImageDraw.Draw(image)
        for n in range(11):
            x = (n*47 + index//2) % (WIDTH+14) - 7
            y = 89 + (n*13)%57
            draw.line((x,y,x+4,y,x+5,y-1,x+9,y-1), fill="#79adb2")
        wharf(draw)
        # Wind lifts the small swallowtail flag on the harbour crane.
        draw.line((229,12,229,27), fill="#b28b87")
        flutter = round(sin(2*pi*t*4))
        draw.polygon([(228,12),(219,12+flutter),(216,13+flutter),
                      (219,15+flutter),(215,17+flutter),(228,16)], fill="#ed7355")
        # Both birds take a few steps toward the gap and catch the fish in a hop.
        stroll = (1-sin(2*pi*(t+.25)))/2
        left_x, right_x = round(53 + 15*stroll), round(149 - 8*stroll)
        left_jump = round(10*hop((t-.72)/.19) + 4*hop((t-.17)/.17))
        right_jump = round(10*hop((t-.38)/.19) + 4*hop((t-.62)/.16))
        for fisher, x, floor, rise in [(True,left_x,109,left_jump),(False,right_x,78,right_jump)]:
            draw.line((x+7,floor-1,x+22,floor-1), fill="#624650")
            sprite = sprites[fisher,(index//3)%2,rise>1]
            image.paste(sprite,(x,floor-31-rise),sprite)
        left_bill = (left_x+32,109-19-left_jump)
        right_bill = (right_x,78-19-right_jump)
        if .23 <= t < .46 or .68 <= t < .82:
            outward = t < .46
            progress = (t-.23)/.23 if outward else (t-.68)/.14
            start, end = (left_bill,right_bill) if outward else (right_bill,left_bill)
            x = round(start[0] + (end[0]-start[0])*progress)
            y = round(start[1] + (end[1]-start[1])*progress - 29*hop(progress))
            silver_fish(draw,x,y,outward)
        else:
            left_holds = t < .23 or t >= .82
            x,y = left_bill if left_holds else right_bill
            silver_fish(draw,x,y+2,left_holds)
        tidepool(draw,index)
        sheet.paste(image,((index%GRID)*WIDTH,(index//GRID)*HEIGHT))
        if index == 22:
            image.save(ASSETS/"puffin-pier-still.webp", lossless=True, method=6)
    sheet.save(ASSETS/"puffin-pier-frames.webp", lossless=True, method=6)


if __name__ == "__main__":
    build()
