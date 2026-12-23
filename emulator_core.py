"""Shared CPU, assembler and demo programs for desktop and web interfaces."""
from dataclasses import dataclass
from enum import IntEnum
import re
from typing import Dict, List, Tuple


# ==========================================
# 1. СПЕЦИФИКАЦИЯ ISA И КОМАНД
# ==========================================

class Opcode(IntEnum):
    HLT  = 0x00
    LDA  = 0x01
    STA  = 0x02
    ADD  = 0x03
    ADC  = 0x04
    SUB  = 0x05
    IMUL = 0x06
    SAR  = 0x07
    CMP  = 0x08
    JMP  = 0x09
    JZ   = 0x0A
    JNZ  = 0x0B


class AddrMode(IntEnum):
    REG     = 0b00  # Rn
    IMM     = 0b01  # const
    DIR     = 0b10  # [addr]
    IND_REG = 0b11  # [Rn]


class Stage(IntEnum):
    FETCH   = 0  # Чтение команды из ОЗУ по PC в IR
    DECODE  = 1  # Дешифрация полей и чтение операнда
    EXECUTE = 2  # Работа АЛУ, запись результата и сдвиг PC


@dataclass(frozen=True)
class Instruction:
    opcode: Opcode
    mode: AddrMode = AddrMode.IMM
    operand: int = 0

    def to_word(self) -> int:
        return ((int(self.opcode) & 0x3F) << 18) | ((int(self.mode) & 0x03) << 16) | (self.operand & 0xFFFF)

    @classmethod
    def from_word(cls, word: int) -> "Instruction":
        opcode_val = (word >> 18) & 0x3F
        opcode = Opcode(opcode_val) if opcode_val in Opcode._value2member_map_ else Opcode.HLT
        mode = AddrMode((word >> 16) & 0x03)
        operand = word & 0xFFFF
        return cls(opcode, mode, operand)

    @staticmethod
    def signed16(val: int) -> int:
        val &= 0xFFFF
        return val - 0x10000 if (val & 0x8000) else val

    def to_asm(self) -> str:
        if self.opcode == Opcode.HLT and self.operand == 0:
            return "HLT"
        if self.mode == AddrMode.REG:
            op_str = f"R{self.operand}"
        elif self.mode == AddrMode.IMM:
            op_str = f"{self.signed16(self.operand)}"
        elif self.mode == AddrMode.DIR:
            op_str = f"[0x{self.operand:04X}]"
        else:
            op_str = f"[R{self.operand}]"
        return f"{self.opcode.name} {op_str}"


# ==========================================
# 2. АППАРАТНЫЕ УЗЛЫ ПРОЦЕССОРА (ООП)
# ==========================================

class FlagsRegister:
    def __init__(self):
        self.zf = 0
        self.sf = 0
        self.cf = 0
        self.of = 0

    def reset(self):
        self.zf = self.sf = self.cf = self.of = 0

    def update_zf_sf(self, val16: int):
        val16 &= 0xFFFF
        self.zf = int(val16 == 0)
        self.sf = int(bool(val16 & 0x8000))


class RegisterFile:
    NAMES = [
        "R0 (ACC - Аккумулятор)",
        "R1 (EXT - Старшее слово)",
        "R2 (PTR1 - Указатель 1)",
        "R3 (PTR2 - Указатель 2)",
        "R4 (TMP - Временный)",
        "R5 (CNT - Счетчик цикла)",
        "R6 (RES_L - Мл. результат)",
        "R7 (RES_H - Ст. результат)"
    ]

    def __init__(self, count: int = 8):
        self._regs: List[int] = [0] * count

    def read(self, idx: int) -> int:
        return self._regs[idx & 0x7] & 0xFFFF

    def read_signed(self, idx: int) -> int:
        return Instruction.signed16(self.read(idx))

    def write(self, idx: int, val: int):
        self._regs[idx & 0x7] = val & 0xFFFF

    @property
    def acc(self) -> int:
        return self.read(0)

    @acc.setter
    def acc(self, val: int):
        self.write(0, val)

    @property
    def ext(self) -> int:
        return self.read(1)

    @ext.setter
    def ext(self, val: int):
        self.write(1, val)

    def reset(self):
        self._regs = [0] * len(self._regs)


