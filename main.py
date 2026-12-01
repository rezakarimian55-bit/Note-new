# -*- coding: utf-8 -*-
"""
Secure Notes - Persian (Farsi) version for Pydroid 3 + Kivy.

Before running:
  1) Pip packages: kivy, cryptography, arabic_reshaper  (python-bidi is optional)
  2) Put NotoNaskhArabicUI-Regular.ttf in the SAME folder as this script
     (or in the phone's Download folder).

How Persian works here
  Kivy cannot shape (connect) Persian letters or handle right-to-left text.
  So we do it ourselves:
    * shape()      -> arabic_reshaper connects the letters, bidi reorders them
    * FaLabel      -> a label that displays Persian correctly
    * FaInput      -> a text field: a hidden TextInput receives the typing,
                      and a FaLabel draws the text correctly on top of it
"""
import base64
import hashlib
import json
import os
import time

import arabic_reshaper

# Encryption backend: "cryptography" (Pydroid) or "pycryptodome" (used when building the APK).
# Both write exactly the same file format (AES-256-GCM).
try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    def aes_encrypt(key, nonce, data, aad):
        return AESGCM(key).encrypt(nonce, data, aad)

    def aes_decrypt(key, nonce, blob, aad):
        return AESGCM(key).decrypt(nonce, blob, aad)
except ImportError:
    from Crypto.Cipher import AES

    def aes_encrypt(key, nonce, data, aad):
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        cipher.update(aad)
        ciphertext, tag = cipher.encrypt_and_digest(data)
        return ciphertext + tag

    def aes_decrypt(key, nonce, blob, aad):
        cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
        cipher.update(aad)
        return cipher.decrypt_and_verify(blob[:-16], blob[-16:])

try:  # only needed to open notes saved by the older version of this app
    from cryptography.fernet import Fernet
except ImportError:
    Fernet = None

try:
    from bidi import get_display                # python-bidi 0.5+
except ImportError:
    try:
        from bidi.algorithm import get_display  # older python-bidi
    except ImportError:
        get_display = None  # not installed: the built-in simple_bidi() is used instead

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel, LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle
from kivy.graphics.texture import Texture
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.screenmanager import FadeTransition, Screen, ScreenManager
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget
from kivy.utils import escape_markup

# =====================================================================
#  Theme (green + blue)
# =====================================================================
GREEN = (0.06, 0.73, 0.51, 1)
GREEN_DARK = (0.02, 0.59, 0.41, 1)
BLUE = (0.15, 0.39, 0.92, 1)
BLUE_DARK = (0.11, 0.31, 0.85, 1)
BG = (0.94, 0.97, 0.98, 1)
WHITE = (1, 1, 1, 1)
TEXT = (0.09, 0.13, 0.20, 1)
MUTED = (0.42, 0.48, 0.55, 1)
FIELD = (0.93, 0.96, 0.97, 1)
RED = (0.86, 0.26, 0.26, 1)
RED_SOFT = (0.99, 0.91, 0.91, 1)
RED_SOFT_DOWN = (0.97, 0.84, 0.84, 1)

FONT_FILE = "NotoNaskhArabicUI-Regular.ttf"
PBKDF2_ITERATIONS = 200_000
MIN_PASSWORD_LENGTH = 8

# =====================================================================
#  Persian texts
# =====================================================================
APP_TITLE = "یادداشت\u200cهای امن"
T_SET_SUB = "یک رمز عبور برای ورود بسازید"
T_LOGIN_SUB = "برای ورود، رمز عبور را وارد کنید"
T_PASS = "رمز عبور"
T_PASS2 = "تکرار رمز عبور"
T_CREATE = "ساخت رمز و ورود"
T_ENTER = "ورود"
T_WARN = "اگر رمز را فراموش کنید،\nیادداشت\u200cها قابل بازیابی نیستند."
T_SHORT = "رمز عبور باید حداقل {} نویسه باشد"
T_MISMATCH = "رمز عبور و تکرار آن یکسان نیست"
T_WRONG = "رمز عبور اشتباه است"
T_WAIT = "تلاش بیش از حد؛ {} ثانیه صبر کنید"
T_SHOW = "نمایش"
T_HIDE = "پنهان"

T_MY_NOTES = "یادداشت\u200cهای من"
T_LOCK = "قفل"
T_COUNT = "{} یادداشت"
T_EMPTY_COUNT = "هنوز یادداشتی ندارید"
T_EMPTY_HINT = "با دکمه سبز پایین صفحه،\nاولین یادداشت را بسازید"
T_UNTITLED = "بدون عنوان"

