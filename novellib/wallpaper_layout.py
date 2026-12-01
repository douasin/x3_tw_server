"""桌布的配置：裝置休眠時顯示哪一張桌布，是照什麼決定的。

另有一樣只在桌布疊在目前畫面上時有用：哪幾種深淺是透明的（黑以外的三種：深灰、淺灰、白；預設只有白）。

配置的其它五樣：
  休眠畫面的模式    裝置的休眠畫面用哪一種（SLEEP_SCREEN_MODES）；只有 MODES_SHOWING_WALLPAPERS 那幾種會用到桌布
  來源的先後        固定圖與時段哪個先看（SOURCE_FIXED、SOURCE_SLOTS 的排列）；兩個都沒有圖可用時用一般桌布
  固定圖            每次休眠都顯示的那一張的檔名；空字串是沒有
  時段              SLOT_COUNT 個，各有星期幾與一段時間；時間到了就從歸在這個時段的桌布裡挑。依序看，第一個符合的算數
  每張桌布的歸屬    一般（GENERAL_PLACEMENT）、第幾個時段（1 起算）或不使用（OFF_PLACEMENT），記在 wallpaper_tab.placement

前四樣合成一筆 JSON 存在 setting_tab，連同最後一次改動的時間（Unix 秒數）；歸屬改動也算改動。
時段的星期與時間的寫法和裝置上的一樣：days 是位元，bit 0 是星期一到 bit 6 是星期日，指時段從哪幾天開始；
start、end 是從午夜起算的第幾個 STEP_MINUTES 分鐘，end 不比 start 晚時是跨到隔天。days 是 0 或 start 等於 end 的時段沒有設。

裝置和伺服器各有一份配置，用同一種文字交換（device_lines、store_device_lines），一行一項：
  LT <最後改動的時間，Unix 秒數>
  LM <休眠畫面的模式>
  LO <先看的來源> <後看的來源>
  LX <固定圖的檔名或 ->
  LS <days> <start> <end>        依序 SLOT_COUNT 行
  LA <疊圖時透明的深淺>          位元：TONE_DARK_GREY、TONE_LIGHT_GREY、TONE_WHITE 各是第幾個位元；沒有這一行時只有白
  LP <歸屬> <檔名>               歸屬不是一般的桌布各一行；沒有列出的都是一般
"""

import json

from django.db import transaction

from novellib import setting
from novellib.model import WallpaperTab

SLOT_COUNT = 6
STEP_MINUTES = 30
STEPS_PER_DAY = 24 * 60 // STEP_MINUTES
DAYS_PER_WEEK = 7
MINUTES_PER_DAY = 24 * 60
MINUTES_PER_WEEK = DAYS_PER_WEEK * MINUTES_PER_DAY
GENERAL_PLACEMENT = 0
OFF_PLACEMENT = -1
SOURCE_FIXED = "fixed"
SOURCE_SLOTS = "slots"
# 裝置上休眠畫面模式的值與名稱
SLEEP_SCREEN_MODES = [(0, "深色"), (1, "淺色"), (2, "自訂"), (3, "封面"), (4, "封面 + 自訂"), (5, "無"), (6, "快速喚醒"),
                      (7, "透明"), (8, "封面 + 透明"), (9, "封面 + 自訂 + 透明")]
