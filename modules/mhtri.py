import re
from time import time
from math import ceil
from collections import OrderedDict

from ahk import AHK

from modules.utils import max_monsters, current_game
from modules.monsters_mhtri import MonstersMHTri
from modules.dolphin import DolphinWithPymem, DolphinWithDME, ResultType
from modules.config import ConfigOverlay

initial_pointer = {
    "RMHP08": 0x9014807C,  # EU
    "RMHE08": 0x9014807C,  # US
    "RMHJ08": 0x900FA07C   # JP
}
# online pointer = 0x901483BC


def get_mhtri_data(
    game_id,
    read,
    hp_state,
    hit_dmg,
    show_small_monsters=True,
    show_dmg_and_hit_dmg=True
):
    large_monster_results = []
    small_monster_results = []

    pointer = initial_pointer[game_id]

    large_monsters = MonstersMHTri.large_monsters
    small_monsters = MonstersMHTri.small_monsters if show_small_monsters else {}
    if pointer:
        for i in range(0, max_monsters):
            offset = 0xB18 * i
            p0 = read(pointer, 4)
            if p0 == 0:
                p0 = read(pointer + 0x340, 4)

            p1 = p0 + offset
            if p0 != 0:
                abnormal_status = OrderedDict()

                def add_abnormal_status(status_name: str, values: list):
                    if values[1] != 0xFFFF:
                        abnormal_status.update({
                            status_name: values,
                        })

                name = read(p1 + 0x3, byteorder="little")
                hp = read(p1 + 0x7A0, 4)
                initial_hp = read(p1 + 0x7A4, 4)
                is_visible = read(p1 + 0x58, 1)
                if large_monsters.get(name):
                    if not hp_state.get(pointer) and show_dmg_and_hit_dmg:
                        hp_state.update({pointer: 0})
                    if not hit_dmg.get(pointer) and show_dmg_and_hit_dmg:
                        hit_dmg.update({pointer: 0})
                    size = int(round(read(p1 + 0x1D0, 4, result_type=ResultType.FLOAT) * 100, 2))
                    add_abnormal_status("Poison", [
                        read(p1 + 0x924),
                        read(p1 + 0x922)
                    ])
                    add_abnormal_status("Paralysis", [
                        read(p1 + 0x92E),
                        read(p1 + 0x92C)
                    ])
                    add_abnormal_status("Sleep", [
                        read(p1 + 0x934),
                        read(p1 + 0x932)
                    ])
                    add_abnormal_status("Dizzy", [
                        read(p1 + 0x93E),
                        read(p1 + 0x940)
                    ])
                    add_abnormal_status("Exhaust", [
                        read(p1 + 0x944),
                        read(p1 + 0x946)
                    ])
                    abnormal_status.update({
                        "Rage": int(ceil(read(p1 + 0x8A8, result_type=ResultType.INT) / 60))
                    })
                    if show_dmg_and_hit_dmg:
                        abnormal_status.update({
                            "DMG": initial_hp - hp
                        })
                        if hp_state.get(pointer) != hp:
                            if hp_state.get(pointer) != 0:
                                hit_dmg.update({pointer: hp_state.get(pointer) - hp})
                            hp_state.update({pointer: hp})
                        abnormal_status.update({
                            "Hit DMG": hit_dmg.get(pointer)
                        })
                        large_monster_results.append([name, hp, initial_hp, size, abnormal_status, hex(p1), is_visible])
                elif small_monsters.get(name) and show_small_monsters and is_visible == 1:
                    small_monster_results.append([name, hp, initial_hp, hex(p1), is_visible])

    return {
        "monsters": large_monster_results + small_monster_results,
        "total": [len(large_monster_results), len(small_monster_results)]
    }


if __name__ == "__main__":
    class Test:
        start = time()
        ahk = AHK(version="v2")
        keys_regex = fr"(\({r"\)|\(".join(map(re.escape, initial_pointer.keys()))}\))"
        target_window_title = fr"^.*\bDolphin\b.*{keys_regex}"
        not_responding_title = r" \([\w\s]+\)"
        end_regex_title = "$"
        win = None
        not_responding = ahk.find_window(
            title=target_window_title + not_responding_title + end_regex_title, title_match_mode="RegEx"
        )
        if not not_responding:
            win = ahk.find_window(
                title=target_window_title + end_regex_title, title_match_mode="RegEx"
            )
        if win and "dolphin" in win.process_name.lower():
            game = current_game(win.title)
            dolphin = DolphinWithPymem(win.process_name, win.pid) if ConfigOverlay.alt_memory_scan else DolphinWithDME()
            data = get_mhtri_data(game["id"], dolphin.read, {}, {})
            monsters = data["monsters"]
            for monster in monsters:
                if monster[2] > 5:
                    large_monster = MonstersMHTri.large_monsters.get(monster[0])
                    small_monster_name = MonstersMHTri.small_monsters.get(monster[0])
                    if large_monster:
                        print([large_monster["name"], *monster[1::], monster[0]])
                    if small_monster_name:
                        print([small_monster_name, *monster[1::], monster[0]])
        end = time()
        print(end - start)
    Test()