class Memory:
    def __init__(self, size: int = 2048):
        self.size = size
        self._cells: List[int] = [0] * size

    def read(self, addr: int) -> int:
        return self._cells[addr] if 0 <= addr < self.size else 0

    def write(self, addr: int, val: int):
        if 0 <= addr < self.size:
            self._cells[addr] = val

    def load_array(self, base_addr: int, elements: List[int]):
        self.write(base_addr, len(elements) & 0xFFFF)
        for i, el in enumerate(elements, start=1):
            self.write(base_addr + i, el & 0xFFFF)

    def read_int32(self, low_addr: int) -> int:
        low = self.read(low_addr) & 0xFFFF
        high = self.read(low_addr + 1) & 0xFFFF
        val32 = (high << 16) | low
        return val32 - 0x100000000 if (val32 & 0x80000000) else val32

    def clear(self):
        self._cells = [0] * self.size


class ALU:
    def __init__(self, flags: FlagsRegister):
        self.flags = flags

    def add(self, a: int, b: int, carry_in: int = 0) -> int:
        a16, b16 = a & 0xFFFF, b & 0xFFFF
        res_full = a16 + b16 + (carry_in & 1)
        res16 = res_full & 0xFFFF
        self.flags.update_zf_sf(res16)
        self.flags.cf = int(res_full > 0xFFFF)
        sa, sb, sr = a16 & 0x8000, b16 & 0x8000, res16 & 0x8000
        self.flags.of = int((sa == sb) and (sa != sr))
        return res16

    def sub(self, a: int, b: int) -> int:
        a16, b16 = a & 0xFFFF, b & 0xFFFF
        res16 = (a16 - b16) & 0xFFFF
        self.flags.update_zf_sf(res16)
        self.flags.cf = int(a16 < b16)
        sa, sb, sr = a16 & 0x8000, b16 & 0x8000, res16 & 0x8000
        self.flags.of = int((sa != sb) and (sa != sr))
        return res16

    def imul(self, a: int, b: int) -> Tuple[int, int]:
        res32 = Instruction.signed16(a) * Instruction.signed16(b)
        low16 = res32 & 0xFFFF
        high16 = (res32 >> 16) & 0xFFFF
        self.flags.zf = int(res32 == 0)
        self.flags.sf = int(res32 < 0)
        self.flags.of = int(not (-32768 <= res32 <= 32767))
        self.flags.cf = self.flags.of
        return low16, high16

    def sar(self, a: int, shift: int) -> int:
        shift &= 0x1F
        sa = Instruction.signed16(a)
        if shift > 0:
            self.flags.cf = (a >> (shift - 1)) & 1
        res16 = (sa >> shift) & 0xFFFF
        self.flags.update_zf_sf(res16)
        self.flags.of = 0
        return res16