T_NEW = "یادداشت جدید"
T_EDIT = "ویرایش یادداشت"
T_BACK = "بازگشت"
T_SAVE = "ذخیره"
T_DELETE = "حذف"
T_SURE = "مطمئنید؟"
T_TITLE_PH = "عنوان"
T_BODY_PH = "متن یادداشت را اینجا بنویسید..."
T_LAST_EDIT = "آخرین ویرایش: "

# =====================================================================
#  Persian helpers: digits, Jalali date, shaping, wrapping
# =====================================================================
PERSIAN_DIGITS = str.maketrans(
    "0123456789",
    "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9",
)
JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                 "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def fa_digits(value):
    return str(value).translate(PERSIAN_DIGITS)


def gregorian_to_jalali(gy, gm, gd):
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100
            + (gy2 + 399) // 400 - 80 + gd + g_d_m[gm - 1])
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def fa_stamp(ts):
    """Epoch seconds -> '۸ آذر ۱۴۰۵ - ۱۴:۳۰'."""
    if not isinstance(ts, (int, float)):
        return fa_digits(ts) if ts else ""
    t = time.localtime(ts)
    jy, jm, jd = gregorian_to_jalali(t.tm_year, t.tm_mon, t.tm_mday)
    return fa_digits("%d %s %d - %02d:%02d" % (jd, JALALI_MONTHS[jm - 1], jy, t.tm_hour, t.tm_min))


def _is_fa(ch):
    o = ord(ch)
    return (0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F
            or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF)


_MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{",
           "<": ">", ">": "<", "\u00ab": "\u00bb", "\u00bb": "\u00ab"}


def simple_bidi(text):
    """Small replacement for python-bidi: right-to-left text with numbers / English inside."""
    def kind(ch):
        if ch.isdigit():
            return "L"
        if _is_fa(ch):
            return "R"
        return "L" if ch.isalpha() else "O"

    kinds = [kind(c) for c in text]
    if "R" not in kinds:
        return text
    n = len(text)
    i = 0
    while i < n:  # spaces/punctuation between two left-to-right parts stay left-to-right
        if kinds[i] != "O":
            i += 1
            continue
        j = i
        while j < n and kinds[j] == "O":
            j += 1
        left = kinds[i - 1] if i > 0 else "R"
        right = kinds[j] if j < n else "R"
        fill = "L" if left == "L" and right == "L" else "R"
        for k in range(i, j):
            kinds[k] = fill
        i = j

    runs = []
    for ch, k in zip(text, kinds):
        if runs and runs[-1][0] == k:
            runs[-1][1].append(ch)
        else:
            runs.append((k, [ch]))
    out = []
    for direction, chars in reversed(runs):
        if direction == "R":
            out.extend(_MIRROR.get(c, c) for c in reversed(chars))
        else:
            out.extend(chars)
    return "".join(out)


def shape_line(text):
    """Logical Persian text -> visual text that Kivy can draw as-is."""
    if not text:
        return ""
    shaped = arabic_reshaper.reshape(text)
    # The letters are already joined correctly, so the invisible joiners are not needed.
    shaped = shaped.replace("\u200c", "").replace("\u200d", "")
    if get_display is None:
        return simple_bidi(shaped)
    base = "R" if any(_is_fa(c) for c in shaped) else "L"
    try:
        return get_display(shaped, base_dir=base)
    except TypeError:
        return get_display(shaped)


def shape(text):
    return "\n".join(shape_line(line) for line in text.split("\n"))


# The Persian font has no Latin letters, so Latin runs use Kivy's default font.
_FONTS = {"fa": "fa", "lat": "Roboto"}


def _runs(visual):
    runs, buf, kind = [], [], "fa"
    for ch in visual:
        if ch in " \n":
            k = kind
        else:
            k = "fa" if _is_fa(ch) else "lat"
        if k != kind and buf:
            runs.append((kind, "".join(buf)))
            buf = []
        kind = k
        buf.append(ch)
    if buf:
        runs.append((kind, "".join(buf)))
    return runs


def to_markup(visual):
    return "".join("[font=%s]%s[/font]" % (_FONTS[k], escape_markup(r)) for k, r in _runs(visual))


_CORE = {}


def text_width(visual, size):
    total = 0
    for kind, run in _runs(visual):
        key = (kind, int(size))
        if key not in _CORE:
            _CORE[key] = CoreLabel(font_name=_FONTS[kind], font_size=size)
        try:
            total += _CORE[key].get_extents(run)[0]
        except Exception:
            total += len(run) * size * 0.55
    return total


_WRAP_CACHE = {}


def _wrap_paragraph(para, size, max_width):
    key = (para, int(size), int(max_width))
    hit = _WRAP_CACHE.get(key)
    if hit is not None:
        return hit
    lines, line = [], ""
    for word in para.split(" "):
        trial = (line + " " + word) if line else word
        if line and text_width(shape_line(trial), size) > max_width:
            lines.append(shape_line(line))
            line = word
        else:
            line = trial
    lines.append(shape_line(line))
    result = "\n".join(lines)
    if len(_WRAP_CACHE) > 800:
        _WRAP_CACHE.clear()
    _WRAP_CACHE[key] = result
    return result


