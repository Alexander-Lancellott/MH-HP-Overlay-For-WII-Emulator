import os
import re
import sys
import time
import math
import cursor
import win32gui
from ahk import AHK, Position
from PySide6.QtCore import QTimer, Qt, QThread, Signal, qInstallMessageHandler
from PySide6.QtGui import QColorConstants
from modules.mhg import get_mhg_data
from modules.monsters_mhg import MonstersMHG
from modules.mhtri import get_mhtri_data
from modules.monsters_mhtri import MonstersMHTri
from modules.dolphin import DolphinWithPymem, DolphinWithDME
from modules.config import ConfigOverlay, ConfigLayout, ConfigColors
from PySide6.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout, QHBoxLayout, QSizePolicy
from modules.utils import (
    GAME_TITLES,
    TextColor,
    PassiveTimer,
    prevent_keyboard_exit_error,
    rgba_int,
    get_crown,
    clear_screen,
    header,
    current_game,
    max_monsters,
    max_status,
    logger_init,
    log_timer,
    log_error,
    enable_ansi_colors,
    disable_quick_edit,
    reset_app,
    Translator,
)
from ahk_wmutil import wmutil_extension


class DataFetcher(QThread):
    data_fetched = Signal(dict)

    def __init__(self, game, read, hp_state, hit_dmg, show_small_monsters, show_dmg_and_hit_dmg):
        super().__init__()
        self.game = game
        self.read = read
        self.hp_state = hp_state
        self.hit_dmg = hit_dmg
        self.show_small_monsters = show_small_monsters
        self.show_dmg_and_hit_dmg = show_dmg_and_hit_dmg

    def run(self):
        while True:
            data = {"monsters": [], "total": [0, 0]}
            game_name, game_id = self.game["name"], self.game["id"]
            is_mhtri = game_name == "MHTri"
            is_mhg = game_name == "MHG"

            try:
                data = (
                    get_mhtri_data(
                        game_id,
                        self.read,
                        self.hp_state,
                        self.hit_dmg,
                        self.show_small_monsters,
                        self.show_dmg_and_hit_dmg
                    )
                    if is_mhtri else get_mhg_data(
                        game_id,
                        self.read,
                        self.hp_state,
                        self.hit_dmg,
                        self.show_small_monsters,
                        self.show_dmg_and_hit_dmg
                    )
                    if is_mhg else {"monsters": [], "total": [0, 0]}
                )
            except (Exception,):
                pass
            self.data_fetched.emit(data)
            self.msleep(round(ConfigOverlay.hp_update_time * 1000))


