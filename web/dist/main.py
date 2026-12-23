from dataclasses import dataclass
from enum import IntEnum
import re
from typing import Dict, List, Tuple


# --- 1. СПЕЦИФИКАЦИЯ ISA ---

class Opcode(IntEnum):
    HLT  = 0x00  # Остановка
    LDA  = 0x01  # Загрузка в аккумулятор: ACC = op
    STA  = 0x02  # Выгрузка из аккумулятора: dest = ACC
    ADD  = 0x03  # Сложение: ACC = ACC + op
    ADC  = 0x04  # Длинное сложение с переносом: ACC = ACC + op + CF
    SUB  = 0x05  # Вычитание: ACC = ACC - op
    IMUL = 0x06  # Знаковое умножение 16x16 -> 32 бита (R1:ACC = ACC * op)
    SAR  = 0x07  # Арифметический сдвиг вправо: ACC = ACC >> op
    CMP  = 0x08  # Сравнение (только флаги): ACC - op
    JMP  = 0x09  # Безусловный переход: PC = op
    JZ   = 0x0A  # Переход, если ZF == 1
    JNZ  = 0x0B  # Переход, если ZF == 0


class AddrMode(IntEnum):
    REG      = 0b00  # Регистровая: Rn
    IMM      = 0b01  # Непосредственная: константа
    DIR      = 0b10  # Прямая: [addr]
    IND_REG  = 0b11  # Косвенно-регистровая: [Rn]


@dataclass(frozen=True)
class Instruction:
    """Объектная модель 24-битной команды: [23..18 OPCODE | 17..16 MODE | 15..0 OPERAND]"""
    opcode: Opcode
    mode: AddrMode = AddrMode.IMM
    operand: int = 0

    def to_word(self) -> int:
        return ((int(self.opcode) & 0x3F) << 18) | ((int(self.mode) & 0x03) << 16) | (self.operand & 0xFFFF)

    @classmethod
    def from_word(cls, word: int) -> "Instruction":
        opcode = Opcode((word >> 18) & 0x3F)
        mode = AddrMode((word >> 16) & 0x03)
        operand = word & 0xFFFF
        return cls(opcode, mode, operand)

    @staticmethod
    def signed16(val: int) -> int:
        val &= 0xFFFF
        return val - 0x10000 if (val & 0x8000) else val

    def to_asm(self) -> str:
        if self.opcode == Opcode.HLT:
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

    def fields_info(self) -> str:
        """Строка с разбивкой полей для отображения в регистре команд (IR)"""
        return (f"HEX: 0x{self.to_word():06X} | "
                f"OP: {self.opcode.name}(0x{self.opcode:02X}) | "
                f"MODE: {self.mode.name}({self.mode:02b}b) | "
                f"ARG: 0x{self.operand:04X}")


# --- 2. АППАРАТНЫЕ КОМПОНЕНТЫ ---

class FlagsRegister:
    """Регистр флагов процессора"""
    def __init__(self):
        self.zf: int = 0  # Zero Flag
        self.sf: int = 0  # Sign Flag
        self.cf: int = 0  # Carry Flag
        self.of: int = 0  # Overflow Flag

    def reset(self):
        self.zf = self.sf = self.cf = self.of = 0

    def update_zf_sf(self, val16: int):
        val16 &= 0xFFFF
        self.zf = int(val16 == 0)
        self.sf = int(bool(val16 & 0x8000))

    def __repr__(self) -> str:
        return f"ZF={self.zf} SF={self.sf} CF={self.cf} OF={self.of}"


class RegisterFile:
    """Блок регистров общего назначения (РОН)"""
    ALIASES = {"ACC": 0, "EXT": 1, "CNT": 5}

    def __init__(self, count: int = 8):
        self._regs: List[int] = [0] * count

    def read(self, idx: int) -> int:
        return self._regs[idx] & 0xFFFF

    def read_signed(self, idx: int) -> int:
        return Instruction.signed16(self._regs[idx])

    def write(self, idx: int, val: int):
        self._regs[idx] = val & 0xFFFF

    @property
    def acc(self) -> int:
        return self.read(0)

    @acc.setter
    def acc(self, val: int):
        self.write(0, val)

    @property
    def ext(self) -> int:
        """Старшее 16-битное слово для 32-битного умножения (R1)"""
        return self.read(1)

    @ext.setter
    def ext(self, val: int):
        self.write(1, val)

    def reset(self):
        for i in range(len(self._regs)):
            self._regs[i] = 0

    def dump(self) -> Dict[str, str]:
        names = ["R0(ACC)", "R1(EXT)", "R2(PTR1)", "R3(PTR2)",
                 "R4(TMP)", "R5(CNT)", "R6(RESL)", "R7(RESH)"]
        return {
            names[i]: f"0x{self.read(i):04X} ({self.read_signed(i)})"
            for i in range(len(self._regs))
        }


