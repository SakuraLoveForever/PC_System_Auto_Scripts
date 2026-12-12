"""Native startup table, filtering feedback and expandable add form."""
from __future__ import annotations

import customtkinter as ctk
from tkinter import Frame as TkFrame, ttk

from .controls import COL_KEYS, COL_MIN_WIDTHS, _ui_font_family


class StartupView:
    def _build_startup_page(self, page):
        card = self._startup_card = self._card(page)
        card.pack(fill="both", expand=True)
        card.grid_columnconfigure(0, weight=1)
        card.grid_rowconfigure(1, weight=1)
        toolbar = ctk.CTkFrame(card, fg_color="transparent")
        toolbar.grid(row=0, column=0, sticky="ew", padx=7, pady=(6, 4))
        toolbar.grid_columnconfigure(1, weight=1)
        self._label(toolbar, "搜索", role="text_secondary").grid(
            row=0, column=0, padx=(0, 7))
        self._startup_search_entry = self._entry(
            toolbar, width=82, textvariable=self._startup_query)
        self._startup_search_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self._startup_query.trace_add("write", self._schedule_startup_search)
        self._source_filter_dropdown = self._dropdown(
            toolbar, [self._i18n.t("startup.source_all")], 108, self._on_source_filter_changed)
        self._source_filter_dropdown.grid(row=0, column=2, padx=(0, 6))
        self._startup_refresh_btn = self._button(
            toolbar, "刷新", self._request_startup_refresh, width=54)
        self._startup_refresh_btn.grid(row=0, column=3, padx=(0, 6))
        self._startup_restore_btn = self._button(
            toolbar, "恢复", self._restore_last_removed, width=62)
        self._startup_restore_btn.grid(row=0, column=4)
        self._startup_add_toggle = self._button(
            toolbar, "添加", self._toggle_startup_add_form, width=52, primary=True)
        self._startup_add_toggle.grid(row=0, column=5, padx=(6, 0))

        table_box = ctk.CTkFrame(card, fg_color="transparent")
        table_box.grid(row=1, column=0, sticky="nsew", padx=7)
        table_box.grid_columnconfigure(0, weight=1)
        table_box.grid_rowconfigure(0, weight=1)
        self._startup_table = table = ttk.Treeview(
            table_box, columns=COL_KEYS, show="headings", selectmode="browse",
            style="Startup.Treeview", height=2)
        table.grid(row=0, column=0, sticky="nsew")
        self._startup_empty_label = self._label(
            table_box, "", size=12, role="text_secondary", justify="center", anchor="center")
        scrollbar = ctk.CTkScrollbar(table_box, width=13, command=table.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        table.configure(yscrollcommand=scrollbar.set)
        for key in COL_KEYS:
            table.column(key, stretch=False)
            table.heading(key, anchor="w", command=lambda column=key: self._toggle_sort(column))
        table.bind("<Configure>", self._size_startup_columns)
        table.bind("<Button-1>", self._start_startup_column_drag, add="+")
        table.bind("<ButtonRelease-1>", self._save_startup_columns, add="+")
        table.bind("<<TreeviewSelect>>", self._update_selected_startup)
        table.bind("<<TreeviewSelect>>", lambda _: self._sync_startup_feedback(), add="+")
        table.bind("<Return>", lambda _: self._on_selected_startup(self._open_startup_location))
        table.bind("<Delete>", lambda _: self._on_selected_startup(self._remove_startup_item))
        self._style_startup_table()
        self._update_sort_indicator()

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", padx=7, pady=4)
        row.grid_columnconfigure(0, weight=1)
        self._startup_count_label = self._label(row, "读取启动项…", role="text_secondary")
        self._startup_count_label.grid(row=0, column=0, sticky="w")
        self._startup_reset_btn = self._button(
            row, "重置筛选", self._reset_startup_filters, width=66, height=28)
        TkFrame.bind(self._startup_reset_btn, "<Unmap>", self._focus_search_from_reset, add="+")
        self._startup_reset_btn.grid(row=0, column=1, padx=(6, 0))
        self._startup_details_btn = self._button(
            row, "详情", lambda: self._on_selected_startup(self._show_startup_details),
            width=46, height=28)
        self._startup_details_btn.grid(row=0, column=2, padx=(6, 0))
        self._startup_open_btn = self._button(
            row, "打开位置", lambda: self._on_selected_startup(self._open_startup_location),
            width=74, height=28)
        self._startup_open_btn.grid(row=0, column=3, padx=(6, 0))
        self._startup_delete_btn = self._button(
            row, "删除", lambda: self._on_selected_startup(self._remove_startup_item),
            width=54, height=28)
        self._startup_delete_btn.grid(row=0, column=4, padx=(6, 0))

        self._startup_form_open = False
        self._startup_form_height = 0.0
        self._startup_form_clip = ctk.CTkFrame(card, fg_color="transparent", height=0)
        self._startup_form_clip.grid_propagate(False)
        form = self._startup_add_form = ctk.CTkFrame(self._startup_form_clip, fg_color="transparent")
        form.place(x=0, y=0, relwidth=1)
        form.grid_columnconfigure(3, weight=1)
        self._label(form, "名称", role="text_secondary").grid(row=0, column=0, padx=(0, 5))
        self._startup_name_entry = self._entry(form, width=86)
        self._startup_name_entry.grid(row=0, column=1, padx=(0, 7))
        self._label(form, "路径", role="text_secondary").grid(row=0, column=2, padx=(0, 5))
        self._startup_path_entry = self._entry(form, width=86)
        self._startup_path_entry.grid(row=0, column=3, sticky="ew", padx=(0, 6))
        self._startup_path_entry.bind("<Return>", lambda _: self._add_startup_item())
        self._startup_browse_btn = self._button(form, "浏览", self._browse_startup_path, width=52)
        self._startup_browse_btn.grid(row=0, column=4, padx=(0, 6))
        self._startup_add_btn = self._button(form, "保存", self._add_startup_item,
                                             width=54, primary=True)
        self._startup_add_btn.grid(row=0, column=5)

    def _toggle_startup_add_form(self):
        if self._startup_form_open:
            self._hide_startup_add_form()
        else:
            self._animate_startup_form(True)
            self._startup_name_entry.focus_set()

    def _animate_startup_form(self, opened):
        self._startup_form_open = opened
        clip = self._startup_form_clip
        clip.grid(row=3, column=0, sticky="ew", padx=7)
        start = self._startup_form_height
        target = 34 if opened else 0
        self._startup_add_toggle.configure(text="收起" if opened else "添加")
        def resize(t):
            self._startup_form_height = start + (target - start) * t
            clip.configure(height=max(1, round(self._startup_form_height)))
        def finish():
            if not opened:
                clip.grid_forget()
        self._motion.animate("form", 180, resize, finish)

    def _hide_startup_add_form(self):
        focused = self.focus_get()
        while focused is not None and focused is not self._startup_add_form:
            focused = focused.master
        if self._page == "startup" and focused is self._startup_add_form:
            self._startup_add_toggle.focus_set()
        self._animate_startup_form(False)

    def _style_startup_table(self):
        s = self._style
        style = ttk.Style(self._startup_table)
        style.theme_use("clam")
        scale = self._tree_scale = ctk.ScalingTracker.get_widget_scaling(self._startup_card)
        font_size = -round(12 * scale)
        for column, minimum in zip(COL_KEYS, COL_MIN_WIDTHS):
            self._startup_table.column(column, minwidth=round(minimum * scale))
        style.configure("Startup.Treeview", background=s.card, fieldbackground=s.card,
                        foreground=s.text_primary, bordercolor=s.border, borderwidth=1,
                        lightcolor=s.border, darkcolor=s.border,
                        rowheight=round(24 * scale), font=(_ui_font_family(), font_size))
        style.configure("Startup.Treeview.Heading", background=s.surface, foreground=s.text_secondary,
                        bordercolor=s.border, lightcolor=s.border, darkcolor=s.border,
                        relief="flat", padding=(round(6 * scale), round(4 * scale)),
                        font=(_ui_font_family(), font_size, "bold"))
        style.map("Startup.Treeview", background=[("selected", s.border_strong)],
                  foreground=[("selected", s.text_primary)])
        style.map("Startup.Treeview.Heading", background=[("active", s.card_elevated)])
        self._startup_table.tag_configure("alternate", background=s.surface)

    def _render_startup_items(self, items):
        table = self._startup_table
        selected = table.selection()
        position = table.yview()[0]
        rows = table.get_children()
        if rows:
            table.delete(*rows)
        self._startup_rows = {item.identity(): item for item in items}
        for index, (key, item) in enumerate(self._startup_rows.items()):
            table.insert("", "end", iid=key, values=(item.name, item.path, self._source_tag(item.source)),
                         tags=("alternate",) if index % 2 else ())
        if selected and selected[0] in self._startup_rows:
            table.selection_set(selected[0])
            table.focus(selected[0])
        table.yview_moveto(position)
        self._update_selected_startup()
        self._sync_startup_feedback()

    def _sync_startup_feedback(self):
        if not hasattr(self, "_startup_empty_label"):
            return
        filtered = bool(self._startup_query.get().strip() or self._startup_source_filter != "all")
        working = self._startup_busy or self._startup_refresh_running
        self._startup_reset_btn.configure(state="disabled" if working else "normal")
        self._startup_details_btn.configure(
            state="normal" if self._startup_table.selection() and not working else "disabled")
        if filtered:
            self._startup_reset_btn.grid(row=0, column=1, padx=(6, 0))
        else:
            self._startup_reset_btn.grid_forget()
        rows = len(self._startup_rows)
        if self._startup_refresh_running:
            caption, explanation = "正在读取启动项…", "正在读取 Windows 启动位置，请稍候"
        elif getattr(self, "_startup_read_error", False):
            caption, explanation = "启动项读取失败", "请点击「刷新」重试，错误详情见顶部"
        elif not self._startup_ready:
            caption, explanation = "尚未读取启动项", "点击「刷新」读取 Windows 启动位置"
        elif not rows and filtered:
            caption, explanation = "没有匹配的启动项", "修改搜索条件，或点击「重置筛选」"
        elif not rows:
            caption, explanation = "暂无启动项", "可使用「添加」创建用户启动项"
        else:
            total = len(self._startup_items_cache)
            caption, explanation = (f"{rows} / {total} 个条目" if filtered else f"{rows} 个条目"), ""
        self._startup_count_label.configure(text=caption)
        if not rows:
            self._startup_empty_label.configure(text=caption + "\n" + explanation)
            self._startup_empty_label.place(relx=.5, rely=.56, anchor="center")
            self._startup_empty_label.lift()
        else:
            self._startup_empty_label.place_forget()

    def _focus_search_from_reset(self, _event=None):
        if (self.focus_get() is self._startup_reset_btn and self._page == "startup"
                and self._startup_search_entry.winfo_viewable()):
            self._startup_search_entry.focus_set()

    def _reset_startup_filters(self):
        if self._startup_busy or self._startup_refresh_running:
            return
        self._startup_query.set("")
        if self._startup_search_job is not None:
            self.after_cancel(self._startup_search_job)
            self._startup_search_job = None
        self._startup_source_filter = "all"
        self._update_source_filter_dropdown()
        self._filter_startup_items()

    def _show_startup_details(self, item):
        """Explicit read-only details, never a hover popup or system operation."""
        window = self._modal("启动项详情", width=460, height=230)
        body = ctk.CTkTextbox(
            window, wrap="word", font=ctk.CTkFont(family=_ui_font_family(), size=12),
            fg_color=self._style.card, text_color=self._style.text_primary,
            border_color=self._style.border, border_width=1)
        body.insert("1.0", f"名称：{item.name}\n来源：{self._format_startup_source(item.source)}\n\n完整路径 / 命令：\n{item.path}")
        body.configure(state="disabled")
        def copy_command():
            window.clipboard_clear()
            window.clipboard_append(item.path)
            copy_button.configure(text="已复制")

        actions = ctk.CTkFrame(window, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=10, pady=(0, 10))
        close = self._button(actions, "关闭", lambda: self._close_modal(window, None), width=66, transient=True)
        close.pack(side="right")
        copy_button = self._button(actions, "复制命令", copy_command, width=80, transient=True)
        copy_button.pack(side="right", padx=(0, 6))
        body.pack(fill="both", expand=True, padx=10, pady=(10, 6))
        window.bind("<Escape>", lambda _: self._close_modal(window, None))
        window.grab_set()
        self._focus_modal_control(window, close)
        self.wait_window(window)
        self._flush_pending_wake()

    def _startup_shortcuts_allowed(self):
        return not self._closing and self._page == "startup" and self.grab_current() is None

    def _focus_startup_search(self, _event=None):
        if not self._startup_shortcuts_allowed():
            return None
        self._startup_search_entry.focus_set()
        self._startup_search_entry.select_range(0, "end")
        return "break"

    def _escape_startup(self, _event=None):
        if not self._startup_shortcuts_allowed():
            return None
        if self._startup_form_open:
            self._hide_startup_add_form()
            return "break"
        if self._startup_query.get():
            self._startup_query.set("")
            return "break"
        return None
