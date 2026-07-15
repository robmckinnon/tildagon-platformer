import app
import math
import random

from app_components import clear_background
from events.input import Buttons, BUTTON_TYPES

# ----- world / render constants -----
TILE = 24
SCREEN = 240
COLS_VISIBLE = SCREEN // TILE          # 10
GROUND_ROW = 8                         # rows 8,9 are solid ground
HEAD_ROW = 6                           # overhang wall fills rows 0..HEAD_ROW, row 7 is the crouch gap
PLATFORM_ROW = 5
HIGH_SCORE_FILE = "aiden_highscore.txt"

# ----- player constants -----
P_W = 18
H_STAND = 46
H_CROUCH = 22
SPEED = 190.0       # px/s horizontal
JUMP_V = 620.0      # px/s initial jump (=> ~4 tiles up)
GRAVITY = 2000.0    # px/s^2  (=> ~5 tiles across at SPEED)
STOMP_V = 420.0     # bounce after a stomp
IFRAME = 1.0        # seconds invulnerable after a hit
KNOCKBACK = 160.0   # px/s pushback on hit
MAX_HP = 10

# ----- enemy constants -----
E_W = 20
E_H = 24
E_SPEED = 60.0
E_RANGE = 3         # tiles either side of spawn

# ----- generation tuning -----
SAFE_COLS = 8       # flat, hazard-free start

# ----- platform towers (optional vertical detours) -----
STAIR_GAP_COLS = 3  # columns between each rung (jumpable with the run speed)
STAIR_ROW_STEP = 3  # rows risen per rung (within one jump's apex height)
COIN_CHANCE = 0.6   # odds a given rung carries a collectible coin

# ----- one-time tutorial (shown once per app launch, before first PLAY) -----
TUTORIAL_TIPS = [
    ("SPIKES", "Jump over spikes!"),
    ("ENEMIES", "Stomp enemies from above!"),
    ("OVERHANGS", "Crouch under low walls!"),
]


