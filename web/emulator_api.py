"""Stateless bounded execution of the same core used by the Tkinter GUI."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from emulator_core import CPU, Assembler, Instruction, Stage, TASK1_ASM, TASK2_ASM

MAX_STAGES = 15000
PRESETS = {
    '1': {'title': 'Сумма массива', 'source': TASK1_ASM, 'a': [15, -20, 100, -50, 30, -10, 5, 25, -40, 12], 'b': [], 'expected': 67},
    '2': {'title': 'Скалярное произведение', 'source': TASK2_ASM, 'a': [2000, -1500, 3000, -4000, 1200, 500, -800, 2500, -1000, 900], 'b': [100, 200, -150, -300, 400, -500, 600, 120, -250, 300], 'expected': 1220000},
}


def execute(payload):
    preset = payload.get('preset', '1')
    if not isinstance(preset, str) or preset not in PRESETS:
        raise ValueError('Неизвестный пример.')
    source = payload.get('source', PRESETS[preset]['source'])
    if not isinstance(source, str) or not source.strip() or len(source) > 24000:
        raise ValueError('Программа должна содержать от 1 до 24000 символов.')
    stages = payload.get('stages', 0)
    if type(stages) is not int or not 0 <= stages <= MAX_STAGES:
        raise ValueError('Некорректный номер микрошагa.')
    action = payload.get('action', 'load')
    if action not in ('load', 'stage', 'instruction', 'run'):
        raise ValueError('Неизвестное действие.')
    compiled, mapping = Assembler.assemble(source)
    if len(compiled) > 1024:
        raise ValueError('Программа не должна превышать 1024 команды.')
    cpu = CPU()
    cpu.mem.load_array(0x400, PRESETS[preset]['a'])
    if PRESETS[preset]['b']:
        cpu.mem.load_array(0x410, PRESETS[preset]['b'])
    for addr, instruction in compiled:
        cpu.mem.write(addr, instruction.to_word())
    count = 0
    def step():
        nonlocal count
        if not 0 <= cpu.pc < cpu.mem.size:
            raise ValueError('Счётчик команд вышел за пределы памяти.')
        cpu.step_stage()
        count += 1
    if action != 'load':
        for _ in range(stages):
            if cpu.halted:
                break
            step()
        if action == 'stage' and not cpu.halted and count < MAX_STAGES:
            step()
        elif action in ('instruction', 'run'):
            while not cpu.halted and count < MAX_STAGES:
                step()
                if action == 'instruction' and cpu.stage == Stage.FETCH:
                    break
    limited = not cpu.halted and count >= MAX_STAGES
    def memory_row(addr):
        raw = cpu.mem.read(addr)
        return {'address': addr, 'raw': raw, 'signed': Instruction.signed16(raw)}
    return {
        'pc': cpu.pc, 'stage': cpu.stage.name, 'stages': count, 'cycles': cpu.cycles,
        'halted': cpu.halted, 'limited': limited, 'action': cpu.last_action,
        'line': mapping.get(cpu.pc), 'ir': {'word': cpu.ir_raw, 'asm': cpu.ir.to_asm(), 'opcode': int(cpu.ir.opcode), 'mode': int(cpu.ir.mode), 'operand': cpu.ir.operand},
        'registers': [{'raw': cpu.regs.read(i), 'signed': cpu.regs.read_signed(i)} for i in range(8)],
        'flags': {name: getattr(cpu.flags, name) for name in ('zf', 'sf', 'cf', 'of')},
        'code': [dict(memory_row(addr), asm=Instruction.from_word(cpu.mem.read(addr)).to_asm()) for addr, _ in compiled],
        'data': [memory_row(addr) for addr in range(0x400, 0x422)],
        'result16': Instruction.signed16(cpu.mem.read(0x420)), 'result32': cpu.mem.read_int32(0x420),
    }