def wrap_text(text, size, max_width):
    """Wrap logical text into visual lines (each line already shaped)."""
    return "\n".join(_wrap_paragraph(p, size, max_width) for p in text.split("\n"))


def clip(text, n):
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "..."


FONT_PATH = ""  # optional: write the full path of the font here if it is not found automatically
SEARCHED = []


def _font_match(name):
    n = name.lower()
    return n.endswith(".ttf") and n.startswith("notonaskharabicui")


def _scan(root, max_depth):
    """Look for the font inside root. Returns the best match or None."""
    best = None
    try:
        base = root.rstrip(os.sep).count(os.sep)
        for current, dirs, files in os.walk(root):
            if current.endswith("/Android"):          # only the media folder is readable
                dirs[:] = [d for d in dirs if d == "media"]
            elif current.endswith("/Android/media"):
                dirs[:] = [d for d in dirs if d.startswith("ru.iiec")]
            if current.count(os.sep) - base >= max_depth:
                dirs[:] = []
            for name in files:
                if name == FONT_FILE:
                    return os.path.join(current, name)
                if _font_match(name) and (best is None or "regular" in name.lower()):
                    best = os.path.join(current, name)
    except Exception:
        pass
    return best


def find_font():
    here = os.path.dirname(os.path.abspath(globals().get("__file__", ".")))
    folders = ("/system/fonts", here, os.getcwd(), os.path.expanduser("~"),
               "/storage/emulated/0/Download", "/storage/emulated/0/Documents",
               "/storage/emulated/0/Android/media/ru.iiec.pydroid3",
               "/storage/emulated/0", "/sdcard/Download", "/sdcard")
    if FONT_PATH and os.path.exists(FONT_PATH):
        return FONT_PATH
    for folder in folders:                      # quick check: exact name in the usual folders
        SEARCHED.append(folder)
        path = os.path.join(folder, FONT_FILE)
        if os.path.exists(path):
            return path
    for folder in (here, os.path.expanduser("~"), "/storage/emulated/0"):   # slower: look inside sub-folders
        found = _scan(folder, 6)
        if found:
            return found
    return None


# =====================================================================
#  Encrypted storage
# =====================================================================
class Vault:
    """One encrypted file: b"NV2" + salt(16) + nonce(12) + AES-256-GCM(data).

    The password is never stored. The key comes from the password with PBKDF2.
    A wrong password makes the decryption fail, so nothing can be read.
    """
    MAGIC = b"NV2"

    def __init__(self, path):
        self.path = path
        self.key = None
        self.salt = None
        self.notes = []

    def exists(self):
        return os.path.exists(self.path)

    @staticmethod
    def _derive_key(password, salt):
        return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt,
                                   PBKDF2_ITERATIONS, dklen=32)

    def create(self, password):
        self.salt = os.urandom(16)
        self.key = self._derive_key(password, self.salt)
        self.notes = []
        self.save()

    def unlock(self, password):
        with open(self.path, "rb") as f:
            raw = f.read()
        legacy = not raw.startswith(self.MAGIC)
        if legacy:  # notes saved by the first version (Fernet): open them and upgrade the file
            if Fernet is None:
                return False
            salt, token = raw[:16], raw[16:]
            key = self._derive_key(password, salt)
            try:
                data = Fernet(base64.urlsafe_b64encode(key)).decrypt(token)
            except Exception:
                return False
        else:
            salt = raw[3:19]
            nonce = raw[19:31]
            key = self._derive_key(password, salt)
            try:
                data = aes_decrypt(key, nonce, raw[31:], self.MAGIC + salt)
            except Exception:
                return False
        self.key, self.salt = key, salt
        self.notes = json.loads(data.decode("utf-8"))
        if legacy:
            self.save()
        return True

    def save(self):
        nonce = os.urandom(12)
        blob = aes_encrypt(self.key, nonce, json.dumps(self.notes).encode("utf-8"),
                           self.MAGIC + self.salt)
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(self.MAGIC + self.salt + nonce + blob)
        os.replace(tmp, self.path)

    def lock(self):
        self.key = None
        self.notes = []