class Assembler:
    REG_ALIASES = {"ACC": 0, "EXT": 1, "CNT": 5}

    @classmethod
    def _parse_reg(cls, token: str) -> int:
        t = token.upper()
        if t in cls.REG_ALIASES:
            return cls.REG_ALIASES[t]
        if re.match(r"^R[0-7]$", t):
            return int(t[1:])
        raise ValueError(f"Неизвестный регистр: {token}")

    @classmethod
    def assemble(cls, source: str, start_addr: int = 0) -> Tuple[List[Tuple[int, Instruction]], Dict[int, int]]:
        """Возвращает список (адрес, Instruction) и маппинг {адрес_ОЗУ: номер_строки_в_редакторе}"""
        labels: Dict[str, int] = {}
        raw_instructions: List[Tuple[int, int, str]] = []
        curr_addr = start_addr

        for line_idx, line in enumerate(source.splitlines(), start=1):
            clean = line.split(";")[0].split("//")[0].strip()
            if not clean:
                continue
            if clean.endswith(":"):
                labels[clean[:-1].strip().upper()] = curr_addr
            else:
                raw_instructions.append((curr_addr, line_idx, clean))
                curr_addr += 1

        compiled: List[Tuple[int, Instruction]] = []
        addr_to_line: Dict[int, int] = {}

        for addr, line_idx, text in raw_instructions:
            parts = text.split(None, 1)
            mnem = parts[0].upper()
            if mnem not in Opcode.__members__:
                raise SyntaxError(f"Строка {line_idx}: неизвестная команда '{mnem}'")
            opcode = Opcode[mnem]

            if opcode == Opcode.HLT or len(parts) == 1:
                compiled.append((addr, Instruction(opcode, AddrMode.IMM, 0)))
            else:
                mode, val = cls._parse_operand(parts[1].strip(), labels, line_idx)
                compiled.append((addr, Instruction(opcode, mode, val & 0xFFFF)))
            addr_to_line[addr] = line_idx

        return compiled, addr_to_line

    @classmethod
    def _parse_operand(cls, op_str: str, labels: Dict[str, int], line_idx: int) -> Tuple[AddrMode, int]:
        try:
            if op_str.startswith("[") and op_str.endswith("]"):
                inner = op_str[1:-1].strip()
                try:
                    return AddrMode.IND_REG, cls._parse_reg(inner)
                except ValueError:
                    val = labels[inner.upper()] if inner.upper() in labels else int(inner, 0)
                    return AddrMode.DIR, val
            try:
                return AddrMode.REG, cls._parse_reg(op_str)
            except ValueError:
                val = labels[op_str.upper()] if op_str.upper() in labels else int(op_str, 0)
                return AddrMode.IMM, val
        except Exception as e:
            raise SyntaxError(f"Строка {line_idx}: ошибка в операнде '{op_str}' ({e})")