class AidenPlatformer(app.App):
    def __init__(self):
        super().__init__()
        self.button_states = Buttons(self)
        self.state = "TITLE"
        self.prev_jump = False
        self.high_score = self._load_high()
        self.tutorial_pending = True
        self.tutorial_index = 0
        self._reset()

    # ---------------------------------------------------------------- state
    def _reset(self):
        self.columns = {}
        self.enemies = []
        self.gen_col = 0
        self.gap_remaining = 0
        self.since_gap = 99
        self.since_feat = 99
        self.px = 2 * TILE
        self.py = GROUND_ROW * TILE - H_STAND
        self.vy = 0.0
        self.vx = 0.0
        self.facing = 1
        self.crouch = False
        self.on_ground = True
        self.hp = MAX_HP
        self.iframe = 0.0
        self.score = 0
        self.coins = 0
        self.camera_x = 0.0
        self.camera_y = 0.0
        self.stair_schedule = {}
        self._gen_to(COLS_VISIBLE + 14)

    def _exit(self):
        self.button_states.clear()
        self.minimise()

    # ------------------------------------------------------------ high score
    def _load_high(self):
        try:
            with open(HIGH_SCORE_FILE) as f:
                return int(f.read().strip())
        except Exception:
            return 0

    def _save_high(self):
        try:
            with open(HIGH_SCORE_FILE, "w") as f:
                f.write(str(self.high_score))
        except Exception:
            pass

    # ------------------------------------------------------------ generation
    def _gen_to(self, target):
        while self.gen_col <= target:
            self._gen_column()

    def _gen_column(self):
        i = self.gen_col
        col = {"ground": True, "platforms": [], "coin_rows": set(), "spike": False, "overhang": False}
        if i in self.stair_schedule:
            row, coin = self.stair_schedule.pop(i)
            col["platforms"].append(row)
            if coin:
                col["coin_rows"].add(row)
        if self.gap_remaining > 0:
            col["ground"] = False
            self.gap_remaining -= 1
        elif i >= SAFE_COLS:
            dist = i
            if self.since_gap >= 4 and random.random() < min(0.22, 0.04 + dist * 0.0002):
                gapmax = min(4, 2 + dist // 90)
                self.gap_remaining = random.randrange(1, gapmax + 1)
                self.since_gap = 0
            else:
                self.since_gap += 1
                if self.since_feat >= 3 and random.random() < min(0.5, 0.15 + dist * 0.0003):
                    feat = random.randrange(4)
                    if feat == 0:
                        col["spike"] = True
                    elif feat == 1:
                        self._spawn_enemy(i)
                    elif feat == 2:
                        col["overhang"] = True
                    else:
                        self._schedule_staircase(i, col)
                    self.since_feat = 0
                else:
                    self.since_feat += 1
        self.columns[i] = col
        self.gen_col += 1

    def _schedule_staircase(self, start_col, col):
        # 2-4 platforms climbing up and away in a jumpable staircase (not a
        # straight shaft): rung 0 lands in the triggering column itself,
        # later rungs are scheduled for future columns as they're generated.
        count = random.randint(2, 4)
        row = PLATFORM_ROW
        for k in range(count):
            coin = random.random() < COIN_CHANCE
            if k == 0:
                col["platforms"].append(row)
                if coin:
                    col["coin_rows"].add(row)
            else:
                self.stair_schedule[start_col + k * STAIR_GAP_COLS] = (row, coin)
            row -= STAIR_ROW_STEP

    def _spawn_enemy(self, col):
        self.enemies.append({
            "px": col * TILE + 2,
            "py": GROUND_ROW * TILE - E_H,
            "dir": 1,
            "spawn": col,
            "alive": True,
        })

    # ------------------------------------------------------------- collision
    def solid(self, c, r):
        if r > 9:
            return False
        col = self.columns.get(c)
        if col is None:
            return False
        if r >= GROUND_ROW and col["ground"]:
            return True
        if r in col["platforms"]:
            return True
        if col["overhang"] and r <= HEAD_ROW:
            return True
        return False

    def _height(self):
        return H_CROUCH if self.crouch else H_STAND

    def _box_clear(self, px, py, h):
        c0 = int(px // TILE)
        c1 = int((px + P_W - 1) // TILE)
        r0 = int(py // TILE)
        r1 = int((py + h - 1) // TILE)
        for c in range(c0, c1 + 1):
            for r in range(r0, r1 + 1):
                if self.solid(c, r):
                    return False
        return True

    def _move_x(self, dx):
        self.px += dx
        h = self._height()
        r0 = int(self.py // TILE)
        r1 = int((self.py + h - 1) // TILE)
        if dx > 0:
            c = int((self.px + P_W - 1) // TILE)
            for r in range(r0, r1 + 1):
                if self.solid(c, r):
                    self.px = c * TILE - P_W
                    break
        elif dx < 0:
            c = int(self.px // TILE)
            for r in range(r0, r1 + 1):
                if self.solid(c, r):
                    self.px = (c + 1) * TILE
                    break

    def _move_y(self, dy):
        self.py += dy
        h = self._height()
        c0 = int(self.px // TILE)
        c1 = int((self.px + P_W - 1) // TILE)
        if dy > 0:
            r = int((self.py + h - 1) // TILE)
            for c in range(c0, c1 + 1):
                if self.solid(c, r):
                    self.py = r * TILE - h
                    self.vy = 0.0
                    self.on_ground = True
                    return
        elif dy < 0:
            r = int(self.py // TILE)
            for c in range(c0, c1 + 1):
                if self.solid(c, r):
                    self.py = (r + 1) * TILE
                    self.vy = 0.0
                    return

    # --------------------------------------------------------------- update
    def update(self, delta):
        b = self.button_states
        cancel = b.get(BUTTON_TYPES["CANCEL"])
        confirm = b.get(BUTTON_TYPES["CONFIRM"])

        if self.state == "TITLE":
            if cancel:
                self._exit()
            elif confirm:
                b.clear()
                if self.tutorial_pending:
                    self.tutorial_pending = False
                    self.tutorial_index = 0
                    self.state = "TUTORIAL"
                else:
                    self._reset()
                    self.state = "PLAY"
            return

        if self.state == "TUTORIAL":
            if cancel:
                b.clear()
                self._reset()
                self.state = "PLAY"
            elif confirm:
                b.clear()
                self.tutorial_index += 1
                if self.tutorial_index >= len(TUTORIAL_TIPS):
                    self._reset()
                    self.state = "PLAY"
            return

        if self.state == "OVER":
            if cancel:
                b.clear()
                self.state = "TITLE"
            elif confirm:
                b.clear()
                self._reset()
                self.state = "PLAY"
            return

        # ---- PLAY ----
        if cancel:
            self._exit()
            return

        dt = delta / 1000.0
        if dt > 0.05:
            dt = 0.05

        left = b.get(BUTTON_TYPES["LEFT"])
        right_move = confirm                       # CONFIRM = move right
        jump = b.get(BUTTON_TYPES["RIGHT"])        # RIGHT = jump
        crouch_held = b.get(BUTTON_TYPES["DOWN"])

        # crouch / stand (feet stay put: bottom fixed)
        if crouch_held and not self.crouch:
            self.py += (H_STAND - H_CROUCH)
            self.crouch = True
        elif not crouch_held and self.crouch:
            newpy = self.py - (H_STAND - H_CROUCH)
            if self._box_clear(self.px, newpy, H_STAND):
                self.py = newpy
                self.crouch = False

        # jump (edge-triggered, no clear() so movement holds survive)
        if jump and not self.prev_jump and self.on_ground and not self.crouch:
            self.vy = -JUMP_V
            self.on_ground = False
        self.prev_jump = jump

        # horizontal
        vx = 0.0
        if left and not right_move:
            vx = -SPEED
        elif right_move and not left:
            vx = SPEED
        self.vx = vx
        if vx > 0:
            self.facing = 1
        elif vx < 0:
            self.facing = -1
        if vx:
            self._move_x(vx * dt)

        # gravity + vertical
        self.vy += GRAVITY * dt
        self.on_ground = False
        self._move_y(self.vy * dt)

        # keep world generated ahead, cull behind (bound memory)
        cam_col = int(self.camera_x // TILE)
        self._gen_to(cam_col + COLS_VISIBLE + 6)
        if cam_col % 16 == 0:
            for c in [k for k in self.columns if k < cam_col - 4]:
                del self.columns[c]

        # camera + score
        self.camera_x = self.px - 72
        if self.camera_x < 0:
            self.camera_x = 0
        # vertical camera only engages once the player climbs above the
        # original screen (row 0) - normal ground-level jumps never trigger it.
        # The margin keeps the player a bit below the top edge while climbing
        # so there's headroom to see what's above them.
        self.camera_y = min(0.0, self.py - 36)
        prog = int(self.px // TILE) - 2
        if prog > self.score:
            self.score = prog

        # enemies
        self._update_enemies(dt)

        # i-frames
        if self.iframe > 0:
            self.iframe -= dt

        # spikes (hazard, HP)
        self._check_spikes()

        # coins (collectibles on platform rungs)
        self._check_coins()

        # death: fell in a gap or HP gone
        if self.py > SCREEN or self.hp <= 0:
            self._game_over()

    def _update_enemies(self, dt):
        cam_col = int(self.camera_x // TILE)
        alive = []
        ph = self._height()
        for e in self.enemies:
            if not e["alive"]:
                continue
            ecol = int(e["px"] // TILE)
            if ecol < cam_col - 2:
                continue  # cull behind
            # patrol: flip at gap edge or range limit
            nx = e["px"] + e["dir"] * E_SPEED * dt
            ahead = int((nx + (E_W if e["dir"] > 0 else 0)) // TILE)
            below = self.columns.get(ahead)
            off_edge = (below is None) or (not below["ground"])
            if off_edge or abs(ahead - e["spawn"]) > E_RANGE:
                e["dir"] = -e["dir"]
            else:
                e["px"] = nx
            # collide with player
            if (self.px < e["px"] + E_W and self.px + P_W > e["px"] and
                    self.py < e["py"] + E_H and self.py + ph > e["py"]):
                if self.vy > 0 and (self.py + ph) - e["py"] < E_H:
                    e["alive"] = False
                    self.vy = -STOMP_V
                    continue
                else:
                    self._hit(e["px"])
            alive.append(e)
        self.enemies = alive

    def _check_spikes(self):
        if self.iframe > 0:
            return
        ph = self._height()
        c0 = int(self.px // TILE)
        c1 = int((self.px + P_W - 1) // TILE)
        foot = self.py + ph
        for c in range(c0, c1 + 1):
            col = self.columns.get(c)
            if col and col["spike"] and foot > GROUND_ROW * TILE - 12:
                self._hit(c * TILE)
                return

    def _check_coins(self):
        # a coin sits visually just above its platform's row, i.e. in the
        # tile a standing player occupies - compare against pixel y-range
        # rather than row indices, since a standing player's own bounding
        # box never includes the solid platform row itself.
        ph = self._height()
        c0 = int(self.px // TILE)
        c1 = int((self.px + P_W - 1) // TILE)
        for c in range(c0, c1 + 1):
            col = self.columns.get(c)
            if not col or not col["coin_rows"]:
                continue
            for r in list(col["coin_rows"]):
                coin_top = r * TILE - TILE
                coin_bottom = r * TILE
                if self.py < coin_bottom and self.py + ph > coin_top:
                    col["coin_rows"].discard(r)
                    self.coins += 1

    def _hit(self, src_x):
        if self.iframe > 0:
            return
        self.hp -= 1
        self.iframe = IFRAME
        self.px += KNOCKBACK * (0.04 if src_x > self.px else -0.04)

    def _game_over(self):
        if self.score > self.high_score:
            self.high_score = self.score
            self._save_high()
        self.state = "OVER"

    # ----------------------------------------------------------------- draw
    def draw(self, ctx):
        clear_background(ctx)
        if self.state == "TITLE":
            self._draw_center(ctx, [
                ("TILDAGON", 1, 0.8, 0.1, 18),
                ("PLATFORMER", 0.3, 0.6, 1, 18),
                ("CONFIRM=fwd LEFT=back", 1, 1, 1, 10),
                ("RIGHT=jump DOWN=crouch", 1, 1, 1, 10),
                ("CONFIRM = start", 1, 1, 1, 11),
                ("Hi: {}".format(self.high_score), 0.7, 0.7, 0.7, 11),
            ])
            return
        if self.state == "TUTORIAL":
            title, tip = TUTORIAL_TIPS[self.tutorial_index]
            self._draw_center(ctx, [
                (title, 1, 0.8, 0.1, 18),
                (tip, 1, 1, 1, 12),
                ("CONFIRM=next CANCEL=skip", 0.7, 0.7, 0.7, 10),
            ])
            return
        self._draw_world(ctx)
        if self.state == "OVER":
            self._draw_center(ctx, [
                ("GAME OVER", 1, 0.2, 0.2, 18),
                ("Score: {}".format(self.score), 1, 1, 1, 13),
                ("Best: {}".format(self.high_score), 1, 0.85, 0.1, 13),
                ("CONFIRM retry / CANCEL quit", 0.8, 0.8, 0.8, 10),
            ])

    def _draw_center(self, ctx, lines):
        ctx.save()
        y = -28 * (len(lines) - 1) / 2
        for text, r, g, bl, size in lines:
            ctx.font_size = size
            w = ctx.text_width(text)
            ctx.rgb(r, g, bl).move_to(-w / 2, y).text(text)
            y += 28
        ctx.restore()

    def _draw_player(self, ctx, sx, sy, w, h):
        # little yellow robot: rounded body, dark visor with a facing-biased
        # eye glow, red antenna (retracted while crouching), and a 2-frame
        # leg cycle driven by world position rather than a clock so it stays
        # in lockstep with actual movement.
        crouch = self.crouch
        airborne = not self.on_ground
        moving = abs(self.vx) > 1

        antenna_h = 0 if crouch else 5
        leg_h = 3 if crouch else 7
        body_top = sy + antenna_h
        body_h = h - antenna_h - leg_h
        body_bottom = body_top + body_h
        leg_w = 6

        if airborne:
            if self.vy < 0:
                lx1, lx2 = sx + w / 2 - leg_w - 1, sx + w / 2 + 1     # tucked, rising
            else:
                lx1, lx2 = sx + 1, sx + w - leg_w - 1                 # braced, falling
        elif moving:
            if int(self.px // 8) % 2 == 0:
                lx1, lx2 = sx + 1, sx + w - leg_w - 1                 # wide stride
            else:
                lx1, lx2 = sx + w / 2 - leg_w - 1, sx + w / 2 + 1     # crossed stride
        else:
            lx1, lx2 = sx + w / 2 - leg_w - 2, sx + w / 2 + 2         # idle stance

        ctx.rgb(0.55, 0.35, 0.06)
        ctx.rectangle(lx1, body_bottom, leg_w, leg_h).fill()
        ctx.rectangle(lx2, body_bottom, leg_w, leg_h).fill()

        ctx.rgb(0.96, 0.78, 0.22)
        ctx.round_rectangle(sx, body_top, w, body_h, 5).fill()

        vw, vh = w - 4, body_h * 0.5
        vx0 = sx + 2
        vy0 = body_top + body_h * 0.22
        ctx.rgb(0.12, 0.14, 0.22)
        ctx.round_rectangle(vx0, vy0, vw, vh, 3).fill()

        eye_w = 4
        eye_frac = 0.65 if self.facing > 0 else 0.15
        eye_x = vx0 + (vw - eye_w) * eye_frac
        ctx.rgb(0.55, 0.85, 0.95)
        ctx.rectangle(eye_x, vy0 + vh * 0.3, eye_w, vh * 0.4).fill()

        if antenna_h:
            ctx.rgb(0.8, 0.15, 0.15)
            ctx.rectangle(sx + w / 2 - 1, sy, 2, antenna_h).fill()
            ctx.begin_path()
            ctx.arc(sx + w / 2, sy, 2.2, 0, 2 * math.pi, True).fill()

    def _draw_world(self, ctx):
        ctx.save()
        ctx.translate(-SCREEN / 2, -SCREEN / 2)  # origin -> top-left

        cam = self.camera_x
        cam_y = self.camera_y
        c0 = int(cam // TILE) - 1
        c1 = c0 + COLS_VISIBLE + 2
        for c in range(c0, c1 + 1):
            col = self.columns.get(c)
            if col is None:
                continue
            sx = c * TILE - cam
            if col["ground"]:
                ctx.rgb(0.45, 0.27, 0.07).rectangle(sx, GROUND_ROW * TILE - cam_y, TILE, TILE * 2).fill()
                ctx.rgb(0.2, 0.7, 0.2).rectangle(sx, GROUND_ROW * TILE - cam_y, TILE, 5).fill()
            for pr in col["platforms"]:
                ctx.rgb(0.6, 0.6, 0.65).rectangle(sx, pr * TILE - cam_y, TILE, TILE).fill()
            for r in col["coin_rows"]:
                ctx.rgb(1, 0.8, 0.1).begin_path()
                ctx.arc(sx + TILE / 2, r * TILE - cam_y - 6, 5, 0, 2 * math.pi, True).fill()
            if col["overhang"]:
                ctx.rgb(0.4, 0.2, 0.5).rectangle(sx, 0 - cam_y, TILE, (HEAD_ROW + 1) * TILE).fill()
            if col["spike"]:
                top = GROUND_ROW * TILE - cam_y
                ctx.rgb(0.9, 0.1, 0.1)
                ctx.move_to(sx, top).line_to(sx + TILE / 2, top - 14).line_to(sx + TILE, top).fill()

        # enemies
        for e in self.enemies:
            if not e["alive"]:
                continue
            ctx.rgb(1, 0.5, 0).rectangle(e["px"] - cam, e["py"] - cam_y, E_W, E_H).fill()

        # player (blink during i-frames)
        if not (self.iframe > 0 and int(self.iframe * 12) % 2 == 0):
            ph = self._height()
            self._draw_player(ctx, self.px - cam, self.py - cam_y, P_W, ph)

        # HUD - stacked score / coins / HP bar, anchored to the player's
        # current position (not a fixed spot) so it scrolls along with them
        # rather than being left behind at the start of the run.
        hud_world_x = self.px - 14
        panel_w, panel_h = 124, 54
        panel_x = hud_world_x - cam
        panel_y = 168 - cam_y
        ctx.rgba(0, 0, 0, 0.45).round_rectangle(panel_x, panel_y, panel_w, panel_h, 8).fill()

        ctx.font_size = 12
        score_text = "{}m".format(self.score)
        w = ctx.text_width(score_text)
        ctx.rgb(1, 1, 1).move_to(hud_world_x + (panel_w - w) / 2 - cam, 182 - cam_y).text(score_text)

        coin_text = "Coins: {}".format(self.coins)
        w = ctx.text_width(coin_text)
        ctx.rgb(1, 0.8, 0.1).move_to(hud_world_x + (panel_w - w) / 2 - cam, 196 - cam_y).text(coin_text)

        seg, gap = 10, 2
        bar_w = MAX_HP * seg + (MAX_HP - 1) * gap
        bar_x = hud_world_x + (panel_w - bar_w) / 2 - cam
        for i in range(MAX_HP):
            on = i < self.hp
            ctx.rgb(0.9, 0.1, 0.1) if on else ctx.rgb(0.3, 0.3, 0.3)
            ctx.rectangle(bar_x + i * (seg + gap), 206 - cam_y, seg, 8).fill()

        ctx.restore()


__app_export__ = AidenPlatformer
