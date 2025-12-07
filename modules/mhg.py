import re
from time import time
from math import ceil
from collections import OrderedDict

from ahk import AHK

from modules.utils import max_monsters, current_game
from modules.monsters_mhg import MonstersMHG
from modules.dolphin import DolphinWithPymem, DolphinWithDME
from modules.config import ConfigOverlay

initial_pointer = {
    "ROMJ08": 0x8073806A
}


def get_mhg_data(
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

    large_monsters = MonstersMHG.large_monsters
    small_monsters = MonstersMHG.small_monsters if show_small_monsters else {}

    for i in range(0, max_monsters):
        offset = 0xA54 * i
        p0 = pointer + offset
        if p0 != 0:
            abnormal_status = OrderedDict()

            def add_abnormal_status(status_name: str, values: list):
                if values[1] != 0xFFFF:
                    abnormal_status.update({
                        status_name: values,
                    })

            name = read(p0 - 0x300, 1)
            hp = read(p0)
            initial_hp = read(p0 + 0x4A0)
            if large_monsters.get(name):
                if not hp_state.get(pointer) and show_dmg_and_hit_dmg:
                    hp_state.update({pointer: 0})
                if not hit_dmg.get(pointer) and show_dmg_and_hit_dmg:
                    hit_dmg.update({pointer: 0})
                size = read(p0 + 0x707, 1)
                add_abnormal_status("Poison", [
                    read(p0 + 0x4C8),
                    read(p0 + 0x4C6)
                ])
                add_abnormal_status("Sleep", [
                    read(p0 + 0x4C0),
                    read(p0 + 0x4BE)
                ])
                add_abnormal_status("Paralysis", [
                    read(p0 + 0x4D2),
                    read(p0 + 0x4D0)
                ])
                abnormal_status.update({
                    "Rage": int(ceil(
                        read(p0 + 0x5C2) / 60
                    ))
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
                large_monster_results.append([name, hp, initial_hp, size, abnormal_status, hex(p0)])
            elif small_monsters.get(name) and show_small_monsters:
                small_monster_results.append([name, hp, initial_hp, hex(p0)])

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
            data = get_mhg_data(game["id"], dolphin.read, {}, {})
            monsters = data["monsters"]
            for monster in monsters:
                if monster[2] > 5:
                    large_monster = MonstersMHG.large_monsters.get(monster[0])
                    small_monster_name = MonstersMHG.small_monsters.get(monster[0])
                    if large_monster:
                        print([large_monster["name"], *monster[1::], monster[0]])
                    if small_monster_name:
                        print([small_monster_name, *monster[1::], monster[0]])
        end = time()
        print(end - start)
    Test()
