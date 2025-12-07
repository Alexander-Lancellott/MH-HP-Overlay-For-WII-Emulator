from enum import StrEnum
from struct import unpack
from typing import TypedDict, Literal

import pymem
import scanmodule
import dolphin_memory_engine


class ResultType(StrEnum):
    INT = "int"
    HEX = "hex"
    FLOAT = "float"
    STRING = "string"


class MemType(TypedDict):
    address: int
    size: int
    physical_address: int


class DolphinWithPymem:
    def __init__(self, process_name: str, pid: int):
        super().__init__()
        self.process_name = process_name
        self.process_handle = pymem.process.open(pid)
        self.mem1 = {"address": 0x80000000, "size": 0x2000000, "physical_address": 0x0}
        self.mem2 = {"address": 0x90000000, "size": 0x4000000, "physical_address": 0x0}
        base_address_mem1 = scanmodule.get_regions(self.process_name, self.mem1["size"])
        base_address_mem2 = scanmodule.get_regions(self.process_name, self.mem2["size"])
        self.mem1["physical_address"] = base_address_mem1
        self.mem2["physical_address"] = base_address_mem2
        self.is_ready = bool(base_address_mem1 and base_address_mem2)

    def read(
        self,
        address: int,
        size=2,
        result_type: ResultType = ResultType.INT,
        byteorder: Literal["little", "big"] = "big"
    ):
        mem1 = self.mem1
        mem2 = self.mem2
        physical_address_mem1 = mem1["physical_address"]
        physical_address_mem2 = mem2["physical_address"]

        if physical_address_mem1 and physical_address_mem2:
            if mem1["address"] <= address < mem2["address"]:
                address -= mem1["address"]
                address += physical_address_mem1
            elif mem2["address"] <= address:
                address -= mem2["address"]
                address += physical_address_mem2

            value = pymem.memory.read_bytes(self.process_handle, address, size)
            if result_type != ResultType.STRING:
                value = int.from_bytes(value, byteorder)
            if result_type == ResultType.HEX:
                value = hex(value)[2:].upper()
            if result_type == ResultType.FLOAT:
                value = unpack('!f', bytes.fromhex(hex(value)[2:].zfill(8)))[0]
            if result_type == ResultType.STRING:
                null_pos = value.find(b'\0')
                if null_pos != -1:
                    value = value[:null_pos]
                value = value.decode('ascii', errors='ignore')

            return value


class DolphinWithDME:
    def __init__(self):
        super().__init__()
        dolphin_memory_engine.hook()
        self.is_hooked = dolphin_memory_engine.is_hooked()

    @staticmethod
    def un_hook():
        dolphin_memory_engine.un_hook()

    def read(
        self,
        address: int,
        size=2,
        result_type: ResultType = ResultType.INT,
        byteorder: Literal["little", "big"] = "big"
    ):
        if self.is_hooked:
            value = dolphin_memory_engine.read_bytes(address, size)
            if result_type != ResultType.STRING:
                value = int.from_bytes(value, byteorder)
            if result_type == ResultType.HEX:
                value = hex(value)[2:].upper()
            if result_type == ResultType.FLOAT:
                value = unpack('!f', bytes.fromhex(hex(value)[2:].zfill(8)))[0]
            if result_type == ResultType.STRING:
                null_pos = value.find(b'\0')
                if null_pos != -1:
                    value = value[:null_pos]
                value = value.decode('ascii', errors='ignore')

            return value