class Memory:
    """Оперативная память (Фон-Неймана: единое пространство команд и данных)"""
    def __init__(self, size: int = 2048):
        self.size = size
        self._cells: List[int] = [0] * size

    def read(self, addr: int) -> int:
        if not (0 <= addr < self.size):
            raise IndexError(f"Выход за пределы ОЗУ: 0x{addr:04X}")
        return self._cells[addr]

    def write(self, addr: int, val: int):
        if not (0 <= addr < self.size):
            raise IndexError(f"Выход за пределы ОЗУ: 0x{addr:04X}")
        self._cells[addr] = val

    def load_array(self, base_addr: int, elements: List[int]):
        """Загрузка массива по правилу пособия: 0-й элемент — размер массива N"""
        self.write(base_addr, len(elements) & 0xFFFF)
        for i, el in enumerate(elements, start=1):
            self.write(base_addr + i, el & 0xFFFF)

    def read_int32(self, low_addr: int) -> int:
        """Чтение 32-битного знакового числа из двух соседних ячеек (для свертки)"""
        low = self.read(low_addr) & 0xFFFF
        high = self.read(low_addr + 1) & 0xFFFF
        val32 = (high << 16) | low
        return val32 - 0x100000000 if (val32 & 0x80000000) else val32

    def clear(self):
        self._cells = [0] * self.size


class ALU:
    """Арифметико-логическое устройство"""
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
        res_full = a16 - b16
        res16 = res_full & 0xFFFF

        self.flags.update_zf_sf(res16)
        self.flags.cf = int(a16 < b16)
        sa, sb, sr = a16 & 0x8000, b16 & 0x8000, res16 & 0x8000
        self.flags.of = int((sa != sb) and (sa != sr))
        return res16

    def imul(self, a: int, b: int) -> Tuple[int, int]:
        """Знаковое умножение: возвращает (low16, high16)"""
        sa = Instruction.signed16(a)
        sb = Instruction.signed16(b)
        res32 = sa * sb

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


# --- 3. КРОСС-АССЕМБЛЕР ---

class Assembler:
    """Двухпроходный транслятор ассемблера в машинные коды"""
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
    def assemble(cls, source: str, start_addr: int = 0) -> List[Tuple[int, Instruction]]:
        labels: Dict[str, int] = {}
        raw_instructions: List[Tuple[int, str]] = []
        curr_addr = start_addr

        # Проход 1: удаление комментариев и сбор таблицы меток
        for line in source.splitlines():
            clean = line.split(";")[0].split("//")[0].strip()
            if not clean:
                continue
            if clean.endswith(":"):
                label_name = clean[:-1].strip().upper()
                labels[label_name] = curr_addr
            else:
                raw_instructions.append((curr_addr, clean))
                curr_addr += 1

        # Проход 2: кодогенерация
        compiled: List[Tuple[int, Instruction]] = []
        for addr, text in raw_instructions:
            parts = text.split(None, 1)
            mnem = parts[0].upper()
            if mnem not in Opcode.__members__:
                raise SyntaxError(f"Неизвестная команда '{mnem}' в строке: {text}")
            opcode = Opcode[mnem]

            if opcode == Opcode.HLT or len(parts) == 1:
                compiled.append((addr, Instruction(opcode, AddrMode.IMM, 0)))
                continue

            op_str = parts[1].strip()
            mode, val = cls._parse_operand(op_str, labels)
            compiled.append((addr, Instruction(opcode, mode, val & 0xFFFF)))

        return compiled

    @classmethod
    def _parse_operand(cls, op_str: str, labels: Dict[str, int]) -> Tuple[AddrMode, int]:
        # Косвенно-регистровая или прямая: [...]
        if op_str.startswith("[") and op_str.endswith("]"):
            inner = op_str[1:-1].strip()
            try:
                reg_idx = cls._parse_reg(inner)
                return AddrMode.IND_REG, reg_idx
            except ValueError:
                val = labels[inner.upper()] if inner.upper() in labels else int(inner, 0)
                return AddrMode.DIR, val

        # Прямая регистровая: R0..R7 или алиасы ACC, EXT, CNT
        try:
            reg_idx = cls._parse_reg(op_str)
            return AddrMode.REG, reg_idx
        except ValueError:
            pass

        # Непосредственная: число или метка перехода
        val = labels[op_str.upper()] if op_str.upper() in labels else int(op_str, 0)
        return AddrMode.IMM, val


