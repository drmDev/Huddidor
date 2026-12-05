"""Player max HP for Huddidor, recomputed from the game's Player.MaxHP() formula (no readable field).

Derived from linygany1/korridor-helper (FORMULAS.md) and korribrr (player.py settings pointer lookup).
Read-only: only reads game memory through memory.Game.
"""
import math
import re
import time

try:
    import capstone
except ImportError:
    capstone = None

BONUS_MAX_HP_PER_LEVEL = 15
BONUS_HEALTH_MULTIPLIER = 39
BONUS_HP_PER_MARK = 60
MIN_VALID, MAX_VALID = 1.0, 1e6
RETRY_SECONDS = 2.0

RIP = re.compile(r'\[rip ([+-]) (0x[0-9a-f]+)\]')
STATIC_LOAD = re.compile(r'rcx, qword ptr \[rax \+ (0x[0-9a-f]+)\]')
KLASS_STATICS = 0xb8


def compute_max_hp(base_hp, base_hp_per_mark, stage, marks, teeth, max_hp_per_level, hp_per_mark, health_multiplier):
    flat = base_hp + max_hp_per_level * (stage + 1) + max(1.0, base_hp_per_mark + hp_per_mark) * marks + 10 * teeth
    return flat * max(1e-5, 1 + health_multiplier / 100.0)


def _rip_target(instruction):
    match = RIP.search(instruction.op_str)
    if not match:
        return None
    return instruction.address + instruction.size + int(match.group(2), 16) * (1 if match.group(1) == '+' else -1)


def settings_pointer(game, code_index, disassembler):
    """PlayerSettings instance pointer from Player.Speed's prologue, or None.

    Prologue: mov rax,[rip+SLOT] (class) -> mov rax,[rax+0xb8] (statics) -> mov rcx,[rax+OFF] (settings).
    """
    method_va = code_index['Player']['Speed'][0] + game.delta
    data = game.read_bytes(method_va, 0x120)
    instructions = list(disassembler.disasm(data, method_va)) if data else []
    class_slot = next((_rip_target(i) for i in instructions
                       if i.mnemonic == 'mov' and i.op_str.startswith('rax, qword ptr [rip')), None)
    static_offset = next((int(m.group(1), 16) for i in instructions for m in [STATIC_LOAD.match(i.op_str)]
                          if i.mnemonic == 'mov' and m), None)
    if not class_slot or static_offset is None:
        return None
    klass = game.read_u64(class_slot)
    statics = game.read_u64(klass + KLASS_STATICS) if klass else 0
    return game.read_u64(statics + static_offset) or None if statics else None


def _default_finder(game, code_index):
    if capstone is None:
        raise RuntimeError('capstone is not installed (pip install -r requirements.txt)')
    return settings_pointer(game, code_index, capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64))


class MaxHPReader:
    def __init__(self, game, code_index=None, pointer_finder=None, clock=None):
        self.game = game
        self.code_index = code_index
        self.pointer_finder = pointer_finder or _default_finder
        self.clock = clock or time.monotonic
        self.settings = None
        self.next_try = None
        self.error = None

    def _resolve(self):
        if self.settings:
            return self.settings
        now = self.clock()
        if self.next_try is not None and now < self.next_try:
            return None
        self.next_try = now + RETRY_SECONDS
        try:
            if self.code_index is None:
                from . import il2cpp
                self.code_index = il2cpp.build_index(extra=())[2]
            self.settings = self.pointer_finder(self.game, self.code_index)
        except Exception as error:
            self.error = str(error)
            return None
        if not self.settings:
            self.error = self.error or 'PlayerSettings not found yet'
        return self.settings

    def _bonuses(self, indices):
        game = self.game
        address = game.static('Player', 'bonusTypeAmounts')
        if not address:
            return None
        list_ptr = game.read_u64(address)
        items = game.read_u64(list_ptr + 0x10) if list_ptr else 0
        if not items:
            return None
        size = game.read_i32(list_ptr + 0x18)
        if any(not 0 <= index < size for index in indices):
            return None
        return [game.read_f32(items + 0x20 + 4 * index) for index in indices]

    def read(self, state):
        """Max HP for the live state dict (stage, marks, teeth), or None (see .error)."""
        try:
            self.error = None
            stage, marks, teeth = (state.get(key) for key in ('stage', 'marks', 'teeth'))
            if stage is None or marks is None or teeth is None:
                self.error = 'run state not available'
                return None
            settings = self._resolve()
            if not settings:
                return None
            game = self.game
            base_off, mark_off = game.off('PlayerSettings', 'baseHP'), game.off('PlayerSettings', 'baseHPPerMark')
            if base_off is None or mark_off is None:
                self.error = 'PlayerSettings fields not found'
                return None
            bonuses = self._bonuses((BONUS_MAX_HP_PER_LEVEL, BONUS_HEALTH_MULTIPLIER, BONUS_HP_PER_MARK))
            if bonuses is None:
                self.error = 'Player.bonusTypeAmounts not readable'
                return None
            per_level, multiplier, per_mark = bonuses
            value = compute_max_hp(game.read_f32(settings + base_off), game.read_f32(settings + mark_off),
                                   stage, marks, teeth, per_level, per_mark, multiplier)
            if not math.isfinite(value) or not MIN_VALID <= value <= MAX_VALID:
                self.error = 'sanity check failed: max hp = %r' % value
                return None
            return value
        except Exception as error:
            self.error = str(error)
            return None
