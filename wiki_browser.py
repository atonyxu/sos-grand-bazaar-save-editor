#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""《牧场物语 来吧！风之繁华集市》中文 Wiki 内容 JSON 浏览器（Flet 1.x）。

运行:
    python3 wiki_browser.py [wiki_data.json 路径]

默认读取同目录下的 wiki_data.json。左侧选择分类，上方搜索（支持中文名、
英文名、ID、描述内容），右侧查看条目详情。只读，不修改数据文件。
"""

import json
import os
import sys

import flet as ft

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_JSON = os.path.join(HERE, "wiki_data.json")
MAX_RESULTS = 300

# ---------------------------------------------------------------------------
# 分类定义
# ---------------------------------------------------------------------------

SECTIONS = [
    ("items", "物品", ft.Icons.INVENTORY_2),
    ("articles_zh", "中文攻略", ft.Icons.MENU_BOOK),
    ("recipes", "料理配方", ft.Icons.RESTAURANT),
    ("fish", "鱼类", ft.Icons.WATER),
    ("residents", "居民", ft.Icons.PEOPLE),
    ("bazaar_stalls", "集市摊位", ft.Icons.STORE),
    ("windmills", "风车加工", ft.Icons.AUTORENEW),
    ("calendar", "日历节日", ft.Icons.CALENDAR_MONTH),
    ("missions", "任务", ft.Icons.ASSIGNMENT),
    ("awards", "称号", ft.Icons.STAR),
    ("stratswiki", "StratsWiki", ft.Icons.PUBLIC),
]

DETAIL_LABELS = {
    "wiki_info": "Wiki 资料卡",
    "recipe_data": "配方数据",
    "fishing_data": "钓鱼数据",
    "windmill_processing": "风车加工",
    "sales_price": "售价", "base_value": "基础价格", "where_to_get": "获取方式",
    "effect": "效果", "utensils": "烹饪器具", "adapt_options": "可选创新食材",
    "season": "季节", "weather": "天气", "locations": "地点", "size": "尺寸",
    "recipe": "配方", "ingredients": "食材", "quantity": "数量", "name": "名称",
    "type": "分类", "group": "分组", "favorite": "最喜欢", "loves": "喜爱",
    "likes": "喜欢", "dislikes": "讨厌", "favorite_color": "喜欢的颜色",
    "birthday": "生日", "rank": "等级", "unit": "单位", "notes": "备注",
    "description": "说明", "process_time": "加工时间", "harvest_time": "收获时间",
    "sell_price": "售价", "open_at": "开始时间", "close_at": "结束时间",
    "end_at": "活动结束", "day": "日期", "price": "价格", "category": "分类",
    "unlock_when": "解锁条件", "info": "说明", "options": "可选食材",
    "adaptOptions": "可选创新食材",
}


def _label(key):
    return DETAIL_LABELS.get(key, key)


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _txt(value, size=13, color=None, weight=None, selectable=True):
    return ft.Text(
        value="" if value is None else str(value),
        size=size,
        color=color,
        weight=weight,
        selectable=selectable,
    )


def _card(content, bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, padding=12):
    return ft.Container(content=content, bgcolor=bgcolor, border_radius=10, padding=padding)


def _heading(text, size=15):
    return ft.Container(
        padding=ft.Padding.only(top=10, bottom=4),
        content=ft.Text(text, size=size, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY),
    )


def _chip(text, bgcolor=ft.Colors.SECONDARY_CONTAINER):
    return ft.Container(
        padding=ft.Padding.symmetric(horizontal=8, vertical=3),
        border_radius=12,
        bgcolor=bgcolor,
        content=_txt(text, size=11),
    )


def _kv(label, value, width=120):
    return ft.Row(
        spacing=8,
        vertical_alignment=ft.CrossAxisAlignment.START,
        controls=[
            ft.Container(width=width, content=_txt(label, size=12, weight=ft.FontWeight.BOLD,
                                                   color=ft.Colors.ON_SURFACE_VARIANT)),
            ft.Container(expand=True, content=_txt(_flat(value), size=12)),
        ],
    )


def _flat(value):
    if value is None:
        return "—"
    if isinstance(value, (list, tuple)):
        return "、".join(str(x) for x in value) if value else "—"
    if isinstance(value, dict):
        return "；".join(f"{k}: {v}" for k, v in value.items()) if value else "—"
    return str(value)


def _paragraphs(text):
    if not text:
        return []
    lines = str(text).splitlines() if isinstance(text, str) else [str(text)]
    return [_txt(line, size=12) for line in lines if line.strip()]


# ---------------------------------------------------------------------------
# 浏览器
# ---------------------------------------------------------------------------

class WikiBrowser:
    def __init__(self, page: ft.Page, data_path: str):
        self.page = page
        self.data_path = data_path
        self.data = {}
        self.error = None
        self.section = "items"
        self.query = ""
        self.limit = MAX_RESULTS
        self.show_en = False
        self._entries_cache = {}
        self._detail_cache = {}
        self._configure_page()
        self._load()
        self._build_ui()

    # ---- 页面与数据 ----

    def _configure_page(self):
        p = self.page
        p.title = "牧场物语 风之繁华集市 · 中文 Wiki 浏览器"
        p.theme_mode = ft.ThemeMode.LIGHT
        p.theme = ft.Theme(color_scheme_seed=ft.Colors.GREEN)
        p.window.width = 1360
        p.window.min_width = 1000
        p.window.min_height = 640
        p.window.height = 900
        p.padding = 0
        p.spacing = 0

    def _load(self):
        try:
            with open(self.data_path, encoding="utf-8") as f:
                self.data = json.load(f)
        except Exception as exc:
            self.error = f"无法载入 {self.data_path}：{exc}"

    def _entries_for(self, key):
        if key in self._entries_cache:
            return self._entries_cache[key]
        d = self.data
        out = []

        if key == "items":
            for iid in sorted(d.get("items", {}), key=lambda x: int(x)):
                it = d["items"][iid]
                out.append({
                    "title": it.get("name") or f"物品 {iid}",
                    "subtitle": f"ID {iid} · {it.get('category') or '未分类'}",
                    "obj": it,
                })
        elif key == "articles_zh":
            for doc in d.get("articles_zh", []):
                out.append({"title": doc.get("title") or doc.get("source_path"),
                            "subtitle": doc.get("source_path", ""), "obj": doc})
        elif key in ("recipes", "fish", "residents"):
            for i, obj in enumerate(d.get(key, [])):
                title = obj.get("name") or obj.get("name_en") or f"#{i + 1}"
                sub = obj.get("name_en") or obj.get("type") or obj.get("group") or ""
                if key == "recipes" and obj.get("sales_price"):
                    sub = f"{sub} · {obj['sales_price']} G" if sub else f"{obj['sales_price']} G"
                out.append({"title": title, "subtitle": str(sub), "obj": obj})
        elif key == "bazaar_stalls":
            for st in d.get("bazaar_stalls", []):
                out.append({"title": st.get("name") or st.get("name_en"),
                            "subtitle": f"等级 {st.get('rank')} · {len(st.get('items', []))} 件商品", "obj": st})
        elif key == "windmills":
            for w in d.get("windmills", []):
                n = sum(len(s.get("items", [])) for s in w.get("sections", []))
                out.append({"title": w.get("name") or w.get("name_en"),
                            "subtitle": f"{n} 种加工品", "obj": w})
        elif key == "calendar":
            for season in d.get("calendar", []):
                for f in season.get("festivals", []) + season.get("extra_from_year_2", []):
                    out.append({"title": f.get("name") or f.get("name_en") or f.get("title"),
                                "subtitle": f"{season.get('season_zh', season.get('season'))} {f.get('day')} 日",
                                "obj": {**f, "_season": season.get("season")}})
        elif key == "missions":
            for m in d.get("missions", []):
                out.append({"title": m.get("title"), "subtitle": "任务", "obj": m})
        elif key == "awards":
            for group in d.get("awards", []):
                for a in group.get("entries", []):
                    out.append({"title": a.get("name"), "subtitle": group.get("title") or "称号",
                                "obj": {**a, "_group": group.get("title")}})
        elif key == "stratswiki":
            for p in d.get("stratswiki_pages", []):
                out.append({"title": p.get("name") or p.get("name_en") or p.get("slug"),
                            "subtitle": f"{p.get('section', '')} / {p.get('subsection', '')}", "obj": p})

        # 预计算搜索文本
        for e in out:
            e["_blob"] = (str(e["title"]) + " " + str(e["subtitle"]) + " " +
                          json.dumps(e["obj"], ensure_ascii=False)[:4000]).lower()
        self._entries_cache[key] = out
        return out

    # ---- 界面骨架 ----

    def _build_ui(self):
        if self.error:
            self.page.add(ft.Container(expand=True, padding=32, content=_txt(self.error, size=16)))
            return

        self.nav_controls = []
        for key, label, icon in SECTIONS:
            c = ft.Container(
                padding=ft.Padding.symmetric(horizontal=12, vertical=9),
                border_radius=8,
                on_click=lambda e, k=key: self._select_section(k),
                content=ft.Row(spacing=10, controls=[ft.Icon(icon, size=18), _txt(label, size=13)]),
            )
            self.nav_controls.append((key, c))

        self.search = ft.TextField(
            hint_text="搜索：中文名 / 物品 ID / 内容（支持英文名）",
            prefix_icon=ft.Icons.SEARCH,
            expand=True,
            height=42,
            border=ft.OutlineInputBorder(border_radius=8),
            on_change=self._on_search,
            suffix=ft.IconButton(icon=ft.Icons.CLOSE, tooltip="清空搜索", on_click=self._clear_search),
        )
        self.status = _txt("", size=12, color=ft.Colors.ON_SURFACE_VARIANT)
        self.en_switch = ft.Checkbox(
            label="英文名",
            value=False,
            on_change=self._toggle_en,
        )

        header = ft.Container(
            padding=ft.Padding.symmetric(horizontal=16, vertical=10),
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Row(
                spacing=12,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[
                    ft.Icon(ft.Icons.MENU_BOOK, color=ft.Colors.PRIMARY, size=28),
                    ft.Column(spacing=0, tight=True, controls=[
                        _txt("中文 Wiki 浏览器", size=16, weight=ft.FontWeight.BOLD),
                        _txt("牧场物语 来吧！风之繁华集市", size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                    ]),
                    ft.Container(width=16),
                    self.search,
                    self.en_switch,
                    self.status,
                ],
            ),
        )

        nav = ft.Container(
            width=170,
            padding=10,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW,
            content=ft.Column(scroll=ft.ScrollMode.AUTO, expand=True, spacing=2, controls=[c for _, c in self.nav_controls]),
        )

        self.list_view = ft.ListView(expand=True, spacing=2, padding=6)
        self.detail_view = ft.ListView(expand=True, spacing=6, padding=16)

        body = ft.Row(
            expand=True,
            spacing=0,
            controls=[
                nav,
                ft.Container(width=1, bgcolor=ft.Colors.OUTLINE_VARIANT),
                ft.Container(width=340, content=self.list_view),
                ft.Container(width=1, bgcolor=ft.Colors.OUTLINE_VARIANT),
                ft.Container(expand=True, content=self.detail_view),
            ],
        )

        self.page.add(ft.Column(expand=True, spacing=0, controls=[header, body]))
        self._select_section(self.section)

    # ---- 导航与搜索 ----

    def _select_section(self, key):
        self.section = key
        self.limit = MAX_RESULTS
        for k, c in self.nav_controls:
            c.bgcolor = ft.Colors.SECONDARY_CONTAINER if k == key else None
        self._refresh_list()
        self.detail_view.controls = [
            ft.Container(expand=True, content=ft.Column(
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                controls=[ft.Icon(ft.Icons.ARROW_BACK, size=40, color=ft.Colors.OUTLINE),
                          _txt("从左侧选择一个条目查看详情", size=13, color=ft.Colors.ON_SURFACE_VARIANT)],
            ))
        ]
        self.page.update()

    def _toggle_en(self, e=None):
        self.show_en = bool(self.en_switch.value)
        self._detail_cache.clear()
        # refresh current detail
        if getattr(self, "_current_entry", None) is not None:
            self._show_detail(self._current_entry)
        self.page.update()

    def _clear_search(self, e=None):
        self.search.value = ""
        self._on_search()

    def _on_search(self, e=None):
        self.query = (self.search.value or "").strip().lower()
        self.limit = MAX_RESULTS
        self._refresh_list()
        self.page.update()

    def _filtered(self):
        entries = self._entries_for(self.section)
        if not self.query:
            return entries
        tokens = self.query.split()
        return [e for e in entries if all(t in e["_blob"] for t in tokens)]

    def _refresh_list(self):
        matches = self._filtered()
        shown = matches[:self.limit]
        controls = []
        for idx, e in enumerate(shown):
            controls.append(ft.ListTile(
                title=_txt(e["title"], size=13, weight=ft.FontWeight.W_500),
                subtitle=_txt(e["subtitle"], size=11, color=ft.Colors.ON_SURFACE_VARIANT),
                leading=ft.Icon(ft.Icons.ARTICLE, size=16, color=ft.Colors.PRIMARY),
                dense=True,
                on_click=lambda ev, i=idx: self._show_detail(i),
            ))
        if len(matches) > self.limit:
            controls.append(ft.TextButton(
                f"显示更多（还有 {len(matches) - self.limit} 条）",
                on_click=lambda e: self._show_more(),
            ))
        if not matches:
            controls = [ft.Container(padding=20, content=_txt("没有匹配的条目", size=13,
                                                              color=ft.Colors.ON_SURFACE_VARIANT))]
        self.list_view.controls = controls
        self.status.value = f"共 {len(matches)} 条 / 显示 {len(shown)} 条"

    def _show_more(self, e=None):
        self.limit += MAX_RESULTS
        self._refresh_list()
        self.page.update()

    def _show_detail(self, index):
        matches = self._filtered()
        if index >= len(matches):
            return
        self._current_entry = index
        e = matches[index]
        key = (self.section, id(e["obj"]), self.show_en)
        controls = self._detail_cache.get(key)
        if controls is None:
            obj = e["obj"]
            if self.section == "items":
                controls = self._render_item(obj)
            elif self.section == "articles_zh":
                controls = self._render_article(obj)
            elif self.section == "stratswiki":
                controls = self._render_wiki_page(obj)
            else:
                controls = self._render_generic(obj)
            self._detail_cache[key] = controls
        self.detail_view.controls = controls
        self.page.run_task(self.detail_view.scroll_to, offset=0)
        self.page.update()

    # ---- 详情渲染 ----

    def _render_item(self, it):
        out = [
            ft.Column(spacing=0, controls=[
                _txt(it.get("name"), size=24, weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY),
                _txt("英文名：" + it["name_en"], size=12, color=ft.Colors.ON_SURFACE_VARIANT)
                if self.show_en and it.get("name_en") else ft.Container(height=0),
            ]),
            ft.Row(spacing=6, wrap=True, controls=[
                _chip(f"ID {it.get('id')}"),
                _chip(it.get("category") or "未分类"),
                _chip("EN: " + it["name_en"]) if self.show_en and it.get("name_en") else ft.Container(),
            ]),
        ]
        if it.get("description"):
            out.append(_heading("物品说明"))
            out.append(_card(ft.Column(spacing=2, controls=_paragraphs(it["description"]))))
        if it.get("article"):
            out.append(_kv("中文 Wiki 出处", f"{it['article']} · {it.get('section', '')}"))

        for key, value in (it.get("details") or {}).items():
            out.append(_heading(_label(key)))
            if key == "wiki_info":
                out.extend(self._render_wiki_info(value))
            else:
                out.append(_card(ft.Column(spacing=4, controls=self._generic(value))))

        out.append(_heading("数据来源"))
        out.append(ft.Row(spacing=6, wrap=True, controls=[
            _chip({"mineraltown": "中文 Wiki", "vitorfdl": "英文资料库", "stratswiki": "StratsWiki"}.get(s, s))
            for s in it.get("sources", [])
        ]))
        return out

    def _render_wiki_info(self, info):
        out = []
        infobox = info.get("infobox") or {}
        if infobox:
            out.append(_card(ft.Column(spacing=4, controls=[_kv(k, v) for k, v in infobox.items()])))
        summary = info.get("summary") or []
        if summary:
            out.append(_card(ft.Column(spacing=3, controls=[_txt(s, size=12) for s in summary])))
        url = info.get("url")
        if url:
            out.append(ft.TextButton("打开 StratsWiki 原始页面", icon=ft.Icons.OPEN_IN_NEW,
                                     on_click=lambda e, u=url: self.page.launch_url(u)))
        return out

    def _render_article(self, doc):
        out = [
            _txt(doc.get("title") or doc.get("source_path"), size=24, weight=ft.FontWeight.BOLD,
                 color=ft.Colors.PRIMARY),
            _chip(doc.get("source_path", ""), bgcolor=ft.Colors.SURFACE_CONTAINER_LOW),
        ]
        for sec in doc.get("sections", []):
            out.append(_heading(sec.get("heading", ""), size=15))
            for para in sec.get("text", []):
                out.extend(_paragraphs(para))
            for note in sec.get("notes", []):
                out.append(_txt("• " + note, size=12, color=ft.Colors.ON_SURFACE_VARIANT))
            for link in sec.get("links", []):
                out.append(_txt("→ " + link.get("name", ""), size=12, color=ft.Colors.PRIMARY))
            for item in sec.get("items", []):
                inner = [_txt(item.get("name", ""), size=13, weight=ft.FontWeight.BOLD)]
                inner.extend(_paragraphs(item.get("description", "")))
                out.append(_card(ft.Column(spacing=2, controls=inner)))
        return out

    def _render_wiki_page(self, p):
        out = [
            ft.Column(spacing=0, controls=[
                _txt(p.get("name") or p.get("name_en") or p.get("slug"), size=23,
                     weight=ft.FontWeight.BOLD, color=ft.Colors.PRIMARY),
                _txt("英文名：" + p["name_en"], size=12, color=ft.Colors.ON_SURFACE_VARIANT)
                if self.show_en and p.get("name_en") else ft.Container(height=0),
            ]),
            ft.Row(spacing=6, wrap=True, controls=[
                _chip(p.get("section", "")),
                _chip(p.get("subsection", "")) if p.get("subsection") else ft.Container(),
            ]),
        ]
        if p.get("url"):
            out.append(ft.TextButton("打开原始页面", icon=ft.Icons.OPEN_IN_NEW,
                                     on_click=lambda e, u=p["url"]: self.page.launch_url(u)))
        if p.get("infobox"):
            out.append(_heading("资料卡"))
            out.append(_card(ft.Column(spacing=4, controls=[_kv(k, v) for k, v in p["infobox"].items()])))
        if p.get("summary"):
            out.append(_heading("简介"))
            out.append(_card(ft.Column(spacing=3, controls=[_txt(s, size=12) for s in p["summary"]])))
        for sec in p.get("sections", []):
            if not sec.get("text") and not sec.get("tables") and not sec.get("lists"):
                continue
            out.append(_heading(sec.get("heading", ""), size=14))
            for s in sec.get("text", []):
                out.append(_txt(s, size=12))
            for lst in sec.get("lists", []):
                out.append(_txt("　" + "、".join(lst), size=12, color=ft.Colors.ON_SURFACE_VARIANT))
            for rows in sec.get("tables", []):
                out.append(self._render_table(rows))
        return out

    def _render_table(self, rows):
        if not rows:
            return ft.Container()
        width = max(len(r) for r in rows)
        header = (rows[0] + [""] * width)[:width]
        data = rows[1:]
        return ft.Container(
            content=ft.Column(spacing=4, controls=[
                ft.DataTable(
                    columns=[ft.DataColumn(_txt(c, size=11, weight=ft.FontWeight.BOLD)) for c in header],
                    rows=[ft.DataRow(cells=[ft.DataCell(_txt((r + [""] * width)[i], size=11))
                                            for i in range(width)]) for r in data[:40]],
                ),
                _txt(f"（共 {len(data)} 行，显示前 {min(len(data), 40)} 行）", size=10,
                     color=ft.Colors.ON_SURFACE_VARIANT) if len(data) > 40 else ft.Container(),
            ]),
        )

    def _render_generic(self, obj):
        out = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.startswith("_") or v is None:
                    continue
                out.append(_heading(_label(k), size=13))
                out.append(_card(ft.Column(spacing=3, controls=self._generic(v))))
        else:
            out.extend(self._generic(obj))
        return out

    def _generic(self, value, depth=0):
        if value is None or value == "":
            return []
        if depth > 5:
            return [_txt("…", size=11, color=ft.Colors.ON_SURFACE_VARIANT)]
        if isinstance(value, str):
            return _paragraphs(value)
        if isinstance(value, (int, float, bool)):
            return [_txt(value, size=12)]
        if isinstance(value, list):
            out = []
            for i, v in enumerate(value[:30]):
                out.append(ft.Row(spacing=6, vertical_alignment=ft.CrossAxisAlignment.START, controls=[
                    _txt(f"{i + 1}.", size=12, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Container(expand=True, content=ft.Column(spacing=2, controls=self._generic(v, depth + 1))),
                ]))
            if len(value) > 30:
                out.append(_txt(f"…另有 {len(value) - 30} 项", size=11, color=ft.Colors.ON_SURFACE_VARIANT))
            return out
        if isinstance(value, dict):
            out = []
            for k, v in value.items():
                if v is None:
                    continue
                label = _label(k)
                if isinstance(v, (str, int, float, bool)):
                    out.append(_kv(label, v))
                else:
                    out.append(_txt(f"▸ {label}", size=12, weight=ft.FontWeight.BOLD))
                    out.extend(self._generic(v, depth + 1))
            return out
        return [_txt(str(value), size=12)]


def main(page: ft.Page):
    path = DEFAULT_JSON
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        path = os.path.abspath(sys.argv[1])
    WikiBrowser(page, path)


if __name__ == "__main__":
    ft.run(main)