class Overlay(QWidget):
    def __init__(self):
        super().__init__()
        self.current_time = 0
        self.last_execution = 0
        self.debounce_time = 0.5
        self.monster_selected = 0
        self.selected_options = 3
        self.is_borderless = False
        self.running = False
        self.game = {"name": "", "id": ""}
        self.is_xx = False
        self.is_open_window = False
        self.process_handle = None
        self.initial_window_state: Position = Position(0, 0, 800, 600)
        self.win_title = None
        self.process_name = None
        self.pid = None
        self.dolphin = None
        self.timeout = (20 * 60) + 1  # 20 minutes
        self.counter = self.timeout
        self.timeout_start = time.time()
        self.orientation = ConfigLayout.orientation
        self.x = ConfigLayout.x
        self.y = ConfigLayout.y
        self.show_initial_hp = ConfigOverlay.show_initial_hp
        self.show_hp_percentage = ConfigOverlay.show_hp_percentage
        self.show_small_monsters = ConfigOverlay.show_small_monsters,
        self.show_size_multiplier = ConfigOverlay.show_size_multiplier
        self.show_crown = ConfigOverlay.show_crown
        self.show_abnormal_status = ConfigOverlay.show_abnormal_status
        self.always_show_abnormal_status = ConfigOverlay.always_show_abnormal_status
        self.show_dmg_and_hit_dmg = ConfigOverlay.show_dmg_and_hit_dmg
        self.t = Translator(ConfigOverlay.language)
        self.fix_offset = dict(x=ConfigLayout.fix_x, y=ConfigLayout.fix_y)
        self.hotkey = ConfigOverlay.hotkey
        self.reset_hotkey = ConfigOverlay.reset_hotkey
        self.monster_selected_hotkey = ConfigOverlay.monster_selected_hotkey
        self.data_fetcher = None
        self.hp_update_time = round(ConfigOverlay.hp_update_time * 1000)
        self.hp_state = {}
        self.hit_dmg = {}
        self.debugger = ConfigOverlay.debugger
        self.alt_memory_scan = ConfigOverlay.alt_memory_scan
        self.pt = PassiveTimer()
        self.initialize_ui()

    def initialize_ui(self):
        keys_regex = fr"(\({r"\)|\(".join(map(re.escape, GAME_TITLES.keys()))}\))"
        target_window_title = fr"^.*\bDolphin\b.*{keys_regex}"
        not_responding_title = r" \([\w\s]+\)"
        end_regex_title = "$"
        ahk = AHK(version="v2", extensions=[wmutil_extension])

        if self.debugger:
            logger_init(".log")
            self.pt.start(5)

        self.setWindowTitle("Overlay")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.CustomizeWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.setStyleSheet(
            f"""
            font-family: {ConfigOverlay.font_family}; 
            font-weight: {ConfigOverlay.font_weight};
            border-radius: 5px;
            margin: 0 0 5px;
            """
        )

        color = rgba_int(
            getattr(QColorConstants.Svg, ConfigColors.text_color).rgb(),
            ConfigColors.text_opacity,
        )
        background_color = rgba_int(
            getattr(QColorConstants.Svg, ConfigColors.background_color).rgb(),
            ConfigColors.background_opacity,
        )

        status_color = rgba_int(
            getattr(QColorConstants.Svg, ConfigColors.abnormal_status_text_color).rgb(),
            ConfigColors.abnormal_status_text_opacity,
        )
        status_background_color = rgba_int(
            getattr(QColorConstants.Svg, ConfigColors.abnormal_status_background_color).rgb(),
            ConfigColors.abnormal_status_background_opacity,
        )

        labels = []
        for _ in range(0, max_monsters):
            label = QLabel()
            label.setStyleSheet(
                f"""
                color: {color};
                background-color: {background_color};
                padding: 5px {15 if self.orientation == 'center' else 10}px;
                font-size: {ConfigOverlay.font_size}px;
                margin: 0 0 5px;
                """
            )
            label.setSizePolicy(
                QSizePolicy.Policy.Expanding if ConfigLayout.align else QSizePolicy.Policy.Fixed,
                QSizePolicy.Policy.Fixed
            )
            if self.orientation == "right":
                label.setAlignment(Qt.AlignmentFlag.AlignRight)
            elif self.orientation == "left":
                label.setAlignment(Qt.AlignmentFlag.AlignLeft)
            else:
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            labels.append(label)

        label_layouts = []
        for _ in range(0, max_monsters):
            label_layout = QVBoxLayout()
            label_layout.setContentsMargins(0, 0, 0, 0)
            if self.orientation == "right":
                label_layout.setAlignment(Qt.AlignmentFlag.AlignRight)
            elif self.orientation == "left":
                label_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
            else:
                label_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label_layouts.append(label_layout)

        status_labels = []
        for _ in range(0, max_status * 2):
            label = QLabel()
            label.setStyleSheet(
                f"""
                color: {status_color};
                background-color: {status_background_color};
                padding: 3px {10 if self.orientation == 'center' else 5}px;
                font-size: {int(ConfigOverlay.font_size / 1.12)}px;
                margin: 0 3px 5px 3px;
                """
            )
            label.setSizePolicy(
                QSizePolicy.Policy.Expanding if ConfigLayout.align else QSizePolicy.Policy.Fixed,
                QSizePolicy.Policy.Fixed
            )
            if self.orientation == "right":
                label.setAlignment(Qt.AlignmentFlag.AlignRight)
            elif self.orientation == "left":
                label.setAlignment(Qt.AlignmentFlag.AlignLeft)
            else:
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status_labels.append(label)

        status_layouts = []
        for _ in range(0, max_status):
            status_layout = QHBoxLayout()
            status_layout.setContentsMargins(0, 0, 0, 0)
            if self.orientation == "right":
                status_layout.setAlignment(Qt.AlignmentFlag.AlignRight)
            elif self.orientation == "left":
                status_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
            else:
                status_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            status_layouts.append(status_layout)

        lm_layout = QVBoxLayout()
        lm_layout.setContentsMargins(0, 0, 0, 0)
        lm_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        sm_layout = QVBoxLayout()
        sm_layout.setContentsMargins(0, 0, 0, 0)
        sm_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        for index, label_layout in enumerate(label_layouts):
            if 2 > index:
                label_layout.addLayout(status_layouts[index])
                label_layout.addLayout(status_layouts[index + 2])
                label_layout.addLayout(status_layouts[index + 4])
                label_layout.addLayout(status_layouts[index + 6])
                lm_layout.addLayout(label_layout)
            else:
                sm_layout.addLayout(label_layout)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addLayout(lm_layout)
        layout.addLayout(sm_layout)

        self.update_position(ahk, layout, target_window_title, not_responding_title, end_regex_title)

        timer1 = QTimer(self)
        timer1.timeout.connect(
            lambda: self.update_position(
                ahk, layout, target_window_title, not_responding_title, end_regex_title
            )
        )
        timer1.start(10)

        ahk.add_hotkey(
            f"~{self.reset_hotkey} Up", reset_app,
        )
        ahk.add_hotkey(
            f"~{self.monster_selected_hotkey} Up", self.toogle_monster_selected,
        )
        ahk.add_hotkey(
            f"~{self.hotkey} Up",
            callback=lambda: self.toggle_borderless_screen(
                ahk, target_window_title, not_responding_title, end_regex_title
            ),
        )
        ahk.start_hotkeys()

        timer2 = QTimer(self)
        timer2.timeout.connect(lambda: self.wait_init_game(labels, label_layouts, status_labels, status_layouts))
        timer2.start(1000)

    def start_data_fetcher(self, labels, label_layouts, status_labels, status_layouts):
        self.data_fetcher = DataFetcher(
            self.game,
            self.dolphin.read,
            self.hp_state,
            self.hit_dmg,
            self.show_small_monsters,
            self.show_dmg_and_hit_dmg,
        )
        self.data_fetcher.data_fetched.connect(
            lambda data: self.update_show(data, labels, label_layouts, status_labels, status_layouts)
        )
        self.data_fetcher.start()

    @staticmethod
    def get_window(ahk, target_window_title, not_responding_title, end_regex_title):
        win = None
        win_not_responding = ahk.find_window(
            title=target_window_title + not_responding_title + end_regex_title, title_match_mode="RegEx"
        )
        if not win_not_responding:
            win = ahk.find_window(title=target_window_title + end_regex_title, title_match_mode="RegEx")
        return win

    @staticmethod
    def get_window_position(hwnd):
        rect = win32gui.GetWindowRect(hwnd)
        x = rect[0]
        y = rect[1]
        width = rect[2] - rect[0]
        height = rect[3] - rect[1]
        return Position(x, y, width, height)

    def toogle_monster_selected(self):
        if not self.always_show_abnormal_status and self.show_abnormal_status:
            self.monster_selected = (self.monster_selected + 1) % self.selected_options
        else:
            self.monster_selected = 0

    def toggle_borderless_screen(self, ahk, target_window_title, not_responding_title, end_regex_title):
        try:
            win = self.get_window(ahk, target_window_title, not_responding_title, end_regex_title)
            monitor = win.get_monitor()
            target = self.get_window_position(win.id)
            win.set_style("^0xC00000")
            win.set_style("^0x40000")
            self.is_borderless = monitor.size[0] <= target.width and monitor.size[1] - 1 <= target.height
            if self.is_borderless:
                win.set_style("+0xC00000")
                win.set_style("+0x40000")
                win32gui.MoveWindow(
                    win.id,
                    self.initial_window_state.x,
                    self.initial_window_state.y,
                    self.initial_window_state.width,
                    self.initial_window_state.height,
                    True
                )
            else:
                self.initial_window_state = target
                win.set_style("-0xC00000")
                win.set_style("-0x40000")
                win32gui.MoveWindow(
                    win.id,
                    monitor.position[0],
                    monitor.position[1],
                    monitor.size[0],
                    monitor.size[1] + 1,
                    True
                )
        except Exception as error:
            if self.debugger:
                log_error(f'Toggle Borderless Error: {error}')

    def wait_init_game(self, labels, label_layouts, status_labels, status_layouts):
        if not self.is_open_window:
            if self.running:
                clear_screen()
                header()
            if self.data_fetcher:
                self.data_fetcher.terminate()
            self.hide()
            self.running = False
            self.monster_selected = 0
            self.counter -= 1
            if not self.alt_memory_scan and self.dolphin:
                self.dolphin.un_hook()
            self.dolphin = None
            m, s = divmod(self.counter, 60)
            if self.counter >= 0:
                red_text = TextColor.red("No game running.")
                yellow_text = TextColor.yellow(f"{m:02d}:{s:02d}")
                text = f"{red_text} Waiting {yellow_text}, then it will close."
                print(f"\r{text}", end="", flush=True)
            if time.time() > self.timeout_start + self.timeout:
                sys.exit()
        elif "Dolphin" in self.process_name:
            if not self.dolphin:
                self.dolphin = (
                    DolphinWithPymem(self.process_name, self.pid) if self.alt_memory_scan else DolphinWithDME()
                )
                is_ready = self.dolphin.is_ready if self.alt_memory_scan else self.dolphin.is_hooked
                if is_ready:
                    self.start_data_fetcher(labels, label_layouts, status_labels, status_layouts)
            if not self.running:
                clear_screen()
                header()
            self.running = True
            self.counter = self.timeout
            self.timeout_start = time.time()
            text = TextColor.green(f"{self.game["name"]} running.")
            print(f"\r{text}", end="", flush=True)

    def update_show(self, data, labels, label_layouts, status_labels, status_layouts):
        for index, label in enumerate(labels):
            if data['total'][0] == 0:
                self.hp_state = {}
                self.hit_dmg = {}
                for i in range(0, max_status):
                    status_label = status_labels[i]
                    status_label2 = status_labels[i + max_status]
                    status_label.clear()
                    status_label.setParent(None)
                    status_label2.clear()
                    status_label2.setParent(None)
            if len(data['monsters']) > index:
                game_name = self.game["name"]
                is_mhtri = game_name == "MHTri"
                is_mhg = game_name == "MHG"
                label_layout = label_layouts[index]
                monster = data['monsters'][index]
                if data['total'][0] == 1:
                    self.selected_options = 2
                    if self.monster_selected > 1:
                        self.monster_selected = 1
                else:
                    self.selected_options = 3
                large_monster = (
                    MonstersMHTri.large_monsters.get(monster[0])
                    if is_mhtri else MonstersMHG.large_monsters.get(monster[0])
                    if is_mhg else {"name": "", "crowns": {}}
                )
                small_monster_name = (
                    MonstersMHTri.small_monsters.get(monster[0])
                    if is_mhtri else MonstersMHG.small_monsters.get(monster[0])
                    if is_mhg else {}
                )
                hp = monster[1]
                initial_hp = monster[2]
                if initial_hp > 5:
                    if large_monster and hp < 45000:
                        text = ""
                        size_multiplier = None
                        monster_number = index + 1
                        abnormal_status = monster[4]
                        if self.show_size_multiplier:
                            size_multiplier = monster[3]
                            if size_multiplier:
                                text += f"({size_multiplier}) "
                        text += (
                            f"{self.t(large_monster['name'])}"
                            f"{self.t(get_crown(size_multiplier, large_monster['crowns'], self.show_crown))}:"
                        )
                        if self.show_hp_percentage:
                            text += f" {math.ceil((hp / initial_hp) * 100)}% |"
                        text += f" {hp}"
                        if self.show_initial_hp:
                            text += f" | {initial_hp}"
                        label.setText(text)
                        if (
                            (monster_number == self.monster_selected or self.always_show_abnormal_status) and
                            self.show_abnormal_status
                        ):
                            i = 0
                            for key, value in abnormal_status.items():
                                status_label = status_labels[i if monster_number == 1 else i + max_status]
                                if key == "Rage":
                                    m, s = divmod(value, 60)
                                    status_label.setText(f"{self.t(key)}: {m}:{s:02d}")
                                elif key in ("DMG", "Hit DMG"):
                                    status_label.setText(f"{self.t(key)}: {value}")
                                else:
                                    status_label.setText(f"{self.t(key)}: {value[0]}/{value[1]}")
                                if i < 2:
                                    status_layouts[index].addWidget(status_label)
                                elif i < 4:
                                    status_layouts[2 + index].addWidget(status_label)
                                elif i < 6:
                                    status_layouts[4 + index].addWidget(status_label)
                                else:
                                    status_layouts[6 + index].addWidget(status_label)
                                i += 1

                        if self.show_abnormal_status:
                            for i in range(0, max_status):
                                status_label = status_labels[i]
                                status_label2 = status_labels[i + max_status]
                                if self.always_show_abnormal_status:
                                    if data["total"][0] == 1:
                                        status_label2.clear()
                                        status_label2.setParent(None)
                                elif self.monster_selected == 0:
                                    status_label.clear()
                                    status_label.setParent(None)
                                    status_label2.clear()
                                    status_label2.setParent(None)
                                elif self.monster_selected == 1:
                                    status_label2.clear()
                                    status_label2.setParent(None)
                                else:
                                    status_label.clear()
                                    status_label.setParent(None)
                        label_layout.insertWidget(0, label)
                    if ConfigOverlay.show_small_monsters:
                        if small_monster_name and hp < 20000:
                            initial_hp = monster[2]
                            text = f"{self.t(small_monster_name)}:"
                            if self.show_hp_percentage:
                                text += f" {math.ceil((hp / initial_hp) * 100)}% |"
                            text += f" {hp}"
                            if self.show_initial_hp:
                                text += f" | {initial_hp}"
                            label.setText(text)
                            label_layout.addWidget(label)
                else:
                    label.clear()
                    label.setParent(None)
            else:
                label.clear()
                label.setParent(None)
            self.show()

    def update_position(self, ahk, layout, target_window_title, not_responding_title, end_regex_title):
        try:
            win = self.get_window(ahk, target_window_title, not_responding_title, end_regex_title)
            target = self.get_window_position(win.id)
            monitor = win.get_monitor()
            scale_factor = monitor.scale_factor
            self.process_name = win.process_name
            self.pid = win.pid
            self.game = current_game(win.title)
            self.resize(self.minimumSizeHint())
            self.is_borderless = monitor.size[0] <= target.width and monitor.size[1] - 1 <= target.height

            margin_top = 35 * scale_factor
            margin_bottom = 11 * scale_factor
            margin_left = 10 * scale_factor
            margin_right = 10 * scale_factor

            if self.is_borderless:
                margin_top = 4 * scale_factor
                margin_bottom = 6 * scale_factor
                margin_left = 4 * scale_factor
                margin_right = 4 * scale_factor

            offset_x = (target.x + (target.width - self.geometry().width()) * self.x / 100) + self.fix_offset["x"]
            offset_y = (target.y + (target.height - self.geometry().height()) * self.y / 100) + self.fix_offset["y"]
            layout.setContentsMargins(margin_left, margin_top, margin_right, margin_bottom)
            if self.debugger:
                log_timer(self.pt, [
                    dict(type="info", msg=f'Window Title: {win.title}'),
                    dict(type="info", msg=f'Window Target: {target}'),
                    dict(type="info", msg=f'Monitor: {monitor.position} {monitor.size}'),
                    dict(type="info", msg=f'Borderless: {self.is_borderless}'),
                    dict(type="info", msg=f'Offsets: {offset_x} {offset_y}'),
                ])
            self.move(offset_x, offset_y)
            self.is_open_window = True
        except Exception as error:
            if self.debugger:
                log_timer(self.pt, [
                    dict(type="error", msg=f'Update Position Error: {error}'),
                ])
            self.is_open_window = False


if __name__ == "__main__":
    os.environ["QT_FONT_DPI"] = '1'
    qInstallMessageHandler(object)
    enable_ansi_colors()
    disable_quick_edit()
    prevent_keyboard_exit_error()
    cursor.hide()
    header()
    app = QApplication(sys.argv)
    overlay = Overlay()
    sys.exit(app.exec())