class CPU:
    """Процессор с пошаговым разделением на микростадии: FETCH -> DECODE -> EXECUTE"""
    def __init__(self, mem_size: int = 2048):
        self.mem = Memory(mem_size)
        self.regs = RegisterFile(8)
        self.flags = FlagsRegister()
        self.alu = ALU(self.flags)

        self.pc: int = 0
        self.ir_raw: int = 0
        self.ir: Instruction = Instruction(Opcode.HLT)
        self.stage: Stage = Stage.FETCH
        self.decoded_val: int = 0
        self.halted: bool = False
        self.cycles: int = 0
        self.last_action: str = "Процессор сброшен. Готов к выборке (FETCH)."

    def reset(self, start_pc: int = 0):
        self.regs.reset()
        self.flags.reset()
        self.pc = start_pc
        self.ir_raw = 0
        self.ir = Instruction(Opcode.HLT)
        self.stage = Stage.FETCH
        self.decoded_val = 0
        self.halted = False
        self.cycles = 0
        self.last_action = "Сброс выполнен. Ожидание стадии FETCH."

    def _resolve_operand(self, instr: Instruction) -> int:
        if instr.mode == AddrMode.REG:
            return self.regs.read(instr.operand)
        elif instr.mode == AddrMode.IMM:
            return instr.operand
        elif instr.mode == AddrMode.DIR:
            return self.mem.read(instr.operand) & 0xFFFF
        elif instr.mode == AddrMode.IND_REG:
            addr = self.regs.read(instr.operand)
            return self.mem.read(addr) & 0xFFFF
        return 0

    def _write_destination(self, instr: Instruction, val: int) -> str:
        val16 = val & 0xFFFF
        if instr.mode == AddrMode.REG:
            self.regs.write(instr.operand, val16)
            return f"R{instr.operand} <= {Instruction.signed16(val16)}"
        elif instr.mode == AddrMode.DIR:
            self.mem.write(instr.operand, val16)
            return f"ОЗУ[0x{instr.operand:04X}] <= {Instruction.signed16(val16)}"
        elif instr.mode == AddrMode.IND_REG:
            addr = self.regs.read(instr.operand)
            self.mem.write(addr, val16)
            return f"ОЗУ[0x{addr:04X}] <= {Instruction.signed16(val16)}"
        raise ValueError("Недопустимый режим для записи STA")

    def step_stage(self) -> bool:
        """Выполнить РОВНО ОДНУ стадию (FETCH, DECODE или EXECUTE)"""
        if self.halted:
            self.last_action = "Процессор остановлен (HLT)."
            return False

        if self.stage == Stage.FETCH:
            self.ir_raw = self.mem.read(self.pc)
            self.ir = Instruction.from_word(self.ir_raw)
            self.last_action = f"[FETCH] Из ОЗУ[0x{self.pc:04X}] считано слово 0x{self.ir_raw:06X} в регистр команд IR."
            self.stage = Stage.DECODE
            return True

        elif self.stage == Stage.DECODE:
            if self.ir.opcode in (Opcode.HLT, Opcode.STA):
                self.decoded_val = self.ir.operand
                self.last_action = f"[DECODE] Команда {self.ir.to_asm()}: декодирован приемник/код операции."
            else:
                self.decoded_val = self._resolve_operand(self.ir)
                s_val = Instruction.signed16(self.decoded_val)
                self.last_action = f"[DECODE] Команда {self.ir.to_asm()}: получено значение операнда = {s_val} (0x{self.decoded_val:04X})."
            self.stage = Stage.EXECUTE
            return True

        elif self.stage == Stage.EXECUTE:
            op = self.ir.opcode
            next_pc = self.pc + 1
            val = self.decoded_val

            if op == Opcode.HLT:
                self.halted = True
                self.last_action = "[EXECUTE] Выполнена команда HLT. Процессор остановлен."
                return False
            elif op == Opcode.LDA:
                self.regs.acc = val
                self.flags.update_zf_sf(self.regs.acc)
                self.last_action = f"[EXECUTE] LDA: Аккумулятор ACC <= {Instruction.signed16(val)}"
            elif op == Opcode.STA:
                info = self._write_destination(self.ir, self.regs.acc)
                self.last_action = f"[EXECUTE] STA: {info}"
            elif op == Opcode.ADD:
                self.regs.acc = self.alu.add(self.regs.acc, val, 0)
                self.last_action = f"[EXECUTE] ADD: ACC <= {Instruction.signed16(self.regs.acc)}"
            elif op == Opcode.ADC:
                old_cf = self.flags.cf
                self.regs.acc = self.alu.add(self.regs.acc, val, old_cf)
                self.last_action = f"[EXECUTE] ADC (c CF={old_cf}): ACC <= {Instruction.signed16(self.regs.acc)}"
            elif op == Opcode.SUB:
                self.regs.acc = self.alu.sub(self.regs.acc, val)
                self.last_action = f"[EXECUTE] SUB: ACC <= {Instruction.signed16(self.regs.acc)}"
            elif op == Opcode.CMP:
                self.alu.sub(self.regs.acc, val)
                self.last_action = f"[EXECUTE] CMP: обновлены флаги (ZF={self.flags.zf}, SF={self.flags.sf})"
            elif op == Opcode.IMUL:
                low16, high16 = self.alu.imul(self.regs.acc, val)
                self.regs.acc = low16
                self.regs.ext = high16
                res32 = (high16 << 16) | low16
                if res32 & 0x80000000:
                    res32 -= 0x100000000
                self.last_action = f"[EXECUTE] IMUL: R1:ACC <= {res32} (R1=0x{high16:04X}, ACC=0x{low16:04X})"
            elif op == Opcode.SAR:
                self.regs.acc = self.alu.sar(self.regs.acc, val)
                self.last_action = f"[EXECUTE] SAR: ACC <= {Instruction.signed16(self.regs.acc)}"
            elif op == Opcode.JMP:
                next_pc = val
                self.last_action = f"[EXECUTE] JMP: переход на адрес 0x{next_pc:04X}"
            elif op == Opcode.JZ:
                if self.flags.zf == 1:
                    next_pc = val
                    self.last_action = f"[EXECUTE] JZ (ZF=1): переход на 0x{next_pc:04X}"
                else:
                    self.last_action = f"[EXECUTE] JZ (ZF=0): переход не выполнен, PC={next_pc:04X}"
            elif op == Opcode.JNZ:
                if self.flags.zf == 0:
                    next_pc = val
                    self.last_action = f"[EXECUTE] JNZ (ZF=0): переход на 0x{next_pc:04X}"
                else:
                    self.last_action = f"[EXECUTE] JNZ (ZF=1): выход из цикла, PC=0x{next_pc:04X}"

            self.pc = next_pc
            self.cycles += 1
            self.stage = Stage.FETCH
            return True
        return False

    def step_instruction(self) -> bool:
        """Выполнить одну команду целиком (до конца стадии EXECUTE)"""
        if self.halted:
            return False
        while True:
            cont = self.step_stage()
            if not cont or self.stage == Stage.FETCH:
                break
        return not self.halted