# =====================================================================
#  Look and feel (KV = Kivy's styling language)
# =====================================================================
KV = """
#:set GREEN (0.06, 0.73, 0.51, 1)
#:set GREEN_DARK (0.02, 0.59, 0.41, 1)
#:set BLUE (0.15, 0.39, 0.92, 1)

<Card>:
    canvas.before:
        Color:
            rgba: 0, 0, 0, 0.09
        RoundedRectangle:
            pos: self.x, self.y - dp(2)
            size: self.size
            radius: [self.radius]
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.radius]

<AutoCard>:
    size_hint_y: None
    height: self.minimum_height

<NoteCard>:
    canvas.after:
        Color:
            rgba: self.accent
        RoundedRectangle:
            pos: self.right - dp(9), self.y + dp(12)
            size: dp(4), self.height - dp(24)
            radius: [dp(2)]

<FaButton>:
    canvas.before:
        Color:
            rgba: self.bg_down if self.state == "down" else self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.radius]

<Fab>:
    canvas:
        Color:
            rgba: 0, 0, 0, 0.18
        Ellipse:
            pos: self.x, self.y - dp(3)
            size: self.size
        Color:
            rgba: GREEN_DARK if self.state == "down" else GREEN
        Ellipse:
            pos: self.pos
            size: self.size
        Color:
            rgba: 1, 1, 1, 1
        Line:
            points: self.center_x - dp(12), self.center_y, self.center_x + dp(12), self.center_y
            width: dp(2.4)
            cap: "round"
        Line:
            points: self.center_x, self.center_y - dp(12), self.center_x, self.center_y + dp(12)
            width: dp(2.4)
            cap: "round"

<LockIcon>:
    canvas:
        Color:
            rgba: GREEN
        Ellipse:
            pos: self.pos
            size: self.size
        Color:
            rgba: 1, 1, 1, 1
        Line:
            rounded_rectangle: self.center_x - self.width * 0.14, self.center_y + self.height * 0.02, self.width * 0.28, self.height * 0.26, self.width * 0.14
            width: dp(2.6)
        RoundedRectangle:
            pos: self.center_x - self.width * 0.22, self.center_y - self.height * 0.24
            size: self.width * 0.44, self.height * 0.32
            radius: [dp(5)]
        Color:
            rgba: BLUE
        Ellipse:
            pos: self.center_x - self.width * 0.045, self.center_y - self.height * 0.12
            size: self.width * 0.09, self.width * 0.09
"""


def make_gradient(c1, c2, horizontal):
    """horizontal: c1=left, c2=right.  vertical: c1=top, c2=bottom."""
    tex = Texture.create(size=(2, 1) if horizontal else (1, 2), colorfmt="rgba")
    first, second = (c1, c2) if horizontal else (c2, c1)  # vertical textures start at the bottom
    tex.blit_buffer(bytes(int(v * 255) for v in first + second), colorfmt="rgba", bufferfmt="ubyte")
    tex.mag_filter = "linear"
    tex.min_filter = "linear"
    return tex