# --- 4. ЦЕНТРАЛЬНЫЙ ПРОЦЕССОР (УСТРОЙСТВО УПРАВЛЕНИЯ) ---

class CPU:
    """Одноадресный процессор с архитектурой Фон-Неймана"""
    def __init__(self, mem_size: int = 2048):
        self.mem = Memory(mem_size)
        self.regs = RegisterFile(8)
        self.flags = FlagsRegister()
        self.alu = ALU(self.flags)

        # Специальные регистры
        self.pc: int = 0
        self.ir: Instruction = Instruction(Opcode.HLT)
        self.halted: bool = False
        self.steps_count: int = 0

    def reset(self, start_pc: int = 0):
        self.regs.reset()
        self.flags.reset()
        self.pc = start_pc
        self.ir = Instruction(Opcode.HLT)
        self.halted = False
        self.steps_count = 0

    def load_program(self, asm_code: str, start_addr: int = 0):
        compiled = Assembler.assemble(asm_code, start_addr)
        for addr, instr in compiled:
            self.mem.write(addr, instr.to_word())
        self.reset(start_addr)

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
        raise ValueError("Неизвестный режим адресации")

    def _write_destination(self, instr: Instruction, val: int):
        if instr.mode == AddrMode.REG:
            self.regs.write(instr.operand, val)
        elif instr.mode == AddrMode.DIR:
            self.mem.write(instr.operand, val & 0xFFFF)
        elif instr.mode == AddrMode.IND_REG:
            addr = self.regs.read(instr.operand)
            self.mem.write(addr, val & 0xFFFF)
        else:
            raise ValueError("Запись в непосредственный операнд невозможна")

    def step(self) -> bool:
        """Выполняет 1 такт (команду) процессора. Возвращает False, если остановлен."""
        if self.halted:
            return False

        # 1. Выборка команды (Fetch) и Декодирование (Decode)
        raw_word = self.mem.read(self.pc)
        self.ir = Instruction.from_word(raw_word)
        next_pc = self.pc + 1

        # 2. Исполнение (Execute)
        op = self.ir.opcode
        if op == Opcode.HLT:
            self.halted = True
            return False
        elif op == Opcode.LDA:
            self.regs.acc = self._resolve_operand(self.ir)
            self.flags.update_zf_sf(self.regs.acc)
        elif op == Opcode.STA:
            self._write_destination(self.ir, self.regs.acc)
        elif op == Opcode.ADD:
            val = self._resolve_operand(self.ir)
            self.regs.acc = self.alu.add(self.regs.acc, val, carry_in=0)
        elif op == Opcode.ADC:
            val = self._resolve_operand(self.ir)
            self.regs.acc = self.alu.add(self.regs.acc, val, carry_in=self.flags.cf)
        elif op == Opcode.SUB:
            val = self._resolve_operand(self.ir)
            self.regs.acc = self.alu.sub(self.regs.acc, val)
        elif op == Opcode.CMP:
            val = self._resolve_operand(self.ir)
            self.alu.sub(self.regs.acc, val)  # Результат не сохраняем
        elif op == Opcode.IMUL:
            val = self._resolve_operand(self.ir)
            low16, high16 = self.alu.imul(self.regs.acc, val)
            self.regs.acc = low16
            self.regs.ext = high16
        elif op == Opcode.SAR:
            val = self._resolve_operand(self.ir)
            self.regs.acc = self.alu.sar(self.regs.acc, val)
        elif op == Opcode.JMP:
            next_pc = self._resolve_operand(self.ir)
        elif op == Opcode.JZ:
            if self.flags.zf == 1:
                next_pc = self._resolve_operand(self.ir)
        elif op == Opcode.JNZ:
            if self.flags.zf == 0:
                next_pc = self._resolve_operand(self.ir)

        self.pc = next_pc
        self.steps_count += 1
        return True

    def run(self, max_steps: int = 10000):
        """Запуск до HLT с защитой от зависания (п. 4.3 пособия)"""
        while not self.halted and self.steps_count < max_steps:
            self.step()


