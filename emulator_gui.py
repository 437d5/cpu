import tkinter as tk
from tkinter import ttk, messagebox
from typing import Dict
from emulator_core import (CPU, Assembler, Stage, Instruction, RegisterFile, TASK1_ASM, TASK2_ASM)


class EmulatorGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Эмулятор одноадресного процессора (Архитектура Фон-Неймана, Вариант 1)")
        self.geometry("1380x820")
        self.minsize(1150, 700)

        self.cpu = CPU()
        self.addr_to_line: Dict[int, int] = {}
        self.auto_running = False

        self._setup_styles()
        self._build_ui()
        self.load_preset_task1()

    def _setup_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Treeview", font=("Monospace", 10), rowheight=22)
        style.configure("Treeview.Heading", font=("Sans", 10, "bold"))
        style.configure("Stage.TLabel", font=("Monospace", 11, "bold"), padding=6)
        style.configure("Action.TButton", font=("Sans", 10, "bold"), padding=5)

    def _build_ui(self):
        # --- ВЕРХНЯЯ ПАНЕЛЬ УПРАВЛЕНИЯ ---
        top_bar = ttk.Frame(self, padding=8)
        top_bar.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(top_bar, text="Пресеты заданий:", font=("Sans", 10, "bold")).pack(side=tk.LEFT, padx=(0, 5))
        ttk.Button(top_bar, text="Задание 1: Сумма массива", command=self.load_preset_task1).pack(side=tk.LEFT, padx=3)
        ttk.Button(top_bar, text="Задание 2: Свертка (32-бит)", command=self.load_preset_task2).pack(side=tk.LEFT, padx=3)

        ttk.Separator(top_bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=10)

        ttk.Button(top_bar, text="Ассемблировать и Сбросить", style="Action.TButton",
                   command=self.compile_and_load).pack(side=tk.LEFT, padx=4)
        ttk.Button(top_bar, text="1 Стадия (Микрошаг)", style="Action.TButton",
                   command=self.on_step_stage).pack(side=tk.LEFT, padx=4)
        ttk.Button(top_bar, text="1 Шаг (Команда)", style="Action.TButton",
                   command=self.on_step_instruction).pack(side=tk.LEFT, padx=4)
        self.btn_run = ttk.Button(top_bar, text="Запуск (Вся программа)", style="Action.TButton",
                                  command=self.on_run_all)
        self.btn_run.pack(side=tk.LEFT, padx=4)

        self.var_animate = tk.BooleanVar(value=True)
        ttk.Checkbutton(top_bar, text="Пошаговая анимация запуска", variable=self.var_animate).pack(side=tk.LEFT, padx=8)

        # --- СТАТУСНАЯ СТРОКА ТЕКУЩЕЙ МИКРООПЕРАЦИИ ---
        status_frame = ttk.Frame(self, padding=(8, 0, 8, 6))
        status_frame.pack(side=tk.TOP, fill=tk.X)
        self.lbl_status = ttk.Label(
            status_frame, text="Готов", font=("Monospace", 10, "bold"),
            background="#e8f4f8", foreground="#0b4f6c", anchor=tk.W, padding=6, relief=tk.GROOVE
        )
        self.lbl_status.pack(fill=tk.X)

        # --- ОСНОВНАЯ РАБОЧАЯ ОБЛАСТЬ (3 КОЛОНКИ) ---
        main_pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        # КОЛОНКА 1: Редактор ассемблера с подсветкой активной строки
        col_asm = ttk.LabelFrame(main_pane, text=" Исходный код программы (Ассемблер) ", padding=6)
        main_pane.add(col_asm, weight=3)

        self.txt_asm = tk.Text(col_asm, font=("Monospace", 10), wrap=tk.NONE, undo=True)
        scroll_asm_y = ttk.Scrollbar(col_asm, orient=tk.VERTICAL, command=self.txt_asm.yview)
        self.txt_asm.configure(yscrollcommand=scroll_asm_y.set)
        self.txt_asm.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_asm_y.pack(side=tk.RIGHT, fill=tk.Y)
        self.txt_asm.tag_configure("active_line", background="#fff3a1", foreground="#000000")

        # КОЛОНКА 2: Центральный процессор (Стадия, Спец. регистры, Поля IR, Флаги, РОН)
        col_cpu = ttk.Frame(main_pane, padding=4)
        main_pane.add(col_cpu, weight=3)

        # 2.1. Индикатор стадии такта (FETCH -> DECODE -> EXECUTE)
        frm_stage = ttk.LabelFrame(col_cpu, text=" Текущая стадия выполнения команды ", padding=8)
        frm_stage.pack(fill=tk.X, pady=(0, 6))

        self.lbl_stages = {}
        for st in (Stage.FETCH, Stage.DECODE, Stage.EXECUTE):
            lbl = tk.Label(frm_stage, text=st.name, font=("Monospace", 11, "bold"),
                           width=10, pady=4, relief=tk.RAISED, bg="#dcdcdc")
            lbl.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=3)
            self.lbl_stages[st] = lbl

        # 2.2. Счетчик команд (PC) и Регистр команд (IR) с разбивкой полей
        frm_ir = ttk.LabelFrame(col_cpu, text=" Специальные регистры и Дешифратор команды (IR) ", padding=8)
        frm_ir.pack(fill=tk.X, pady=(0, 6))

        self.var_pc = tk.StringVar()
        self.var_cycles = tk.StringVar()
        self.var_ir_hex = tk.StringVar()
        self.var_ir_asm = tk.StringVar()
        self.var_ir_op = tk.StringVar()
        self.var_ir_mode = tk.StringVar()
        self.var_ir_arg = tk.StringVar()

        grid_ir = ttk.Frame(frm_ir)
        grid_ir.pack(fill=tk.X)

        self._add_kv_row(grid_ir, 0, "Счетчик команд (PC):", self.var_pc)
        self._add_kv_row(grid_ir, 1, "Выполнено команд:", self.var_cycles)
        ttk.Separator(grid_ir, orient=tk.HORIZONTAL).grid(row=2, column=0, columnspan=2, sticky="ew", pady=4)
        self._add_kv_row(grid_ir, 3, "IR (Машинный код):", self.var_ir_hex)
        self._add_kv_row(grid_ir, 4, "IR (Мнемоника АСМ):", self.var_ir_asm, bold=True)
        self._add_kv_row(grid_ir, 5, "Поле OPCODE [23..18]:", self.var_ir_op)
        self._add_kv_row(grid_ir, 6, "Поле MODE   [17..16]:", self.var_ir_mode)
        self._add_kv_row(grid_ir, 7, "Поле OPERAND [15..0]:", self.var_ir_arg)

        # 2.3. Регистр флагов (FLAGS)
        frm_flags = ttk.LabelFrame(col_cpu, text=" Регистр флагов (FLAGS) ", padding=8)
        frm_flags.pack(fill=tk.X, pady=(0, 6))

        self.lbl_flags = {}
        flag_Compiling = [
            ("ZF", "Zero (Ноль)"),
            ("SF", "Sign (Знак)"),
            ("CF", "Carry (Перенос)"),
            ("OF", "Overflow (Переполн.)")
        ]
        for key, desc in flag_Compiling:
            f_box = ttk.Frame(frm_flags)
            f_box.pack(side=tk.LEFT, expand=True)
            lbl = tk.Label(f_box, text=f"{key} = 0", font=("Monospace", 11, "bold"),
                           width=8, pady=3, relief=tk.GROOVE, bg="#eeeeee")
            lbl.pack()
            ttk.Label(f_box, text=desc, font=("Sans", 8)).pack()
            self.lbl_flags[key] = lbl

        # 2.4. Регистры общего назначения (РОН)
        frm_regs = ttk.LabelFrame(col_cpu, text=" Регистры общего назначения (РОН) ", padding=6)
        frm_regs.pack(fill=tk.BOTH, expand=True)

        self.tree_regs = ttk.Treeview(frm_regs, columns=("reg", "hex", "dec"), show="headings", height=8)
        self.tree_regs.heading("reg", text="Регистр / Назначение")
        self.tree_regs.heading("hex", text="HEX")
        self.tree_regs.heading("dec", text="Знаковое (DEC)")
        self.tree_regs.column("reg", width=190, anchor=tk.W)
        self.tree_regs.column("hex", width=80, anchor=tk.CENTER)
        self.tree_regs.column("dec", width=100, anchor=tk.E)
        self.tree_regs.pack(fill=tk.BOTH, expand=True)

        # Итог 32-битного результата
        self.var_res32 = tk.StringVar(value="Итог ОЗУ[0x0420..0x0421]: 0")
        ttk.Label(frm_regs, textvariable=self.var_res32, font=("Monospace", 10, "bold"),
                  foreground="#1b5e20", padding=(2, 6, 2, 0)).pack(anchor=tk.W)

        # КОЛОНКА 3: Оперативная память (Фон-Неймана: Команды и Данные)
        col_mem = ttk.LabelFrame(main_pane, text=" Оперативная память (ОЗУ Фон-Неймана) ", padding=6)
        main_pane.add(col_mem, weight=4)

        # 3.1. Секция команд в ОЗУ (0x0000 .. 0x003F)
        ttk.Label(col_mem, text="Область команд (0x0000..0x002F) — зеленым выделен PC:",
                  font=("Sans", 9, "bold")).pack(anchor=tk.W)

        frm_mem_code = ttk.Frame(col_mem)
        frm_mem_code.pack(fill=tk.BOTH, expand=True, pady=(2, 8))

        self.tree_code = ttk.Treeview(frm_mem_code, columns=("addr", "hex", "asm"), show="headings", height=10)
        self.tree_code.heading("addr", text="Адрес")
        self.tree_code.heading("hex", text="Код (HEX)")
        self.tree_code.heading("asm", text="Дизассемблер")
        self.tree_code.column("addr", width=70, anchor=tk.CENTER)
        self.tree_code.column("hex", width=95, anchor=tk.CENTER)
        self.tree_code.column("asm", width=180, anchor=tk.W)
        scroll_code = ttk.Scrollbar(frm_mem_code, orient=tk.VERTICAL, command=self.tree_code.yview)
        self.tree_code.configure(yscrollcommand=scroll_code.set)
        self.tree_code.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_code.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_code.tag_configure("pc_row", background="#b9f6ca", foreground="#000000")

        # 3.2. Секция данных в ОЗУ (0x0400 .. 0x0425)
        ttk.Label(col_mem, text="Область данных и массивов (0x0400..0x0425):",
                  font=("Sans", 9, "bold")).pack(anchor=tk.W)

        frm_mem_data = ttk.Frame(col_mem)
        frm_mem_data.pack(fill=tk.BOTH, expand=True, pady=(2, 0))

        self.tree_data = ttk.Treeview(frm_mem_data, columns=("addr", "hex", "dec", "note"), show="headings", height=11)
        self.tree_data.heading("addr", text="Адрес")
        self.tree_data.heading("hex", text="HEX")
        self.tree_data.heading("dec", text="Знаковое")
        self.tree_data.heading("note", text="Описание ячейки")
        self.tree_data.column("addr", width=70, anchor=tk.CENTER)
        self.tree_data.column("hex", width=75, anchor=tk.CENTER)
        self.tree_data.column("dec", width=85, anchor=tk.E)
        self.tree_data.column("note", width=160, anchor=tk.W)
        scroll_data = ttk.Scrollbar(frm_mem_data, orient=tk.VERTICAL, command=self.tree_data.yview)
        self.tree_data.configure(yscrollcommand=scroll_data.set)
        self.tree_data.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_data.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_data.tag_configure("res_row", background="#e1f5fe")
        self.tree_data.tag_configure("ptr_row", background="#ffe082")

    def _add_kv_row(self, parent: ttk.Frame, row: int, label_txt: str, var: tk.StringVar, bold: bool = False):
        ttk.Label(parent, text=label_txt, font=("Sans", 9)).grid(row=row, column=0, sticky=tk.W, pady=1)
        font_spec = ("Monospace", 10, "bold") if bold else ("Monospace", 10)
        ttk.Label(parent, textvariable=var, font=font_spec, foreground="#1a237e").grid(
            row=row, column=1, sticky=tk.W, padx=(8, 0), pady=1
        )

    # --- ЗАГРУЗКА ПРЕСЕТОВ ---

    def load_preset_task1(self):
        self.auto_running = False
        self.current_preset = 1
        self.txt_asm.delete("1.0", tk.END)
        self.txt_asm.insert("1.0", TASK1_ASM)
        self.compile_and_load()

    def load_preset_task2(self):
        self.auto_running = False
        self.current_preset = 2
        self.txt_asm.delete("1.0", tk.END)
        self.txt_asm.insert("1.0", TASK2_ASM)
        self.compile_and_load()

    def _init_memory_arrays(self):
        if getattr(self, "current_preset", 1) == 1:
            arr1 = [15, -20, 100, -50, 30, -10, 5, 25, -40, 12]  # Сумма = 67
            self.cpu.mem.load_array(0x0400, arr1)
        else:
            arr_a = [2000, -1500, 3000, -4000, 1200, 500, -800, 2500, -1000, 900]
            arr_b = [100,   200,  -150,  -300,  400, -500,  600,  120,  -250, 300]
            self.cpu.mem.load_array(0x0400, arr_a)
            self.cpu.mem.load_array(0x0410, arr_b)

    def compile_and_load(self):
        self.auto_running = False
        source = self.txt_asm.get("1.0", tk.END)
        try:
            compiled, self.addr_to_line = Assembler.assemble(source, start_addr=0)
        except Exception as e:
            messagebox.showerror("Ошибка ассемблирования", str(e))
            return

        self.cpu.mem.clear()
        self._init_memory_arrays()
        for addr, instr in compiled:
            self.cpu.mem.write(addr, instr.to_word())

        self.cpu.reset(start_pc=0)
        self.refresh_ui()

    # --- ОБРАБОТЧИКИ КНОПОК ШАГОВ ---

    def on_step_stage(self):
        self.auto_running = False
        self.cpu.step_stage()
        self.refresh_ui()

    def on_step_instruction(self):
        self.auto_running = False
        self.cpu.step_instruction()
        self.refresh_ui()

    def on_run_all(self):
        if self.cpu.halted:
            return
        if not self.var_animate.get():
            steps = 0
            while not self.cpu.halted and steps < 5000:
                self.cpu.step_instruction()
                steps += 1
            self.refresh_ui()
        else:
            self.auto_running = True
            self._animate_step()

    def _animate_step(self):
        if not self.auto_running or self.cpu.halted:
            self.auto_running = False
            return
        self.cpu.step_instruction()
        self.refresh_ui()
        if not self.cpu.halted:
            self.after(60, self._animate_step)

    # --- ОБНОВЛЕНИЕ ВСЕХ ВИДЖЕТОВ НА ЭКРАНЕ ---

    def refresh_ui(self):
        # 1. Статус-бар
        self.lbl_status.config(text=self.cpu.last_action)

        # 2. Подсветка текущей стадии (FETCH / DECODE / EXECUTE)
        for st, lbl in self.lbl_stages.items():
            if self.cpu.halted:
                lbl.config(bg="#ffcdd2", fg="#b71c1c")
            elif st == self.cpu.stage:
                lbl.config(bg="#ffd54f", fg="#000000")
            else:
                lbl.config(bg="#e0e0e0", fg="#757575")

        # 3. Специальные регистры и поля IR
        self.var_pc.set(f"0x{self.cpu.pc:04X} ({self.cpu.pc})")
        self.var_cycles.set(str(self.cpu.cycles))

        ir = self.cpu.ir
        self.var_ir_hex.set(f"0x{self.cpu.ir_raw:06X}")
        self.var_ir_asm.set(ir.to_asm())
        self.var_ir_op.set(f"0x{int(ir.opcode):02X} ({ir.opcode.name})")
        self.var_ir_mode.set(f"{int(ir.mode):02b}b ({ir.mode.name})")
        self.var_ir_arg.set(f"0x{ir.operand:04X} ({Instruction.signed16(ir.operand)})")

        # 4. Флаги
        flag_vals = {"ZF": self.cpu.flags.zf, "SF": self.cpu.flags.sf,
                     "CF": self.cpu.flags.cf, "OF": self.cpu.flags.of}
        for k, val in flag_vals.items():
            lbl = self.lbl_flags[k]
            lbl.config(text=f"{k} = {val}",
                       bg="#a5d6a7" if val else "#eeeeee",
                       fg="#1b5e20" if val else "#424242")

        # 5. Таблица РОН
        self.tree_regs.delete(*self.tree_regs.get_children())
        for i, name in enumerate(RegisterFile.NAMES):
            u_val = self.cpu.regs.read(i)
            s_val = self.cpu.regs.read_signed(i)
            self.tree_regs.insert("", tk.END, values=(name, f"0x{u_val:04X}", s_val))

        res16 = Instruction.signed16(self.cpu.mem.read(0x0420))
        res32 = self.cpu.mem.read_int32(0x0420)
        self.var_res32.set(f"Результат ОЗУ[0x420] (16 бит): {res16}  |  [0x420..421] (32 бита): {res32}")

        # 6. Подсветка активной строки в редакторе ассемблера
        self.txt_asm.tag_remove("active_line", "1.0", tk.END)
        active_addr = self.cpu.pc if self.cpu.stage == Stage.FETCH else (self.cpu.pc)
        if active_addr in self.addr_to_line:
            line_no = self.addr_to_line[active_addr]
            self.txt_asm.tag_add("active_line", f"{line_no}.0", f"{line_no}.end+1c")
            self.txt_asm.see(f"{line_no}.0")

        # 7. Таблица ОЗУ Команд (0x0000 .. 0x0025)
        self.tree_code.delete(*self.tree_code.get_children())
        max_code_addr = max(max(self.addr_to_line.keys(), default=0) + 3, 24)
        pc_item = None
        for addr in range(max_code_addr):
            word = self.cpu.mem.read(addr)
            inst = Instruction.from_word(word)
            asm_txt = inst.to_asm() if (word != 0 or addr in self.addr_to_line) else "HLT (пусто)"
            tags = ("pc_row",) if addr == self.cpu.pc else ()
            item = self.tree_code.insert("", tk.END, values=(f"0x{addr:04X}", f"0x{word:06X}", asm_txt), tags=tags)
            if addr == self.cpu.pc:
                pc_item = item
        if pc_item:
            self.tree_code.see(pc_item)

        # 8. Таблица ОЗУ Данных (0x0400 .. 0x0422)
        self.tree_data.delete(*self.tree_data.get_children())
        ptr_r2 = self.cpu.regs.read(2)
        ptr_r3 = self.cpu.regs.read(3)

        for addr in range(0x0400, 0x0423):
            raw = self.cpu.mem.read(addr) & 0xFFFF
            s_val = Instruction.signed16(raw)
            note = self._describe_data_cell(addr)
            tags = ()
            if addr in (ptr_r2, ptr_r3):
                tags = ("ptr_row",)
                note += " <-- [Указатель]"
            elif addr in (0x0420, 0x0421):
                tags = ("res_row",)
            self.tree_data.insert("", tk.END, values=(f"0x{addr:04X}", f"0x{raw:04X}", s_val, note), tags=tags)

    @staticmethod
    def _describe_data_cell(addr: int) -> str:
        if addr == 0x0400:
            return "Длина массива A (N)"
        elif 0x0401 <= addr <= 0x040A:
            return f"Массив A[{addr - 0x0401}]"
        elif addr == 0x0410:
            return "Длина массива B (N)"
        elif 0x0411 <= addr <= 0x041A:
            return f"Массив B[{addr - 0x0411}]"
        elif addr == 0x0420:
            return "Результат (Младшие 16 бит)"
        elif addr == 0x0421:
            return "Результат (Старшие 16 бит)"
        return "Свободно"


if __name__ == "__main__":
    app = EmulatorGUI()
    app.mainloop()