class GradMixin:
    def __init__(self, c1=GREEN, c2=BLUE, horizontal=True, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            Color(1, 1, 1, 1)
            self._grad = Rectangle(texture=make_gradient(c1, c2, horizontal),
                                   pos=self.pos, size=self.size)
        self.bind(pos=self._sync_grad, size=self._sync_grad)

    def _sync_grad(self, *args):
        self._grad.pos = self.pos
        self._grad.size = self.size


class GradBox(GradMixin, BoxLayout):
    pass


class GradFloat(GradMixin, FloatLayout):
    pass


class Card(BoxLayout):
    bg = ListProperty(WHITE)
    radius = NumericProperty(0)

    def __init__(self, **kw):
        kw.setdefault("orientation", "vertical")
        kw.setdefault("radius", dp(16))
        super().__init__(**kw)


class AutoCard(Card):
    pass


class Fab(ButtonBehavior, Widget):
    pass


class LockIcon(Widget):
    pass


# =====================================================================
#  Persian widgets
# =====================================================================
class FaLabel(Label):
    """Label that takes LOGICAL Persian text in .fa and draws it correctly."""
    fa = StringProperty("")

    def __init__(self, natural_h=False, **kw):
        kw.setdefault("markup", True)
        kw.setdefault("halign", "right")
        kw.setdefault("valign", "middle")
        kw.setdefault("color", TEXT)
        kw.setdefault("font_size", sp(16))
        super().__init__(**kw)
        self.natural_h = natural_h
        self.bind(size=self._fit, fa=self._refresh)
        self._fit()
        self._refresh()

    def _fit(self, *args):
        self.text_size = (self.width, None) if self.natural_h else self.size

    def _refresh(self, *args):
        self.text = to_markup(shape(self.fa)) if self.fa else ""


class FaButton(ButtonBehavior, FaLabel):
    bg = ListProperty(GREEN)
    bg_down = ListProperty(GREEN_DARK)
    radius = NumericProperty(0)

    def __init__(self, **kw):
        kw.setdefault("halign", "center")
        kw.setdefault("radius", dp(14))
        super().__init__(**kw)


class GhostInput(TextInput):
    """Invisible TextInput: it only receives typing. The cursor always stays at the end."""
    max_len = NumericProperty(0)

    def insert_text(self, substring, from_undo=False):
        if not self.multiline:
            substring = substring.replace("\n", " ")
        if self.max_len:
            room = self.max_len - len(self.text)
            if room <= 0:
                return
            substring = substring[:room]
        return super().insert_text(substring, from_undo=from_undo)

    def on_touch_down(self, touch):
        hit = super().on_touch_down(touch)
        if hit:
            Clock.schedule_once(self._to_end, 0)
        return hit

    def _to_end(self, dt):
        self.cancel_selection()
        self.do_cursor_movement("cursor_end", control=True)


class FaInput(FloatLayout):
    """Right-to-left text field. .text always holds the logical (typed) text."""
    text = StringProperty("")
    placeholder = StringProperty("")
    reveal = BooleanProperty(False)

    def __init__(self, multiline=False, secret=False, min_h=None, max_len=0, **kw):
        kw.setdefault("size_hint_y", None)
        super().__init__(**kw)
        self.secret = secret
        self.pad = dp(14)
        self.min_h = min_h or dp(50)
        self.font_px = sp(17)
        self._caret_on = False
        self._caret_event = None
        self.height = self.min_h

        clear = (0, 0, 0, 0)
        self.ti = GhostInput(
            multiline=multiline, password=secret, max_len=max_len, write_tab=False,
            background_normal="", background_active="", background_color=clear,
            foreground_color=clear, cursor_color=clear, selection_color=clear,
            use_handles=False, font_size=self.font_px, size_hint=(1, 1),
            pos_hint={"x": 0, "y": 0})
        self.add_widget(self.ti)

        holder = BoxLayout(orientation="vertical", padding=[self.pad] * 4, size_hint=(1, 1),
                          pos_hint={"x": 0, "y": 0})
        self.view = FaLabel(natural_h=True, valign="top", font_size=self.font_px,
                            size_hint_y=None, height=dp(24))
        self.view.bind(texture_size=self._on_texture)
        holder.add_widget(self.view)
        holder.add_widget(Widget())
        self.add_widget(holder)

        self.ti.bind(text=self._on_ti_text, focus=self._on_focus)
        self.bind(width=self._redraw)
        self._redraw()

    # --- keep .text and the hidden TextInput in sync
    def _on_ti_text(self, ti, value):
        if self.text != value:
            self.text = value

    def on_text(self, instance, value):
        if hasattr(self, "ti") and self.ti.text != value:
            self.ti.text = value
        self._redraw()

    def on_reveal(self, instance, value):
        self.ti.password = self.secret and not value
        self._redraw()

    # --- blinking caret
    def _on_focus(self, ti, focused):
        if self._caret_event:
            self._caret_event.cancel()
            self._caret_event = None
        self._caret_on = bool(focused)
        if focused:
            self._caret_event = Clock.schedule_interval(self._blink, 0.55)
        self._redraw()

    def _blink(self, dt):
        self._caret_on = not self._caret_on
        self._redraw()

    # --- drawing
    def _on_texture(self, view, size):
        view.height = size[1]
        self.height = max(self.min_h, size[1] + 2 * self.pad)

    def _redraw(self, *args):
        if not hasattr(self, "view"):
            return
        max_w = self.width - 2 * self.pad
        if max_w < dp(30):
            return
        raw = self.text
        if self.secret and not self.reveal:
            raw = "\u2022" * len(raw)
        shown = raw + ("|" if self._caret_on else "")
        if shown:
            self.view.color = TEXT
            source = shown
        else:
            self.view.color = MUTED
            source = self.placeholder
        self.view.text = to_markup(wrap_text(source, self.font_px, max_w * 0.97))


class NoteCard(ButtonBehavior, AutoCard):
    accent = ListProperty(GREEN)

    def __init__(self, title, preview, stamp, accent, **kw):
        super().__init__(bg=WHITE, radius=dp(16), accent=accent, spacing=dp(2),
                         padding=[dp(16), dp(12), dp(24), dp(12)], **kw)
        self.add_widget(FaLabel(fa=title, font_size=sp(18), size_hint_y=None, height=dp(36)))
        if preview:
            self.add_widget(FaLabel(fa=preview, color=MUTED, font_size=sp(14),
                                    size_hint_y=None, height=dp(30)))
        self.add_widget(FaLabel(fa=stamp, color=accent, font_size=sp(12),
                                size_hint_y=None, height=dp(26)))


def make_header(height):
    return GradBox(c1=BLUE, c2=GREEN, horizontal=True, size_hint_y=None, height=height,
                   padding=[dp(16), dp(26), dp(16), dp(10)], spacing=dp(10))


def make_header_button(text):
    return FaButton(fa=text, size_hint=(None, None), size=(dp(84), dp(42)),
                    pos_hint={"center_y": 0.5}, bg=(1, 1, 1, 0.22), bg_down=(1, 1, 1, 0.40),
                    color=WHITE, font_size=sp(15), radius=dp(21))


# =====================================================================
#  Screens
# =====================================================================
class LoginScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(**kw)
        self.app = app
        self.fails = 0
        self.locked_until = 0
        self.first = False

        root = GradFloat(c1=BLUE, c2=GREEN, horizontal=False)
        self.card = AutoCard(bg=WHITE, radius=dp(26), size_hint=(0.9, None),
                             pos_hint={"center_x": 0.5, "center_y": 0.5},
                             padding=[dp(20), dp(24)], spacing=dp(12))
        root.add_widget(self.card)
        self.add_widget(root)

        self.icon = LockIcon(size_hint=(None, None), size=(dp(72), dp(72)),
                             pos_hint={"center_x": 0.5})
        self.title = FaLabel(fa=APP_TITLE, halign="center", font_size=sp(24),
                             color=BLUE_DARK, size_hint_y=None, height=dp(46))
        self.subtitle = FaLabel(halign="center", color=MUTED, font_size=sp(14),
                                size_hint_y=None, height=dp(30))

        self.eye = FaButton(fa=T_SHOW, size_hint=(None, 1), width=dp(70), bg=(0, 0, 0, 0),
                            bg_down=(0, 0, 0, 0.07), color=BLUE, font_size=sp(14))
        self.eye.bind(on_release=self.toggle_reveal)
        self.pw1, self.row1 = self._make_row(T_PASS, self.eye)
        self.pw2, self.row2 = self._make_row(T_PASS2, None)

        self.btn = FaButton(size_hint_y=None, height=dp(54), bg=GREEN, bg_down=GREEN_DARK,
                            color=WHITE, font_size=sp(18), radius=dp(14))
        self.btn.bind(on_release=self.submit)
        self.info = FaLabel(halign="center", color=MUTED, font_size=sp(13),
                            size_hint_y=None, height=dp(60))

    def _make_row(self, placeholder, extra):
        row = Card(bg=FIELD, radius=dp(14), orientation="horizontal",
                   size_hint_y=None, height=dp(56))
        field = FaInput(placeholder=placeholder, secret=True, min_h=dp(56), max_len=64)
        field.bind(height=row.setter("height"))
        if extra is not None:
            row.add_widget(extra)
        row.add_widget(field)
        return field, row

    def on_pre_enter(self, *args):
        self.first = not self.app.vault.exists()
        self.card.clear_widgets()
        widgets = [self.icon, self.title, self.subtitle, self.row1]
        if self.first:
            widgets.append(self.row2)
        widgets += [self.btn, self.info]
        for w in widgets:
            self.card.add_widget(w)

        self.pw1.text = ""
        self.pw2.text = ""
        self.pw1.reveal = self.pw2.reveal = False
        self.eye.fa = T_SHOW
        self.subtitle.fa = T_SET_SUB if self.first else T_LOGIN_SUB
        self.btn.fa = T_CREATE if self.first else T_ENTER
        self.say(T_WARN if self.first else "", error=False)

    def toggle_reveal(self, *args):
        show = not self.pw1.reveal
        self.pw1.reveal = self.pw2.reveal = show
        self.eye.fa = T_HIDE if show else T_SHOW

    def say(self, text, error=True):
        self.info.color = RED if error else MUTED
        self.info.fa = text

    def submit(self, *args):
        vault = self.app.vault
        password = self.pw1.text

        if self.first:
            if len(password) < MIN_PASSWORD_LENGTH:
                return self.say(T_SHORT.format(fa_digits(MIN_PASSWORD_LENGTH)))
            if password != self.pw2.text:
                return self.say(T_MISMATCH)
            vault.create(password)
        else:
            wait = self.locked_until - time.time()
            if wait > 0:
                return self.say(T_WAIT.format(fa_digits(int(wait) + 1)))
            if not vault.unlock(password):
                self.fails += 1
                if self.fails >= 3:
                    self.locked_until = time.time() + min(300, 5 * 2 ** (self.fails - 3))
                self.pw1.text = ""
                return self.say(T_WRONG)

        self.fails = 0
        self.pw1.text = ""
        self.pw2.text = ""
        self.app.go("list")


class ListScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(**kw)
        self.app = app

        root = FloatLayout()
        column = BoxLayout(orientation="vertical")

        header = make_header(dp(124))
        lock = make_header_button(T_LOCK)
        lock.bind(on_release=lambda *_: app.lock())
        titles = BoxLayout(orientation="vertical")
        titles.add_widget(FaLabel(fa=T_MY_NOTES, color=WHITE, font_size=sp(26), valign="bottom"))
        self.count = FaLabel(color=(1, 1, 1, 0.88), font_size=sp(14), valign="top")
        titles.add_widget(self.count)
        header.add_widget(lock)
        header.add_widget(titles)
        column.add_widget(header)

        self.grid = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(12),
                              padding=[dp(14), dp(14), dp(14), dp(110)])
        self.grid.bind(minimum_height=self.grid.setter("height"))
        scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        scroll.add_widget(self.grid)
        column.add_widget(scroll)
        root.add_widget(column)

        fab = Fab(size_hint=(None, None), size=(dp(62), dp(62)), pos_hint={"x": 0.06, "y": 0.035})
        fab.bind(on_release=lambda *_: app.edit(None))
        root.add_widget(fab)
        self.add_widget(root)

    def on_pre_enter(self, *args):
        self.refresh()

    def refresh(self):
        notes = self.app.vault.notes
        self.grid.clear_widgets()
        if not notes:
            self.count.fa = T_EMPTY_COUNT
            self.grid.add_widget(FaLabel(fa=T_EMPTY_HINT, halign="center", color=MUTED,
                                         font_size=sp(16), size_hint_y=None, height=dp(160)))
            return

        self.count.fa = T_COUNT.format(fa_digits(len(notes)))

        def newest_first(i):
            ts = notes[i].get("updated")
            return ts if isinstance(ts, (int, float)) else 0

        for pos, i in enumerate(sorted(range(len(notes)), key=newest_first, reverse=True)):
            note = notes[i]
            card = NoteCard(title=clip(note.get("title") or T_UNTITLED, 34),
                            preview=clip(note.get("body", ""), 48),
                            stamp=fa_stamp(note.get("updated")),
                            accent=GREEN if pos % 2 == 0 else BLUE)
            card.bind(on_release=lambda _c, idx=i: self.app.edit(idx))
            self.grid.add_widget(card)