# ==========================================
# 3. ТЕСТОВЫЕ ПРОГРАММЫ ДЛЯ ЗАДАНИЙ 1 И 2
# ==========================================

TASK1_ASM = """; ЗАДАНИЕ 1: Сумма элементов массива (10 знаковых чисел)
; Массив расположен по адресу 0x0400 (0x0400 - длина N, 0x0401..0x040A - элементы)
; Результат записывается в ячейку 0x0420

LDA [0x0400]    ; Прямая адресация: загружаем длину массива N в ACC
STA CNT         ; Регистровая адресация: R5 (CNT) = счетчик цикла
LDA 0x0401      ; Непосредственная адресация: адрес 1-го элемента
STA R2          ; R2 = указатель на текущий элемент массива
LDA 0
STA R6          ; R6 = 0 (накопленная сумма)

LOOP_SUM:
LDA R6          ; Загружаем текущую сумму в аккумулятор
ADD [R2]        ; Косвенно-регистровая: прибавляем элемент ОЗУ[R2]
STA R6          ; Сохраняем сумму в R6

LDA R2          ; Сдвигаем указатель на следующий элемент
ADD 1
STA R2

LDA CNT         ; Уменьшаем счетчик цикла на 1
SUB 1
STA CNT
JNZ LOOP_SUM    ; Если счетчик != 0 (ZF == 0), продолжаем цикл

LDA R6
STA [0x0420]    ; Сохраняем итоговую сумму в ОЗУ[0x0420]
HLT             ; Остановка процессора
"""

TASK2_ASM = """; ЗАДАНИЕ 2: Свертка двух массивов (10 знаковых чисел, длинная арифметика)
; Массив A: 0x0400 (длина N=10), 0x0401..0x040A (элементы)
; Массив B: 0x0410 (длина N=10), 0x0411..0x041A (элементы)
; 32-битный результат: 0x0420 (младшие 16 бит) и 0x0421 (старшие 16 бит)

LDA [0x0400]    ; Загружаем размер массива N = 10
STA CNT         ; Счетчик цикла в R5 (CNT)
LDA 0x0401
STA R2          ; R2 = указатель на массив A
LDA 0x0411
STA R3          ; R3 = указатель на массив B
LDA 0
STA R6          ; R6 = младшее слово суммы (Sum_Low = 0)
STA R7          ; R7 = старшее слово суммы (Sum_High = 0)

LOOP_CONV:
LDA [R2]        ; ACC = A[i] (косвенно-регистровая)
IMUL [R3]       ; Длинное знаковое умножение: R1:ACC = A[i] * B[i] (32 бита)

ADD R6          ; Складываем младшие 16 бит (взводится флаг переноса CF)
STA R6          ; Сохраняем младшие 16 бит суммы
LDA EXT         ; Загружаем старшие 16 бит произведения из R1 (EXT)
ADC R7          ; Складываем старшие 16 бит с учетом переноса CF!
STA R7          ; Сохраняем старшие 16 бит суммы

LDA R2          ; Инкремент указателя массива A
ADD 1
STA R2
LDA R3          ; Инкремент указателя массива B
ADD 1
STA R3

LDA CNT         ; Декремент счетчика цикла
SUB 1
STA CNT
JNZ LOOP_CONV   ; Переход в начало цикла, пока CNT != 0

LDA R6
STA [0x0420]    ; Запись младшего слова 32-битной свертки
LDA R7
STA [0x0421]    ; Запись старшего слова 32-битной свертки
HLT
"""


# ==========================================
# 4. ГРАФИЧЕСКАЯ ОБОЛОЧКА (TKINTER GUI)
# ==========================================

