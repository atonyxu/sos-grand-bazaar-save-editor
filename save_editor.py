#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
牧场物语 风之繁华集市（STORY OF SEASONS: Grand Bazaar）存档修改器 — Flet 界面版
适用于 PC/Switch 版 Data0/Data1/Data2、SlotSystem*、System 存档文件。

文件格式（已逆向验证）：
  file = LE32(key) + XOR( raw_deflate( HMAC_SHA256(key=固定密钥, json) + utf8(json) ), MT19937(key) 低字节流 )

运行：
  python3 save_editor.py [存档目录]
"""

import os
import sys
import json
import hmac
import hashlib
import zlib
import struct
import random
import shutil
import time

import flet as ft

from item_data import ITEM_NAMES, item_name

try:
    from pypinyin import lazy_pinyin as _lazy_pinyin
except Exception:  # 未安装 pypinyin 时仍可启动，仅退回 ID/中文搜索
    _lazy_pinyin = None


# ---------------------------------------------------------------------------
# 存档编解码
# ---------------------------------------------------------------------------

HMAC_KEY = bytes.fromhex("67e5d0e9fd99c8")   # 固定 HMAC-SHA256 密钥（从游戏代码中提取）


class MT19937:
    """与游戏 BokuMono.Utility.RandomMT 一致的 MT19937 实现。"""

    def __init__(self, seed: int):
        self.mt = [0] * 624
        self.mt[0] = seed & 0xFFFFFFFF
        for i in range(1, 624):
            self.mt[i] = (0x6C078965 * (self.mt[i - 1] ^ (self.mt[i - 1] >> 30)) + i) & 0xFFFFFFFF
        self.index = 624

    def next(self) -> int:
        if self.index >= 624:
            for kk in range(624):
                y = (self.mt[kk] & 0x80000000) | (self.mt[(kk + 1) % 624] & 0x7FFFFFFF)
                self.mt[kk] = self.mt[(kk + 397) % 624] ^ (y >> 1) ^ (0x9908B0DF if (y & 1) else 0)
            self.index = 0
        y = self.mt[self.index]
        self.index += 1
        y ^= y >> 11
        y ^= (y << 7) & 0x9D2C5680
        y ^= (y << 15) & 0xEFC60000
        y ^= y >> 18
        return y & 0xFFFFFFFF


def _xor_mt(data: bytes, key: int) -> bytes:
    rng = MT19937(key)
    return bytes(b ^ (rng.next() & 0xFF) for b in data)


def _raw_deflate(data: bytes) -> bytes:
    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    return co.compress(data) + co.flush()


def _raw_inflate(data: bytes) -> bytes:
    do = zlib.decompressobj(-15)
    out = do.decompress(data) + do.flush()
    if not do.eof:
        raise ValueError("Deflate 数据不完整")
    return out


def decode_save(raw: bytes):
    """返回 (json_text, json_obj)。校验失败抛出 ValueError。"""
    if len(raw) < 44:
        raise ValueError("存档文件过短")
    key = struct.unpack_from("<I", raw, 0)[0]
    payload = _raw_inflate(_xor_mt(raw[4:], key))
    if len(payload) < 32:
        raise ValueError("解压后数据过短")
    digest, js = payload[:32], payload[32:]
    if hmac.new(HMAC_KEY, js, hashlib.sha256).digest() != digest:
        raise ValueError("HMAC 校验失败（格式不匹配或文件损坏）")
    text = js.decode("utf-8")
    return text, json.loads(text)


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def encode_save(obj) -> bytes:
    """把 json 对象编码回存档文件字节，并自动做一次解码自检。"""
    js = canonical_json(obj).encode("utf-8")
    digest = hmac.new(HMAC_KEY, js, hashlib.sha256).digest()
    compressed = _raw_deflate(digest + js)

    key = random.SystemRandom().getrandbits(32)
    raw = struct.pack("<I", key) + _xor_mt(compressed, key)

    # 自检：确保写出的文件一定能被本工具（以及同样算法的游戏）读回
    decode_save(raw)
    return raw


def decode_field_blob(raw):
    """解码 FieldSaveDatas 内的对象数据（LE32 种子 + MT19937 异或 + raw deflate JSON）。"""
    b = bytes(raw) if isinstance(raw, (list, tuple, bytearray, bytes)) else b""
    if len(b) < 4:
        raise ValueError("田地对象数据过短")
    key = struct.unpack_from("<I", b, 0)[0]
    comp = _xor_mt(b[4:], key)
    text = _raw_inflate(comp).decode("utf-8")
    return json.loads(text)


def encode_field_blob(obj) -> list:
    """把田地对象 JSON 编码为存档中的字节数组（与 decode_field_blob 互逆）。"""
    data = canonical_json(obj).encode("utf-8")
    comp = _raw_deflate(data)
    key = random.SystemRandom().getrandbits(32)
    raw = struct.pack("<I", key) + _xor_mt(comp, key)
    decode_field_blob(raw)
    return list(raw)


# ---------------------------------------------------------------------------
# 字段定义
# ---------------------------------------------------------------------------

SLOT_FIELDS = [
    # key, 标签, 类型, 说明
    ("PlayerName", "玩家名", "str", ""),
    ("FarmName", "牧场名", "str", ""),
    ("BazaarName", "集市店名", "str", ""),
    ("PlayerMoney", "金钱", "int", ""),
    ("PlayerHappyPoint", "快乐点数", "int", ""),
    ("BazaarSales", "集市销售额", "int", ""),
    ("PlayTime", "游玩时间", "int", "游戏内单位"),
    ("TotalSellShopPrice", "商店累计销售额", "int", ""),
    ("FaintCount", "晕倒次数", "int", ""),
    ("PlayerHP", "当前体力", "float", ""),
    ("PlayerMaxHP", "体力上限", "float", ""),
    ("PlayerBirthMonth", "生日(月)", "int", "1-12"),
    ("PlayerBirthDay", "生日(日)", "int", "1-31"),
    ("SaveDataSeed", "世界种子", "int", ""),
    ("PlayerGender", "性别 (0=男 1=女)", "int", ""),
    ("FishingOneDayAchievement", "钓鱼单日记录", "int", ""),
    ("InsectOneDayAchievement", "捕虫单日记录", "int", ""),
    ("FieldItemOneDayAchievement", "采集单日记录", "int", ""),
    ("CookingOneDayAchievement", "料理单日记录", "int", ""),
]

SLOT_BAZAAR_FIELDS = [
    ("maxPrice", "集市最高售价", "int"),
    ("DevelopLevel", "发展等级", "int"),
    ("TotalSalePrice", "累计销售额", "int"),
    ("EvaluateSalePrice", "本周评价销售额", "int"),
    ("ThisWeekTotalSalePrice", "本周总销售额", "int"),
    ("Reputation", "声望", "int"),
]

SOUND_VOLUME_FIELDS = [
    ("MasterVolume", "主音量 (0~1)"),
    ("VoiceVolume", "语音音量 (0~1)"),
    ("ResidentVoiceVolume", "居民语音音量 (0~1)"),
    ("ActionVoiceVolume", "动作语音音量 (0~1)"),
    ("BGMVolume", "BGM 音量 (0~1)"),
    ("SEVolume", "音效音量 (0~1)"),
]

GRAPHIC_BOOL_FIELDS = [
    ("EnableSSAO", "SSAO"),
    ("EnableDOF", "景深 (DOF)"),
    ("EnableAntiAliasing", "抗锯齿"),
]

DISPLAY_BOOL_FIELDS = [
    ("EnableVSync", "垂直同步 (VSync)"),
]

EMPTY_ITEM = {
    "ItemId": 0,
    "Stack": 0,
    "QualityValue": 0,
    "FreshnessValue": 0,
    "WrapId": 0,
    "IsAttachment": False,
    "DeckNumber": 0,
    "isInExhibitStorage": False,
    "IsPictureBookIcon": False,
}


def _parse_value(raw: str, typ: str, label: str):
    raw = (raw or "").strip()
    if typ == "int":
        try:
            val = int(raw)
        except Exception:
            raise ValueError(f"“{label}” 必须是整数")
        if val < -2147483648 or val > 2147483647:
            raise ValueError(f"“{label}” 超出 32 位整数范围")
        return val
    if typ == "float":
        try:
            val = float(raw)
        except Exception:
            raise ValueError(f"“{label}” 必须是数字")
        return val
    return raw


def _split_int_list(raw: str, label: str):
    """解析逗号 / 空格 / 换行分隔的整数列表。"""
    text = (raw or "").replace("，", ",").replace(";", ",").replace("；", ",")
    result = []
    for part in text.replace("\n", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            result.append(int(part))
        except Exception:
            raise ValueError(f"“{label}” 含有非整数项：{part}")
    return result


def _format_int_list(values) -> str:
    return ", ".join(str(v) for v in values) if isinstance(values, list) else ""



# ---------------------------------------------------------------------------
# Flet 界面辅助
# ---------------------------------------------------------------------------

def _get_screen_size():
    """返回主屏幕逻辑尺寸 (宽, 高)；无法获取时返回 (None, None)。"""
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        try:
            return root.winfo_screenwidth(), root.winfo_screenheight()
        finally:
            root.destroy()
    except Exception:
        return None, None

def _event_bool(event) -> bool:
    data = getattr(event, "data", None)
    if isinstance(data, bool):
        return data
    return bool(getattr(event.control, "value", False))


def _event_text(event) -> str:
    data = getattr(event, "data", None)
    if isinstance(data, str):
        return data
    value = getattr(event.control, "value", None)
    return value if isinstance(value, str) else ""


def section(title: str, controls, icon=None) -> ft.Container:
    """带标题和边框/圆角的分组卡片。"""
    title_row = ft.Row(
        spacing=6,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        controls=([ft.Icon(icon, size=18, color=ft.Colors.PRIMARY)] if icon else [])
        + [ft.Text(title, size=14, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY)],
    )
    inner = controls if isinstance(controls, list) else [controls]
    return ft.Container(
        padding=12,
        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        border_radius=10,
        content=ft.Column(
            spacing=10,
            controls=[
                title_row,
                ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                *inner,
            ],
        ),
    )


def wrap_row(controls) -> ft.Row:
    return ft.Row(
        controls=list(controls),
        wrap=True,
        spacing=12,
        run_spacing=10,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def build_tabs(tabs, contents, selected_index=0) -> ft.Tabs:
    """Flet 1.x 的 Tabs：TabBar + TabBarView。"""
    return ft.Tabs(
        length=len(contents),
        selected_index=selected_index,
        expand=True,
        content=ft.Column(
            expand=True,
            spacing=0,
            controls=[
                ft.TabBar(tabs=tabs, scrollable=True),
                ft.TabBarView(expand=True, controls=contents),
            ],
        ),
    )


class FieldBinder:
    """把 TextField / Checkbox 绑定到 key，并跟踪用户输入的新值。"""

    def _init_binder(self):
        self.fields = {}
        self._raw = {}
        self.bool_values = {}

    def bind_field(self, key, label, initial, width=170, **kwargs) -> ft.TextField:
        s = "" if initial is None else str(initial)
        tf = ft.TextField(
            label=label,
            value=s,
            width=width,
            dense=True,
            text_size=13,
            data=key,
            on_change=self._on_bound_change,
            **kwargs,
        )
        self.fields[key] = tf
        self._raw[key] = s
        return tf

    def bind_checkbox(self, key, label, initial) -> ft.Checkbox:
        self.bool_values[key] = bool(initial)

        def _changed(event, k=key):
            self.bool_values[k] = _event_bool(event)
            self._after_checkbox_change(k)

        return ft.Checkbox(label=label, value=bool(initial), on_change=_changed)

    def _after_checkbox_change(self, key):
        pass

    def _on_bound_change(self, event):
        key = event.control.data
        self._raw[key] = _event_text(event)
        self._after_field_change(key)

    def _after_field_change(self, key):
        pass

    def field_value(self, key) -> str:
        if key in self._raw:
            return self._raw[key]
        value = self.fields[key].value
        return "" if value is None else str(value)

    def set_field_value(self, key, value):
        s = "" if value is None else str(value)
        self._raw[key] = s
        self.fields[key].value = s


# ---------------------------------------------------------------------------
# 物品搜索（支持 ID / 中文 / 全拼 / 拼音首字母 / 拼音子序列）
# ---------------------------------------------------------------------------

_ITEM_SEARCH_INDEX = None


def _normalize_search_text(text: str) -> str:
    return "".join(ch for ch in (text or "").lower() if ch.isalnum())


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle or not haystack:
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _get_item_search_index():
    global _ITEM_SEARCH_INDEX
    if _ITEM_SEARCH_INDEX is not None:
        return _ITEM_SEARCH_INDEX
    entries = []
    for iid, name in sorted(ITEM_NAMES.items()):
        full = ""
        initials = ""
        if _lazy_pinyin is not None:
            try:
                syllables = [s for s in _lazy_pinyin(name, errors="default") if s]
                full = _normalize_search_text("".join(syllables))
                initials = "".join(s[0] for s in syllables if s[0].isalnum()).lower()
            except Exception:
                full = ""
                initials = ""
        entries.append({
            "id": iid,
            "name": name,
            "name_lower": name.lower(),
            "name_norm": _normalize_search_text(name),
            "full": full,
            "initials": initials,
        })
    _ITEM_SEARCH_INDEX = entries
    return entries


def search_item_entries(query: str):
    """按匹配优先级返回 [(item_id, name), ...]。
    支持：精确/前缀/包含 ID、中文名包含、全拼（caomei）、首字母（cm）、全拼子序列。
    """
    raw = (query or "").strip().lower()
    entries = _get_item_search_index()
    if not raw:
        return [(e["id"], e["name"]) for e in entries]
    q = _normalize_search_text(raw)
    if not q:
        return []
    scored = []
    for e in entries:
        iid = str(e["id"])
        name_lower = e["name_lower"]
        full = e["full"]
        initials = e["initials"]
        if raw == iid:
            score = 0
        elif iid.startswith(raw):
            score = 1
        elif raw in iid:
            score = 2
        elif raw in name_lower:
            score = 3 if name_lower.startswith(raw) else 4
        elif q in e["name_norm"]:
            score = 5 if e["name_norm"].startswith(q) else 6
        elif full and full == q:
            score = 7
        elif full and full.startswith(q):
            score = 8
        elif full and q in full:
            score = 9
        elif initials and initials == q:
            score = 10
        elif initials and initials.startswith(q):
            score = 11
        elif initials and q in initials:
            score = 12
        elif full and _is_subsequence(q, full):
            score = 13
        else:
            continue
        scored.append((score, e["id"], e["name"]))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [(iid, name) for _score, iid, name in scored]


# ---------------------------------------------------------------------------
# 物品选择对话框
# ---------------------------------------------------------------------------

class ItemPickerDialog:
    MAX_DISPLAY = 600

    def __init__(self, page: ft.Page, initial_id, on_pick):
        self.page = page
        self.on_pick = on_pick
        self.items = sorted(ITEM_NAMES.items())
        self.filtered = []
        self._query = ""
        self.selected_id = initial_id if initial_id in ITEM_NAMES else None

        hint = "输入物品 ID、中文名、拼音或首字母搜索"
        if _lazy_pinyin is None:
            hint = "输入物品 ID 或中文名搜索（未安装 pypinyin，拼音搜索不可用）"
        self.search_field = ft.TextField(
            hint_text=hint,
            prefix_icon=ft.Icons.SEARCH,
            dense=True,
            autofocus=True,
            expand=True,
            on_change=self._on_search_change,
            on_submit=self._on_search_submit,
        )
        self.count_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)

        self.dialog = ft.AlertDialog(
            modal=True,
            title=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.SEARCH, size=20, color=ft.Colors.PRIMARY),
                    ft.Text("选择物品", size=18, weight=ft.FontWeight.W_600),
                ],
            ),
            content=ft.Container(
                width=760,
                height=520,
                content=ft.Column(
                    spacing=8,
                    controls=[
                        self.search_field,
                        self.count_text,
                        ft.Container(
                            expand=True,
                            padding=2,
                            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                            border_radius=8,
                            clip_behavior=ft.ClipBehavior.HARD_EDGE,
                            content=self.list_view,
                        ),
                    ],
                ),
            ),
            actions=[
                ft.TextButton(content="取消", on_click=lambda e: self.page.pop_dialog()),
                ft.FilledButton(content="确定", on_click=lambda e: self._confirm()),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self._render(refresh=False)

    def open(self):
        self.page.show_dialog(self.dialog)

    def _on_search_change(self, event):
        self._query = _event_text(event)
        self._render(refresh=True)

    def _on_search_submit(self, event):
        self._query = _event_text(event)
        self._render(refresh=False)
        self._confirm()

    def _render(self, refresh=True):
        q = self._query.strip().lower()
        # 展示顺序固定按物品序号（ID）从小到大；双列按 左→右、下一行 左→右 排列
        self.filtered = sorted(search_item_entries(self._query), key=lambda item: item[0])
        valid_ids = {iid for iid, _ in self.filtered}
        if self.selected_id not in valid_ids:
            self.selected_id = self.filtered[0][0] if self.filtered else None

        def make_cell(iid, name):
            selected = (iid == self.selected_id)
            return ft.Container(
                expand=True,
                padding=ft.Padding.symmetric(horizontal=8, vertical=5),
                border_radius=6,
                bgcolor=ft.Colors.SECONDARY_CONTAINER if selected else None,
                on_click=lambda e, i=iid: self._select(i),
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text(
                            f"{iid}",
                            width=66,
                            size=13,
                            font_family="Menlo",
                            color=ft.Colors.PRIMARY if selected else ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        ft.Text(
                            name,
                            expand=True,
                            size=13,
                            weight=ft.FontWeight.W_600 if selected else ft.FontWeight.NORMAL,
                            no_wrap=True,
                            overflow=ft.TextOverflow.ELLIPSIS,
                        ),
                    ],
                ),
            )

        rows = []
        visible_items = self.filtered[:self.MAX_DISPLAY]
        for pos in range(0, len(visible_items), 2):
            pair = visible_items[pos:pos + 2]
            cells = [make_cell(iid, name) for iid, name in pair]
            if len(cells) == 1:
                cells.append(ft.Container(expand=True))
            rows.append(
                ft.Row(
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=cells,
                )
            )
        if not rows:
            rows = [ft.Container(padding=16, content=ft.Text("没有匹配的物品", color=ft.Colors.ON_SURFACE_VARIANT))]
        self.list_view.controls = rows

        extra = ""
        if len(self.filtered) > self.MAX_DISPLAY:
            extra = f"，仅显示前 {self.MAX_DISPLAY} 项，请输入关键字缩小范围"
        if q:
            self.count_text.value = f"共匹配 {len(self.filtered)} 项{extra}"
        else:
            self.count_text.value = f"共 {len(self.filtered)} 种物品{extra}"
        if refresh:
            self.page.update()

    def _select(self, iid):
        self.selected_id = iid
        self._render(refresh=True)

    def _confirm(self):
        iid = self.selected_id
        self.page.pop_dialog()
        if iid is not None:
            self.on_pick(iid)


# ---------------------------------------------------------------------------
# 物品栏编辑器（背包 / 仓库）
# ---------------------------------------------------------------------------

class ItemListEditor(FieldBinder):
    COL_IDX = 56
    COL_ID = 88
    COL_NUM = 68

    def __init__(self, app, filename, title_text, items, show_empty_default=False, tab_name=None, tab: ft.Tab = None):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.title_text = title_text
        self.tab_name = tab_name or title_text
        self.tab = tab
        self.items = items if isinstance(items, list) else []
        self.show_empty = bool(show_empty_default)
        self.selected_idx = None
        self.row_controls = {}
        self.checked = set()
        self._query = ""
        self._build()
        self.refresh_tree()

    # ---------- 构建 ----------
    def _col_header(self, text, width=None, expand=False, align=None):
        return ft.Text(
            text,
            width=width,
            expand=expand,
            size=12,
            weight=ft.FontWeight.W_600,
            color=ft.Colors.ON_SURFACE_VARIANT,
            text_align=align,
        )

    def _build(self):
        self.header_label = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        self.show_empty_cb = ft.Checkbox(
            label="显示空槽位",
            value=self.show_empty,
            on_change=self._on_toggle_empty,
        )
        top_bar = ft.Row(
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
            controls=[self.header_label, ft.Container(expand=True), self.show_empty_cb],
        )

        self.select_all_cb = ft.Checkbox(
            value=False,
            width=32,
            tooltip="全选当前列表中有内容的物品",
            on_change=self._on_select_all_change,
        )
        header_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(width=32, alignment=ft.Alignment.CENTER, content=self.select_all_cb),
                    self._col_header("槽位", width=self.COL_IDX),
                    self._col_header("物品ID", width=self.COL_ID),
                    self._col_header("名称", expand=True),
                    self._col_header("数量", width=self.COL_NUM, align=ft.TextAlign.RIGHT),
                    self._col_header("品质", width=self.COL_NUM, align=ft.TextAlign.RIGHT),
                    self._col_header("新鲜度", width=self.COL_NUM, align=ft.TextAlign.RIGHT),
                    self._col_header("包装", width=self.COL_NUM, align=ft.TextAlign.RIGHT),
                ],
            ),
        )
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)
        table = ft.Container(
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    header_row,
                    ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                    self.list_view,
                ],
            ),
        )

        self.cur_label = ft.Text("请选择上方一行物品进行编辑", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.name_field = ft.TextField(
            label="名称",
            value="",
            width=230,
            dense=True,
            text_size=13,
            read_only=True,
        )

        row1 = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self.bind_field("item_id", "物品ID", "", width=110),
                self.name_field,
                ft.OutlinedButton(content="选择物品...", icon=ft.Icons.SEARCH, on_click=self._open_picker),
                ft.FilledTonalButton(content="应用到所选格", icon=ft.Icons.CHECK, on_click=self._apply_item),
                ft.OutlinedButton(content="清空所选格", icon=ft.Icons.DELETE_OUTLINE, on_click=self._clear_selected),
            ],
        )
        row2 = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self.bind_field("stack", "数量", "1", width=90),
                self.bind_field("quality", "品质", "0", width=90),
                self.bind_field("fresh", "新鲜度", "0", width=90),
                self.bind_field("wrap", "包装", "0", width=90),
                ft.TextButton(content="数量设 99", on_click=self._set_stack_99),
                ft.TextButton(content="品质设 100", on_click=self._set_quality_100),
                ft.TextButton(content="新鲜度设 100", on_click=self._set_fresh_100),
                ft.TextButton(content="新鲜度设 -1", on_click=self._set_fresh_neg1),
                ft.OutlinedButton(content="放入第一个空槽", icon=ft.Icons.ADD, on_click=self._put_first_empty),
            ],
        )
        batch_row = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Text("批量设置勾选物品：", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY),
                self.bind_field("batch_stack", "数量", "99", width=90),
                self.bind_field("batch_fresh", "新鲜度（默认 -1）", "-1", width=135),
                self.bind_field("batch_quality", "品质", "100", width=90),
                ft.FilledTonalButton(content="应用到勾选物品", icon=ft.Icons.CHECKLIST, on_click=self._apply_batch),
                ft.TextButton(content="清除勾选", on_click=self._clear_checks),
            ],
        )
        form = ft.Container(
            padding=12,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            content=ft.Column(
                spacing=8,
                controls=[self.cur_label, row1, row2, ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT), batch_row],
            ),
        )
        hint = ft.Text(
            "提示：物品ID 或数量设为 0 并应用即清空该格；空槽位需勾选“显示空槽位”后才能选中查看。"
            "列表左侧勾选后可批量设置数量/品质/新鲜度，“全选”只选择当前有内容的物品。",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        self.view = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[top_bar, table, form, hint],
            ),
        )

    # ---------- 字段输入联动 ----------
    def _after_field_change(self, key):
        if key == "item_id":
            self.name_field.value = self._name_for_raw(self.field_value("item_id"))
            self.name_field.update()

    @staticmethod
    def _name_for_raw(raw):
        try:
            iid = int((raw or "").strip())
        except Exception:
            return "（请输入数字ID）"
        return item_name(iid) if iid else "（空）"

    def _set_stack_99(self, event=None):
        self.set_field_value("stack", "99")
        self.page.update()

    def _set_quality_100(self, event=None):
        self.set_field_value("quality", "100")
        self.page.update()

    def _set_fresh_100(self, event=None):
        self.set_field_value("fresh", "100")
        self.page.update()

    def _set_fresh_neg1(self, event=None):
        self.set_field_value("fresh", "-1")
        self.page.update()

    # ---------- 列表渲染 ----------
    def _visible_indices(self):
        for i, it in enumerate(self.items):
            if not isinstance(it, dict):
                continue
            if self.show_empty or int(it.get("ItemId", 0) or 0) != 0:
                yield i

    def _make_row(self, i, it):
        iid = int(it.get("ItemId", 0) or 0)
        check_cb = ft.Checkbox(
            value=(i in self.checked),
            width=32,
            on_change=lambda e, idx=i: self._on_row_check(idx, e),
        )
        idx_txt = ft.Text(str(i), width=self.COL_IDX, size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        id_txt = ft.Text(str(iid), width=self.COL_ID, size=13, font_family="Menlo")
        name_txt = ft.Text(
            item_name(iid) if iid else "",
            expand=True,
            size=13,
            no_wrap=True,
            overflow=ft.TextOverflow.ELLIPSIS,
        )
        stack_txt = ft.Text(str(it.get("Stack", 0)), width=self.COL_NUM, size=13, text_align=ft.TextAlign.RIGHT)
        quality_txt = ft.Text(str(it.get("QualityValue", 0)), width=self.COL_NUM, size=13, text_align=ft.TextAlign.RIGHT)
        fresh_txt = ft.Text(str(it.get("FreshnessValue", 0)), width=self.COL_NUM, size=13, text_align=ft.TextAlign.RIGHT)
        wrap_txt = ft.Text(str(it.get("WrapId", 0)), width=self.COL_NUM, size=13, text_align=ft.TextAlign.RIGHT)
        row = ft.Container(
            data=i,
            padding=ft.Padding.symmetric(horizontal=8, vertical=4),
            border_radius=6,
            bgcolor=ft.Colors.SECONDARY_CONTAINER if i == self.selected_idx else None,
            on_click=self._on_row_click,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Container(width=32, alignment=ft.Alignment.CENTER, content=check_cb),
                    idx_txt, id_txt, name_txt, stack_txt, quality_txt, fresh_txt, wrap_txt,
                ],
            ),
        )
        self.row_controls[i] = {
            "row": row,
            "check": check_cb,
            "id": id_txt,
            "name": name_txt,
            "stack": stack_txt,
            "quality": quality_txt,
            "fresh": fresh_txt,
            "wrap": wrap_txt,
        }
        return row

    def _rebuild_rows(self):
        self.checked = {
            i for i in self.checked
            if 0 <= i < len(self.items)
            and isinstance(self.items[i], dict)
            and int(self.items[i].get("ItemId", 0) or 0) != 0
        }
        self.row_controls = {}
        rows = []
        for i in self._visible_indices():
            it = self.items[i]
            if isinstance(it, dict):
                rows.append(self._make_row(i, it))
        self.list_view.controls = rows
        self._sync_select_all()

    def _update_row_visual(self, i):
        refs = self.row_controls.get(i)
        if not refs or not (0 <= i < len(self.items)) or not isinstance(self.items[i], dict):
            return
        it = self.items[i]
        iid = int(it.get("ItemId", 0) or 0)
        refs["id"].value = str(iid)
        refs["name"].value = item_name(iid) if iid else ""
        refs["stack"].value = str(it.get("Stack", 0))
        refs["quality"].value = str(it.get("QualityValue", 0))
        refs["fresh"].value = str(it.get("FreshnessValue", 0))
        refs["wrap"].value = str(it.get("WrapId", 0))

    def _update_counts(self):
        nonempty = sum(
            1 for it in self.items
            if isinstance(it, dict) and int(it.get("ItemId", 0) or 0) != 0
        )
        checked_n = len(self.checked)
        checked_part = f"，已勾选 {checked_n} 格" if checked_n else ""
        self.header_label.value = f"{self.title_text}（共 {len(self.items)} 格，有物品 {nonempty} 格{checked_part}）"
        if self.tab is not None:
            self.tab.label = f"{self.tab_name} ({nonempty}/{len(self.items)})"

    def refresh_tree(self):
        self._rebuild_rows()
        self._update_counts()

    def _load_item_into_form(self, idx):
        it = self.items[idx]
        iid = int(it.get("ItemId", 0) or 0)
        self.set_field_value("item_id", iid)
        self.name_field.value = item_name(iid) if iid else "（空）"
        self.set_field_value("stack", it.get("Stack", 0))
        self.set_field_value("quality", it.get("QualityValue", 0))
        self.set_field_value("fresh", it.get("FreshnessValue", 0))
        self.set_field_value("wrap", it.get("WrapId", 0))
        self.cur_label.value = f"当前编辑：第 {idx} 格，物品 {iid} {item_name(iid)}"

    def _select_index(self, idx, refresh=True):
        if not (0 <= idx < len(self.items)) or not isinstance(self.items[idx], dict):
            return
        prev = self.selected_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_idx = idx
        if idx in self.row_controls:
            self.row_controls[idx]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
        self._load_item_into_form(idx)
        if refresh:
            self.page.update()

    def _on_row_click(self, event):
        self._select_index(event.control.data)

    def _on_toggle_empty(self, event):
        self.show_empty = _event_bool(event)
        self.refresh_tree()
        self.page.update()

    def _visible_nonempty(self):
        return [
            i for i in self._visible_indices()
            if isinstance(self.items[i], dict) and int(self.items[i].get("ItemId", 0) or 0) != 0
        ]

    def _sync_select_all(self):
        if not hasattr(self, "select_all_cb"):
            return
        candidates = set(self._visible_nonempty())
        self.select_all_cb.value = bool(candidates) and candidates.issubset(self.checked)

    def _on_select_all_change(self, event):
        checked = _event_bool(event)
        if checked:
            self.checked = set(self._visible_nonempty())
        else:
            self.checked.clear()
        for i, refs in self.row_controls.items():
            refs["check"].value = i in self.checked
        self._sync_select_all()
        self._update_counts()
        self.page.update()

    def _on_row_check(self, idx, event):
        if _event_bool(event):
            self.checked.add(idx)
        else:
            self.checked.discard(idx)
        self._sync_select_all()
        self._update_counts()
        self.page.update()

    def _clear_checks(self, event=None):
        self.checked.clear()
        for refs in self.row_controls.values():
            refs["check"].value = False
        self._sync_select_all()
        self._update_counts()
        self.page.update()

    def _apply_batch(self, event=None):
        try:
            stack = _parse_value(self.field_value("batch_stack"), "int", "批量数量")
            fresh = _parse_value(self.field_value("batch_fresh"), "int", "批量新鲜度")
            quality = _parse_value(self.field_value("batch_quality"), "int", "批量品质")
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)
            return
        if stack <= 0:
            self.app.show_message("输入错误", "批量数量必须大于 0", error=True)
            return
        if quality < 0:
            self.app.show_message("输入错误", "批量品质不能为负数", error=True)
            return
        targets = [
            i for i in sorted(self.checked)
            if 0 <= i < len(self.items)
            and isinstance(self.items[i], dict)
            and int(self.items[i].get("ItemId", 0) or 0) != 0
        ]
        if not targets:
            self.app.show_message("提示", "请先勾选至少一个含物品的槽位")
            return
        for i in targets:
            it = self.items[i]
            for k, v in EMPTY_ITEM.items():
                it.setdefault(k, v)
            it["Stack"] = stack
            it["QualityValue"] = quality
            it["FreshnessValue"] = fresh
        self.checked.clear()
        self._rebuild_rows()
        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.items):
            self._load_item_into_form(self.selected_idx)
        self._update_counts()
        self.page.update()
        self.app.set_status(
            f"{self.filename}: 已批量修改 {len(targets)} 个物品"
            f"（数量 {stack} / 新鲜度 {fresh} / 品质 {quality}，尚未保存到磁盘）"
        )

    # ---------- 表单解析与写入 ----------
    def _parse_form(self):
        item_id = _parse_value(self.field_value("item_id"), "int", "物品ID")
        stack = _parse_value(self.field_value("stack"), "int", "数量")
        quality = _parse_value(self.field_value("quality"), "int", "品质")
        fresh = _parse_value(self.field_value("fresh"), "int", "新鲜度")
        wrap = _parse_value(self.field_value("wrap"), "int", "包装")
        if item_id < 0:
            raise ValueError("“物品ID” 不能为负数")
        if stack < 0:
            raise ValueError("“数量” 不能为负数")
        if wrap < 0:
            raise ValueError("“包装” 不能为负数")
        return item_id, stack, quality, fresh, wrap

    def _write_item(self, idx, parsed):
        it = self.items[idx]
        item_id, stack, quality, fresh, wrap = parsed
        for k, v in EMPTY_ITEM.items():
            it.setdefault(k, v)
        if item_id == 0 or stack == 0:
            it.update(EMPTY_ITEM)
            return True
        it["ItemId"] = item_id
        it["Stack"] = stack
        it["QualityValue"] = quality
        it["FreshnessValue"] = fresh
        it["WrapId"] = wrap
        return False

    # ---------- 按钮操作 ----------
    def _open_picker(self, event=None):
        initial = None
        try:
            initial = int(self.field_value("item_id").strip())
        except Exception:
            pass

        def on_pick(iid):
            self.set_field_value("item_id", iid)
            self.name_field.value = item_name(iid)
            cur_stack = self.field_value("stack").strip()
            if not cur_stack or cur_stack == "0":
                self.set_field_value("stack", "1")
            self.page.update()

        ItemPickerDialog(self.page, initial, on_pick).open()

    def _apply_item(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先在列表中选择一个物品格")
            return
        idx = self.selected_idx
        try:
            parsed = self._parse_form()
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)
            return
        cleared = self._write_item(idx, parsed)
        if cleared:
            self.checked.discard(idx)
        if cleared and not self.show_empty:
            self.selected_idx = None
            self._rebuild_rows()
            self._update_counts()
            self.cur_label.value = f"已清空第 {idx} 格"
        else:
            self._update_row_visual(idx)
            self._load_item_into_form(idx)
            self._update_counts()
        self.page.update()
        action = "已清空" if cleared else "已修改"
        self.app.set_status(f"{self.filename}: {action}第 {idx} 格（尚未保存到磁盘）")

    def _clear_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先在列表中选择一个物品格")
            return
        idx = self.selected_idx
        self.items[idx].update(EMPTY_ITEM)
        self.checked.discard(idx)
        if not self.show_empty:
            self.selected_idx = None
            self._rebuild_rows()
        else:
            self._update_row_visual(idx)
            self._load_item_into_form(idx)
        self._update_counts()
        self.cur_label.value = f"已清空第 {idx} 格"
        self.page.update()
        self.app.set_status(f"{self.filename}: 已清空第 {idx} 格（尚未保存到磁盘）")

    def _put_first_empty(self, event=None):
        try:
            parsed = self._parse_form()
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)
            return
        if parsed[0] <= 0 or parsed[1] <= 0:
            self.app.show_message("提示", "请填写大于 0 的物品ID和数量")
            return
        target = None
        for i, it in enumerate(self.items):
            if isinstance(it, dict) and int(it.get("ItemId", 0) or 0) == 0:
                target = i
                break
        if target is None:
            self.app.show_message("提示", "没有空槽位了")
            return
        self._write_item(target, parsed)
        prev = self.selected_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_idx = target
        if target in self.row_controls:
            self.row_controls[target]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
            self._update_row_visual(target)
        self._load_item_into_form(target)
        self._update_counts()
        self.page.update()
        self.app.set_status(f"{self.filename}: 已把物品放入第 {target} 格（尚未保存到磁盘）")


# ---------------------------------------------------------------------------
# 通用 UI 小组件
# ---------------------------------------------------------------------------

def _hint_card(text, icon=ft.Icons.INFO_OUTLINE):
    return ft.Container(
        padding=10,
        border_radius=8,
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        content=ft.Row(
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(icon, size=16, color=ft.Colors.PRIMARY),
                ft.Text(text, size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
            ],
        ),
    )


def _empty_placeholder(icon, title, subtitle):
    return ft.Container(
        padding=24,
        alignment=ft.Alignment.CENTER,
        content=ft.Column(
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=6,
            controls=[
                ft.Icon(icon, size=36, color=ft.Colors.ON_SURFACE_VARIANT),
                ft.Text(title, size=14, weight=ft.FontWeight.W_600),
                ft.Text(subtitle, size=12, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER),
            ],
        ),
    )


def _selectable_panel(content, selected=False, padding=10):
    return ft.Container(
        padding=padding,
        border=ft.Border.all(1, ft.Colors.PRIMARY if selected else ft.Colors.OUTLINE_VARIANT),
        border_radius=8,
        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
        content=content,
    )


# ---------------------------------------------------------------------------
# NPC 好感编辑器（LikeabilityData）
# ---------------------------------------------------------------------------

class LikeabilityEditor(FieldBinder):
    COL_ID = 90
    COL_NUM = 96
    COL_STATE = 86

    FIELDS = [
        ("Point", "当前好感点数 Point"),
        ("PresentCount", "礼物数量 PresentCount"),
        ("FestivalPresentCount", "节日礼物数 FestivalPresentCount"),
        ("TotalPresentCount", "累计礼物数 TotalPresentCount"),
        ("TalkCount", "对话次数 TalkCount"),
        ("CapDayTick", "CapDayTick"),
    ]
    VISIBLE_COLS = ["Point", "PresentCount", "TalkCount"]

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        ld = self.user.get("LikeabilityData")
        self.data = ld if isinstance(ld, dict) else {}
        entries = self.data.get("LikeabilityDatas")
        self.entries = entries if isinstance(entries, list) else []
        self._orig_values = [
            dict(e.get("Value")) if isinstance(e, dict) and isinstance(e.get("Value"), dict) else {}
            for e in self.entries
        ]
        self.selected_idx = None
        self.row_controls = {}
        self._query = ""
        self._only_active = False
        self._build()
        self._rebuild_rows()
        self._update_summary()
        self._refresh_dirty_ui()

    def _build(self):
        self.summary_text = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.FAVORITE, color=ft.Colors.PRIMARY, size=20),
                ft.Text("NPC 好感", size=16, weight=ft.FontWeight.BOLD),
                self.summary_text,
            ],
        )

        # --- 左侧：筛选 + 列表 ---
        self.search_field = ft.TextField(
            hint_text="按 CharaId 搜索",
            prefix_icon=ft.Icons.SEARCH,
            width=190,
            dense=True,
            text_size=13,
            on_change=self._on_search_change,
        )
        self.active_filter = ft.Checkbox(
            label="只看有好感的角色",
            value=False,
            on_change=self._on_filter_change,
        )
        toolbar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[self.search_field, self.active_filter],
        )

        header_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text("CharaId", width=self.COL_ID, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("好感", width=self.COL_NUM, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("礼物", width=self.COL_NUM, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("对话", width=self.COL_NUM, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("状态", width=self.COL_STATE, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                ],
            ),
        )
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)
        table = ft.Container(
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    header_row,
                    ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                    self.list_view,
                ],
            ),
        )
        left = ft.Column(
            expand=True,
            spacing=8,
            controls=[toolbar, table],
        )

        # --- 右侧：婚约 + 选中角色编辑 ---
        partner_fields = [
            self.bind_field("PartnerCharaId", "结婚对象 CharaId", self.data.get("PartnerCharaId", 0), width=165),
            self.bind_field("FianceCharaId", "婚约对象 CharaId", self.data.get("FianceCharaId", 0), width=165),
        ]
        partner_section = section("婚约 / 结婚对象", [wrap_row(partner_fields)], icon=ft.Icons.FAVORITE)

        self.detail_title = ft.Text("请选择角色", size=15, weight=ft.FontWeight.BOLD)
        self.detail_sub = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.form_fields = [
            self.bind_field(key, label, 0, width=170)
            for key, label in self.FIELDS
        ]
        self.dirty_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.apply_btn = ft.FilledButton(content="应用修改", icon=ft.Icons.CHECK, on_click=self._apply_selected)
        self.revert_btn = ft.OutlinedButton(content="还原输入", icon=ft.Icons.UNDO, on_click=self._revert_selected)
        self.detail_placeholder = _empty_placeholder(
            ft.Icons.TOUCH_APP,
            "从左侧列表选择一位角色",
            "选中后在这里编辑好感数据，点击“应用修改”写入内存，再点顶部“保存修改”写盘。",
        )
        self.detail_body = ft.Column(
            visible=False,
            spacing=10,
            controls=[
                ft.Column(spacing=2, controls=[self.detail_title, self.detail_sub]),
                wrap_row(self.form_fields),
                wrap_row([
                    self.apply_btn,
                    self.revert_btn,
                    self.dirty_text,
                ]),
            ],
        )
        detail_host = _selectable_panel(
            ft.Column(spacing=10, controls=[self.detail_placeholder, self.detail_body]),
            padding=12,
        )
        right = ft.Container(
            width=390,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                controls=[partner_section, detail_host],
            ),
        )

        main = ft.Row(
            expand=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[left, right],
        )
        hint = _hint_card(
            "左侧列表展示 CharaId 与核心数值；切换角色时会自动应用已修改的输入。"
            "好感点数为游戏内 Point，礼物/对话计数用于记录统计。"
        )
        self.view = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[top_bar, hint, main],
            ),
        )

    # ---------- 列表 ----------
    def _visible_indices(self):
        q = (self._query or "").strip().lower()
        for i, entry in enumerate(self.entries):
            if not isinstance(entry, dict):
                continue
            cid = entry.get("CharaId", 0)
            if q and q not in str(cid).lower():
                continue
            val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
            if self._only_active and int(val.get("Point", 0) or 0) <= 0:
                continue
            yield i

    def _update_summary(self):
        visible = list(self._visible_indices())
        changed = 0
        for i, entry in enumerate(self.entries):
            if not isinstance(entry, dict):
                continue
            val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
            if i < len(self._orig_values) and val != self._orig_values[i]:
                changed += 1
        self.entry_count = len(self.entries)
        self.summary_text.value = f"共 {len(self.entries)} 位角色 · 显示 {len(visible)} 位 · 已修改 {changed} 位"
        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.entries):
            self.detail_sub.value = f"CharaId {self.entries[self.selected_idx].get('CharaId', 0)} · 第 {self.selected_idx + 1} 项"
        else:
            self.detail_sub.value = ""

    def _rebuild_rows(self):
        self.row_controls = {}
        rows = []
        for i in self._visible_indices():
            rows.append(self._make_row(i, self.entries[i]))
        self.list_view.controls = rows

    def _make_row(self, i, entry):
        cid = entry.get("CharaId", 0)
        val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
        cid_txt = ft.Text(str(cid), width=self.COL_ID, size=13, font_family="Menlo")
        cells = {}
        for col in self.VISIBLE_COLS:
            cells[col] = ft.Text(str(val.get(col, 0)), width=self.COL_NUM, size=13, text_align=ft.TextAlign.RIGHT)
        state_txt = ft.Text("", width=self.COL_STATE, size=12, text_align=ft.TextAlign.RIGHT, color=ft.Colors.TERTIARY)
        row = ft.Container(
            data=i,
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            border_radius=6,
            bgcolor=ft.Colors.SECONDARY_CONTAINER if i == self.selected_idx else None,
            on_click=self._on_row_click,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[cid_txt, *[cells[c] for c in self.VISIBLE_COLS], state_txt],
            ),
        )
        self.row_controls[i] = {"row": row, "cells": cells, "state": state_txt}
        if i < len(self._orig_values) and val != self._orig_values[i]:
            state_txt.value = "● 已改"
        return row

    def _refresh_row(self, idx):
        refs = self.row_controls.get(idx)
        if not refs or not (0 <= idx < len(self.entries)):
            return
        entry = self.entries[idx]
        val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
        for col, txt in refs["cells"].items():
            txt.value = str(val.get(col, 0))
        changed = idx < len(self._orig_values) and val != self._orig_values[idx]
        refs["state"].value = "● 已改" if changed else ""
        if idx == self.selected_idx:
            self._update_summary()

    # ---------- 选择与表单 ----------
    def _on_row_click(self, event):
        self._request_select(event.control.data)

    def _on_search_change(self, event):
        self._query = _event_text(event)
        self._rebuild_rows()
        self._update_summary()
        self.page.update()

    def _on_filter_change(self, event):
        self._only_active = _event_bool(event)
        self._rebuild_rows()
        self._update_summary()
        self.page.update()

    def _is_dirty(self):
        if self.selected_idx is None or not (0 <= self.selected_idx < len(self.entries)):
            return False
        entry = self.entries[self.selected_idx]
        if not isinstance(entry, dict):
            return False
        val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
        for key, _label in self.FIELDS:
            if (self.field_value(key) or "").strip() != str(val.get(key, 0)):
                return True
        return False

    def _refresh_dirty_ui(self):
        if self.selected_idx is None:
            self.dirty_text.value = ""
            self.apply_btn.disabled = True
            return
        dirty = self._is_dirty()
        self.dirty_text.value = "● 有未应用的修改" if dirty else "已与存档一致"
        self.dirty_text.color = ft.Colors.ERROR if dirty else ft.Colors.ON_SURFACE_VARIANT
        self.apply_btn.disabled = not dirty

    def _after_field_change(self, key):
        if key in self.fields:
            self._refresh_dirty_ui()
            try:
                self.dirty_text.update()
                self.apply_btn.update()
            except Exception:
                pass

    def _select_index(self, idx):
        if not (0 <= idx < len(self.entries)) or not isinstance(self.entries[idx], dict):
            return
        prev = self.selected_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_idx = idx
        self.row_controls[idx]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
        entry = self.entries[idx]
        val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
        for key, _label in self.FIELDS:
            self.set_field_value(key, val.get(key, 0))
        self.detail_placeholder.visible = False
        self.detail_body.visible = True
        self.detail_title.value = f"CharaId {entry.get('CharaId', 0)}"
        self._update_summary()
        self._refresh_dirty_ui()
        self.page.update()

    def _request_select(self, idx):
        if idx == self.selected_idx:
            return
        if self.selected_idx is not None and self._is_dirty():
            try:
                self._apply_to_selected(silent=True)
            except ValueError as exc:
                self.app.show_message("输入错误", str(exc), error=True)
                return
        self._select_index(idx)

    def _parse_fields(self):
        values = {}
        for key, label in self.FIELDS:
            values[key] = _parse_value(self.field_value(key), "int", f"{self.filename} {label}")
        return values

    def _apply_to_selected(self, silent=False):
        if self.selected_idx is None:
            if not silent:
                self.app.show_message("提示", "请先从左侧列表选择一位角色")
            return
        idx = self.selected_idx
        entry = self.entries[idx]
        values = self._parse_fields()
        if not isinstance(entry.get("Value"), dict):
            entry["Value"] = {}
        entry["Value"].update(values)
        self._refresh_row(idx)
        self._update_summary()
        self._refresh_dirty_ui()
        if not silent:
            self.page.update()
            self.app.set_status(f"{self.filename}: 已修改 CharaId {entry.get('CharaId', 0)} 的好感数据（尚未保存到磁盘）")

    def _apply_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先从左侧列表选择一位角色")
            return
        try:
            self._apply_to_selected(silent=False)
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)

    def _revert_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先从左侧列表选择一位角色")
            return
        entry = self.entries[self.selected_idx]
        val = entry.get("Value") if isinstance(entry.get("Value"), dict) else {}
        for key, _label in self.FIELDS:
            self.set_field_value(key, val.get(key, 0))
        self._refresh_dirty_ui()
        self.page.update()
        self.app.set_status(f"{self.filename}: 已还原 CharaId {entry.get('CharaId', 0)} 的输入")

    def collect(self):
        if self.selected_idx is not None and self._is_dirty():
            self._apply_to_selected(silent=True)
        if not self.data:
            return
        for key in ("PartnerCharaId", "FianceCharaId"):
            if key in self.fields:
                self.data[key] = _parse_value(self.field_value(key), "int", f"{self.filename} {key}")


# ---------------------------------------------------------------------------
# 动物编辑器（FarmAnimalData / PetAnimalData）
# ---------------------------------------------------------------------------

class AnimalEditor(FieldBinder):
    FARM_FIELDS = [
        ("FriendPoint", "亲密度 FriendPoint", 110),
        ("HappyPoint", "心情 HappyPoint", 110),
        ("HealthPoint", "健康度 HealthPoint", 120),
        ("GrowUpDays", "成长天数 GrowUpDays", 120),
        ("PregnancyDays", "怀孕天数 PregnancyDays", 130),
    ]
    PET_FIELDS = [
        ("FriendPoint", "亲密度 FriendPoint", 130),
        ("TrainingPoint", "训练点数 TrainingPoint", 140),
    ]

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        farm = self.user.get("FarmAnimalData")
        self.farm = farm if isinstance(farm, dict) else {}
        params = self.farm.get("Parameters")
        self.farm_params = params if isinstance(params, list) else []
        pet = self.user.get("PetAnimalData")
        self.pet = pet if isinstance(pet, dict) else {}
        pet_params = self.pet.get("PetParams")
        self.pet_params = pet_params if isinstance(pet_params, list) else []

        self.farm_bindings = []
        self.pet_bindings = []
        self.records = []
        self.row_controls = {}
        self._key_owner = {}
        self.selected_idx = None
        self._build()
        self._rebuild_rows()
        self._update_summary()

    def _build(self):
        self.summary_text = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.PETS, color=ft.Colors.PRIMARY, size=20),
                ft.Text("农场动物与宠物", size=16, weight=ft.FontWeight.BOLD),
                self.summary_text,
            ],
        )

        def add_record(kind, i, p):
            rec = {"kind": kind, "index": i, "rec_idx": len(self.records), "obj": p, "keys": {}, "controls": {}}
            field_wrap = []
            if kind == "farm":
                rec["name"] = p.get("Name") or "（未命名）"
                rec["master"] = p.get("FieldAnimalMasterId", 0)
                for field, label, width in self.FARM_FIELDS:
                    key = f"farm.{i}.{field}"
                    rec["keys"][field] = key
                    field_wrap.append(self.bind_field(key, label, p.get(field, 0), width=width))
                kb = f"farm.{i}.IsPregnant"
                rec["keys"]["IsPregnant"] = kb
                rec["controls"]["IsPregnant"] = self.bind_checkbox(kb, "怀孕中 IsPregnant", p.get("IsPregnant", False))
                field_wrap.append(rec["controls"]["IsPregnant"])
                self.farm_bindings.append((i, p, rec["keys"]))
            else:
                rec["name"] = p.get("Name") or "（未命名）"
                rec["master"] = p.get("FieldAnimalMasterId", 0)
                for field, label, width in self.PET_FIELDS:
                    key = f"pet.{i}.{field}"
                    rec["keys"][field] = key
                    field_wrap.append(self.bind_field(key, label, p.get(field, 0), width=width))
                self.pet_bindings.append((i, p, rec["keys"]))

            rec["dirty_text"] = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            rec["apply_btn"] = ft.FilledButton(
                content="应用修改",
                icon=ft.Icons.CHECK,
                disabled=True,
                on_click=lambda e, r=rec: self._apply_record(r, notify=True),
            )
            rec["revert_btn"] = ft.OutlinedButton(
                content="还原输入",
                icon=ft.Icons.UNDO,
                on_click=lambda e, r=rec: self._revert_record(r),
            )
            rec["title"] = ft.Text(
                ("农场动物" if kind == "farm" else "宠物") + f" · #{i} {rec['name']}",
                size=15,
                weight=ft.FontWeight.BOLD,
            )
            rec["subtitle"] = ft.Text(
                f"MasterId {rec['master']}" + ("" if kind == "farm" else " · 宠物"),
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            )
            rec["panel"] = _selectable_panel(
                ft.Column(
                    spacing=10,
                    controls=[
                        ft.Column(spacing=2, controls=[rec["title"], rec["subtitle"]]),
                        wrap_row(field_wrap),
                        wrap_row([rec["apply_btn"], rec["revert_btn"], rec["dirty_text"]]),
                    ],
                ),
                padding=12,
            )
            rec["panel"].visible = False
            for k in rec["keys"].values():
                self._key_owner[k] = rec
            self.records.append(rec)
            return rec

        for i, p in enumerate(self.farm_params):
            if not isinstance(p, dict):
                continue
            if not p.get("Name") and not p.get("FieldAnimalMasterId"):
                continue
            add_record("farm", i, p)
        for i, p in enumerate(self.pet_params):
            if not isinstance(p, dict):
                continue
            if not p.get("Name") and not p.get("FieldAnimalMasterId") and not p.get("Guid"):
                continue
            add_record("pet", i, p)

        header_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text("类型", width=56, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("#", width=36, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("名称 / MasterId", width=170, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("亲密度", width=74, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("状态摘要", width=180, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                ],
            ),
        )
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)
        table = ft.Container(
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    header_row,
                    ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                    self.list_view,
                ],
            ),
        )
        left = ft.Column(expand=True, spacing=8, controls=[table])

        self.detail_placeholder = _empty_placeholder(
            ft.Icons.TOUCH_APP,
            "从左侧列表选择一只动物",
            "选中后可在右侧修改亲密度、心情/健康或训练点数。",
        )
        self.detail_body = ft.Column(
            visible=False,
            spacing=10,
            controls=[rec["panel"] for rec in self.records],
        )
        detail_host = _selectable_panel(
            ft.Column(spacing=10, controls=[self.detail_placeholder, self.detail_body]),
            padding=12,
        )
        right = ft.Container(
            width=390,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                controls=[detail_host],
            ),
        )

        main = ft.Row(
            expand=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[left, right],
        )
        hint = _hint_card(
            "农场动物可编辑系统、心情、健康、成长/怀孕状态；宠物可编辑亲密度与训练点数。"
            "切换选择时会自动应用已修改的输入。"
        )
        self.view = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[top_bar, hint, main],
            ),
        )

    # ---------- 列表与摘要 ----------
    def _update_summary(self):
        farm_n = sum(1 for r in self.records if r["kind"] == "farm")
        pet_n = sum(1 for r in self.records if r["kind"] == "pet")
        extra = "" if pet_n else "（未领养宠物）"
        self.summary_text.value = f"农场动物 {farm_n} 只 · 宠物 {pet_n} 只{extra}"

    def _row_summary(self, rec):
        p = rec["obj"]
        if rec["kind"] == "farm":
            text = f"心情 {p.get('HappyPoint', 0)} · 健康 {p.get('HealthPoint', 0)}"
            if p.get("IsPregnant"):
                text += " · 怀孕"
            return text
        return f"训练 {p.get('TrainingPoint', 0)}"

    def _rebuild_rows(self):
        self.row_controls = {}
        rows = []
        for idx, rec in enumerate(self.records):
            p = rec["obj"]
            kind_txt = ft.Text("农场" if rec["kind"] == "farm" else "宠物", width=56, size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            idx_txt = ft.Text(str(rec["index"]), width=36, size=13, font_family="Menlo")
            name_txt = ft.Text(
                f"{rec['name']} · {rec['master']}",
                width=170,
                size=13,
                no_wrap=True,
                overflow=ft.TextOverflow.ELLIPSIS,
            )
            friend_txt = ft.Text(
                str(p.get("FriendPoint", 0)),
                width=74,
                size=13,
                text_align=ft.TextAlign.RIGHT,
            )
            summary_txt = ft.Text(self._row_summary(rec), width=180, size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            row = ft.Container(
                data=idx,
                padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                border_radius=6,
                bgcolor=ft.Colors.SECONDARY_CONTAINER if idx == self.selected_idx else None,
                on_click=self._on_row_click,
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[kind_txt, idx_txt, name_txt, friend_txt, summary_txt],
                ),
            )
            self.row_controls[idx] = {
                "row": row,
                "friend": friend_txt,
                "summary": summary_txt,
            }
            rows.append(row)
        if not rows:
            rows = [_empty_placeholder(ft.Icons.PETS, "当前没有动物数据", "领养农场动物或宠物后，这里会列出可编辑的条目。")]
        self.list_view.controls = rows

    def _refresh_row(self, idx):
        refs = self.row_controls.get(idx)
        if not refs or not (0 <= idx < len(self.records)):
            return
        rec = self.records[idx]
        refs["friend"].value = str(rec["obj"].get("FriendPoint", 0))
        refs["summary"].value = self._row_summary(rec)

    # ---------- 选择与表单 ----------
    def _on_row_click(self, event):
        self._request_select(event.control.data)

    def _is_record_dirty(self, rec):
        p = rec["obj"]
        if rec["kind"] == "farm":
            for field, _label, _width in self.FARM_FIELDS:
                key = rec["keys"][field]
                if (self.field_value(key) or "").strip() != str(p.get(field, 0)):
                    return True
            return bool(self.bool_values.get(rec["keys"]["IsPregnant"], False)) != bool(p.get("IsPregnant", False))
        for field, _label, _width in self.PET_FIELDS:
            key = rec["keys"][field]
            if (self.field_value(key) or "").strip() != str(p.get(field, 0)):
                return True
        return False

    def _refresh_record_ui(self, rec):
        dirty = self._is_record_dirty(rec)
        rec["dirty_text"].value = "● 有未应用的修改" if dirty else "已与存档一致"
        rec["dirty_text"].color = ft.Colors.ERROR if dirty else ft.Colors.ON_SURFACE_VARIANT
        rec["apply_btn"].disabled = not dirty

    def _after_field_change(self, key):
        rec = self._key_owner.get(key)
        if rec is None:
            return
        self._refresh_record_ui(rec)
        try:
            rec["dirty_text"].update()
            rec["apply_btn"].update()
        except Exception:
            pass

    def _after_checkbox_change(self, key):
        self._after_field_change(key)

    def _populate_record(self, rec):
        p = rec["obj"]
        if rec["kind"] == "farm":
            for field, _label, _width in self.FARM_FIELDS:
                self.set_field_value(rec["keys"][field], p.get(field, 0))
            cb = rec["controls"].get("IsPregnant")
            if cb is not None:
                cb.value = bool(p.get("IsPregnant", False))
            self.bool_values[rec["keys"]["IsPregnant"]] = bool(p.get("IsPregnant", False))
        else:
            for field, _label, _width in self.PET_FIELDS:
                self.set_field_value(rec["keys"][field], p.get(field, 0))

    def _parse_record(self, rec):
        values = {}
        if rec["kind"] == "farm":
            for field, label, _width in self.FARM_FIELDS:
                values[field] = _parse_value(
                    self.field_value(rec["keys"][field]),
                    "int",
                    f"{self.filename} 农场动物#{rec['index']} {label}",
                )
        else:
            for field, label, _width in self.PET_FIELDS:
                values[field] = _parse_value(
                    self.field_value(rec["keys"][field]),
                    "int",
                    f"{self.filename} 宠物#{rec['index']} {label}",
                )
        return values

    def _apply_record(self, rec, notify=False, silent=False):
        values = self._parse_record(rec)
        p = rec["obj"]
        p.update(values)
        if rec["kind"] == "farm":
            p["IsPregnant"] = bool(self.bool_values.get(rec["keys"]["IsPregnant"], False))
        idx = rec["rec_idx"]
        self._refresh_row(idx)
        self._refresh_record_ui(rec)
        if notify and not silent:
            self.page.update()
            self.app.set_status(
                f"{self.filename}: 已修改{'农场动物' if rec['kind'] == 'farm' else '宠物'} #{rec['index']} {rec['name']}（尚未保存到磁盘）"
            )

    def _revert_record(self, rec, event=None):
        self._populate_record(rec)
        self._refresh_record_ui(rec)
        self.page.update()
        self.app.set_status(f"{self.filename}: 已还原 {rec['name']} 的输入")

    def _select_index(self, idx):
        if not (0 <= idx < len(self.records)):
            return
        prev = self.selected_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_idx = idx
        self.row_controls[idx]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
        for i, rec in enumerate(self.records):
            rec["panel"].visible = (i == idx)
            if i == idx:
                self._refresh_record_ui(rec)
                self._refresh_row(i)
        self.detail_placeholder.visible = False
        self.detail_body.visible = True
        self.page.update()

    def _request_select(self, idx):
        if idx == self.selected_idx:
            return
        if self.selected_idx is not None:
            rec = self.records[self.selected_idx]
            if self._is_record_dirty(rec):
                try:
                    self._apply_record(rec, notify=False, silent=True)
                except ValueError as exc:
                    self.app.show_message("输入错误", str(exc), error=True)
                    return
        self._select_index(idx)

    def collect(self):
        if self.selected_idx is not None:
            rec = self.records[self.selected_idx]
            if self._is_record_dirty(rec):
                self._apply_record(rec, notify=False, silent=True)
        for i, p, keys in self.farm_bindings:
            for field, label, _width in self.FARM_FIELDS:
                p[field] = _parse_value(self.field_value(keys[field]), "int", f"{self.filename} 动物#{i} {label}")
            p["IsPregnant"] = bool(self.bool_values.get(keys["IsPregnant"], False))
        for i, p, keys in self.pet_bindings:
            for field, label, _width in self.PET_FIELDS:
                p[field] = _parse_value(self.field_value(keys[field]), "int", f"{self.filename} 宠物#{i} {label}")


# ---------------------------------------------------------------------------
# 农田与环境（地下室太阳石 / 扩建标志 / 强化 / 蘑菇原木 / 花盆）
# ---------------------------------------------------------------------------

class FarmEditor(FieldBinder):
    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}

        def subdict(key):
            v = self.user.get(key)
            return v if isinstance(v, dict) else {}

        self.expansion = subdict("ExpansionData")
        self.basement = subdict("BasementData")
        self.reinforce = subdict("ReinForceData")
        self.mushroom = subdict("MushroomData")
        self.flowerpot = subdict("FlowerPotData")
        self.beekeeping = subdict("BeekeepingData")
        self.field_datas = self.user.get("FieldSaveDatas")
        if not isinstance(self.field_datas, list):
            self.field_datas = []
        self.layer_datas = self.user.get("FieldCreateLayerIdDatas")
        if not isinstance(self.layer_datas, list):
            self.layer_datas = []

        self.upland = self.reinforce.get("m_UplandReinforcementInfos")
        if not isinstance(self.upland, list):
            self.upland = []
        self.flowerbed = self.reinforce.get("m_FlowerbedReinforcementInfo")
        if not isinstance(self.flowerbed, dict):
            self.flowerbed = {}
        self.raw_wood = self.reinforce.get("m_MushroomRawWoodReinforcementInfos")
        if not isinstance(self.raw_wood, list):
            self.raw_wood = []
        self.logs = self.mushroom.get("MushroomLogDatas")
        if not isinstance(self.logs, list):
            self.logs = []
        self.flower = self.flowerpot.get("flowerData")
        if not isinstance(self.flower, dict):
            self.flower = {}

        self.flower_name = None
        self.log_rows = []
        self.upland_rows = []
        self.flower_fields = []
        self._build()
        self._refresh_flower_name()

    def _sun_card(self, key, label, initial):
        cb = self.bind_checkbox(key, label, initial)
        return ft.Container(
            width=250,
            padding=10,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=cb,
        )

    def _build(self):
        sun_count = sum(
            1 for k in ("IsSetSpringSun", "IsSetSummerSun", "IsSetAutumnSun", "IsSetWinterSun")
            if self.basement.get(k)
        )
        active_logs = sum(
            1 for log in self.logs
            if isinstance(log, dict) and (log.get("CropId") or log.get("GrowthLevel"))
        )
        self.summary_text = ft.Text(
            f"当前存档：太阳石 {sun_count}/4 · 蘑菇原木使用中 {active_logs}/{len(self.logs)} · 田地强化 {len(self.upland)} 条",
            size=13,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.AGRICULTURE, color=ft.Colors.PRIMARY, size=20),
                ft.Text("农田与环境", size=16, weight=ft.FontWeight.BOLD),
                self.summary_text,
            ],
        )

        basement_cards = [
            self._sun_card("basement.IsSetSpringSun", "春之太阳（可种春季作物）", self.basement.get("IsSetSpringSun", False)),
            self._sun_card("basement.IsSetSummerSun", "夏之太阳（可种夏季作物）", self.basement.get("IsSetSummerSun", False)),
            self._sun_card("basement.IsSetAutumnSun", "秋之太阳（可种秋季作物）", self.basement.get("IsSetAutumnSun", False)),
            self._sun_card("basement.IsSetWinterSun", "冬之太阳（可种冬季作物）", self.basement.get("IsSetWinterSun", False)),
        ]
        basement_box = section("地下室太阳石 (BasementData)", [
            wrap_row(basement_cards),
            ft.Text(
                "对应地下室季节太阳石：点亮后在储藏地窖中可种植对应季节作物。",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ),
        ], icon=ft.Icons.WB_SUNNY)

        flower_controls = []
        self.flower_fields = []
        if self.flower:
            id_tf = self.bind_field("flower.ItemId", "物品ID ItemId", self.flower.get("ItemId", 0), width=150)
            self.flower_fields.append(("ItemId", id_tf))
            flower_controls.append(id_tf)
            flower_controls.append(ft.IconButton(
                icon=ft.Icons.SEARCH,
                tooltip="选择物品",
                on_click=self._open_flower_picker,
            ))
            for key, label, width in (
                ("Stack", "数量", 80),
                ("QualityValue", "品质", 90),
                ("FreshnessValue", "新鲜度", 100),
                ("WrapId", "包装", 80),
            ):
                if key in self.flower:
                    tf = self.bind_field(f"flower.{key}", label, self.flower.get(key, 0), width=width)
                    self.flower_fields.append((key, tf))
                    flower_controls.append(tf)
            self.flower_name = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            flower_box = section(
                "花盆 (FlowerPotData.flowerData)",
                [wrap_row(flower_controls), self.flower_name],
                icon=ft.Icons.LOCAL_FLORIST,
            )
        else:
            self.flower_name = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            flower_box = section(
                "花盆 (FlowerPotData.flowerData)",
                [ft.Text("当前存档没有花盆数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
                icon=ft.Icons.LOCAL_FLORIST,
            )

        log_controls = []
        self.log_rows = []
        for i, log in enumerate(self.logs):
            if not isinstance(log, dict):
                continue
            self.log_rows.append((i, log))
            active = bool(log.get("CropId") or log.get("GrowthLevel"))
            status = "使用中" if active else "空置"
            tile = ft.ExpansionTile(
                title=ft.Text(f"原木 #{i + 1} · {status}", weight=ft.FontWeight.W_600, size=14),
                subtitle=ft.Text(
                    f"菌种 CropId {log.get('CropId', 0)} · 阶段 {log.get('GrowthLevel', 0)} · 品质 {log.get('SpawnQuality', 0)}",
                    size=12,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
                leading=ft.Icon(ft.Icons.PARK, size=18, color=ft.Colors.PRIMARY),
                expanded=active,
                controls=[
                    ft.Container(
                        padding=10,
                        content=wrap_row([
                            self.bind_field(f"mushroom.{i}.CropId", "菌种 CropId", log.get("CropId", 0), width=140),
                            self.bind_field(f"mushroom.{i}.GrowthLevel", "生长阶段 GrowthLevel", log.get("GrowthLevel", 0), width=170),
                            self.bind_field(f"mushroom.{i}.ElapsedDaysAtGrowthLevel", "阶段天数 ElapsedDays", log.get("ElapsedDaysAtGrowthLevel", 0), width=180),
                            self.bind_field(f"mushroom.{i}.SpawnQuality", "产出品质 SpawnQuality", log.get("SpawnQuality", 0), width=185),
                            self.bind_field(f"mushroom.{i}.CropMasterId", "CropMasterId", log.get("CropMasterId", 0), width=135),
                            self.bind_field(f"mushroom.{i}.PlusCropMasterId", "PlusCropMasterId", log.get("PlusCropMasterId", 0), width=155),
                            self.bind_checkbox(f"mushroom.{i}.HasSuspiciousMushroom", "可疑蘑菇", log.get("HasSuspiciousMushroom", False)),
                        ]),
                    )
                ],
            )
            log_controls.append(tile)
        if not log_controls:
            log_controls = [ft.Text("当前存档没有蘑菇原木数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        else:
            log_controls.append(ft.Text(
                "蘑菇原木全年可种、无需浇水；种下菌种 3 天后收获 6 个蘑菇。点击原木卡片展开编辑。",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ))
        log_box = section("蘑菇原木 (MushroomData.MushroomLogDatas)", log_controls, icon=ft.Icons.PARK)

        slip_controls = []
        self.upland_rows = []
        for i, info in enumerate(self.upland):
            if not isinstance(info, dict):
                continue
            self.upland_rows.append((i, info))
            pos = info.get("Pos") if isinstance(info.get("Pos"), dict) else {}
            pos_text = f"坐标 ({pos.get('x', 0)}, {pos.get('y', 0)}, {pos.get('z', 0)})"
            slip_controls.append(_selectable_panel(
                ft.Column(
                    spacing=6,
                    controls=[
                        ft.Row(
                            spacing=8,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Text(f"强化条目 #{i + 1}", weight=ft.FontWeight.W_600, size=13),
                                ft.Text(pos_text, size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                            ],
                        ),
                        wrap_row([
                            self.bind_field(f"upland.{i}.Id", "Id（强化/土壤等级）", info.get("Id", 0), width=170),
                            self.bind_field(f"upland.{i}.FieldId", "FieldId（田地编号）", info.get("FieldId", 0), width=150),
                        ]),
                    ],
                ),
                padding=10,
            ))
        if not slip_controls:
            slip_controls = [ft.Text("当前没有田地强化记录", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        else:
            slip_controls.append(ft.Text(
                "m_UplandReinforcementInfos：田地强化记录；Id 推测为强化/土壤等级，FieldId=1 通常指农场主田。",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ))
        slip_controls.append(
            wrap_row([
                self.bind_checkbox("flowerbed.isReinforced", "养蜂场花坛已强化 isReinforced", self.flowerbed.get("isReinforced", False)),
                self.bind_field("flowerbed.FieldId", "花坛 FieldId", self.flowerbed.get("FieldId", 0), width=150),
            ])
        )
        slip_controls.append(ft.Text(
            f"花坛记录对应山区养蜂场；蘑菇原木扩建记录 m_MushroomRawWoodReinforcementInfos 当前 {len(self.raw_wood)} 条。",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        ))
        reinforce_box = section("田地强化与花坛 (ReinForceData)", slip_controls, icon=ft.Icons.GRASS)

        exp_controls = []
        for group_name, group_label in (
            ("ReservedFlags", "预约/进行中标志 ReservedFlags"),
            ("CompletedFlags", "已完成标志 CompletedFlags"),
        ):
            group = self.expansion.get(group_name)
            bits = group.get("Bits") if isinstance(group, dict) else None
            if isinstance(bits, list):
                exp_controls.append(ft.Text(group_label, size=13, weight=ft.FontWeight.W_600))
                exp_controls.append(wrap_row([
                    self.bind_field(f"exp.{group_name}.{i}", f"Bits[{i}]", v, width=140)
                    for i, v in enumerate(bits)
                ]))
        if not exp_controls:
            exp_controls = [ft.Text("当前存档没有扩建标志数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        exp_tile = ft.ExpansionTile(
            title=ft.Text("扩建 / 解锁标志位 (ExpansionData)", weight=ft.FontWeight.W_600, size=14),
            subtitle=ft.Text("高级：位含义未在官方资料公开，修改前请先备份存档", size=12, color=ft.Colors.ERROR),
            leading=ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, size=18, color=ft.Colors.ERROR),
            controls=[ft.Container(padding=10, content=ft.Column(spacing=10, controls=[
                _hint_card("这些是位掩码整数，不是普通数值。仅在清楚用途时修改。", icon=ft.Icons.WARNING_AMBER_ROUNDED),
                *exp_controls,
            ]))],
        )

        field_info = []
        for f in self.field_datas[:6]:
            if not isinstance(f, dict):
                continue
            def blen(k):
                v = f.get(k)
                return len(v) if isinstance(v, list) else 0
            field_info.append(ft.Text(
                f"FieldId {f.get('FieldId', 0)}：Crop {blen('CropObjectSaveData')}B / Ridge {blen('RidgeObjectSaveData')}B "
                f"/ General {blen('GeneralObjectSaveData')}B / Animal {blen('AnimalObjectSaveData')}B / LastTicks {f.get('LastTicks', 0)}",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ))
        field_info.append(ft.Text(
            "FieldSaveDatas 中的作物/地块对象已解码（LE32 种子 + MT19937 异或 + raw deflate JSON），"
            "可在“田地与作物”页编辑 FieldId=1 的 54 格作物与垄沟数据；"
            f"FieldCreateLayerIdDatas 共 {len(self.layer_datas)} 块（只读）。",
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
        ))
        readonly_tile = ft.ExpansionTile(
            title=ft.Text("田地对象概况（只读）", weight=ft.FontWeight.W_600, size=14),
            subtitle=ft.Text("查看 FieldSaveDatas 各区段字节长度与更新时间", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            leading=ft.Icon(ft.Icons.INFO_OUTLINE, size=18, color=ft.Colors.PRIMARY),
            controls=[ft.Container(padding=10, content=ft.Column(spacing=6, controls=field_info))],
        )
        advanced_box = section("高级选项（默认折叠）", [exp_tile, readonly_tile], icon=ft.Icons.TUNE)

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                top_bar,
                _hint_card("常用操作集中在上方：地下室太阳石、花盆、蘑菇原木、田地强化；不常用的标志位放在底部高级折叠区。"),
                basement_box,
                flower_box,
                log_box,
                reinforce_box,
                advanced_box,
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    def _open_flower_picker(self, event=None):
        initial = None
        if "flower.ItemId" in self.fields:
            try:
                initial = int((self.field_value("flower.ItemId") or "").strip())
            except Exception:
                initial = None

        def on_pick(iid):
            self.set_field_value("flower.ItemId", iid)
            self._refresh_flower_name()
            self.page.update()

        ItemPickerDialog(self.page, initial, on_pick).open()

    def _after_field_change(self, key):
        if key == "flower.ItemId":
            self._refresh_flower_name()

    def _refresh_flower_name(self):
        if self.flower_name is None:
            return
        raw = self.field_value("flower.ItemId") if "flower.ItemId" in self.fields else ""
        try:
            iid = int((raw or "").strip())
        except Exception:
            iid = 0
        self.flower_name.value = f"当前花盆物品：{item_name(iid) if iid else '（空）'}"
        try:
            self.flower_name.update()
        except Exception:
            pass

    def collect(self):
        for key in ("IsSetSpringSun", "IsSetSummerSun", "IsSetAutumnSun", "IsSetWinterSun"):
            if self.basement and ("basement." + key) in self.bool_values:
                self.basement[key] = bool(self.bool_values["basement." + key])
        for group_name in ("ReservedFlags", "CompletedFlags"):
            group = self.expansion.get(group_name)
            bits = group.get("Bits") if isinstance(group, dict) else None
            if isinstance(bits, list):
                for i in range(len(bits)):
                    fk = f"exp.{group_name}.{i}"
                    if fk in self.fields:
                        bits[i] = _parse_value(self.field_value(fk), "int", f"{self.filename} {group_name}.Bits[{i}]")
        for i, info in self.upland_rows:
            for field_name in ("Id", "FieldId"):
                fk = f"upland.{i}.{field_name}"
                if fk in self.fields:
                    info[field_name] = _parse_value(self.field_value(fk), "int", f"{self.filename} 强化条目#{i + 1} {field_name}")
        if self.flowerbed:
            if "flowerbed.isReinforced" in self.bool_values:
                self.flowerbed["isReinforced"] = bool(self.bool_values["flowerbed.isReinforced"])
            if "flowerbed.FieldId" in self.fields:
                self.flowerbed["FieldId"] = _parse_value(self.field_value("flowerbed.FieldId"), "int", f"{self.filename} 花坛 FieldId")
        for i, log in self.log_rows:
            for field_name in ("CropId", "GrowthLevel", "ElapsedDaysAtGrowthLevel", "SpawnQuality", "CropMasterId", "PlusCropMasterId"):
                fk = f"mushroom.{i}.{field_name}"
                if fk in self.fields:
                    log[field_name] = _parse_value(self.field_value(fk), "int", f"{self.filename} 蘑菇原木#{i + 1} {field_name}")
            bk = f"mushroom.{i}.HasSuspiciousMushroom"
            if bk in self.bool_values:
                log["HasSuspiciousMushroom"] = bool(self.bool_values[bk])
        for key, _tf in self.flower_fields:
            fk = f"flower.{key}"
            if fk in self.fields:
                self.flower[key] = _parse_value(self.field_value(fk), "int", f"{self.filename} 花盆 {key}")


# ---------------------------------------------------------------------------
# 配方与收藏（料理 / 风车 / 展示架 / 品牌 / 称号成就）
# ---------------------------------------------------------------------------

class RecipeCollectionEditor(FieldBinder):
    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}

        def subdict(key):
            v = self.user.get(key)
            return v if isinstance(v, dict) else {}

        self.cooking = subdict("CookingSaveData")
        self.windmill = subdict("WindmillCraftingData")
        self.trophy = subdict("TrophyRackData")
        self.award = subdict("AwardSaveData")
        self.achievement = subdict("AchievementSaveData")
        self.trophies = self.trophy.get("TrophyRackLists")
        if not isinstance(self.trophies, list):
            self.trophies = []
        self.awards = self.award.get("AwardDatas")
        if not isinstance(self.awards, list):
            self.awards = []
        self._previews = {}
        self._trophy_names = {}
        self.trophy_fields = []
        self._build()

    def _preview_text(self, raw, with_names=True):
        try:
            ids = _split_int_list(raw, "列表")
        except ValueError:
            return "格式有误：请输入整数 ID，并用逗号分隔", ft.Colors.ERROR
        if not ids:
            return "空列表（0 项）", ft.Colors.ON_SURFACE_VARIANT
        if with_names:
            named = []
            for i in ids:
                n = item_name(i)
                if n and not n.startswith("未知"):
                    named.append(f"{i} {n}")
            if named:
                suffix = "…" if len(named) > 6 else ""
                return f"共 {len(ids)} 项 · 识别：{'、'.join(named[:6])}{suffix}", ft.Colors.ON_SURFACE_VARIANT
        return f"共 {len(ids)} 项", ft.Colors.ON_SURFACE_VARIANT

    def _update_preview(self, key):
        if key not in self._previews:
            return
        pv, with_names = self._previews[key]
        text, color = self._preview_text(self.field_value(key), with_names)
        pv.value = text
        pv.color = color
        try:
            pv.update()
        except Exception:
            pass

    def _update_trophy_name(self, idx):
        lbl = self._trophy_names.get(idx)
        if lbl is None:
            return
        key = f"trophy.{idx}.trophyItemId"
        raw = self.field_value(key)
        try:
            iid = int((raw or "").strip())
        except Exception:
            iid = 0
        if not iid:
            lbl.value = "（空位）"
        else:
            lbl.value = item_name(iid)
        try:
            lbl.update()
        except Exception:
            pass

    def _refresh_award_summary(self):
        total = len(self.awards)
        done = sum(1 for a in self.awards if isinstance(a, dict) and a.get("IsComplete"))
        got = sum(1 for a in self.awards if isinstance(a, dict) and a.get("IsReceived"))
        self.award_summary.value = f"AwardDatas 共 {total} 条：已完成 {done} 条，已领取 {got} 条。"
        try:
            self.award_summary.update()
        except Exception:
            pass

    def _build(self):
        learned = self.cooking.get("LearnedRecipeId")
        cooked = self.cooking.get("CookedRecipeId")
        windmill = self.windmill.get("CreatedRecipeId")
        self.summary_text = ft.Text(
            f"当前存档：已学料理 {len(learned) if isinstance(learned, list) else 0} 道 · "
            f"已做料理 {len(cooked) if isinstance(cooked, list) else 0} 道 · "
            f"风车配方 {len(windmill) if isinstance(windmill, list) else 0} 项",
            size=13,
            color=ft.Colors.ON_SURFACE_VARIANT,
        )
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.MENU_BOOK, color=ft.Colors.PRIMARY, size=20),
                ft.Text("配方与收藏", size=16, weight=ft.FontWeight.BOLD),
                self.summary_text,
            ],
        )

        recipe_cards = []
        for key, label, data, with_names, note in (
            ("CookingSaveData.LearnedRecipeId", "已学料理配方 LearnedRecipeId", learned, True, "118xxx 为料理配方 ID，逗号分隔"),
            ("CookingSaveData.CookedRecipeId", "已做料理配方 CookedRecipeId", cooked, True, "记录已烹饪过的料理配方 ID"),
            ("WindmillCraftingData.CreatedRecipeId", "风车配方 CreatedRecipeId", windmill, False, "风车加工配方编号，逗号分隔"),
        ):
            if not isinstance(data, list):
                continue
            tf = self.bind_field(
                key,
                label,
                _format_int_list(data),
                width=700,
                multiline=True,
                min_lines=2,
                max_lines=4,
            )
            pv = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            self._previews[key] = (pv, with_names)
            recipe_cards.append(ft.Container(
                padding=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                border_radius=8,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                content=ft.Column(
                    spacing=4,
                    controls=[
                        tf,
                        pv,
                        ft.Text(note, size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                    ],
                ),
            ))
        if not recipe_cards:
            recipe_cards = [ft.Text("当前存档没有可编辑的配方列表", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        recipe_box = section(
            "配方列表（每行/逗号分隔 ID）",
            [
                _hint_card("直接编辑整数 ID 列表；下方会实时显示识别出的物品名称。保存时会校验每项是否为整数。"),
                *recipe_cards,
            ],
            icon=ft.Icons.MENU_BOOK,
        )

        trophy_cards = []
        for i, t in enumerate(self.trophies):
            if not isinstance(t, dict):
                continue
            key = f"trophy.{i}.trophyItemId"
            tf = self.bind_field(key, "物品ID", t.get("trophyItemId", 0), width=130)
            self.trophy_fields.append((i, tf))
            name_lbl = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
            self._trophy_names[i] = name_lbl
            btn = ft.IconButton(
                icon=ft.Icons.SEARCH,
                tooltip="选择奖杯/纪念品",
                on_click=lambda e, idx=i: self._open_trophy_picker(idx),
            )
            trophy_cards.append(ft.Container(
                width=270,
                padding=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                border_radius=8,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Text(f"展示位 #{i + 1}", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY),
                        ft.Row(
                            spacing=2,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[tf, btn],
                        ),
                        name_lbl,
                    ],
                ),
            ))
            self._update_trophy_name(i)
        if not trophy_cards:
            trophy_cards = [ft.Text("当前存档没有展示架数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        trophy_box = section(
            "展示架 (TrophyRackData.TrophyRackLists)",
            [
                _hint_card("对应家中展示架 9 个位置，填 0 表示空位；可点击放大镜选择物品。"),
                wrap_row(trophy_cards),
            ],
            icon=ft.Icons.EMOJI_EVENTS,
        )

        brand_controls = []
        for key, label, data in (
            ("BrandItemIds", "品牌物品 BrandItemIds", self.user.get("BrandItemIds")),
            ("BrandAnimalIds", "品牌动物 BrandAnimalIds", self.user.get("BrandAnimalIds")),
        ):
            if not isinstance(data, list):
                continue
            tf = self.bind_field(key, label, _format_int_list(data), width=700, multiline=True, min_lines=2, max_lines=3)
            pv = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            self._previews[key] = (pv, True)
            brand_controls.append(tf)
            brand_controls.append(pv)
        if not brand_controls:
            brand_controls = [ft.Text("当前存档没有品牌列表数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        brand_tile = ft.ExpansionTile(
            title=ft.Text("品牌物品 / 动物列表 (高级)", weight=ft.FontWeight.W_600, size=14),
            subtitle=ft.Text("黄金奖夺冠后的永久品牌化条目（售价 ×3），一般无需手动修改", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            leading=ft.Icon(ft.Icons.VERIFIED, size=18, color=ft.Colors.PRIMARY),
            controls=[ft.Container(padding=10, content=ft.Column(spacing=8, controls=[
                _hint_card("品牌对象按物品/动物 ID 列表存储；修改前请确认对应图鉴/奖品已存在。"),
                *brand_controls,
            ]))],
        )

        award_controls = []
        self.award_title_field = None
        if "SettingTitleId" in self.award:
            self.award_title_field = self.bind_field(
                "AwardSaveData.SettingTitleId",
                "当前佩戴称号 SettingTitleId",
                self.award.get("SettingTitleId", 0),
                width=240,
            )
            award_controls.append(wrap_row([self.award_title_field]))
        self.award_summary = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        award_controls.append(self.award_summary)
        ach_data = self.achievement.get("UnlockedAchievements")
        if isinstance(ach_data, list):
            ach_tf = self.bind_field(
                "AchievementSaveData.UnlockedAchievements",
                "已解锁成就 UnlockedAchievements",
                _format_int_list(ach_data),
                width=700,
                multiline=True,
                min_lines=2,
                max_lines=3,
            )
            ach_pv = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            self._previews["AchievementSaveData.UnlockedAchievements"] = (ach_pv, True)
            award_controls.append(ach_tf)
            award_controls.append(ach_pv)
        else:
            award_controls.append(ft.Text("当前存档没有成就列表数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT))

        def bulk(field, value, field_label):
            def do():
                for a in self.awards:
                    if isinstance(a, dict):
                        a[field] = value
                self._refresh_award_summary()
                self.page.update()
                self.app.set_status(f"{self.filename}: 已将 {len(self.awards)} 条称号设为 {field_label}（尚未保存到磁盘）")
            self.app.confirm(
                "确认修改称号数据",
                f"确定要把全部 {len(self.awards)} 条 AwardDatas 的“{field_label}”设为开启吗？",
                do,
            )

        bulk_tile = ft.ExpansionTile(
            title=ft.Text("批量操作（谨慎使用）", weight=ft.FontWeight.W_600, size=14),
            subtitle=ft.Text("一次性修改全部 208 条称号的完成/领取状态", size=12, color=ft.Colors.ERROR),
            leading=ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, size=18, color=ft.Colors.ERROR),
            controls=[ft.Container(padding=10, content=ft.Column(spacing=8, controls=[
                _hint_card("批量操作会同时改动全部称号条目；建议先备份存档，修改前会再次确认。", icon=ft.Icons.WARNING_AMBER_ROUNDED),
                wrap_row([
                    ft.OutlinedButton(content="全部标记已完成", icon=ft.Icons.DONE_ALL, on_click=lambda e: bulk("IsComplete", True, "已完成")),
                    ft.OutlinedButton(content="全部标记已领取", icon=ft.Icons.CARD_GIFTCARD, on_click=lambda e: bulk("IsReceived", True, "已领取")),
                ]),
            ]))],
        )
        award_box = section(
            "称号与成就 (AwardSaveData / AchievementSaveData)",
            [*award_controls, bulk_tile],
            icon=ft.Icons.WORKSPACE_PREMIUM,
        )

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                top_bar,
                recipe_box,
                trophy_box,
                brand_tile,
                award_box,
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)
        for key in list(self._previews.keys()):
            self._update_preview(key)
        self._refresh_award_summary()

    def _open_trophy_picker(self, idx):
        key = f"trophy.{idx}.trophyItemId"
        initial = None
        try:
            initial = int((self.field_value(key) or "").strip())
        except Exception:
            initial = None

        def on_pick(iid):
            self.set_field_value(key, iid)
            self._update_trophy_name(idx)
            self.page.update()

        ItemPickerDialog(self.page, initial, on_pick).open()

    def _after_field_change(self, key):
        if key in self._previews:
            self._update_preview(key)
        elif key.startswith("trophy.") and key.endswith(".trophyItemId"):
            try:
                idx = int(key.split(".")[1])
            except Exception:
                return
            self._update_trophy_name(idx)

    def collect(self):
        for key, attr, field in (
            ("CookingSaveData.LearnedRecipeId", self.cooking, "LearnedRecipeId"),
            ("CookingSaveData.CookedRecipeId", self.cooking, "CookedRecipeId"),
            ("WindmillCraftingData.CreatedRecipeId", self.windmill, "CreatedRecipeId"),
        ):
            if key in self.fields:
                attr[field] = _split_int_list(self.field_value(key), key)
        for key in ("BrandItemIds", "BrandAnimalIds"):
            if key in self.fields:
                self.user[key] = _split_int_list(self.field_value(key), key)
        if "AchievementSaveData.UnlockedAchievements" in self.fields:
            self.achievement["UnlockedAchievements"] = _split_int_list(
                self.field_value("AchievementSaveData.UnlockedAchievements"),
                "UnlockedAchievements",
            )
        for i, tf in self.trophy_fields:
            if 0 <= i < len(self.trophies) and isinstance(self.trophies[i], dict):
                self.trophies[i]["trophyItemId"] = _parse_value(
                    self.field_value(tf.data), "int", f"{self.filename} 展示架#{i + 1}"
                )
        if self.award_title_field is not None:
            self.award["SettingTitleId"] = _parse_value(
                self.field_value("AwardSaveData.SettingTitleId"), "int", f"{self.filename} 称号 SettingTitleId"
            )


# ---------------------------------------------------------------------------
# 节日活动（FestivalData）
# ---------------------------------------------------------------------------

class FestivalEditor(FieldBinder):
    FESTIVAL_NAMES = {
        "MyHoneySaveData": "我的蜂蜜 (My Honey)",
        "TeaPartySaveData": "茶会 (Tea Party)",
        "CountDownPartySaveData": "倒计时派对 (Countdown Party)",
        "SpringCropCompetitonSaveData": "春季作物评鉴会",
        "SummerCropCompetitonSaveData": "夏季作物评鉴会",
        "AutumnCropCompetitonSaveData": "秋季作物评鉴会",
        "WinterCropCompetitonSaveData": "冬季作物评鉴会",
        "FlowerSaveData": "花祭",
        "SpringAnimalCompetitionSaveData": "春季动物评鉴会",
        "SummerAnimalCompetitionSaveData": "夏季动物评鉴会",
        "AutumnAnimalCompetitionSaveData": "秋季动物评鉴会",
        "WinterAnimalCompetitionSaveData": "冬季动物评鉴会",
        "SummerHorseRacingSaveData": "夏季赛马",
        "WinterHorseRacingSaveData": "冬季赛马",
        "SummerPetContestSaveData": "夏季宠物大赛",
        "WinterPetContestSaveData": "冬季宠物大赛",
        "FoodMainSaveData": "料理祭（主菜）",
        "FoodDessertSaveData": "料理祭（甜点）",
        "JuiceSaveData": "果汁祭",
        "HalloweenSaveData": "万圣节",
        "WarmSaveData": "温暖祭",
        "StarNightSaveData": "星夜祭",
    }
    DETAIL_FIELDS = [
        ("JoinCount", "参加次数 JoinCount", 190),
        ("State", "状态 State", 150),
        ("Score", "当前得分 Score", 180),
        ("FirstScore", "最高分 FirstScore", 180),
        ("PartnerId", "搭档 PartnerId", 190),
    ]

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        data = self.user.get("FestivalData")
        self.data = data if isinstance(data, dict) else {}
        self.records = []
        self.row_controls = {}
        self.selected_idx = None
        self._build()
        self._rebuild_rows()
        self._update_summary()

    def _build(self):
        self.summary_text = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.EMOJI_EVENTS, color=ft.Colors.PRIMARY, size=20),
                ft.Text("节日活动", size=16, weight=ft.FontWeight.BOLD),
                self.summary_text,
            ],
        )

        for key, item in self.data.items():
            if not isinstance(item, dict) or "FestivalId" not in item:
                continue
            self.records.append({
                "rec_idx": len(self.records),
                "key": key,
                "label": self.FESTIVAL_NAMES.get(key, key),
                "obj": item,
            })

        top_controls = []
        if "CurrentFestival" in self.data:
            top_controls.append(self.bind_field("festival.CurrentFestival", "当前节日 CurrentFestival", self.data.get("CurrentFestival", 0), width=230))
        if isinstance(self.data.get("IsCloseReception"), bool):
            top_controls.append(self.bind_checkbox("festival.IsCloseReception", "报名已截止 IsCloseReception", self.data.get("IsCloseReception")))
        self.global_box = section(
            "全局状态 (FestivalData)",
            [wrap_row(top_controls)] if top_controls else [ft.Text("当前存档没有全局节日字段", size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
            icon=ft.Icons.FLAG,
        )

        header_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text("节日", width=220, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("参加", width=64, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("状态", width=64, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("得分", width=80, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                ],
            ),
        )
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)
        table = ft.Container(
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    header_row,
                    ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                    self.list_view,
                ],
            ),
        )
        left = ft.Column(expand=True, spacing=8, controls=[table])

        self.detail_title = ft.Text("请选择节日", size=15, weight=ft.FontWeight.BOLD)
        self.detail_sub = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.detail_inputs = {}
        for field, label, width in self.DETAIL_FIELDS:
            tf = self.bind_field(f"festival_detail.{field}", label, 0, width=width)
            self.detail_inputs[field] = tf
        self.dirty_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.apply_btn = ft.FilledButton(content="应用修改", icon=ft.Icons.CHECK, on_click=self._apply_selected)
        self.revert_btn = ft.OutlinedButton(content="还原输入", icon=ft.Icons.UNDO, on_click=self._revert_selected)
        self.detail_placeholder = _empty_placeholder(
            ft.Icons.TOUCH_APP,
            "从左侧选择节日",
            "选中后可编辑参加次数、状态与得分；切换节日时会自动应用已修改的输入。",
        )
        self.detail_body = ft.Column(
            visible=False,
            spacing=10,
            controls=[
                ft.Column(spacing=2, controls=[self.detail_title, self.detail_sub]),
                wrap_row([
                    self.detail_inputs["JoinCount"],
                    self.detail_inputs["State"],
                    self.detail_inputs["PartnerId"],
                ]),
                wrap_row([
                    self.detail_inputs["Score"],
                    self.detail_inputs["FirstScore"],
                ]),
                wrap_row([self.apply_btn, self.revert_btn, self.dirty_text]),
            ],
        )
        detail_host = _selectable_panel(
            ft.Column(spacing=10, controls=[self.detail_placeholder, self.detail_body]),
            padding=12,
        )
        right = ft.Container(
            width=390,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                controls=[self.global_box, detail_host],
            ),
        )

        main = ft.Row(
            expand=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[left, right],
        )
        hint = _hint_card(
            "列表显示每个节日的参加次数、状态和得分；右侧详情按该节日实际拥有的字段显示，"
            "没有得分的节日会自动隐藏得分输入框。"
        )
        self.view = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[top_bar, hint, main],
            ),
        )

    def _append_join_count(self):
        return sum(1 for r in self.records if isinstance(r["obj"], dict) and int(r["obj"].get("JoinCount", 0) or 0) > 0)

    def _update_summary(self):
        self.summary_text.value = f"共 {len(self.records)} 个节日 · 有参加记录 {self._append_join_count()} 个"

    def _rebuild_rows(self):
        self.row_controls = {}
        rows = []
        for idx, rec in enumerate(self.records):
            obj = rec["obj"]
            score = obj.get("Score") if isinstance(obj.get("Score"), dict) else {}
            score_val = score.get("Score", 0) if score else 0
            label_txt = ft.Text(rec["label"], width=220, size=13, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
            join_txt = ft.Text(str(obj.get("JoinCount", 0)), width=64, size=13, text_align=ft.TextAlign.RIGHT)
            state_txt = ft.Text(str(obj.get("State", 0)), width=64, size=13, text_align=ft.TextAlign.RIGHT)
            score_txt = ft.Text(str(score_val), width=80, size=13, text_align=ft.TextAlign.RIGHT)
            row = ft.Container(
                data=idx,
                padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                border_radius=6,
                bgcolor=ft.Colors.SECONDARY_CONTAINER if idx == self.selected_idx else None,
                on_click=self._on_row_click,
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[label_txt, join_txt, state_txt, score_txt],
                ),
            )
            self.row_controls[idx] = {
                "row": row,
                "JoinCount": join_txt,
                "State": state_txt,
                "Score": score_txt,
            }
            rows.append(row)
        if not rows:
            rows = [_empty_placeholder(ft.Icons.EMOJI_EVENTS, "当前存档没有节日数据", "开始游戏并度过节日后会自动记录。")]
        self.list_view.controls = rows

    def _refresh_row(self, idx):
        refs = self.row_controls.get(idx)
        if not refs or not (0 <= idx < len(self.records)):
            return
        obj = self.records[idx]["obj"]
        score = obj.get("Score") if isinstance(obj.get("Score"), dict) else {}
        refs["JoinCount"].value = str(obj.get("JoinCount", 0))
        refs["State"].value = str(obj.get("State", 0))
        refs["Score"].value = str(score.get("Score", 0) if score else 0)

    def _available_fields(self, rec):
        obj = rec["obj"]
        available = set()
        for key in ("JoinCount", "State", "PartnerId"):
            if key in obj:
                available.add(key)
        score = obj.get("Score")
        if isinstance(score, dict):
            for key in ("Score", "FirstScore"):
                if key in score:
                    available.add(key)
        return available

    def _current_field_value(self, rec, field):
        obj = rec["obj"]
        if field in ("Score", "FirstScore"):
            score = obj.get("Score") if isinstance(obj.get("Score"), dict) else {}
            return score.get(field, 0)
        return obj.get(field, 0)

    def _is_record_dirty(self, rec):
        for field in self._available_fields(rec):
            key = f"festival_detail.{field}"
            if (self.field_value(key) or "").strip() != str(self._current_field_value(rec, field)):
                return True
        return False

    def _refresh_dirty_ui(self):
        if self.selected_idx is None:
            self.dirty_text.value = ""
            self.apply_btn.disabled = True
            return
        rec = self.records[self.selected_idx]
        dirty = self._is_record_dirty(rec)
        self.dirty_text.value = "● 有未应用的修改" if dirty else "已与存档一致"
        self.dirty_text.color = ft.Colors.ERROR if dirty else ft.Colors.ON_SURFACE_VARIANT
        self.apply_btn.disabled = not dirty

    def _after_field_change(self, key):
        if key.startswith("festival_detail."):
            self._refresh_dirty_ui()
            try:
                self.dirty_text.update()
                self.apply_btn.update()
            except Exception:
                pass

    def _populate_detail(self, rec):
        available = self._available_fields(rec)
        for field, _label, _width in self.DETAIL_FIELDS:
            tf = self.detail_inputs[field]
            tf.visible = field in available
            if field in available:
                self.set_field_value(f"festival_detail.{field}", self._current_field_value(rec, field))
            else:
                self.set_field_value(f"festival_detail.{field}", 0)

    def _select_index(self, idx):
        if not (0 <= idx < len(self.records)):
            return
        prev = self.selected_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_idx = idx
        rec = self.records[idx]
        self.row_controls[idx]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
        self.detail_placeholder.visible = False
        self.detail_body.visible = True
        self.detail_title.value = rec["label"]
        self.detail_sub.value = f"FestivalId {rec['obj'].get('FestivalId', 0)} · {rec['key']}"
        self._populate_detail(rec)
        self._refresh_dirty_ui()
        self.page.update()

    def _on_row_click(self, event):
        self._request_select(event.control.data)

    def _request_select(self, idx):
        if idx == self.selected_idx:
            return
        if self.selected_idx is not None:
            rec = self.records[self.selected_idx]
            if self._is_record_dirty(rec):
                try:
                    self._apply_record(rec, notify=False, silent=True)
                except ValueError as exc:
                    self.app.show_message("输入错误", str(exc), error=True)
                    return
        self._select_index(idx)

    def _parse_record(self, rec):
        values = {}
        for field in self._available_fields(rec):
            values[field] = _parse_value(
                self.field_value(f"festival_detail.{field}"),
                "int",
                f"{self.filename} {rec['label']} {field}",
            )
        return values

    def _apply_record(self, rec, notify=False, silent=False):
        values = self._parse_record(rec)
        obj = rec["obj"]
        for field, value in values.items():
            if field in ("Score", "FirstScore"):
                if not isinstance(obj.get("Score"), dict):
                    obj["Score"] = {}
                obj["Score"][field] = value
            else:
                obj[field] = value
        idx = rec["rec_idx"]
        self._refresh_row(idx)
        self._refresh_dirty_ui()
        self._update_summary()
        if notify and not silent:
            self.page.update()
            self.app.set_status(f"{self.filename}: 已修改 {rec['label']} 的节日数据（尚未保存到磁盘）")

    def _apply_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先从左侧列表选择一个节日")
            return
        rec = self.records[self.selected_idx]
        try:
            self._apply_record(rec, notify=True)
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)

    def _revert_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先从左侧列表选择一个节日")
            return
        rec = self.records[self.selected_idx]
        self._populate_detail(rec)
        self._refresh_dirty_ui()
        self.page.update()
        self.app.set_status(f"{self.filename}: 已还原 {rec['label']} 的输入")

    def collect(self):
        if self.selected_idx is not None:
            rec = self.records[self.selected_idx]
            if self._is_record_dirty(rec):
                self._apply_record(rec, notify=False, silent=True)
        if "festival.CurrentFestival" in self.fields:
            self.data["CurrentFestival"] = _parse_value(
                self.field_value("festival.CurrentFestival"), "int", f"{self.filename} CurrentFestival"
            )
        if "festival.IsCloseReception" in self.bool_values:
            self.data["IsCloseReception"] = bool(self.bool_values["festival.IsCloseReception"])


# ---------------------------------------------------------------------------
# 商店与集市扩展（CustomData / ShopData / BazaarSaveData 附加字段）
# ---------------------------------------------------------------------------

class ShopEditor(FieldBinder):
    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}

        def subdict(key):
            v = self.user.get(key)
            return v if isinstance(v, dict) else {}

        self.custom = subdict("CustomData")
        self.bazaar = subdict("BazaarSaveData")
        self.shop = subdict("ShopData")
        self.limited = self.shop.get("LimitedItems")
        if not isinstance(self.limited, list):
            self.limited = []
        self.lottery = self.shop.get("LotteryStatusList")
        if not isinstance(self.lottery, dict):
            self.lottery = {}
        self.lottery_caches = self.lottery.get("LotteryStatusCaches")
        if not isinstance(self.lottery_caches, list):
            self.lottery_caches = []
        self.simple_fields = []
        self.limited_fields = []
        self.lottery_fields = []
        self._build()

    def _build(self):
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.STOREFRONT, color=ft.Colors.PRIMARY, size=20),
                ft.Text("商店与集市", size=16, weight=ft.FontWeight.BOLD),
                ft.Text(
                    f"限量商品 {len(self.limited)} 项 · 抽奖状态 {len(self.lottery_caches)} 项",
                    size=13,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            ],
        )

        base_controls = []
        for label, fk, obj, field, typ in (
            ("集市摊位升级次数 BazaarShelfUpgradeCount", "shop.shelf", self.custom, "BazaarShelfUpgradeCount", "int"),
            ("集市奖励槽剩余 BonusGaugeRemain", "shop.bonus_remain", self.bazaar, "BonusGaugeRemain", "float"),
            ("集市奖励槽计数 BonusGaugeCountRemain", "shop.bonus_count", self.bazaar, "BonusGaugeCountRemain", "int"),
            ("特殊抽奖剩余 lotterySpecialRemain", "shop.lottery_remain", self.shop, "lotterySpecialRemain", "int"),
            ("特殊抽奖已抽 lotterySpecialAlreadyCount", "shop.lottery_already", self.shop, "lotterySpecialAlreadyCount", "int"),
            ("单日抽奖次数 lotteryCountOneDay", "shop.lottery_day", self.shop, "lotteryCountOneDay", "int"),
        ):
            if field in obj:
                tf = self.bind_field(fk, label, obj.get(field, 0), width=300)
                base_controls.append(tf)
                self.simple_fields.append((obj, field, fk, typ, label))
        base_box = section(
            "集市与抽奖数值",
            [wrap_row(base_controls)] if base_controls else [ft.Text("当前存档没有相关数值字段", size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
            icon=ft.Icons.TUNE,
        )

        limited_cards = []
        self.limited_fields = []
        for i, item in enumerate(self.limited):
            if not isinstance(item, dict):
                continue
            sid = item.get("ShopItemId", 0)
            fk = f"shop.limited.{i}"
            tf = self.bind_field(fk, "已购数", item.get("AlreadyBoughtNum", 0), width=170)
            self.limited_fields.append((item, fk))
            limited_cards.append(ft.Container(
                width=220,
                padding=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                border_radius=8,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Text(f"限量商品 {sid}", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY),
                        tf,
                    ],
                ),
            ))
        limited_content = [wrap_row(limited_cards)] if limited_cards else [ft.Text("当前存档没有限量商品数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        if limited_cards:
            def reset_limited():
                for item, fk in self.limited_fields:
                    self.set_field_value(fk, 0)
                self.page.update()
                self.app.set_status(f"{self.filename}: 已把限量商品已购数全部清零（尚未保存到磁盘）")
            limited_content.append(ft.Row(
                controls=[
                    ft.OutlinedButton(
                        content="全部清零",
                        icon=ft.Icons.RESTART_ALT,
                        on_click=lambda e: self.app.confirm("确认", "确定要把全部限量商品的已购数改为 0 吗？", reset_limited),
                    )
                ],
            ))
            limited_content.append(ft.Text(
                "对应商店限量购买计数；清零后通常可以重新购买限量商品，改完记得保存。",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ))
        limited_box = section("限量商品 (ShopData.LimitedItems)", limited_content, icon=ft.Icons.SHOPPING_BAG)

        lottery_cards = []
        self.lottery_fields = []
        for i, entry in enumerate(self.lottery_caches):
            if not isinstance(entry, dict):
                continue
            fk = f"shop.lotterycache.{i}.MissingCount"
            tf = self.bind_field(fk, "MissingCount", entry.get("MissingCount", 0), width=170)
            self.lottery_fields.append((entry, fk))
            lottery_cards.append(ft.Container(
                width=220,
                padding=10,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                border_radius=8,
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                content=ft.Column(
                    spacing=4,
                    controls=[
                        ft.Text(f"抽奖 Id {entry.get('Id', 0)}", size=12, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY),
                        tf,
                    ],
                ),
            ))
        lottery_content = [wrap_row(lottery_cards)] if lottery_cards else [ft.Text("当前存档没有抽奖状态数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]
        lottery_box = section(
            "抽奖状态 (ShopData.LotteryStatusList)",
            [*lottery_content, ft.Text("MissingCount 为该抽奖目标缺少/未完成计数，修改前请确认当前游戏进度。", size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
            icon=ft.Icons.CASINO,
        )

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                top_bar,
                _hint_card("常用操作按卡片分组：上方为集市/抽奖数值，下方为限量商品与抽奖状态卡片。"),
                base_box,
                limited_box,
                lottery_box,
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    def collect(self):
        for obj, field, fk, typ, label in self.simple_fields:
            obj[field] = _parse_value(self.field_value(fk), typ, f"{self.filename} {label}")
        for item, fk in self.limited_fields:
            item["AlreadyBoughtNum"] = _parse_value(self.field_value(fk), "int", f"{self.filename} 限量商品已购数")
        for entry, fk in self.lottery_fields:
            entry["MissingCount"] = _parse_value(self.field_value(fk), "int", f"{self.filename} 抽奖 MissingCount")


# ---------------------------------------------------------------------------
# 小矮人精灵（CoroMissionData.MissionExp）
# ---------------------------------------------------------------------------

class NatureSpriteEditor(FieldBinder):
    SPRITES = [
        (1, "Ivy · 卡卡波乐", "采集物（石头 / 木材 / 矿石 / 野花 / 药草等）", ft.Colors.PURPLE),
        (2, "Finley · 奇奇波乐", "鱼类（全部鱼类）", ft.Colors.BLUE),
        (3, "Penny · 可可波乐", "昆虫与小动物（虫子 / 青蛙等）", ft.Colors.RED),
        (4, "Honey · 库库波乐", "蜂蜜与巢蜜", ft.Colors.AMBER),
        (5, "Webby · 凯凯波乐", "蘑菇（全部菇类）", ft.Colors.GREEN),
    ]

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        data = self.user.get("CoroMissionData")
        self.data = data if isinstance(data, dict) else {}
        exp = self.data.get("MissionExp")
        self.mission_exp = exp if isinstance(exp, list) else []
        bonus_lists = self.data.get("BonusItemLists")
        self.bonus_lists = bonus_lists if isinstance(bonus_lists, list) else []
        self.bindings = []
        self._build()

    def _bonus_text(self, idx):
        if not (0 <= idx < len(self.bonus_lists)):
            return "加成道具：无数据"
        entry = self.bonus_lists[idx]
        if not isinstance(entry, dict):
            return "加成道具：无数据"
        ids = entry.get("BonusItems")
        if not isinstance(ids, list) or not any(ids):
            return "加成道具：无"
        names = []
        for iid in ids:
            try:
                iid = int(iid)
            except Exception:
                continue
            if iid:
                names.append(f"{item_name(iid)} ({iid})")
        return "当前加成道具：" + ("、".join(names) if names else "无")

    def _build(self):
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.AUTO_AWESOME, color=ft.Colors.PRIMARY, size=20),
                ft.Text("小矮人精灵", size=16, weight=ft.FontWeight.BOLD),
                ft.Text(
                    "五位小矮人精灵的等级/经验进度 (CoroMissionData.MissionExp)",
                    size=13,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            ],
        )

        cards = []
        if self.mission_exp:
            for idx, en_name, category, color in self.SPRITES:
                current = self.mission_exp[idx] if idx < len(self.mission_exp) else 0
                key = f"coro.exp.{idx}"
                tf = self.bind_field(key, "经验 / 等级进度 MissionExp", current, width=230)
                self.bindings.append((idx, key, f"{en_name} MissionExp"))
                card = _selectable_panel(
                    ft.Row(
                        spacing=12,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Icon(ft.Icons.AUTO_AWESOME, color=color, size=26),
                            ft.Column(
                                expand=True,
                                spacing=3,
                                controls=[
                                    ft.Text(f"{en_name}　[{idx}]", size=14, weight=ft.FontWeight.W_600),
                                    ft.Text(f"捐赠分类：{category}", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                    ft.Text(self._bonus_text(idx), size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                                ],
                            ),
                            tf,
                        ],
                    ),
                    padding=12,
                )
                cards.append(card)
        else:
            cards.append(ft.Text("当前存档没有 CoroMissionData.MissionExp 数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT))

        # 高级：索引 0 原始字段
        advanced_controls = []
        if self.mission_exp:
            raw_tf = self.bind_field("coro.exp.0", "MissionExp[0]（系统/保留，通常为 0）", self.mission_exp[0], width=230)
            self.bindings.append((0, "coro.exp.0", "MissionExp[0]"))
            advanced_controls.append(wrap_row([raw_tf]))
            advanced_controls.append(ft.Text(
                "JSON 数组共 " + str(len(self.mission_exp)) + " 项：索引 0 通常为 0，索引 1~5 对应五位小矮人。",
                size=12,
                color=ft.Colors.ON_SURFACE_VARIANT,
            ))
        adv_tile = ft.ExpansionTile(
            title=ft.Text("高级：原始 MissionExp 数组说明", weight=ft.FontWeight.W_600, size=14),
            subtitle=ft.Text("查看索引 0 与数组长度；一般无需修改", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
            leading=ft.Icon(ft.Icons.TUNE, size=18, color=ft.Colors.PRIMARY),
            controls=[ft.Container(padding=10, content=ft.Column(spacing=8, controls=advanced_controls or [
                ft.Text("无 MissionExp 数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            ]))],
        )

        hint = _hint_card(
            "存档 JSON 中该数值保存在 CoroMissionData.MissionExp；游戏内的精灵等级由进度换算，"
            "数值越高等级越高（最高 Lv.50 / ☆7 品质）。修改后点击顶部“保存修改”，"
            "建议先备份并进游戏确认等级变化。加成道具会随等级/季节变化，本页仅展示。"
        )

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                top_bar,
                hint,
                section("精灵等级进度（索引 1~5）", cards, icon=ft.Icons.AUTO_AWESOME),
                adv_tile,
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    def collect(self):
        if not self.mission_exp:
            return
        for idx, key, label in self.bindings:
            val = _parse_value(self.field_value(key), "int", f"{self.filename} {label}")
            if val < 0:
                raise ValueError(f"“{label}” 不能为负数")
            if idx < len(self.mission_exp):
                self.mission_exp[idx] = val
        self.data["MissionExp"] = self.mission_exp


# ---------------------------------------------------------------------------
# 田地与作物编辑器（FieldSaveDatas 内的 Crop/Ridge 对象 JSON）
# ---------------------------------------------------------------------------

class FieldDataEditor(FieldBinder):
    CROP_INT_FIELDS = [
        ("CropId", "作物ID CropId", 150),
        ("GrowthLevel", "生长阶段 GrowthLevel", 140),
        ("HP", "作物 HP", 90),
        ("SeedCropId", "种子作物ID SeedCropId", 160),
        ("SeedQuality", "种子品质 SeedQuality", 135),
        ("RepeatCount", "重复收获计数 RepeatCount", 165),
        ("RotType", "外观变体 RotType", 135),
        ("RandomValue", "随机值 RandomValue", 135),
        ("IrregularProb", "异变概率 IrregularProb", 160),
        ("FertilizerBonus", "作物肥料加成 FertilizerBonus", 180),
        ("QualityValueBonus", "品质加成 QualityValueBonus", 175),
        ("QuantityBonus", "产量加成 QuantityBonus", 155),
        ("SavedQualityValueBonus", "已存品质加成 SavedQualityValueBonus", 220),
    ]
    CROP_FLOAT_FIELDS = [
        ("Waters", "水分进度 Waters", 125),
        ("WateringCount", "浇水计数 WateringCount", 165),
    ]
    RIDGE_INT_FIELDS = [
        ("FertilizerBonus", "田地肥料加成 FertilizerBonus", 180),
        ("UnregisterDay", "注销日 UnregisterDay", 160),
    ]

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        self.field_entry = None
        self.crop_obj = {}
        self.ridge_obj = {}
        self.crop_list = []
        self.ridge_list = []
        self.tiles = []
        self.row_controls = {}
        self.selected_idx = None
        self._only_unwatered = False
        self._only_unfertilized = False
        self.orig_crop_canon = ""
        self.orig_ridge_canon = ""

        field_datas = self.user.get("FieldSaveDatas")
        if isinstance(field_datas, list):
            for entry in field_datas:
                if isinstance(entry, dict) and entry.get("FieldId") == 1:
                    self.field_entry = entry
                    break
        if self.field_entry is not None:
            try:
                self.crop_obj = self._decode_member("CropObjectSaveData", "CropObjectSaveDatas", "CropObjectSaveDatas")
                self.ridge_obj = self._decode_member("RidgeObjectSaveData", "RidgeObjectSaveDatas", "RidgeObjectSaveDatas")
            except Exception as exc:
                self.app.show_message("田地数据解析失败", str(exc), error=True)
                self.crop_obj, self.ridge_obj = {}, {}
            crops = self.crop_obj.get("CropObjectSaveDatas")
            self.crop_list = crops if isinstance(crops, list) else []
            ridges = self.ridge_obj.get("RidgeObjectSaveDatas")
            self.ridge_list = ridges if isinstance(ridges, list) else []
            self.orig_crop_canon = canonical_json(self.crop_obj)
            self.orig_ridge_canon = canonical_json(self.ridge_obj)
        self._build_tiles()

        self.crop_fields = {}
        self.ridge_fields = {}
        self._build()
        self._rebuild_rows()
        self._update_summary()
        self._refresh_dirty_ui()

    def _decode_member(self, member_key, inner_key, default_key):
        raw = self.field_entry.get(member_key) if isinstance(self.field_entry, dict) else None
        if not isinstance(raw, list):
            return {inner_key: []}
        return decode_field_blob(raw)

    def _build_tiles(self):
        def pos_key(pos):
            if not isinstance(pos, dict):
                return None
            try:
                return (round(float(pos.get("x", 0)) * 100), round(float(pos.get("z", 0)) * 100))
            except Exception:
                return None

        ridges = [r for r in self.ridge_list if isinstance(r, dict)]
        ridges.sort(key=lambda r: (
            (r.get("Position") or {}).get("z", 0) if isinstance(r.get("Position"), dict) else 0,
            (r.get("Position") or {}).get("x", 0) if isinstance(r.get("Position"), dict) else 0,
        ))
        xs = sorted({round(float((r.get("Position") or {}).get("x", 0)), 3) for r in ridges if isinstance(r.get("Position"), dict)})
        zs = sorted({round(float((r.get("Position") or {}).get("z", 0)), 3) for r in ridges if isinstance(r.get("Position"), dict)})
        crop_by_parent = {}
        crop_by_pos = {}
        for c in self.crop_list:
            if not isinstance(c, dict):
                continue
            pg = c.get("ParentGuid")
            if pg:
                crop_by_parent.setdefault(pg, c)
            k = pos_key(c.get("Position"))
            if k is not None:
                crop_by_pos.setdefault(k, c)
        used = set()
        for idx, ridge in enumerate(ridges):
            pos = ridge.get("Position") if isinstance(ridge.get("Position"), dict) else {}
            x = round(float(pos.get("x", 0)), 3)
            z = round(float(pos.get("z", 0)), 3)
            crop = crop_by_parent.get(ridge.get("Guid"))
            if crop is None:
                crop = crop_by_pos.get((round(x * 100), round(z * 100)))
            if crop is not None:
                used.add(id(crop))
            try:
                row = zs.index(z) + 1
                col = xs.index(x) + 1
            except ValueError:
                row, col = 0, 0
            self.tiles.append({
                "idx": idx,
                "ridge": ridge,
                "crop": crop,
                "row": row,
                "col": col,
                "x": x,
                "z": z,
            })

    # ---------- 构建界面 ----------
    def _build(self):
        self.summary_text = ft.Text("", size=13, color=ft.Colors.ON_SURFACE_VARIANT)
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.AGRICULTURE, color=ft.Colors.PRIMARY, size=20),
                ft.Text("田地与作物", size=16, weight=ft.FontWeight.BOLD),
                self.summary_text,
            ],
        )

        self.unwatered_filter = ft.Checkbox(label="只看未浇水", value=False, on_change=self._on_filter_change)
        self.unfertilized_filter = ft.Checkbox(label="只看未施肥", value=False, on_change=self._on_filter_change)
        toolbar = ft.Row(
            wrap=True,
            spacing=10,
            run_spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self.unwatered_filter,
                self.unfertilized_filter,
                ft.TextButton(content="全部浇水", icon=ft.Icons.WATER_DROP, on_click=lambda e: self._bulk_ridge("IsWatered", True, "全部浇水")),
                ft.TextButton(content="全部施肥", icon=ft.Icons.COMPOST, on_click=lambda e: self._bulk_ridge("IsFertilized", True, "全部施肥")),
            ],
        )

        header_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text("位置", width=56, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("作物 / 物品ID", width=170, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("阶段", width=50, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ft.Text("浇水", width=50, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER),
                    ft.Text("施肥", width=50, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.CENTER),
                    ft.Text("水分", width=64, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                ],
            ),
        )
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)
        table = ft.Container(
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    header_row,
                    ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                    self.list_view,
                ],
            ),
        )
        left = ft.Column(expand=True, spacing=8, controls=[toolbar, table])

        # --- 右侧详情 ---
        self.detail_title = ft.Text("请选择一块田", size=15, weight=ft.FontWeight.BOLD)
        self.detail_sub = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.ridge_fields["IsWatered"] = self.bind_checkbox("ridge.IsWatered", "已浇水 IsWatered", False)
        self.ridge_fields["IsFertilized"] = self.bind_checkbox("ridge.IsFertilized", "已施肥 IsFertilized", False)
        ridge_int_controls = []
        for field, label, width in self.RIDGE_INT_FIELDS:
            tf = self.bind_field(f"ridge.{field}", label, 0, width=width)
            self.ridge_fields[field] = tf
            ridge_int_controls.append(tf)
        self.water_tick_text = ft.Text("", size=11, color=ft.Colors.ON_SURFACE_VARIANT)
        ridge_box = section(
            "田地状态 (RidgeObjectSaveDatas)",
            [
                wrap_row([self.ridge_fields["IsWatered"], self.ridge_fields["IsFertilized"]]),
                wrap_row(ridge_int_controls),
                self.water_tick_text,
            ],
            icon=ft.Icons.LANDSCAPE,
        )

        self.crop_name = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        crop_id_tf = self.bind_field("crop.CropId", "作物ID CropId", 0, width=150)
        self.crop_fields["CropId"] = crop_id_tf
        pick_btn = ft.IconButton(icon=ft.Icons.SEARCH, tooltip="选择作物物品", on_click=self._open_crop_picker)
        sync_btn = ft.TextButton(content="同步种子ID", icon=ft.Icons.SYNC, on_click=self._sync_seed_id)
        crop_basic_controls = [crop_id_tf, pick_btn, sync_btn]
        for field, label, width in self.CROP_FLOAT_FIELDS[:1]:
            tf = self.bind_field(f"crop.{field}", label, 0, width=width)
            self.crop_fields[field] = tf
            crop_basic_controls.append(tf)
        for field, label, width in self.CROP_INT_FIELDS:
            if field == "CropId":
                continue
            tf = self.bind_field(f"crop.{field}", label, 0, width=width)
            self.crop_fields[field] = tf
        for field, label, width in self.CROP_FLOAT_FIELDS[1:]:
            tf = self.bind_field(f"crop.{field}", label, 0, width=width)
            self.crop_fields[field] = tf

        def get_tf(name):
            return self.crop_fields[name]

        crop_fields_body = ft.Column(
            spacing=8,
            controls=[
                wrap_row(crop_basic_controls),
                self.crop_name,
                wrap_row([
                    get_tf("GrowthLevel"),
                    get_tf("HP"),
                    get_tf("WateringCount"),
                    get_tf("SeedCropId"),
                    get_tf("SeedQuality"),
                ]),
                wrap_row([
                    get_tf("RepeatCount"),
                    get_tf("RotType"),
                    get_tf("RandomValue"),
                    get_tf("IrregularProb"),
                ]),
                wrap_row([
                    get_tf("FertilizerBonus"),
                    get_tf("QualityValueBonus"),
                    get_tf("QuantityBonus"),
                    get_tf("SavedQualityValueBonus"),
                ]),
            ],
        )
        self.no_crop_note = ft.Text("此格没有作物对象（空地/未种植）。", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.crop_fields_body = crop_fields_body
        crop_box = section("作物数据 (CropObjectSaveDatas)", [self.no_crop_note, crop_fields_body], icon=ft.Icons.LOCAL_FLORIST)

        self.dirty_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.apply_btn = ft.FilledButton(content="应用修改", icon=ft.Icons.CHECK, on_click=self._apply_selected)
        self.revert_btn = ft.OutlinedButton(content="还原输入", icon=ft.Icons.UNDO, on_click=self._revert_selected)
        self.detail_placeholder = _empty_placeholder(
            ft.Icons.TOUCH_APP,
            "从左侧选择一块田",
            "可编辑该格是否浇水/施肥、作物 ID、生长阶段、品质与产量加成等；切换格子会自动应用已修改的输入。",
        )
        self.detail_body = ft.Column(
            visible=False,
            spacing=10,
            controls=[
                ft.Column(spacing=2, controls=[self.detail_title, self.detail_sub]),
                ridge_box,
                crop_box,
                wrap_row([self.apply_btn, self.revert_btn, self.dirty_text]),
            ],
        )
        detail_host = _selectable_panel(
            ft.Column(spacing=10, controls=[self.detail_placeholder, self.detail_body]),
            padding=12,
        )
        right = ft.Container(
            width=450,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                controls=[detail_host],
            ),
        )
        main = ft.Row(
            expand=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[left, right],
        )
        hint = _hint_card(
            "已解码 FieldId=1 的 54 格农田（9×6）：RidgeObjectSaveDatas 保存每格浇水/施肥/肥料加成，"
            "CropObjectSaveDatas 保存作物 ID、生长阶段与品质/产量加成；修改后点击“应用修改”或直接保存。"
        )
        self.view = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                spacing=10,
                controls=[top_bar, hint, main],
            ),
        )

        if not self.tiles:
            self.detail_placeholder.visible = True

    # ---------- 工具 ----------
    @staticmethod
    def _fmt_orig(value):
        return "" if value is None else str(value)

    def _crop_label(self, crop):
        if not isinstance(crop, dict):
            return "（空地）"
        iid = crop.get("CropId", 0)
        return f"{item_name(iid)} ({iid})" if iid else "（无作物）"

    def _tile_title(self, tile):
        return f"田地 {tile['row']} 行 {tile['col']} 列（x={tile['x']}, z={tile['z']}）"

    def _update_summary(self):
        total = len(self.tiles)
        crops = sum(1 for t in self.tiles if isinstance(t.get("crop"), dict))
        watered = sum(1 for t in self.tiles if t["ridge"].get("IsWatered"))
        fertilized = sum(1 for t in self.tiles if t["ridge"].get("IsFertilized"))
        self.summary_text.value = f"共 {total} 格 · 有作物 {crops} 格 · 已浇水 {watered} · 已施肥 {fertilized}"

    def _visible_tiles(self):
        for t in self.tiles:
            r = t["ridge"]
            if self._only_unwatered and r.get("IsWatered"):
                continue
            if self._only_unfertilized and r.get("IsFertilized"):
                continue
            yield t

    def _rebuild_rows(self):
        self.row_controls = {}
        rows = []
        for tile in self._visible_tiles():
            idx = tile["idx"]
            r = tile["ridge"]
            crop = tile.get("crop")
            pos_txt = ft.Text(f"{tile['row']}-{tile['col']}", width=56, size=12, font_family="Menlo", color=ft.Colors.ON_SURFACE_VARIANT)
            name_txt = ft.Text(
                self._crop_label(crop),
                width=170,
                size=12,
                no_wrap=True,
                overflow=ft.TextOverflow.ELLIPSIS,
            )
            growth_txt = ft.Text("-", width=50, size=12, text_align=ft.TextAlign.RIGHT)
            water_txt = ft.Text("", width=50, size=13, text_align=ft.TextAlign.CENTER)
            fert_txt = ft.Text("", width=50, size=13, text_align=ft.TextAlign.CENTER)
            waters_txt = ft.Text("-", width=64, size=12, text_align=ft.TextAlign.RIGHT, color=ft.Colors.ON_SURFACE_VARIANT)
            row = ft.Container(
                data=idx,
                padding=ft.Padding.symmetric(horizontal=8, vertical=5),
                border_radius=6,
                bgcolor=ft.Colors.SECONDARY_CONTAINER if idx == self.selected_idx else None,
                on_click=self._on_row_click,
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[pos_txt, name_txt, growth_txt, water_txt, fert_txt, waters_txt],
                ),
            )
            self.row_controls[idx] = {
                "row": row,
                "name": name_txt,
                "growth": growth_txt,
                "water": water_txt,
                "fert": fert_txt,
                "waters": waters_txt,
            }
            self._refresh_row_text(idx)
            rows.append(row)
        if not rows:
            rows = [_empty_placeholder(
                ft.Icons.LANDSCAPE,
                "没有可显示的田地格子",
                "当前存档没有 FieldId=1 的 Ridge 数据，或筛选后无结果。",
            )]
        self.list_view.controls = rows

    def _refresh_row_text(self, idx):
        refs = self.row_controls.get(idx)
        if not refs or not (0 <= idx < len(self.tiles)):
            return
        tile = self.tiles[idx]
        r = tile["ridge"]
        c = tile.get("crop")
        refs["name"].value = self._crop_label(c)
        if isinstance(c, dict):
            refs["growth"].value = str(c.get("GrowthLevel", 0))
            try:
                refs["waters"].value = f"{float(c.get('Waters', 0)):.1f}"
            except Exception:
                refs["waters"].value = str(c.get("Waters", 0))
        else:
            refs["growth"].value = "-"
            refs["waters"].value = "-"
        refs["water"].value = "✓" if r.get("IsWatered") else "—"
        refs["fert"].value = "✓" if r.get("IsFertilized") else "—"

    def _refresh_row(self, idx):
        self._refresh_row_text(idx)

    # ---------- 选择与表单 ----------
    def _on_row_click(self, event):
        self._request_select(event.control.data)

    def _on_filter_change(self, event):
        self._only_unwatered = bool(self.unwatered_filter.value)
        self._only_unfertilized = bool(self.unfertilized_filter.value)
        self._rebuild_rows()
        self.page.update()

    def _tile_dirty(self, tile):
        r = tile["ridge"]
        for field, _label, _width in self.RIDGE_INT_FIELDS:
            key = f"ridge.{field}"
            if (self.field_value(key) or "").strip() != self._fmt_orig(r.get(field, 0)):
                return True
        if bool(self.bool_values.get("ridge.IsWatered", False)) != bool(r.get("IsWatered", False)):
            return True
        if bool(self.bool_values.get("ridge.IsFertilized", False)) != bool(r.get("IsFertilized", False)):
            return True
        c = tile.get("crop")
        if isinstance(c, dict):
            for field, _label, _width in self.CROP_INT_FIELDS:
                key = f"crop.{field}"
                if (self.field_value(key) or "").strip() != self._fmt_orig(c.get(field, 0)):
                    return True
            for field, _label, _width in self.CROP_FLOAT_FIELDS:
                key = f"crop.{field}"
                if (self.field_value(key) or "").strip() != self._fmt_orig(c.get(field, 0)):
                    return True
        return False

    def _refresh_dirty_ui(self):
        if self.selected_idx is None:
            self.dirty_text.value = ""
            self.apply_btn.disabled = True
            return
        tile = self.tiles[self.selected_idx]
        dirty = self._tile_dirty(tile)
        self.dirty_text.value = "● 有未应用的修改" if dirty else "已与存档一致"
        self.dirty_text.color = ft.Colors.ERROR if dirty else ft.Colors.ON_SURFACE_VARIANT
        self.apply_btn.disabled = not dirty

    def _after_field_change(self, key):
        if key.startswith("crop.") or key.startswith("ridge."):
            if key == "crop.CropId":
                self._refresh_crop_name()
            self._refresh_dirty_ui()
            try:
                self.dirty_text.update()
                self.apply_btn.update()
            except Exception:
                pass

    def _after_checkbox_change(self, key):
        if key.startswith("ridge."):
            self._refresh_dirty_ui()
            try:
                self.dirty_text.update()
                self.apply_btn.update()
            except Exception:
                pass

    def _refresh_crop_name(self):
        raw = self.field_value("crop.CropId") if "crop.CropId" in self.fields else ""
        try:
            iid = int((raw or "").strip())
        except Exception:
            iid = 0
        self.crop_name.value = f"当前作物：{item_name(iid) if iid else '（空）'}"
        try:
            self.crop_name.update()
        except Exception:
            pass

    def _populate_tile(self, tile):
        r = tile["ridge"]
        c = tile.get("crop")
        for field, _label, _width in self.RIDGE_INT_FIELDS:
            self.set_field_value(f"ridge.{field}", r.get(field, 0))
        for field, key in (("IsWatered", "ridge.IsWatered"), ("IsFertilized", "ridge.IsFertilized")):
            val = bool(r.get(field, False))
            self.bool_values[key] = val
            cb = self.ridge_fields.get(field)
            if cb is not None:
                cb.value = val
        self.water_tick_text.value = f"上次浇水时间戳 WaterDateTimeTicks：{r.get('WaterDateTimeTicks', 0)}"
        if isinstance(c, dict):
            self.no_crop_note.visible = False
            self.crop_fields_body.visible = True
            for field, _label, _width in self.CROP_INT_FIELDS:
                self.set_field_value(f"crop.{field}", c.get(field, 0))
            for field, _label, _width in self.CROP_FLOAT_FIELDS:
                self.set_field_value(f"crop.{field}", c.get(field, 0))
            self._refresh_crop_name()
        else:
            self.no_crop_note.visible = True
            self.crop_fields_body.visible = False
            self.crop_name.value = "当前作物：（无）"
        self.detail_title.value = self._tile_title(tile)
        self.detail_sub.value = (
            f"Ridge {r.get('Guid', '')[:8]}… · "
            + (f"Crop {c.get('Guid', '')[:8]}…" if isinstance(c, dict) else "无 Crop 对象")
        )

    def _select_index(self, idx):
        if not (0 <= idx < len(self.tiles)):
            return
        prev = self.selected_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_idx = idx
        if idx in self.row_controls:
            self.row_controls[idx]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
        self.detail_placeholder.visible = False
        self.detail_body.visible = True
        self._populate_tile(self.tiles[idx])
        self._refresh_dirty_ui()
        self.page.update()

    def _request_select(self, idx):
        if idx == self.selected_idx:
            return
        if self.selected_idx is not None:
            tile = self.tiles[self.selected_idx]
            if self._tile_dirty(tile):
                try:
                    self._apply_tile(tile, notify=False, silent=True)
                except ValueError as exc:
                    self.app.show_message("输入错误", str(exc), error=True)
                    return
        self._select_index(idx)

    def _parse_and_apply(self, tile):
        r = tile["ridge"]
        c = tile.get("crop")
        nonneg = {"CropId", "GrowthLevel", "HP", "SeedCropId", "SeedQuality", "RepeatCount", "RotType", "RandomValue", "IrregularProb", "FertilizerBonus", "QualityValueBonus", "QuantityBonus", "SavedQualityValueBonus"}
        ridge_vals = {}
        for field, label, _width in self.RIDGE_INT_FIELDS:
            val = _parse_value(self.field_value(f"ridge.{field}"), "int", f"{self.filename} {self._tile_title(tile)} {label}")
            if field == "UnregisterDay" and val < 0:
                raise ValueError(f"“{label}” 不能为负数")
            ridge_vals[field] = val
        watered = bool(self.bool_values.get("ridge.IsWatered", False))
        fertilized = bool(self.bool_values.get("ridge.IsFertilized", False))
        crop_int_vals = {}
        crop_float_vals = {}
        if isinstance(c, dict):
            for field, label, _width in self.CROP_INT_FIELDS:
                val = _parse_value(self.field_value(f"crop.{field}"), "int", f"{self.filename} {self._tile_title(tile)} {label}")
                if field in nonneg and val < 0:
                    raise ValueError(f"“{label}” 不能为负数")
                if field == "CropId" and val <= 0:
                    raise ValueError("作物ID CropId 必须大于 0")
                crop_int_vals[field] = val
            for field, label, _width in self.CROP_FLOAT_FIELDS:
                val = _parse_value(self.field_value(f"crop.{field}"), "float", f"{self.filename} {self._tile_title(tile)} {label}")
                if val < 0:
                    raise ValueError(f"“{label}” 不能为负数")
                crop_float_vals[field] = val
        r.update(ridge_vals)
        r["IsWatered"] = watered
        r["IsFertilized"] = fertilized
        if isinstance(c, dict):
            c.update(crop_int_vals)
            c.update(crop_float_vals)
        return True

    def _apply_tile(self, tile, notify=False, silent=False):
        self._parse_and_apply(tile)
        self._populate_tile(tile)
        idx = tile["idx"]
        self._refresh_row(idx)
        self._update_summary()
        self._refresh_dirty_ui()
        if notify and not silent:
            self.page.update()
            self.app.set_status(f"{self.filename}: 已修改{self._tile_title(tile)}的田地数据（尚未保存到磁盘）")

    def _apply_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先从左侧列表选择一块田")
            return
        tile = self.tiles[self.selected_idx]
        try:
            self._apply_tile(tile, notify=True)
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)

    def _revert_selected(self, event=None):
        if self.selected_idx is None:
            self.app.show_message("提示", "请先从左侧列表选择一块田")
            return
        tile = self.tiles[self.selected_idx]
        self._populate_tile(tile)
        self._refresh_dirty_ui()
        self.page.update()
        self.app.set_status(f"{self.filename}: 已还原{self._tile_title(tile)}的输入")

    def _bulk_ridge(self, field, value, action_label):
        def do():
            for tile in self.tiles:
                tile["ridge"][field] = value
            if self.selected_idx is not None:
                key = {"IsWatered": "ridge.IsWatered", "IsFertilized": "ridge.IsFertilized"}[field]
                self.bool_values[key] = bool(value)
                cb = self.ridge_fields.get(field)
                if cb is not None:
                    cb.value = bool(value)
            for t in self.tiles:
                self._refresh_row(t["idx"])
            self._update_summary()
            self._refresh_dirty_ui()
            self.page.update()
            self.app.set_status(f"{self.filename}: 已将全部 {len(self.tiles)} 格设为{action_label}（尚未保存到磁盘）")
        self.app.confirm(
            "确认批量修改",
            f"确定要把全部 {len(self.tiles)} 块田设为“{action_label}”吗？",
            do,
        )

    # ---------- 选择委派 ----------
    def _open_crop_picker(self, event=None):
        initial = None
        try:
            initial = int((self.field_value("crop.CropId") or "").strip())
        except Exception:
            initial = None

        def on_pick(iid):
            self.set_field_value("crop.CropId", iid)
            self._refresh_crop_name()
            self._refresh_dirty_ui()
            self.page.update()

        ItemPickerDialog(self.page, initial, on_pick).open()

    def _sync_seed_id(self, event=None):
        raw = (self.field_value("crop.CropId") or "").strip()
        try:
            int(raw)
        except Exception:
            self.app.show_message("输入错误", "请先填写有效的作物ID CropId", error=True)
            return
        self.set_field_value("crop.SeedCropId", raw)
        self._refresh_dirty_ui()
        self.page.update()
        self.app.set_status(f"{self.filename}: 已将种子作物ID SeedCropId 同步为 CropId={raw}")

    def collect(self):
        if self.selected_idx is not None:
            tile = self.tiles[self.selected_idx]
            if self._tile_dirty(tile):
                self._apply_tile(tile, notify=False, silent=True)
        if not isinstance(self.field_entry, dict):
            return
        if canonical_json(self.crop_obj) != self.orig_crop_canon and "CropObjectSaveData" in self.field_entry:
            self.field_entry["CropObjectSaveData"] = encode_field_blob(self.crop_obj)
            self.orig_crop_canon = canonical_json(self.crop_obj)
        if canonical_json(self.ridge_obj) != self.orig_ridge_canon and "RidgeObjectSaveData" in self.field_entry:
            self.field_entry["RidgeObjectSaveData"] = encode_field_blob(self.ridge_obj)
            self.orig_ridge_canon = canonical_json(self.ridge_obj)


# ---------------------------------------------------------------------------
# 工具强化编辑器（ToolSaveDatas）
# ---------------------------------------------------------------------------

class ToolEditor(FieldBinder):
    TOOLTYPE_NAMES = {
        1: "斧头",
        2: "镰刀",
        5: "鱼竿",
        6: "锄头",
        7: "洒水壶",
        10: "挤奶器",
        12: "剃毛剪",
        13: "毛刷",
    }

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        self.records = []
        self._tool_by_index = {}
        self._build()
        for rec in self.records:
            self._refresh_name(rec)

    def _build(self):
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.BUILD, color=ft.Colors.PRIMARY, size=20),
                ft.Text("工具升级", size=16, weight=ft.FontWeight.BOLD),
                ft.Text("ToolSaveDatas 中的工具 Id / Level", size=13, color=ft.Colors.ON_SURFACE_VARIANT),
            ],
        )
        hint = _hint_card(
            "ToolSaveDatas 的 SaveData 与田地数据使用同一套编码（MT19937 + raw deflate JSON）。"
            "解码后字段为 Id（工具物品ID）、ToolType（工具类型）、Level（工具强化等级，与 Id 对应）。"
            "修改后点击顶部“保存修改”写盘；建议先备份。"
        )

        cards = []
        raw_list = self.user.get("ToolSaveDatas")
        if isinstance(raw_list, list):
            for idx, td in enumerate(raw_list):
                if not isinstance(td, dict):
                    continue
                tt = td.get("ToolType", 0)
                try:
                    obj = decode_field_blob(td.get("SaveData", []))
                except Exception as exc:
                    self.app.show_message("工具数据解析失败", f"第 {idx + 1} 项 ToolType={tt}：{exc}", error=True)
                    continue
                if not isinstance(obj, dict):
                    continue
                rec = {
                    "idx": idx,
                    "td": td,
                    "obj": obj,
                    "orig": canonical_json(obj),
                    "tool_type": tt,
                    "type_name": self.TOOLTYPE_NAMES.get(tt, f"ToolType {tt}"),
                    "keys": {},
                }
                id_key = f"tool.{idx}.Id"
                level_key = f"tool.{idx}.Level"
                rec["keys"]["Id"] = id_key
                rec["keys"]["Level"] = level_key
                id_tf = self.bind_field(id_key, "Id 工具物品ID", obj.get("Id", 0), width=150)
                level_tf = self.bind_field(level_key, "Level 强化等级", obj.get("Level", 0), width=140)
                name_label = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
                rec["name_label"] = name_label
                rec["id_tf"] = id_tf
                rec["level_tf"] = level_tf
                self.records.append(rec)
                self._tool_by_index[idx] = rec
                cards.append(ft.Container(
                    width=390,
                    padding=12,
                    border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                    border_radius=10,
                    bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                    content=ft.Column(
                        spacing=8,
                        controls=[
                            ft.Row(
                                spacing=8,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                controls=[
                                    ft.Icon(ft.Icons.CONSTRUCTION, color=ft.Colors.PRIMARY, size=22),
                                    ft.Column(
                                        spacing=0,
                                        controls=[
                                            ft.Text(f"#{idx + 1}  ToolType {tt} · {rec['type_name']}", size=13, weight=ft.FontWeight.W_600),
                                            name_label,
                                        ],
                                    ),
                                ],
                            ),
                            wrap_row([id_tf, level_tf]),
                        ],
                    ),
                ))

        if not cards:
            cards = [ft.Text("当前存档没有可解析的 ToolSaveDatas 数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                top_bar,
                hint,
                section("工具配置与强化等级", [wrap_row(cards)], icon=ft.Icons.BUILD),
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    def _refresh_name(self, rec):
        raw = self.field_value(rec["keys"]["Id"])
        try:
            iid = int((raw or "").strip())
        except Exception:
            iid = 0
        name = item_name(iid) if iid else "（空）"
        rec["name_label"].value = f"当前工具：{name}"
        try:
            rec["name_label"].update()
        except Exception:
            pass

    def _after_field_change(self, key):
        if key.startswith("tool.") and key.endswith(".Id"):
            try:
                idx = int(key.split(".")[1])
            except Exception:
                return
            rec = self._tool_by_index.get(idx)
            if rec is not None:
                self._refresh_name(rec)

    def collect(self):
        for rec in self.records:
            obj = rec["obj"]
            id_key = rec["keys"]["Id"]
            level_key = rec["keys"]["Level"]
            iid = _parse_value(self.field_value(id_key), "int", f"{self.filename} 工具#{rec['idx'] + 1} Id")
            level = _parse_value(self.field_value(level_key), "int", f"{self.filename} 工具#{rec['idx'] + 1} Level")
            if iid <= 0:
                raise ValueError(f"工具#{rec['idx'] + 1} 的 Id 必须大于 0")
            if level < 0:
                raise ValueError(f"工具#{rec['idx'] + 1} 的 Level 不能为负数")
            obj["Id"] = iid
            obj["Level"] = level
            obj.setdefault("ToolType", rec["tool_type"])
            if canonical_json(obj) != rec["orig"]:
                rec["td"]["SaveData"] = encode_field_blob(obj)
                rec["orig"] = canonical_json(obj)


# ---------------------------------------------------------------------------
# 畜舍与可骑乘动物（FarmAnimalData.Barns / RideableAnimalData）
# ---------------------------------------------------------------------------

class FacilityEditor(FieldBinder):
    RIDE_LABELS = {
        "FriendPoint": "亲密度 FriendPoint",
        "TrainingPoint": "训练点数 TrainingPoint",
        "HappyPoint": "心情 HappyPoint",
        "HealthPoint": "健康度 HealthPoint",
        "GrowUpDays": "成长天数 GrowUpDays",
        "FriendShipPoint": "好感度 FriendShipPoint",
    }

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        farm = self.user.get("FarmAnimalData")
        self.farm = farm if isinstance(farm, dict) else {}
        barns = self.farm.get("Barns")
        self.barns = barns if isinstance(barns, list) else []
        ride = self.user.get("RideableAnimalData")
        self.ride = ride if isinstance(ride, dict) else {}
        params = self.ride.get("Parameters")
        self.ride_params = params if isinstance(params, list) else []
        self.records = []
        self.barn_rows = {}
        self.barn_selected = None
        self.ride_bindings = []
        self.ride_checkboxes = {}
        self._build()
        self._rebuild_barn_rows()
        if self.records:
            self._select_barn_idx(0, refresh=False)
        self._refresh_ride_names()

    def _build(self):
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.HOME_WORK, color=ft.Colors.PRIMARY, size=20),
                ft.Text("畜舍与马匹", size=16, weight=ft.FontWeight.BOLD),
                ft.Text(
                    f"FarmAnimalData.Barns 共 {len(self.barns)} 座 · RideableAnimalData 参数 {len(self.ride_params)} 条",
                    size=13,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
            ],
        )
        hint = _hint_card(
            "畜舍可编辑饲料槽数量、自动喂食/早晚喂食状态，以及产品容器中的物品ID/数量/品质。"
            "马匹数据（RideableAnimalData.Parameters）会在存档存在参数时显示，可编辑其中的数值与布尔字段。"
        )

        # ---------- 畜舍：左侧列表 + 右侧详情 ----------
        barn_panels = []
        barn_rows_controls = []
        for bi, barn in enumerate(self.barns):
            if not isinstance(barn, dict):
                continue
            rec = {
                "bi": bi,
                "obj": barn,
                "feed": [],
                "eggs": [],
                "bools": [],
            }
            # 饲料槽
            feed_controls = []
            feed_boxes = barn.get("FeedBoxContainers")
            if isinstance(feed_boxes, list):
                for ci, box in enumerate(feed_boxes):
                    if not isinstance(box, dict):
                        continue
                    fk = f"barn.{bi}.feed.{ci}"
                    tf = self.bind_field(fk, "FeedCount", box.get("FeedCount", 0), width=110)
                    rec["feed"].append((box, fk))
                    feed_controls.append(ft.Container(
                        width=155,
                        padding=8,
                        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                        border_radius=8,
                        bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                        content=ft.Column(
                            spacing=4,
                            controls=[
                                ft.Text(f"饲料槽 #{ci + 1}（Category {box.get('Category', 0)}）", size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                                tf,
                            ],
                        ),
                    ))
            if not feed_controls:
                feed_controls = [ft.Text("该畜舍没有饲料槽数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]

            # 自动喂食 / 喂食执行状态
            bool_controls = []
            for field, label in (
                ("ExistAutoFeeding", "已开启自动喂食 ExistAutoFeeding"),
                ("ExecutedMorningFeed", "早间已喂 ExecutedMorningFeed"),
                ("ExecutedNigheFeed", "晚间已喂 ExecutedNigheFeed"),
            ):
                fk = f"barn.{bi}.{field}"
                cb = self.bind_checkbox(fk, label, barn.get(field, False))
                rec["bools"].append((barn, field, fk, cb))
                bool_controls.append(cb)

            # 产品容器（蛋/副产品）
            egg_rows = []
            eggs = barn.get("ProductEggContainers")
            if isinstance(eggs, list):
                for ei, egg in enumerate(eggs):
                    if not isinstance(egg, dict):
                        continue
                    specs = {}
                    for field, label, width in (
                        ("ItemId", "ItemId", 120),
                        ("Count", "Count", 85),
                        ("Quality", "Quality", 85),
                    ):
                        fk = f"barn.{bi}.egg.{ei}.{field}"
                        specs[field] = fk
                        if field == "ItemId":
                            tf = self.bind_field(fk, label, egg.get(field, 0), width=width)
                        else:
                            tf = self.bind_field(fk, label, egg.get(field, 0), width=width)
                        egg_rows.append((ei, field, tf))
                    rec["eggs"].append((egg, specs))
            egg_controls = []
            if egg_rows:
                grouped = {}
                for ei, field, tf in egg_rows:
                    grouped.setdefault(ei, []).append(tf)
                for ei in sorted(grouped):
                    egg_controls.append(ft.Row(
                        wrap=True,
                        spacing=6,
                        run_spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            ft.Text(f"产品槽 #{ei + 1}", width=82, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                            *grouped[ei],
                        ],
                    ))
            else:
                egg_controls = [ft.Text("没有产品容器", size=12, color=ft.Colors.ON_SURFACE_VARIANT)]

            rec["dirty_text"] = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
            rec["apply_btn"] = ft.FilledButton(
                content="应用修改",
                icon=ft.Icons.CHECK,
                on_click=lambda e, r=rec: self._apply_barn_safe(r),
            )
            rec["revert_btn"] = ft.OutlinedButton(
                content="还原输入",
                icon=ft.Icons.UNDO,
                on_click=lambda e, r=rec: self._revert_barn(r),
            )
            rec["panel"] = ft.Column(
                visible=False,
                spacing=10,
                controls=[
                    ft.Column(
                        spacing=2,
                        controls=[
                            ft.Text(f"畜舍 #{bi + 1} · FacilityId {barn.get('FacilityId', 0)}", size=15, weight=ft.FontWeight.BOLD),
                            ft.Text(
                                f"FieldId {barn.get('FieldId', 0)} · Guid {barn.get('Guid', '')}",
                                size=11,
                                color=ft.Colors.ON_SURFACE_VARIANT,
                            ),
                        ],
                    ),
                    ft.Container(
                        padding=10,
                        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                        border_radius=8,
                        content=ft.Column(
                            spacing=8,
                            controls=[
                                ft.Text("饲料与喂食状态", size=13, weight=ft.FontWeight.W_600),
                                wrap_row(feed_controls),
                                wrap_row(bool_controls),
                            ],
                        ),
                    ),
                    ft.ExpansionTile(
                        title=ft.Text("产品容器 (ProductEggContainers)", weight=ft.FontWeight.W_600, size=13),
                        subtitle=ft.Text("可编辑每格产出的 ItemId / Count / Quality", size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                        leading=ft.Icon(ft.Icons.EGG_ALT, size=18, color=ft.Colors.PRIMARY),
                        controls=[ft.Container(padding=8, content=ft.Column(spacing=8, controls=egg_controls))],
                    ),
                    wrap_row([rec["apply_btn"], rec["revert_btn"], rec["dirty_text"]]),
                ],
            )
            barn_panels.append(rec["panel"])
            self.records.append(rec)

            # 左侧列表行
            fac_txt = ft.Text(str(barn.get("FacilityId", 0)), width=90, size=13, font_family="Menlo")
            field_txt = ft.Text(str(barn.get("FieldId", 0)), width=68, size=13)
            animal_txt = ft.Text(str(self._barn_animal_count(barn)), width=65, size=13, text_align=ft.TextAlign.RIGHT)
            feed_txt = ft.Text(str(self._barn_feed_total(barn)), width=75, size=13, text_align=ft.TextAlign.RIGHT)
            row = ft.Container(
                data=bi,
                padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                border_radius=6,
                on_click=self._on_barn_row_click,
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text(f"#{bi + 1}", width=36, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                        fac_txt, field_txt, animal_txt, feed_txt,
                    ],
                ),
            )
            rec["row_refs"] = {"row": row, "animal": animal_txt, "feed": feed_txt}
            self.barn_rows[bi] = rec["row_refs"]
            barn_rows_controls.append(row)

        if self.records:
            header = ft.Container(
                padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
                content=ft.Row(
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    controls=[
                        ft.Text("#", width=36, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text("FacilityId", width=90, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text("区域", width=68, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text("动物", width=65, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                        ft.Text("饲料合计", width=75, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                    ],
                ),
            )
            left = ft.Container(
                width=360,
                border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
                border_radius=8,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                content=ft.Column(
                    spacing=0,
                    controls=[
                        header,
                        ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                        ft.Column(spacing=2, controls=barn_rows_controls),
                    ],
                ),
            )
            self.barn_placeholder = _empty_placeholder(
                ft.Icons.HOME_WORK,
                "从左侧选择一座畜舍",
                "选中后可编辑饲料槽数量、喂食状态与产品容器。",
            )
            right = ft.Container(
                expand=True,
                content=ft.Column(
                    spacing=10,
                    controls=[self.barn_placeholder, *barn_panels],
                ),
            )
            barn_main = ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.START,
                controls=[left, right],
            )
            barn_controls = [barn_main]
        else:
            self.barn_placeholder = None
            barn_controls = [_empty_placeholder(
                ft.Icons.HOME_WORK,
                "当前存档没有畜舍数据",
                "建造畜舍后这里会列出可编辑的畜舍与饲料槽。",
            )]
        barn_box = section("畜舍 (FarmAnimalData.Barns)", barn_controls, icon=ft.Icons.HOME_WORK)

        # ---------- 可骑乘动物（马匹） ----------
        ride_controls = []
        if self.ride_params:
            domesticated = self.ride.get("DomesticatedList")
            if isinstance(domesticated, list) and domesticated:
                ride_controls.append(ft.Text(
                    f"DomesticatedList 共 {len(domesticated)} 项（只读）；以下为 Parameters 中的可编辑标量字段。",
                    size=12,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ))
            for pi, p in enumerate(self.ride_params):
                if not isinstance(p, dict):
                    continue
                controls = []
                for key, val in p.items():
                    if key in ("Guid",) or key.endswith("Guid"):
                        continue
                    fk = f"ride.{pi}.{key}"
                    label = self.RIDE_LABELS.get(key, key)
                    if isinstance(val, bool):
                        cb = self.bind_checkbox(fk, label, val)
                        self.ride_checkboxes[fk] = cb
                        self.ride_bindings.append((p, key, "bool", fk, label))
                        controls.append(cb)
                    elif isinstance(val, int):
                        controls.append(self.bind_field(fk, label, val, width=145))
                        self.ride_bindings.append((p, key, "int", fk, label))
                    elif isinstance(val, float):
                        controls.append(self.bind_field(fk, label, val, width=145))
                        self.ride_bindings.append((p, key, "float", fk, label))
                ride_controls.append(_selectable_panel(
                    ft.Column(
                        spacing=8,
                        controls=[
                            ft.Text(
                                f"马匹 #{pi + 1} {p.get('Name', '')} · MasterId {p.get('FieldAnimalMasterId', 0)}",
                                size=13,
                                weight=ft.FontWeight.W_600,
                            ),
                            wrap_row(controls) if controls else ft.Text("该条目没有可编辑的标量字段", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                        ],
                    ),
                    padding=12,
                ))
        else:
            ride_controls.append(_empty_placeholder(
                ft.Icons.PETS,
                "当前存档没有可骑乘动物数据",
                "RideableAnimalData.Parameters 为空（尚未获得马匹或该版本不在此字段保存）。",
            ))
        ride_box = section("可骑乘动物 (RideableAnimalData)", ride_controls, icon=ft.Icons.PETS)

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[top_bar, hint, barn_box, ride_box],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    # ---------- 畜舍工具 ----------
    @staticmethod
    def _barn_animal_count(barn):
        arr = barn.get("AnimalContainers")
        if isinstance(arr, list):
            return sum(1 for x in arr if isinstance(x, str) and x)
        return 0

    @staticmethod
    def _barn_feed_total(barn):
        boxes = barn.get("FeedBoxContainers")
        if not isinstance(boxes, list):
            return 0
        total = 0
        for b in boxes:
            if isinstance(b, dict):
                try:
                    total += int(b.get("FeedCount", 0) or 0)
                except Exception:
                    pass
        return total

    def _record_by_bi(self, bi):
        for rec in self.records:
            if rec["bi"] == bi:
                return rec
        return None

    def _rebuild_barn_rows(self):
        for rec in self.records:
            bi = rec["bi"]
            refs = self.barn_rows.get(bi)
            if not refs:
                continue
            refs["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER if bi == self.barn_selected else None
            refs["animal"].value = str(self._barn_animal_count(rec["obj"]))
            refs["feed"].value = str(self._barn_feed_total(rec["obj"]))

    def _barn_dirty(self, rec):
        obj = rec["obj"]
        for box, fk in rec["feed"]:
            if (self.field_value(fk) or "").strip() != str(box.get("FeedCount", 0)):
                return True
        for egg, specs in rec["eggs"]:
            for field, fk in specs.items():
                if (self.field_value(fk) or "").strip() != str(egg.get(field, 0)):
                    return True
        for _obj, field, fk, _cb in rec["bools"]:
            if bool(self.bool_values.get(fk, False)) != bool(obj.get(field, False)):
                return True
        return False

    def _refresh_barn_dirty(self, rec):
        dirty = self._barn_dirty(rec)
        rec["dirty_text"].value = "● 有未应用的修改" if dirty else "已与存档一致"
        rec["dirty_text"].color = ft.Colors.ERROR if dirty else ft.Colors.ON_SURFACE_VARIANT
        rec["apply_btn"].disabled = not dirty
        try:
            rec["dirty_text"].update()
            rec["apply_btn"].update()
        except Exception:
            pass

    def _populate_barn(self, rec):
        obj = rec["obj"]
        for box, fk in rec["feed"]:
            self.set_field_value(fk, box.get("FeedCount", 0))
        for egg, specs in rec["eggs"]:
            for field, fk in specs.items():
                self.set_field_value(fk, egg.get(field, 0))
        for _o, field, fk, cb in rec["bools"]:
            val = bool(obj.get(field, False))
            self.bool_values[fk] = val
            if cb is not None:
                cb.value = val

    def _apply_barn(self, rec, notify=False, silent=False):
        obj = rec["obj"]
        feed_vals = []
        for box, fk in rec["feed"]:
            val = _parse_value(self.field_value(fk), "int", f"{self.filename} 畜舍#{rec['bi'] + 1} FeedCount")
            if val < 0:
                raise ValueError(f"畜舍#{rec['bi'] + 1} 的 FeedCount 不能为负数")
            feed_vals.append((box, val))
        egg_vals = []
        for egg, specs in rec["eggs"]:
            for field, fk in specs.items():
                val = _parse_value(self.field_value(fk), "int", f"{self.filename} 畜舍#{rec['bi'] + 1} 产品 {field}")
                if field in ("ItemId", "Count") and val < 0:
                    raise ValueError(f"畜舍#{rec['bi'] + 1} 产品 {field} 不能为负数")
                if field == "Quality" and val < 0:
                    raise ValueError(f"畜舍#{rec['bi'] + 1} 产品 Quality 不能为负数")
                egg_vals.append((egg, field, val))
        bool_vals = []
        for _o, field, fk, _cb in rec["bools"]:
            bool_vals.append((field, bool(self.bool_values.get(fk, False))))
        for box, val in feed_vals:
            box["FeedCount"] = val
        for egg, field, val in egg_vals:
            egg[field] = val
        for field, val in bool_vals:
            obj[field] = val
        self._rebuild_barn_rows()
        self._refresh_barn_dirty(rec)
        if notify and not silent:
            self.page.update()
            self.app.set_status(
                f"{self.filename}: 已修改畜舍 #{rec['bi'] + 1}（上方饲料合计 {self._barn_feed_total(obj)}，尚未保存到磁盘）"
            )

    def _apply_barn_safe(self, rec, event=None):
        try:
            self._apply_barn(rec, notify=True)
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)

    def _revert_barn(self, rec, event=None):
        self._populate_barn(rec)
        self._refresh_barn_dirty(rec)
        self.page.update()
        self.app.set_status(f"{self.filename}: 已还原畜舍 #{rec['bi'] + 1} 的输入")

    def _select_barn_idx(self, idx, refresh=True):
        rec = self._record_by_bi(idx)
        if rec is None:
            return
        self.barn_selected = idx
        for other in self.records:
            other["panel"].visible = (other["bi"] == idx)
            if other["bi"] == idx:
                self._populate_barn(other)
                self._refresh_barn_dirty(other)
        if self.barn_placeholder is not None:
            self.barn_placeholder.visible = False
        self._rebuild_barn_rows()
        if refresh:
            self.page.update()

    def _on_barn_row_click(self, event):
        bi = event.control.data
        if bi == self.barn_selected:
            return
        current = self._record_by_bi(self.barn_selected) if self.barn_selected is not None else None
        if current is not None and self._barn_dirty(current):
            try:
                self._apply_barn(current, notify=False, silent=True)
            except ValueError as exc:
                self.app.show_message("输入错误", str(exc), error=True)
                return
        self._select_barn_idx(bi)

    def _after_field_change(self, key):
        if key.startswith("barn."):
            try:
                bi = int(key.split(".")[1])
            except Exception:
                return
            rec = self._record_by_bi(bi)
            if rec is not None:
                self._refresh_barn_dirty(rec)

    def _after_checkbox_change(self, key):
        if key.startswith("barn."):
            self._after_field_change(key)

    # ---------- 可骑乘动物绑定 ----------
    def _refresh_ride_names(self):
        # 若 Parameters 中有 Name 以外的字段，标签已直接显示原始字段名；此处无需额外处理
        pass

    def collect(self):
        for rec in self.records:
            if self._barn_dirty(rec):
                self._apply_barn(rec, notify=False, silent=True)
        for param, key, typ, fk, label in self.ride_bindings:
            if typ == "bool":
                param[key] = bool(self.bool_values.get(fk, False))
                continue
            raw = (self.field_value(fk) or "").strip()
            if typ == "int":
                try:
                    param[key] = int(raw)
                except Exception:
                    raise ValueError(f"{self.filename} 马匹字段“{label}”必须是整数")
            elif typ == "float":
                try:
                    param[key] = float(raw)
                except Exception:
                    raise ValueError(f"{self.filename} 马匹字段“{label}”必须是数字")


# ---------------------------------------------------------------------------
# 场景物件编辑器（FieldSaveDatas.GeneralObjectSaveData）
# ---------------------------------------------------------------------------

class GeneralObjectEditor(FieldBinder):
    FIELDS = [
        ("ObjectId", "ObjectId 物件ID", 140, "int"),
        ("LayerId", "LayerId 层ID", 130, "int"),
        ("GroupId", "GroupId 分组", 110, "int"),
        ("GridType", "GridType 网格类型", 140, "int"),
        ("HP", "HP 耐久/数量", 130, "int"),
        ("AccessableToolType", "AccessableToolType 可用工具", 210, "int"),
        ("ObjectRotation", "ObjectRotation 旋转角度", 170, "float"),
    ]

    def __init__(self, app, filename, user):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.user = user if isinstance(user, dict) else {}
        field_datas = self.user.get("FieldSaveDatas")
        self.field_datas = field_datas if isinstance(field_datas, list) else []
        self.states = []
        self.state_by_field = {}
        self.selected_state_idx = None
        self.selected_obj_idx = None
        self.row_controls = {}
        self.obj_fields = {}
        self._query = ""
        self._load_states()
        self._build()
        if self.states:
            self._select_field_index(0, refresh=False)
            self._rebuild_rows()
            self._refresh_dirty_ui()
        else:
            self._rebuild_rows()

    def _load_states(self):
        for entry in self.field_datas:
            if not isinstance(entry, dict):
                continue
            raw = entry.get("GeneralObjectSaveData")
            if not isinstance(raw, list) or len(raw) <= 40:
                continue
            try:
                obj = decode_field_blob(raw)
            except Exception:
                continue
            arr = obj.get("GeneralObjectSaveDatas") if isinstance(obj, dict) else None
            if not isinstance(arr, list):
                continue
            st = {
                "field_id": entry.get("FieldId", 0),
                "entry": entry,
                "obj": obj,
                "list": arr,
                "orig": canonical_json(obj),
            }
            self.state_by_field[st["field_id"]] = len(self.states)
            self.states.append(st)
            if not arr:
                continue

    def _build(self):
        top_bar = ft.Row(
            spacing=10,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                ft.Icon(ft.Icons.FOREST, color=ft.Colors.PRIMARY, size=20),
                ft.Text("场景物件", size=16, weight=ft.FontWeight.BOLD),
                ft.Text("FieldSaveDatas.GeneralObjectSaveData", size=13, color=ft.Colors.ON_SURFACE_VARIANT),
            ],
        )
        hint = _hint_card(
            "GeneralObjectSaveDatas 保存场景中的石头/树木/杂草/设施等物件（ObjectId、LayerId、Position、Rotation、HP）。"
            "可修改单个物件属性，也可删除物件（删除前会二次确认）；不熟悉 ObjectId 时请先备份再操作。"
        )

        # 区域选择 + 搜索
        if self.states:
            options = []
            for st in self.states:
                fid = st["field_id"]
                n = len(st["list"])
                label = f"FieldId {fid} · {n} 个物件"
                if fid == 1:
                    label += "（农场主区域）"
                options.append(ft.dropdown.Option(key=str(fid), text=label))
            self.field_dd = ft.Dropdown(
                label="选择区域 FieldId",
                width=280,
                options=options,
                value=str(self.states[0]["field_id"]),
                on_select=self._on_field_select,
            )
            self.search_field = ft.TextField(
                hint_text="按 ObjectId 筛选",
                prefix_icon=ft.Icons.SEARCH,
                width=170,
                dense=True,
                text_size=13,
                on_change=self._on_search_change,
            )
            toolbar = ft.Row(
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[self.field_dd, self.search_field, ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)],
            )
        else:
            self.field_dd = None
            self.search_field = None
            toolbar = ft.Row(controls=[ft.Text("当前存档没有 GeneralObject 数据", size=12, color=ft.Colors.ON_SURFACE_VARIANT)])

        header_row = ft.Container(
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Text("#", width=42, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("ObjectId", width=80, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("LayerId", width=76, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("坐标 (x, z)", width=150, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Text("HP", width=45, size=12, weight=ft.FontWeight.W_600, color=ft.Colors.ON_SURFACE_VARIANT, text_align=ft.TextAlign.RIGHT),
                ],
            ),
        )
        self.list_view = ft.ListView(expand=True, spacing=2, padding=4)
        table = ft.Container(
            expand=True,
            border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
            border_radius=8,
            clip_behavior=ft.ClipBehavior.HARD_EDGE,
            content=ft.Column(
                expand=True,
                spacing=0,
                controls=[
                    header_row,
                    ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                    self.list_view,
                ],
            ),
        )

        self.detail_title = ft.Text("请选择物件", size=15, weight=ft.FontWeight.BOLD)
        self.detail_sub = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        controls = []
        for field, label, width, typ in self.FIELDS:
            tf = self.bind_field(f"obj.{field}", label, 0, width=width)
            self.obj_fields[field] = (tf, typ)
            controls.append(tf)
        for field, label, width in (
            ("x", "Position.x", 130),
            ("y", "Position.y", 130),
            ("z", "Position.z", 130),
        ):
            tf = self.bind_field(f"obj.pos.{field}", label, 0, width=width)
            self.obj_fields[f"pos.{field}"] = (tf, "float")
            controls.append(tf)
        self.guid_text = ft.Text("", size=11, color=ft.Colors.ON_SURFACE_VARIANT, selectable=True)
        self.dirty_text = ft.Text("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.apply_btn = ft.FilledButton(content="应用修改", icon=ft.Icons.CHECK, on_click=self._apply_selected)
        self.revert_btn = ft.OutlinedButton(content="还原输入", icon=ft.Icons.UNDO, on_click=self._revert_selected)
        self.delete_btn = ft.OutlinedButton(content="删除此物件", icon=ft.Icons.DELETE_OUTLINE, on_click=self._delete_selected)
        self.delete_same_btn = ft.OutlinedButton(content="删除同 ObjectId 全部", icon=ft.Icons.DELETE_SWEEP, on_click=self._delete_same_object_id)
        self.detail_placeholder = _empty_placeholder(
            ft.Icons.TOUCH_APP,
            "从左侧选择一个物件",
            "可编辑 ObjectId、LayerId、位置、旋转、HP 等；切换物件会自动应用已修改输入。",
        )
        self.detail_body = ft.Column(
            visible=False,
            spacing=10,
            controls=[
                ft.Column(spacing=2, controls=[self.detail_title, self.detail_sub]),
                wrap_row(controls),
                self.guid_text,
                wrap_row([self.apply_btn, self.revert_btn, self.dirty_text]),
                wrap_row([self.delete_btn, self.delete_same_btn]),
            ],
        )
        detail_host = _selectable_panel(
            ft.Column(spacing=10, controls=[self.detail_placeholder, self.detail_body]),
            padding=12,
        )
        right = ft.Container(
            width=450,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                controls=[detail_host],
            ),
        )
        main = ft.Row(
            expand=True,
            spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.STRETCH,
            controls=[
                ft.Column(expand=True, spacing=8, controls=[toolbar, table]),
                right,
            ],
        )
        body = ft.Column(
            expand=True,
            spacing=10,
            controls=[top_bar, hint, main],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    # ---------- 状态 / 列表 ----------
    def _current_state(self):
        if self.selected_state_idx is None or not (0 <= self.selected_state_idx < len(self.states)):
            return None
        return self.states[self.selected_state_idx]

    def _current_obj(self):
        st = self._current_state()
        if st is None or self.selected_obj_idx is None:
            return None
        if not (0 <= self.selected_obj_idx < len(st["list"])):
            return None
        return st["list"][self.selected_obj_idx]

    def _matching_indices(self):
        st = self._current_state()
        if st is None:
            return []
        q = (self._query or "").strip().lower()
        out = []
        for i, obj in enumerate(st["list"]):
            if not isinstance(obj, dict):
                continue
            if q and q not in str(obj.get("ObjectId", "")).lower():
                continue
            out.append(i)
        return out

    def _rebuild_rows(self):
        self.row_controls = {}
        rows = []
        st = self._current_state()
        if st is not None:
            for i in self._matching_indices():
                obj = st["list"][i]
                pos = obj.get("Position") if isinstance(obj.get("Position"), dict) else {}
                idx_txt = ft.Text(str(i), width=42, size=12, color=ft.Colors.ON_SURFACE_VARIANT, font_family="Menlo")
                oid_txt = ft.Text(str(obj.get("ObjectId", 0)), width=80, size=13, font_family="Menlo")
                layer_txt = ft.Text(str(obj.get("LayerId", 0)), width=76, size=13, font_family="Menlo")
                pos_txt = ft.Text(
                    f"{pos.get('x', 0):.1f}, {pos.get('z', 0):.1f}",
                    width=150,
                    size=12,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
                hp_txt = ft.Text(str(obj.get("HP", 0)), width=45, size=13, text_align=ft.TextAlign.RIGHT)
                row = ft.Container(
                    data=i,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=5),
                    border_radius=6,
                    bgcolor=ft.Colors.SECONDARY_CONTAINER if i == self.selected_obj_idx else None,
                    on_click=self._on_row_click,
                    content=ft.Row(
                        spacing=8,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[idx_txt, oid_txt, layer_txt, pos_txt, hp_txt],
                    ),
                )
                self.row_controls[i] = {
                    "row": row, "obj": oid_txt, "layer": layer_txt, "pos": pos_txt, "hp": hp_txt,
                }
                rows.append(row)
        if not rows:
            rows = [_empty_placeholder(
                ft.Icons.FOREST,
                "没有匹配的物件",
                "调整 ObjectId 筛选或切换其他区域。",
            )]
        self.list_view.controls = rows

    def _refresh_row(self, idx):
        refs = self.row_controls.get(idx)
        st = self._current_state()
        if refs is None or st is None or not (0 <= idx < len(st["list"])):
            return
        obj = st["list"][idx]
        pos = obj.get("Position") if isinstance(obj.get("Position"), dict) else {}
        refs["obj"].value = str(obj.get("ObjectId", 0))
        refs["layer"].value = str(obj.get("LayerId", 0))
        refs["pos"].value = f"{pos.get('x', 0):.1f}, {pos.get('z', 0):.1f}"
        refs["hp"].value = str(obj.get("HP", 0))

    def _on_row_click(self, event):
        self._request_select(event.control.data)

    def _on_search_change(self, event):
        self._query = _event_text(event)
        self._rebuild_rows()
        self.page.update()

    def _on_field_select(self, event):
        val = _event_text(event)
        if not val and event is not None:
            val = getattr(getattr(event, "control", None), "value", "") or ""
        try:
            fid = int(str(val))
        except Exception:
            return
        idx = self.state_by_field.get(fid)
        if idx is None or idx == self.selected_state_idx:
            return
        if self.selected_obj_idx is not None and self._is_dirty():
            try:
                self._apply_selected_internal(silent=True)
            except ValueError as exc:
                self.app.show_message("输入错误", str(exc), error=True)
                return
        self._select_field_index(idx)

    def _select_field_index(self, idx, refresh=True):
        if not (0 <= idx < len(self.states)):
            return
        self.selected_state_idx = idx
        self.selected_obj_idx = None
        st = self.states[idx]
        if self.field_dd is not None:
            self.field_dd.value = str(st["field_id"])
        self._query = ""
        if self.search_field is not None:
            self.search_field.value = ""
        self.detail_placeholder.visible = True
        self.detail_body.visible = False
        self._rebuild_rows()
        if refresh:
            self.page.update()

    # ---------- 选中与表单 ----------
    def _is_dirty(self):
        obj = self._current_obj()
        if not isinstance(obj, dict):
            return False
        for field, _label, _width, typ in self.FIELDS:
            fk = f"obj.{field}"
            if (self.field_value(fk) or "").strip() != str(obj.get(field, 0)):
                return True
        pos = obj.get("Position") if isinstance(obj.get("Position"), dict) else {}
        for field in ("x", "y", "z"):
            fk = f"obj.pos.{field}"
            if (self.field_value(fk) or "").strip() != str(pos.get(field, 0)):
                return True
        return False

    def _refresh_dirty_ui(self):
        if self.selected_obj_idx is None:
            self.dirty_text.value = ""
            self.apply_btn.disabled = True
            return
        dirty = self._is_dirty()
        self.dirty_text.value = "● 有未应用的修改" if dirty else "已与存档一致"
        self.dirty_text.color = ft.Colors.ERROR if dirty else ft.Colors.ON_SURFACE_VARIANT
        self.apply_btn.disabled = not dirty

    def _after_field_change(self, key):
        if key.startswith("obj."):
            self._refresh_dirty_ui()
            try:
                self.dirty_text.update()
                self.apply_btn.update()
            except Exception:
                pass

    def _populate(self, obj):
        for field, _label, _width, _typ in self.FIELDS:
            self.set_field_value(f"obj.{field}", obj.get(field, 0))
        pos = obj.get("Position") if isinstance(obj.get("Position"), dict) else {}
        for field in ("x", "y", "z"):
            self.set_field_value(f"obj.pos.{field}", pos.get(field, 0))
        st = self._current_state()
        self.detail_title.value = f"ObjectId {obj.get('ObjectId', 0)} · LayerId {obj.get('LayerId', 0)}"
        self.detail_sub.value = f"FieldId {st.get('field_id', 0) if st else ''} · 第 {self.selected_obj_idx + 1} 项"
        self.guid_text.value = f"Guid：{obj.get('Guid', '')}　ParentGuid：{obj.get('ParentGuid', '')}"

    def _select_obj_index(self, idx, refresh=True):
        st = self._current_state()
        if st is None or not (0 <= idx < len(st["list"])):
            return
        prev = self.selected_obj_idx
        if prev is not None and prev in self.row_controls:
            self.row_controls[prev]["row"].bgcolor = None
        self.selected_obj_idx = idx
        if idx in self.row_controls:
            self.row_controls[idx]["row"].bgcolor = ft.Colors.SECONDARY_CONTAINER
        self.detail_placeholder.visible = False
        self.detail_body.visible = True
        self._populate(st["list"][idx])
        self._refresh_dirty_ui()
        if refresh:
            self.page.update()

    def _request_select(self, idx):
        if idx == self.selected_obj_idx:
            return
        if self.selected_obj_idx is not None and self._is_dirty():
            try:
                self._apply_selected_internal(silent=True)
            except ValueError as exc:
                self.app.show_message("输入错误", str(exc), error=True)
                return
        self._select_obj_index(idx)

    def _apply_selected_internal(self, silent=False):
        obj = self._current_obj()
        if obj is None:
            return
        st = self._current_state()
        values = {}
        for field, _label, _width, typ in self.FIELDS:
            val = _parse_value(self.field_value(f"obj.{field}"), typ, f"{self.filename} {field}")
            if field in ("ObjectId",) and val <= 0:
                raise ValueError("ObjectId 必须大于 0")
            if field in ("LayerId", "GroupId", "GridType", "HP", "AccessableToolType") and val < 0:
                raise ValueError(f"{field} 不能为负数")
            values[field] = val
        pos_vals = {}
        for field in ("x", "y", "z"):
            pos_vals[field] = _parse_value(self.field_value(f"obj.pos.{field}"), "float", f"{self.filename} Position.{field}")
        obj.update(values)
        if not isinstance(obj.get("Position"), dict):
            obj["Position"] = {}
        obj["Position"].update(pos_vals)
        if self.selected_obj_idx is not None:
            self._refresh_row(self.selected_obj_idx)
        self._populate(obj)
        self._refresh_dirty_ui()
        if not silent:
            self.page.update()
            self.app.set_status(
                f"{self.filename}: 已修改 FieldId {st.get('field_id', 0) if st else ''} 物件 ObjectId {obj.get('ObjectId', 0)}（尚未保存到磁盘）"
            )

    def _apply_selected(self, event=None):
        if self.selected_obj_idx is None:
            self.app.show_message("提示", "请先在左侧列表选择一个物件")
            return
        try:
            self._apply_selected_internal(silent=False)
        except ValueError as exc:
            self.app.show_message("输入错误", str(exc), error=True)

    def _revert_selected(self, event=None):
        obj = self._current_obj()
        if obj is None:
            self.app.show_message("提示", "请先在左侧列表选择一个物件")
            return
        self._populate(obj)
        self._refresh_dirty_ui()
        self.page.update()
        self.app.set_status(f"{self.filename}: 已还原物件 ObjectId {obj.get('ObjectId', 0)} 的输入")

    # ---------- 删除 ----------
    def _delete_at_indices(self, indices):
        st = self._current_state()
        if st is None or not indices:
            return
        idx_set = set(indices)
        st["list"][:] = [o for i, o in enumerate(st["list"]) if i not in idx_set]
        self.selected_obj_idx = None
        self.detail_placeholder.visible = True
        self.detail_body.visible = False
        if self.field_dd is not None and st["field_id"] in self.state_by_field:
            # 刷新下拉标签
            try:
                option = next((o for o in self.field_dd.options if o.key == str(st["field_id"])), None)
                if option is not None:
                    prefix = f"FieldId {st['field_id']} · {len(st['list'])} 个物件"
                    if st["field_id"] == 1:
                        prefix += "（农场主区域）"
                    option.text = prefix
            except Exception:
                pass
        self._rebuild_rows()
        self.page.update()
        self.app.set_status(
            f"{self.filename}: 已删除 FieldId {st['field_id']} 的 {len(indices)} 个物件（尚未保存到磁盘）"
        )

    def _delete_selected(self, event=None):
        obj = self._current_obj()
        st = self._current_state()
        if obj is None or st is None:
            self.app.show_message("提示", "请先在左侧列表选择一个物件")
            return
        idx = self.selected_obj_idx
        oid = obj.get("ObjectId", 0)
        self.app.confirm(
            "确认删除物件",
            f"确定要删除 FieldId {st['field_id']} 中的物件 #{idx + 1}（ObjectId {oid}）吗？\n"
            "删除只会在点击顶部“保存修改”后写入存档，请确保已备份。",
            lambda: self._delete_at_indices([idx]),
            confirm_text="删除",
        )

    def _delete_same_object_id(self, event=None):
        obj = self._current_obj()
        st = self._current_state()
        if obj is None or st is None:
            self.app.show_message("提示", "请先在左侧列表选择一个物件")
            return
        target = obj.get("ObjectId")
        indices = [i for i, o in enumerate(st["list"]) if isinstance(o, dict) and o.get("ObjectId") == target]
        self.app.confirm(
            "确认批量删除物件",
            f"确定要删除 FieldId {st['field_id']} 中全部 {len(indices)} 个 ObjectId={target} 的物件吗？\n"
            "请确认该 ObjectId 不是必需设施；删除在保存后生效。",
            lambda: self._delete_at_indices(indices),
            confirm_text="删除全部",
        )

    def collect(self):
        if self.selected_obj_idx is not None and self._is_dirty():
            self._apply_selected_internal(silent=True)
        for st in self.states:
            if canonical_json(st["obj"]) != st["orig"]:
                st["entry"]["GeneralObjectSaveData"] = encode_field_blob(st["obj"])
                st["orig"] = canonical_json(st["obj"])


# ---------------------------------------------------------------------------
# 单个存档槽（Data0 / Data1 / Data2 / Data3）
# ---------------------------------------------------------------------------

class SlotPanel(FieldBinder):
    def __init__(self, app, filename, obj):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.filename = filename
        self.obj = obj
        user = obj.get("UserData", {})
        self.user = user if isinstance(user, dict) else {}
        bazaar = self.user.get("BazaarSaveData", {})
        self.bazaar = bazaar if isinstance(bazaar, dict) else {}
        self._build()

    def _build(self):
        # --- 基础信息 ---
        role_fields = [
            self.bind_field(key, label, self.user.get(key, ""), width=240)
            for key, label, typ, _hint in SLOT_FIELDS if typ == "str"
        ]
        numeric_fields = []
        for key, label, typ, hint in SLOT_FIELDS:
            if typ == "str":
                continue
            lbl = f"{label}（{hint}）" if hint else label
            tf = self.bind_field(key, lbl, self.user.get(key, 0), width=200 if hint else 170)
            if key == "PlayerMoney":
                numeric_fields.append(
                    ft.Row(
                        spacing=2,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        controls=[
                            tf,
                            ft.TextButton(content="999999", on_click=lambda e: self._quick_set("PlayerMoney", "999999")),
                            ft.TextButton(content="99999999", on_click=lambda e: self._quick_set("PlayerMoney", "99999999")),
                        ],
                    )
                )
            else:
                numeric_fields.append(tf)

        bazaar_fields = []
        if isinstance(self.bazaar, dict):
            for key, label, typ in SLOT_BAZAAR_FIELDS:
                if key in self.bazaar and isinstance(self.bazaar[key], int):
                    bazaar_fields.append(
                        self.bind_field("BazaarSaveData." + key, label, self.bazaar[key], width=170)
                    )

        tool_data = self.user.get("ToolData", {})
        self.tool_data = tool_data if isinstance(tool_data, dict) else {}
        water_cap_field = self.bind_field(
            "ToolData.WateringPotInnerCapacity",
            "水壶当前水量 WateringPotInnerCapacity（上限随水壶等级 80~200）",
            self.tool_data.get("WateringPotInnerCapacity", 0),
            width=440,
        )

        info_tab = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
                controls=[
                    section("角色信息", [wrap_row(role_fields)], icon=ft.Icons.PERSON),
                    section("金钱与数值", [wrap_row(numeric_fields)], icon=ft.Icons.SAVINGS),
                    section(
                        "工具 (ToolData)",
                        [wrap_row([water_cap_field, ft.TextButton(content="设为 200", on_click=lambda e: self._quick_set("ToolData.WateringPotInnerCapacity", "200"))])],
                        icon=ft.Icons.BUILD,
                    ),
                    section(
                        "集市相关 (BazaarSaveData)",
                        [wrap_row(bazaar_fields)] if bazaar_fields else [ft.Text("该存档没有集市数据", color=ft.Colors.ON_SURFACE_VARIANT)],
                        icon=ft.Icons.STORE,
                    ),
                ],
            ),
        )

        # --- 物品栏容器（背包 / 仓库 / 工具栏 / 装饰仓库 / 摊位仓库） ---
        tabs_objs = [ft.Tab(label="基础信息")]
        contents = [info_tab]
        item_specs = [
            ("BagItemSaveData", "背包物品 (BagItemSaveData.itemDatas)", "背包", True),
            ("HouseStorageSaveData", "仓库物品 (HouseStorageSaveData.itemDatas)", "仓库", False),
            ("BagToolSaveData", "工具栏 (BagToolSaveData.itemDatas)", "工具栏", True),
            ("BazaarCustomPartsStorageSaveData", "集市装饰仓库 (BazaarCustomPartsStorageSaveData.itemDatas)", "装饰仓库", False),
            ("DeckStorageSaveData", "集市摊位仓库 (DeckStorageSaveData.itemDatas)", "摊位仓库", False),
        ]
        self.item_editors = {}
        for key, title, tab_name, show_empty in item_specs:
            data = self.user.get(key, {})
            items = data.get("itemDatas", []) if isinstance(data, dict) else []
            tab = ft.Tab(label=tab_name)
            editor = ItemListEditor(
                self.app, self.filename, title, items,
                show_empty_default=show_empty, tab_name=tab_name, tab=tab,
            )
            self.item_editors[key] = editor
            tabs_objs.append(tab)
            contents.append(editor.view)
        self.bag_editor = self.item_editors["BagItemSaveData"]
        self.storage_editor = self.item_editors["HouseStorageSaveData"]

        self.tool_editor = ToolEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="工具升级"))
        contents.append(self.tool_editor.view)

        # --- NPC 好感 / 动物 ---
        self.like_editor = LikeabilityEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="NPC 好感"))
        contents.append(self.like_editor.view)

        self.animal_editor = AnimalEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="动物"))
        contents.append(self.animal_editor.view)

        self.facility_editor = FacilityEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="畜舍与马匹"))
        contents.append(self.facility_editor.view)

        self.sprite_editor = NatureSpriteEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="小矮人精灵"))
        contents.append(self.sprite_editor.view)

        self.farm_editor = FarmEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="农田与环境"))
        contents.append(self.farm_editor.view)

        self.field_data_editor = FieldDataEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="田地与作物"))
        contents.append(self.field_data_editor.view)

        self.general_editor = GeneralObjectEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="场景物件"))
        contents.append(self.general_editor.view)

        self.recipe_editor = RecipeCollectionEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="配方与收藏"))
        contents.append(self.recipe_editor.view)

        self.festival_editor = FestivalEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="节日活动"))
        contents.append(self.festival_editor.view)

        self.shop_editor = ShopEditor(self.app, self.filename, self.user)
        tabs_objs.append(ft.Tab(label="商店与集市"))
        contents.append(self.shop_editor.view)

        self.tabs = build_tabs(tabs_objs, contents)

    @staticmethod
    def _nonempty_count(items):
        return sum(
            1 for it in items
            if isinstance(it, dict) and int(it.get("ItemId", 0) or 0) != 0
        )

    def _quick_set(self, key, value):
        self.set_field_value(key, value)
        self.page.update()

    def collect(self):
        """把界面输入写回 self.user。物品栏的修改在点击“应用”时已直接写入 itemDatas。"""
        for key, label, typ, _hint in SLOT_FIELDS:
            if key in self.fields:
                self.user[key] = _parse_value(self.field_value(key), typ, f"{self.filename} {label}")
        if isinstance(self.bazaar, dict):
            for key, label, typ in SLOT_BAZAAR_FIELDS:
                vk = "BazaarSaveData." + key
                if vk in self.fields and key in self.bazaar:
                    self.bazaar[key] = _parse_value(self.field_value(vk), typ, f"{self.filename} {label}")
        cap_key = "ToolData.WateringPotInnerCapacity"
        if cap_key in self.fields:
            if not isinstance(self.user.get("ToolData"), dict):
                self.user["ToolData"] = {}
            self.user["ToolData"]["WateringPotInnerCapacity"] = _parse_value(
                self.field_value(cap_key), "int", f"{self.filename} 洒水壶容量"
            )
        if getattr(self, "tool_editor", None) is not None:
            self.tool_editor.collect()
        if getattr(self, "like_editor", None) is not None:
            self.like_editor.collect()
        if getattr(self, "animal_editor", None) is not None:
            self.animal_editor.collect()
        if getattr(self, "facility_editor", None) is not None:
            self.facility_editor.collect()
        if getattr(self, "sprite_editor", None) is not None:
            self.sprite_editor.collect()
        if getattr(self, "farm_editor", None) is not None:
            self.farm_editor.collect()
        if getattr(self, "field_data_editor", None) is not None:
            self.field_data_editor.collect()
        if getattr(self, "general_editor", None) is not None:
            self.general_editor.collect()
        if getattr(self, "recipe_editor", None) is not None:
            self.recipe_editor.collect()
        if getattr(self, "festival_editor", None) is not None:
            self.festival_editor.collect()
        if getattr(self, "shop_editor", None) is not None:
            self.shop_editor.collect()


# ---------------------------------------------------------------------------
# SlotSystem 设置
# ---------------------------------------------------------------------------

class SlotSystemPanel(FieldBinder):
    BOOL_KEYS = [
        ("CameraZoom", "CameraZoom"),
        ("DispPortRait", "DispPortRait（显示立绘）"),
        ("GamePadVibrate", "GamePadVibrate（手柄震动）"),
    ]

    def __init__(self, app, objs):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.objs = objs
        first = next(iter(objs.values()))
        sd = first.get("SlotSystemData", {})
        opt = sd.get("OptionGamePlay", {}) if isinstance(sd, dict) else {}
        self.opt = opt if isinstance(opt, dict) else {}
        self._build()

    def _build(self):
        speed_field = self.bind_field(
            "MessageSpeedLv", "MessageSpeedLv（文字速度等级）", self.opt.get("MessageSpeedLv", 1), width=280
        )
        boxes = [self.bind_checkbox(key, label, self.opt.get(key, False)) for key, label in self.BOOL_KEYS]
        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                ft.Text(
                    "这些文件里保存的是按键/画面等游戏选项；下方修改会同步写入所有已存在的 SlotSystem 文件。",
                    size=13,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                ),
                section("OptionGamePlay", [wrap_row([speed_field]), wrap_row(boxes)], icon=ft.Icons.TUNE),
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    def collect(self):
        speed = _parse_value(self.field_value("MessageSpeedLv"), "int", "MessageSpeedLv")
        for obj in self.objs.values():
            if not isinstance(obj, dict):
                continue
            sd = obj.get("SlotSystemData")
            if not isinstance(sd, dict):
                sd = {}
                obj["SlotSystemData"] = sd
            opt = sd.get("OptionGamePlay")
            if not isinstance(opt, dict):
                opt = {}
                sd["OptionGamePlay"] = opt
            opt["MessageSpeedLv"] = speed
            for key, _label in self.BOOL_KEYS:
                opt[key] = bool(self.bool_values.get(key, False))


# ---------------------------------------------------------------------------
# System 设置
# ---------------------------------------------------------------------------

class SystemPanel(FieldBinder):
    def __init__(self, app, obj):
        self._init_binder()
        self.app = app
        self.page = app.page
        self.obj = obj
        sd = obj.get("SystemData", {})
        self.system = sd if isinstance(sd, dict) else {}
        opt = self.system.get("OptionSystem", {})
        self.opt = opt if isinstance(opt, dict) else {}
        self._build()

    def _group(self, name):
        g = self.opt.get(name)
        return g if isinstance(g, dict) else {}

    def _build(self):
        sound = self._group("OptionSound")
        sound_fields = [
            self.bind_field("OptionSound." + key, label, sound.get(key, 1.0), width=210)
            for key, label in SOUND_VOLUME_FIELDS
        ]

        og = self._group("OptionGraphic")
        graphic_boxes = [
            self.bind_checkbox("OptionGraphic." + key, label, og.get(key, False))
            for key, label in GRAPHIC_BOOL_FIELDS
        ]

        od = self._group("OptionDisplay")
        display_controls = [
            self.bind_checkbox("OptionDisplay." + key, label, od.get(key, False))
            for key, label in DISPLAY_BOOL_FIELDS
        ]
        display_controls.append(
            self.bind_field("OptionDisplay.TargetFPS", "TargetFPS（0=不限）", od.get("TargetFPS", 0), width=190)
        )

        ol = self._group("OptionLanguage")
        language_fields = [
            self.bind_field("OptionLanguage.Language", "语言 ID", ol.get("Language", 0), width=150),
            self.bind_field("OptionLanguage.LanguageVoice", "语音语言 ID", ol.get("LanguageVoice", 0), width=150),
        ]

        body = ft.Column(
            expand=True,
            scroll=ft.ScrollMode.AUTO,
            spacing=12,
            controls=[
                section("音量 (OptionSound)", [wrap_row(sound_fields)], icon=ft.Icons.VIDEO_SETTINGS),
                section("画面 (OptionGraphic)", [wrap_row(graphic_boxes)], icon=ft.Icons.WIDGETS),
                section("显示 (OptionDisplay)", [wrap_row(display_controls)], icon=ft.Icons.TUNE),
                section("语言 (OptionLanguage)", [wrap_row(language_fields)], icon=ft.Icons.EDIT_NOTE),
            ],
        )
        self.view = ft.Container(expand=True, padding=12, content=body)

    def collect(self):
        sound_keys = {key for key, _label in SOUND_VOLUME_FIELDS}
        for full_key in self.fields:
            group, key = full_key.split(".", 1)
            container = self.opt.get(group)
            if not isinstance(container, dict):
                continue
            typ = "float" if key in sound_keys else "int"
            container[key] = _parse_value(self.field_value(full_key), typ, f"System {key}")
        for full_key, value in self.bool_values.items():
            group, key = full_key.split(".", 1)
            container = self.opt.get(group)
            if isinstance(container, dict):
                container[key] = bool(value)


# ---------------------------------------------------------------------------
# 高级 JSON 编辑
# ---------------------------------------------------------------------------

class AdvancedJsonPanel:
    def __init__(self, app):
        self.app = app
        self.page = app.page
        self.current = None
        self._build()

    def _build(self):
        files = list(self.app.data.keys())
        self.dropdown = ft.Dropdown(
            label="文件",
            width=220,
            dense=True,
            options=[ft.DropdownOption(key=fn, text=fn) for fn in files],
            value=files[0] if files else None,
        )
        bar = ft.Row(
            wrap=True,
            spacing=8,
            run_spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            controls=[
                self.dropdown,
                ft.OutlinedButton(content="读取到编辑器", icon=ft.Icons.EDIT_NOTE, on_click=self._load_current),
                ft.OutlinedButton(content="格式化", icon=ft.Icons.TUNE, on_click=self._format_text),
                ft.FilledButton(content="校验并应用", icon=ft.Icons.CHECK, on_click=self._apply_text),
            ],
        )
        self.editor = ft.TextField(
            value="",
            multiline=True,
            min_lines=24,
            max_lines=24,
            dense=True,
            border=ft.OutlineInputBorder(border_radius=8),
            text_style=ft.TextStyle(font_family="Menlo", size=12),
        )
        self.view = ft.Container(
            expand=True,
            padding=12,
            content=ft.Column(
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=8,
                controls=[
                    bar,
                    ft.Text(
                        "直接改 JSON 后点“校验并应用”，然后点顶部“保存修改”写入磁盘。",
                        size=12,
                        color=ft.Colors.ON_SURFACE_VARIANT,
                    ),
                    self.editor,
                ],
            ),
        )

    def _load_current(self, event=None):
        fn = self.dropdown.value
        if not fn or fn not in self.app.data:
            return
        self.current = fn
        self.editor.value = json.dumps(self.app.data[fn], ensure_ascii=False, indent=1)
        self.page.update()
        self.app.set_status(f"已载入 {fn} 的 JSON")

    def _format_text(self, event=None):
        try:
            obj = json.loads(self.editor.value or "")
        except Exception as exc:
            self.app.show_message("JSON 解析错误", str(exc), error=True)
            return
        self.editor.value = json.dumps(obj, ensure_ascii=False, indent=1)
        self.page.update()

    def _apply_text(self, event=None):
        fn = self.dropdown.value
        if not fn or fn not in self.app.data:
            return
        try:
            obj = json.loads(self.editor.value or "")
        except Exception as exc:
            self.app.show_message("JSON 解析错误", str(exc), error=True)
            return
        if not isinstance(obj, dict) or "HeaderData" not in obj:
            self.app.show_message("结构错误", "该 JSON 不包含 HeaderData，可能不是有效的存档结构", error=True)
            return

        def do_apply():
            target = self.app.data[fn]
            target.clear()
            target.update(obj)
            self.app.set_status(f"{fn}: 已应用 JSON（尚未保存到磁盘）")
            self.app.rebuild_tabs()

        self.app.confirm(
            "确认应用",
            f"将用编辑器中的 JSON 覆盖 {fn} 的内存数据。\n其它标签页未保存的修改会被刷新掉，是否继续？",
            do_apply,
        )


# ---------------------------------------------------------------------------
# 主应用
# ---------------------------------------------------------------------------

class SaveEditorApp:
    def __init__(self, page: ft.Page, save_dir=None):
        self.page = page
        if save_dir is None:
            save_dir = os.path.dirname(os.path.abspath(__file__))
        self.save_dir = os.path.abspath(save_dir)
        self.data = {}
        self.orig_canon = {}
        self.slot_panels = []
        self.system_panel = None
        self.slotsystem_panel = None
        self.advanced_panel = None
        self.tabs_control = None
        self.selected_slot = None
        self.slot_panel_map = {}
        self.slot_dropdown = None
        self.slot_host = None

        self._configure_page()
        self.file_picker = ft.FilePicker()
        self._build_root()
        self.load_all()

    def _configure_page(self):
        p = self.page
        p.title = "牧场物语 风之繁华集市 存档修改器"
        p.theme_mode = ft.ThemeMode.LIGHT
        p.theme = ft.Theme(color_scheme_seed=ft.Colors.GREEN)
        p.window.width = 1280
        p.window.min_width = 980
        p.window.min_height = 640
        screen_w, screen_h = _get_screen_size()
        if screen_w and screen_h:
            win_h = max(int(round(screen_h * 0.8)), 640)
            p.window.height = win_h
            p.window.left = max(0, int((screen_w - p.window.width) / 2))
            p.window.top = max(0, int((screen_h - win_h) / 2))
        else:
            p.window.height = 880
            try:
                p.run_task(p.window.center)
            except Exception:
                pass
        p.padding = 0
        p.spacing = 0

    def _build_root(self):
        self.dir_text = ft.Text(
            self.save_dir,
            size=12,
            color=ft.Colors.ON_SURFACE_VARIANT,
            overflow=ft.TextOverflow.ELLIPSIS,
            expand=True,
            tooltip=self.save_dir,
        )
        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=10,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.INVENTORY_2, color=ft.Colors.PRIMARY, size=28),
                    ft.Column(
                        spacing=0,
                        tight=True,
                        controls=[
                            ft.Text("存档修改器", size=16, weight=ft.FontWeight.BOLD),
                            ft.Text("牧场物语 风之繁华集市", size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                        ],
                    ),
                    ft.Container(
                        expand=True,
                        padding=ft.Padding.symmetric(horizontal=10, vertical=6),
                        bgcolor=ft.Colors.SURFACE,
                        border_radius=8,
                        content=ft.Row(
                            spacing=6,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                            controls=[
                                ft.Icon(ft.Icons.FOLDER_OPEN, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                                self.dir_text,
                            ],
                        ),
                    ),
                    ft.OutlinedButton(content="选择目录", icon=ft.Icons.FOLDER_OPEN, on_click=self.on_choose_dir),
                    ft.OutlinedButton(content="重新加载", icon=ft.Icons.REFRESH, on_click=self.on_reload_click),
                    ft.FilledButton(content="保存修改", icon=ft.Icons.SAVE, on_click=self.on_save_click),
                ],
            ),
        )

        self.status_text = ft.Text("就绪", size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True, selectable=True)
        footer = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=6),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=6,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.INFO_OUTLINE, size=16, color=ft.Colors.ON_SURFACE_VARIANT),
                    self.status_text,
                ],
            ),
        )

        self.tabs_host = ft.Container(expand=True)
        root = ft.Column(
            expand=True,
            spacing=0,
            controls=[
                header,
                ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                self.tabs_host,
                ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                footer,
            ],
        )
        self.page.add(root)

    # ---------- 提示与确认 ----------
    def set_status(self, text):
        self.status_text.value = text
        self.page.update()

    def show_message(self, title, message, error=False):
        icon = ft.Icons.ERROR_OUTLINE if error else ft.Icons.INFO_OUTLINE
        color = ft.Colors.ERROR if error else ft.Colors.PRIMARY
        dialog = ft.AlertDialog(
            modal=True,
            icon=ft.Icon(icon, color=color),
            title=ft.Text(title),
            content=ft.Container(width=460, content=ft.Text(message, selectable=True)),
            actions=[ft.FilledButton(content="确定", on_click=lambda e: self.page.pop_dialog())],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.show_dialog(dialog)

    def confirm(self, title, message, on_confirm, confirm_text="确定"):
        def cancel(event):
            self.page.pop_dialog()

        def ok(event):
            self.page.pop_dialog()
            on_confirm()

        dialog = ft.AlertDialog(
            modal=True,
            icon=ft.Icon(ft.Icons.WARNING_AMBER_ROUNDED, color=ft.Colors.PRIMARY),
            title=ft.Text(title),
            content=ft.Container(width=460, content=ft.Text(message, selectable=True)),
            actions=[
                ft.TextButton(content="取消", on_click=cancel),
                ft.FilledButton(content=confirm_text, on_click=ok),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.page.show_dialog(dialog)

    # ---------- 加载与标签页 ----------
    def load_all(self):
        self.data = {}
        self.orig_canon = {}
        errors = []
        for fn in ["Data0", "Data1", "Data2", "Data3", "SlotSystem0", "SlotSystem1", "SlotSystem2", "SlotSystem3", "System"]:
            path = os.path.join(self.save_dir, fn)
            if not os.path.isfile(path):
                continue
            try:
                with open(path, "rb") as f:
                    _text, obj = decode_save(f.read())
                self.data[fn] = obj
                self.orig_canon[fn] = canonical_json(obj)
            except Exception as exc:
                errors.append(f"{fn}: {exc}")
        self.selected_slot = None
        self.build_tabs()
        self.set_status(f"已加载 {len(self.data)} 个存档文件： {self.save_dir}")
        if errors:
            self.show_message("部分文件读取失败", "\n".join(errors), error=True)

    def build_tabs(self, selected_index=0):
        prev_slot = self.selected_slot
        self.slot_panels = []
        self.slot_panel_map = {}
        self.slot_dropdown = None
        self.slot_host = None
        self.selected_slot = None
        self.system_panel = None
        self.slotsystem_panel = None
        self.advanced_panel = None

        tabs = []
        contents = []
        slot_files = [fn for fn in ["Data0", "Data1", "Data2", "Data3"] if fn in self.data]
        for fn in slot_files:
            panel = SlotPanel(self, fn, self.data[fn])
            self.slot_panels.append(panel)
            self.slot_panel_map[fn] = panel

        def slot_user(fn):
            obj = self.data.get(fn)
            user = obj.get("UserData") if isinstance(obj, dict) else None
            return user if isinstance(user, dict) else {}

        def play_time(fn):
            try:
                return int(slot_user(fn).get("PlayTime", 0) or 0)
            except Exception:
                return 0

        def slot_label(fn):
            user = slot_user(fn)
            pname = user.get("PlayerName") or "未命名"
            fname = user.get("FarmName") or "未命名"
            return f"{fn} · {pname} / {fname} · 游玩时间 {play_time(fn)}"

        if slot_files:
            self.selected_slot = prev_slot if prev_slot in slot_files else max(slot_files, key=play_time)
            self.slot_dropdown = ft.Dropdown(
                label="选择存档",
                width=460,
                value=self.selected_slot,
                options=[ft.dropdown.Option(key=fn, text=slot_label(fn)) for fn in slot_files],
                on_select=self._on_slot_select,
            )
            self.slot_host = ft.Container(
                expand=True,
                content=self.slot_panel_map[self.selected_slot].tabs,
            )
            tabs.append(ft.Tab(label="存档"))
            contents.append(
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=10, vertical=8),
                    content=ft.Column(
                        expand=True,
                        spacing=8,
                        controls=[
                            ft.Row(
                                spacing=10,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                                controls=[
                                    self.slot_dropdown,
                                    ft.Text("默认显示游玩时间最长的存档", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                                ],
                            ),
                            ft.Divider(height=1, thickness=1, color=ft.Colors.OUTLINE_VARIANT),
                            self.slot_host,
                        ],
                    ),
                )
            )

        ss = {fn: self.data[fn] for fn in ["SlotSystem0", "SlotSystem1", "SlotSystem2", "SlotSystem3"] if fn in self.data}
        if ss:
            self.slotsystem_panel = SlotSystemPanel(self, ss)
            tabs.append(ft.Tab(label="SlotSystem 选项"))
            contents.append(self.slotsystem_panel.view)

        if "System" in self.data:
            self.system_panel = SystemPanel(self, self.data["System"])
            tabs.append(ft.Tab(label="System 设置"))
            contents.append(self.system_panel.view)

        if self.data:
            self.advanced_panel = AdvancedJsonPanel(self)
            tabs.append(ft.Tab(label="高级 JSON"))
            contents.append(self.advanced_panel.view)

        if contents:
            selected_index = max(0, min(int(selected_index or 0), len(contents) - 1))
            self.tabs_control = build_tabs(tabs, contents, selected_index=selected_index)
            self.tabs_host.content = self.tabs_control
        else:
            self.tabs_control = None
            self.tabs_host.content = ft.Container(
                alignment=ft.Alignment.CENTER,
                content=ft.Column(
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                    controls=[
                        ft.Icon(ft.Icons.FOLDER_OPEN, size=48, color=ft.Colors.ON_SURFACE_VARIANT),
                        ft.Text(
                            "当前目录没有找到存档文件（Data0~Data3、SlotSystem*、System）",
                            color=ft.Colors.ON_SURFACE_VARIANT,
                        ),
                        ft.Text(self.save_dir, size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                    ],
                ),
            )
        self.page.update()

    def _on_slot_select(self, event=None):
        fn = _event_text(event) if event is not None else self.selected_slot
        if not fn or fn not in self.slot_panel_map:
            fn = getattr(getattr(event, "control", None), "value", None)
        if not fn or fn not in self.slot_panel_map:
            return
        self.selected_slot = fn
        if self.slot_host is not None:
            self.slot_host.content = self.slot_panel_map[fn].tabs
            self.page.update()

    def rebuild_tabs(self):
        idx = 0
        if self.tabs_control is not None:
            try:
                idx = int(self.tabs_control.selected_index or 0)
            except Exception:
                idx = 0
        self.build_tabs(selected_index=idx)

    # ---------- 顶部按钮 ----------
    async def on_choose_dir(self, event=None):
        try:
            chosen = await self.file_picker.get_directory_path(
                dialog_title="选择存档所在目录",
                initial_directory=self.save_dir,
            )
        except Exception as exc:
            self.show_message("选择目录失败", str(exc), error=True)
            return
        if chosen:
            self.save_dir = os.path.abspath(chosen)
            self.dir_text.value = self.save_dir
            self.dir_text.tooltip = self.save_dir
            self.load_all()

    def on_reload_click(self, event=None):
        self.confirm(
            "确认",
            "重新从磁盘加载会丢弃内存中未保存的修改，是否继续？",
            self.load_all,
        )

    def on_save_click(self, event=None):
        self.save_all()

    # ---------- 收集与保存 ----------
    def collect_all(self):
        for panel in self.slot_panels:
            panel.collect()
        if self.slotsystem_panel is not None:
            self.slotsystem_panel.collect()
        if self.system_panel is not None:
            self.system_panel.collect()

    def save_all(self):
        try:
            self.collect_all()
        except ValueError as exc:
            self.show_message("输入错误", str(exc), error=True)
            return

        changed = [
            fn for fn, obj in self.data.items()
            if canonical_json(obj) != self.orig_canon.get(fn)
        ]
        if not changed:
            self.show_message("提示", "没有需要保存的修改。")
            return

        encoded = {}
        try:
            for fn in changed:
                encoded[fn] = encode_save(self.data[fn])
        except Exception as exc:
            self.show_message("编码失败", str(exc), error=True)
            return

        backup_dir = os.path.join(
            os.path.expanduser("~"),
            "SOS_GrandBazaar_SaveBackups",
            time.strftime("%Y%m%d_%H%M%S"),
        )
        try:
            os.makedirs(backup_dir, exist_ok=True)
            for fn in changed:
                src = os.path.join(self.save_dir, fn)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(backup_dir, fn))
        except Exception as exc:
            self.show_message("备份失败", f"创建备份失败，已取消写入：\n{exc}", error=True)
            return

        ok = True
        err_msg = ""
        try:
            for fn in changed:
                path = os.path.join(self.save_dir, fn)
                tmp = path + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(encoded[fn])
                os.replace(tmp, path)
                self.orig_canon[fn] = canonical_json(self.data[fn])
        except Exception as exc:
            ok = False
            err_msg = f"{exc}\n备份目录：{backup_dir}"

        if ok:
            self.set_status(f"已保存 {len(changed)} 个文件：{', '.join(changed)}  ｜ 备份：{backup_dir}")
            self.show_message(
                "保存成功",
                f"已保存 {len(changed)} 个文件：\n{', '.join(changed)}\n\n"
                f"原文件已备份到：\n{backup_dir}\n\n"
                "如游戏正在运行，请先完全退出游戏后再重新启动以读取新存档。",
            )
        else:
            self.show_message("写入失败", err_msg, error=True)


def main(page: ft.Page):
    save_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "SaveData", "save")
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
        save_dir = sys.argv[1]
    SaveEditorApp(page, save_dir)


if __name__ == "__main__":
    ft.run(main)