class EditScreen(Screen):
    def __init__(self, app, **kw):
        super().__init__(**kw)
        self.app = app
        self.index = None
        self.original = ("", "")
        self._confirm_delete = False

        root = BoxLayout(orientation="vertical")

        header = make_header(dp(104))
        back = make_header_button(T_BACK)
        back.bind(on_release=lambda *_: self.go_back())
        self.head_title = FaLabel(color=WHITE, font_size=sp(24))
        header.add_widget(back)
        header.add_widget(self.head_title)
        root.add_widget(header)

        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(3))
        content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(12),
                            padding=[dp(14), dp(14), dp(14), dp(20)])
        content.bind(minimum_height=content.setter("height"))

        self.title_in = FaInput(placeholder=T_TITLE_PH, max_len=80)
        self.body_in = FaInput(placeholder=T_BODY_PH, multiline=True, min_h=dp(300))
        for field in (self.title_in, self.body_in):
            card = AutoCard(bg=WHITE, radius=dp(16))
            card.add_widget(field)
            content.add_widget(card)
        self.body_in.bind(text=self._follow_typing)

        self.stamp = FaLabel(color=MUTED, font_size=sp(13), size_hint_y=None, height=dp(30))
        content.add_widget(self.stamp)
        self.scroll.add_widget(content)
        root.add_widget(self.scroll)

        bar = Card(bg=WHITE, radius=0, orientation="horizontal", size_hint_y=None,
                   height=dp(80), padding=dp(12), spacing=dp(12))
        self.delete_btn = FaButton(fa=T_DELETE, size_hint_x=0.38, bg=RED_SOFT,
                                   bg_down=RED_SOFT_DOWN, color=RED, font_size=sp(17))
        self.delete_btn.bind(on_release=self.delete)
        save = FaButton(fa=T_SAVE, bg=GREEN, bg_down=GREEN_DARK, color=WHITE, font_size=sp(18))
        save.bind(on_release=self.save)
        bar.add_widget(self.delete_btn)
        bar.add_widget(save)
        root.add_widget(bar)
        self.add_widget(root)

    def _follow_typing(self, *args):
        Clock.schedule_once(self._stick_bottom, 0.05)

    def _stick_bottom(self, dt):
        if self.body_in.ti.focus:
            self.scroll.scroll_y = 0

    def load(self, index):
        self.index = index
        if index is None:
            self.title_in.text = ""
            self.body_in.text = ""
            self.head_title.fa = T_NEW
            self.stamp.fa = ""
        else:
            note = self.app.vault.notes[index]
            self.title_in.text = note.get("title", "")
            self.body_in.text = note.get("body", "")
            self.head_title.fa = T_EDIT
            self.stamp.fa = T_LAST_EDIT + fa_stamp(note.get("updated"))
        self.original = (self.title_in.text, self.body_in.text)
        self.delete_btn.opacity = 0 if index is None else 1
        self.delete_btn.disabled = index is None
        self._reset_delete()
        self.scroll.scroll_y = 1

    def commit(self):
        """Save the note if something changed. Used by Save, Back, and auto-lock."""
        vault = self.app.vault
        if vault is None or vault.key is None:
            return
        title = self.title_in.text.strip()
        body = self.body_in.text
        if (self.title_in.text, body) == self.original:
            return
        if self.index is None and not title and not body.strip():
            return
        note = {"title": title, "body": body, "updated": int(time.time())}
        if self.index is None:
            vault.notes.append(note)
            self.index = len(vault.notes) - 1
        else:
            vault.notes[self.index] = note
        vault.save()
        self.original = (self.title_in.text, body)

    def save(self, *args):
        self.commit()
        self.app.go("list")

    def go_back(self):
        self.commit()
        self.app.go("list")

    def delete(self, *args):
        if not self._confirm_delete:
            self._confirm_delete = True
            self.delete_btn.fa = T_SURE
            Clock.schedule_once(self._reset_delete, 3)
            return
        if self.index is not None:
            del self.app.vault.notes[self.index]
            self.app.vault.save()
        self.index = None
        self.original = (self.title_in.text, self.body_in.text)
        self.app.go("list")

    def _reset_delete(self, *args):
        self._confirm_delete = False
        self.delete_btn.fa = T_DELETE