MODES_SHOWING_WALLPAPERS = {2, 4, 7, 9}
# 桌布的四種深淺在裝置上的值：0 黑、1 深灰、2 淺灰、3 白；「透明的深淺」是以這個值當位元位置的一個數
TONE_DARK_GREY, TONE_LIGHT_GREY, TONE_WHITE = 1, 2, 3
TONES_THAT_CAN_BE_TRANSPARENT = (1 << TONE_DARK_GREY) | (1 << TONE_LIGHT_GREY) | (1 << TONE_WHITE)
DEFAULT_TRANSPARENT_TONES = 1 << TONE_WHITE
DEFAULT_LAYOUT = {"mode": 0, "sources": [SOURCE_FIXED, SOURCE_SLOTS], "fixed": "", "transparentTones": DEFAULT_TRANSPARENT_TONES,
                  "slots": [[0, 9 * 60 // STEP_MINUTES, 18 * 60 // STEP_MINUTES] for _slot in range(SLOT_COUNT)], "changedAt": 0}

SHOWN_BY_MODE = "mode"        # 目前的模式不顯示桌布
SHOWN_FIXED = "fixed"
SHOWN_SLOT = "slot"
SHOWN_GENERAL = "general"
SHOWN_NOTHING = "nothing"     # 該顯示桌布，但沒有一張可用


def layout():
    """現在的配置：mode、sources、fixed、slots（每個是 [days, start, end]）、changedAt。
    固定圖指的那張桌布已經不在時，fixed 是空字串。"""
    stored = setting.get_setting(setting.WALLPAPER_LAYOUT)
    result = json.loads(stored) if stored else json.loads(json.dumps(DEFAULT_LAYOUT))
    result.setdefault("transparentTones", DEFAULT_TRANSPARENT_TONES)
    if result["fixed"] and not WallpaperTab.objects.filter(file_name=result["fixed"]).exists():
        result["fixed"] = ""
    return result


def store_layout_and_mark_changed(mode, sources, fixed, slots, transparent_tones, now_epoch):
    """存配置裡歸屬以外的每一樣，並把最後改動的時間記成 now_epoch。任何一樣不合規定時丟 ValueError，什麼都不存。"""
    if transparent_tones & ~TONES_THAT_CAN_BE_TRANSPARENT:
        raise ValueError("透明的深淺只能是深灰、淺灰、白")
    if mode not in [value for value, _name in SLEEP_SCREEN_MODES]:
        raise ValueError("沒有這個休眠畫面模式")
    if sorted(sources) != sorted([SOURCE_FIXED, SOURCE_SLOTS]):
        raise ValueError("來源的先後要剛好是固定圖與時段各一次")
    if fixed and not WallpaperTab.objects.filter(file_name=fixed).exists():
        raise ValueError("固定圖指的桌布不存在")
    if len(slots) != SLOT_COUNT:
        raise ValueError(f"時段要剛好 {SLOT_COUNT} 個")
    for days, start, end in slots:
        if not (0 <= days < 1 << DAYS_PER_WEEK and 0 <= start <= STEPS_PER_DAY and 0 <= end <= STEPS_PER_DAY):
            raise ValueError("時段的星期或時間超出範圍")
    setting.set_setting(setting.WALLPAPER_LAYOUT, json.dumps(
        {"mode": mode, "sources": list(sources), "fixed": fixed, "slots": [list(slot) for slot in slots],
         "transparentTones": transparent_tones, "changedAt": now_epoch}))


def set_placement_and_mark_layout_changed(row, placement, now_epoch):
    """把一張桌布歸到一般、某個時段或不使用，並把配置最後改動的時間記成 now_epoch。placement 超出範圍時丟 ValueError。"""
    if not is_placement(placement):
        raise ValueError("沒有這個時段")
    row.placement = placement
    row.save(update_fields=["placement", "updated_at"])
    current = layout()
    store_layout_and_mark_changed(current["mode"], current["sources"], current["fixed"], current["slots"],
                                  current["transparentTones"], now_epoch)


def is_placement(placement):
    return placement == OFF_PLACEMENT or GENERAL_PLACEMENT <= placement <= SLOT_COUNT


def device_lines():
    """現在的配置寫成和裝置交換的那幾行（見檔案開頭）。"""
    current = layout()
    lines = [f"LT {current['changedAt']}", f"LM {current['mode']}", "LO " + " ".join(current["sources"]),
             f"LX {current['fixed'] or '-'}"]
    lines += [f"LS {days} {start} {end}" for days, start, end in current["slots"]]
    lines.append(f"LA {current['transparentTones']}")
    placed = WallpaperTab.objects.exclude(placement=GENERAL_PLACEMENT).order_by("display_order", "id")
    return lines + [f"LP {row.placement} {row.file_name}" for row in placed]


def store_device_lines(text, now_epoch):
    """把裝置交來的配置（見檔案開頭的那幾行）整份存成現在的配置。
    最後改動的時間照裝置給的，但不晚於 now_epoch（裝置的時鐘超前時不讓它一直算最新）。
    固定圖或歸屬指到伺服器沒有的檔名時，那一項當作沒有；沒有列在 LP 的桌布都歸到一般。
    少了哪一項或內容不合規定時丟 ValueError，什麼都不存。"""
    changed_at = mode = sources = fixed = None
    slots = []
    placement_of = {}
    transparent_tones = DEFAULT_TRANSPARENT_TONES
    for line in text.splitlines():
        kind, _space, rest = line.partition(" ")
        if kind == "LT":
            changed_at = int(rest)
        elif kind == "LM":
            mode = int(rest)
        elif kind == "LO":
            sources = rest.split(" ")
        elif kind == "LX":
            fixed = "" if rest == "-" else rest
        elif kind == "LS":
            slots.append([int(value) for value in rest.split(" ")])
        elif kind == "LA":
            transparent_tones = int(rest)
        elif kind == "LP":
            placement_text, _space, file_name = rest.partition(" ")
            placement_of[file_name] = int(placement_text)
    if changed_at is None or mode is None or sources is None or fixed is None:
        raise ValueError("layout lines missing")
    if any(len(slot) != 3 for slot in slots) or not all(is_placement(placement) for placement in placement_of.values()):
        raise ValueError("layout lines out of range")
    with transaction.atomic():
        if fixed and not WallpaperTab.objects.filter(file_name=fixed).exists():
            fixed = ""
        store_layout_and_mark_changed(mode, sources, fixed, slots, transparent_tones, min(changed_at, now_epoch))
        for row in WallpaperTab.objects.all():
            placement = placement_of.get(row.file_name, GENERAL_PLACEMENT)
            if row.placement != placement:
                row.placement = placement
                row.save(update_fields=["placement", "updated_at"])


def is_slot_set(slot):
    days, start, end = slot
    return days != 0 and start != end


def active_slot_number_at(slots, moment):
    """moment（裝置所在地的時間）落在第幾個時段，1 起算；都不在時是 0。依序看，第一個符合的算數。"""
    minute_of_week = moment.weekday() * MINUTES_PER_DAY + moment.hour * 60 + moment.minute
    for number, slot in enumerate(slots, start=1):
        if not is_slot_set(slot):
            continue
        days, start, end = slot
        length = (end - start) * STEP_MINUTES
        if length <= 0:
            length += MINUTES_PER_DAY
        for day in range(DAYS_PER_WEEK):
            if not days & (1 << day):
                continue
            since_start = (minute_of_week - (day * MINUTES_PER_DAY + start * STEP_MINUTES)) % MINUTES_PER_WEEK
            if since_start < length:
                return number
    return 0


def shown_at(moment):
    """裝置在 moment 休眠的話會顯示什麼：{"by": SHOWN_*, "slot": 第幾個時段或 0, "fileNames": 會從哪幾張裡挑}。
    照配置的來源先後看：固定圖有設就是它；時段是現在落在的那一個、而且有桌布歸在它底下；都沒有就是一般桌布。"""
    current = layout()
    if current["mode"] not in MODES_SHOWING_WALLPAPERS:
        return {"by": SHOWN_BY_MODE, "slot": 0, "fileNames": []}

    def file_names_placed_at(placement):
        return list(WallpaperTab.objects.filter(placement=placement).order_by("display_order", "id").values_list("file_name", flat=True))

    for source in current["sources"]:
        if source == SOURCE_FIXED:
            if current["fixed"]:
                return {"by": SHOWN_FIXED, "slot": 0, "fileNames": [current["fixed"]]}
            continue
        slot_number = active_slot_number_at(current["slots"], moment)
        file_names = file_names_placed_at(slot_number) if slot_number else []
        if file_names:
            return {"by": SHOWN_SLOT, "slot": slot_number, "fileNames": file_names}
    file_names = file_names_placed_at(GENERAL_PLACEMENT)
    return {"by": SHOWN_GENERAL if file_names else SHOWN_NOTHING, "slot": 0, "fileNames": file_names}