if __name__ == "__main__":
    cpu = CPU()

    # --- ТЕСТ 1: СУММА ЭЛЕМЕНТОВ МАССИВА (10 знаковых чисел) ---
    arr1 = [15, -20, 100, -50, 30, -10, 5, 25, -40, 12]  # Сумма = 67
    cpu.mem.load_array(0x400, arr1)

    prog_sum = """
        LDA [0x0400]    ; Загружаем размер массива N = 10
        STA CNT         ; CNT (R5) = счетчик цикла
        LDA 0x0401      ; Адрес первого элемента
        STA R2          ; R2 = указатель на элемент
        LDA 0
        STA R6          ; R6 = накопленная сумма

    LOOP_SUM:
        LDA R6
        ADD [R2]        ; Косвенно-регистровая адресация
        STA R6

        LDA R2
        ADD 1
        STA R2

        LDA CNT
        SUB 1
        STA CNT
        JNZ LOOP_SUM

        LDA R6
        STA [0x0420]    ; Запись суммы в ОЗУ по адресу 0x0420
        HLT
    """
    cpu.load_program(prog_sum)
    cpu.run()
    res_sum = Instruction.signed16(cpu.mem.read(0x420))
    print(f"[Задание 1] Сумма в ОЗУ[0x420]: {res_sum} (Ожидалось: {sum(arr1)})")
    print(f"Последняя команда в IR: {cpu.ir.to_asm()} | {cpu.ir.fields_info()}\n")

    # --- ТЕСТ 2: СВЕРТКА ДВУХ МАССИВОВ (с длинной 32-битной арифметикой) ---
    cpu.mem.clear()
    arr_a = [2000, -1500, 3000, -4000, 1200, 500, -800, 2500, -1000, 900]
    arr_b = [100,  200,  -150,  -300,  400, -500,  600,  120,  -250, 300]
    cpu.mem.load_array(0x400, arr_a)
    cpu.mem.load_array(0x410, arr_b)

    prog_conv = """
        LDA [0x0400]    ; N = 10
        STA CNT         ; Счетчик цикла в R5
        LDA 0x0401
        STA R2          ; Указатель на массив A
        LDA 0x0411
        STA R3          ; Указатель на массив B
        LDA 0
        STA R6          ; Младшее слово 32-битной суммы (Sum_Low)
        STA R7          ; Старшее слово 32-битной суммы (Sum_High)

    LOOP_CONV:
        LDA [R2]        ; ACC = A[i]
        IMUL [R3]       ; EXT:ACC (R1:R0) = A[i] * B[i] (32 бита со знаком)

        ADD R6          ; Складываем младшие 16 бит (взводится CF при переполнении)
        STA R6
        LDA EXT         ; Берем старшие 16 бит произведения из R1
        ADC R7          ; Складываем старшие 16 бит + CF
        STA R7

        LDA R2
        ADD 1
        STA R2
        LDA R3
        ADD 1
        STA R3

        LDA CNT
        SUB 1
        STA CNT
        JNZ LOOP_CONV

        LDA R6
        STA [0x0420]    ; Младшие 16 бит результата
        LDA R7
        STA [0x0421]    ; Старшие 16 бит результата
        HLT
    """
    cpu.load_program(prog_conv)
    cpu.run()
    res_conv = cpu.mem.read_int32(0x420)
    expected_conv = sum(a * b for a, b in zip(arr_a, arr_b))
    print(f"[Задание 2] Свертка в ОЗУ[0x420..0x421]: {res_conv} (Ожидалось: {expected_conv})")
    print("Состояние РОН:", cpu.regs.dump())
    print("Флаги:", cpu.flags)