# =====================================================================
#  App
# =====================================================================
def protect_screen():
    """Android APK only: block screenshots and hide the preview in the recent-apps list."""
    if "pydroid" in os.path.expanduser("~").lower():
        return  # running inside Pydroid: not our own app window
    try:
        from android.runnables import run_on_ui_thread
        from jnius import autoclass

        @run_on_ui_thread
        def apply_flag():
            try:
                activity = autoclass("org.kivy.android.PythonActivity").mActivity
                params = autoclass("android.view.WindowManager$LayoutParams")
                activity.getWindow().addFlags(params.FLAG_SECURE)
            except Exception:
                pass

        apply_flag()
    except Exception:
        pass


def log_error(report):
    """Save the error text next to this script so it can be sent for debugging."""
    try:
        here = os.path.dirname(os.path.abspath(globals().get("__file__", ".")))
        with open(os.path.join(here, "crash_log.txt"), "w", encoding="utf-8") as f:
            f.write(report)
    except Exception:
        pass


def error_view(report):
    """A scrollable screen that shows the error instead of closing the app."""
    label = Label(text="ERROR (send this text):\n\n" + report, markup=False, halign="left",
                  valign="top", font_size=sp(11), size_hint_y=None,
                  text_size=(Window.width - dp(20), None))
    label.bind(texture_size=lambda w, size: setattr(w, "height", size[1]))
    scroll = ScrollView()
    scroll.add_widget(label)
    return scroll


class SecureNotesApp(App):
    title = "Secure Notes"

    def build(self):
        try:
            return self._build()
        except Exception:
            import traceback
            report = traceback.format_exc()
            log_error(report)
            print(report)
            return error_view(report)

    def _build(self):
        self.vault = None
        font_path = find_font()
        if not font_path:
            info = "Font file not found: %s\n\nscript: %s\ncurrent folder: %s\n\nsearched:\n%s" % (
                FONT_FILE, globals().get("__file__", "?"), os.getcwd(), "\n".join(SEARCHED))
            return error_view(info)

        LabelBase.register(name="fa", fn_regular=font_path)
        Window.clearcolor = BG
        Window.softinput_mode = "resize"
        protect_screen()
        Builder.load_string(KV)

        self.vault = Vault(os.path.join(self.user_data_dir, "notes.vault"))
        self.sm = ScreenManager(transition=FadeTransition(duration=0.15))
        self.edit_screen = EditScreen(self, name="edit")
        self.sm.add_widget(LoginScreen(self, name="login"))
        self.sm.add_widget(ListScreen(self, name="list"))
        self.sm.add_widget(self.edit_screen)
        Window.bind(on_keyboard=self.on_back_key)
        return self.sm

    def go(self, name):
        self.sm.current = name

    def edit(self, index):
        self.edit_screen.load(index)
        self.go("edit")

    def lock(self):
        if self.vault is None:
            return
        if self.sm.current == "edit":
            self.edit_screen.commit()
        self.vault.lock()
        self.go("login")

    def on_pause(self):
        self.lock()  # auto-lock whenever the app goes to the background
        return True

    def on_back_key(self, window, key, *args):
        if key == 27 and self.vault is not None and self.sm.current == "edit":
            self.edit_screen.go_back()
            return True
        return False


if __name__ == "__main__":
    try:
        SecureNotesApp().run()
    except Exception:
        import traceback
        report = traceback.format_exc()
        log_error(report)
        print(report)
        raise
