"""Tarn: programs in an invented language whose faults only show when distant modules are put together.

A program is built without faults, every function after those it calls. A fault is planted by pointing one ``use``
line at another function, and stays only if the checker then reports exactly this fault more. Further modules, which
the older ones know nothing about, make the same program longer without touching a fault or what a function does.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from .item import Item, ending, rng

# Characters of the whole question by its length in thousands of tokens. Codex takes 1,048,576 at most, which is a
# little less than 400,000 tokens.
SIZES = {64: 178_000, 200: 556_000, 400: 1_040_000}
PROGRAMS = 3
_KINDS = ("closed", "unit", "quiet")
_LEVELS = 5
# Nobody who sees only this share of the program before a function and after it can find a planted fault.
_FAR = 0.2
_TRIES = 200_000

_NOUNS = (
    "arch bark barn bead beam bell bolt boom brim buoy cask clay coal comb cord cove crag dale deck dome dune fern flax floe "
    "foam ford fork gale gate glen gull helm hive hook hull isle kelp kiln knot lamp lane loft loom mast mill mint mole moss "
    "nest oast pail peat pier pike pine plum pond quay raft reed reef rill root rope rust sail salt sand seam shed silo sled "
    "slip soil span spar spur stem tern tide tile vane vine wade wall weir well wharf wick wolf yard yoke").split()
_VERBS = (
    "bind cast chip coil dive drag draw drop fold gild haul heat hoist lash lift link load melt mend pack pull push roll scan "
    "seal send sift skim snap sort spin stow tie tilt trim turn warm weld wind wrap").split()
_TYPES = "Reach Span Depth Range Width Girth Pitch Slope Drift Bulk".split()

RULES = """\
Tarn is a small language. Below are its rules, a program, and questions about the faults of this program.

RULES

"mod a.b" begins the module a.b, which goes on until the next "mod". The order of the modules means nothing.
"use a.b.f as g" lets this module call the function f of the module a.b by the name g. The same name can stand for
different functions in different modules.
"type T = metre" and "type T = foot" give the type T of this module its unit. "type T = a.b.S" gives T the unit that
the type S of the module a.b has.
"fn f(h, d: T) {" begins a function. It gets an open handle h and a length d of the type T. Its statements run in order:
  read h               uses the handle
  close h              uses the handle and closes it
  g(h, d)              uses the handle, and calls g with this handle and this length
  hold K { g(h, d) }   the same call, but takes the lock K before it and releases K after it
  emit d               writes the length out and does not use the handle
A lock has the same name in every module that takes it, and the same name always means the same lock.
A call does everything that the called function does, and that includes everything done by the functions it calls in turn.

FAULTS

closed    A statement uses the handle although an earlier statement of the same function has closed it, itself or
          through its call.
unit      A function makes a call, and the type of its own d and the type of d in the called function have different units.
quiet     A function is marked "quiet" and still emits, itself or through a call. The mark is only a claim. It changes
          nothing about what a function does.
deadlock  Two locks K and L are taken in both orders: somewhere the call inside "hold K" takes L, and somewhere the call
          inside "hold L" takes K, each time in the called function itself or further down.
A fault belongs to the function whose own statements break the rule. Its callers are not at fault for that.

PROGRAM

"""


@dataclass(eq=False)
class Module:
    name: str
    level: int
    lock: str
    # Where it stands in the text, from 0 to 1, however long the program gets.
    place: float
    uses: dict[str, Function] = field(default_factory=dict)
    types: dict[str, str | tuple[Module, str]] = field(default_factory=dict)
    functions: list[Function] = field(default_factory=list)


@dataclass(eq=False)
class Function:
    module: Module
    name: str
    type: str
    quiet: bool
    # What a statement is, and the local name that it calls.
    body: list[tuple[str, str]] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"{self.module.name}.{self.name}"

    def callees(self) -> list[Function]:
        return [self.module.uses[alias] for kind, alias in self.body if alias]


@dataclass(frozen=True)
class Effects:
    closes: bool = False
    emits: bool = False
    takes: frozenset[str] = frozenset()


Fault = tuple[str, str]


class Checker:
    """Reports what is wrong. Modules that it does not see count as harmless."""

    def __init__(self, sees: Callable[[Module], bool] = lambda _: True):
        self._sees = sees
        self._known: dict[Function, Effects] = {}

    def effects(self, function: Function) -> Effects:
        if not self._sees(function.module):
            return Effects()
        if function not in self._known:
            below = [self.effects(callee) for callee in function.callees()]
            kinds = [kind for kind, _ in function.body]
            self._known[function] = Effects(
                "close" in kinds or any(item.closes for item in below), "emit" in kinds or any(item.emits for item in below),
                frozenset({function.module.lock} if "hold" in kinds else ()).union(*(item.takes for item in below)))
        return self._known[function]

    def unit(self, module: Module, name: str) -> str | None:
        while self._sees(module):
            target = module.types[name]
            if isinstance(target, str):
                return target
            module, name = target
        return None

    def faults(self, function: Function) -> set[str]:
        found, closed = set(), False
        own = self.unit(function.module, function.type)
        for kind, alias in function.body:
            if closed and kind != "emit":
                found.add("closed")
            closed |= kind == "close"
            if alias:
                callee = function.module.uses[alias]
                closed |= self.effects(callee).closes
                if self._sees(callee.module) and None not in (own, other := self.unit(callee.module, callee.type)) and own != other:
                    found.add("unit")
        if function.quiet and self.effects(function).emits:
            found.add("quiet")
        return found

    def orders(self, modules: list[Module]) -> set[tuple[str, str]]:
        """Pairs of locks where the second is taken while the first is held."""
        return {(module.lock, lock) for module in modules for function in module.functions for kind, alias in function.body
                if kind == "hold" for lock in self.effects(module.uses[alias]).takes}


def check(modules: list[Module]) -> set[Fault]:
    checker = Checker()
    orders = checker.orders(modules)
    return {(kind, function.title) for module in modules for function in module.functions for kind in checker.faults(function)} | {
        ("deadlock", f"{first} {second}") for first, second in orders if first <= second and (second, first) in orders}


def show(module: Module) -> str:
    lines = [f"mod {module.name}"]
    lines += [f"use {function.title} as {alias}" for alias, function in module.uses.items()]
    lines += [f"type {name} = {target if isinstance(target, str) else f'{target[0].name}.{target[1]}'}"
              for name, target in module.types.items()]
    for function in module.functions:
        lines.append(f"{'quiet ' if function.quiet else ''}fn {function.name}(h, d: {function.type}) {{")
        lines += [{"read": " read h", "close": " close h", "emit": " emit d", "call": f" {alias}(h, d)",
                   "hold": f" hold {module.lock} {{ {alias}(h, d) }}"}[kind] for kind, alias in function.body]
        lines.append("}")
    return "\n".join(lines) + "\n\n"


class Program:
    """A growing program. What exists never changes when a module is added, unless a fault is planted in it."""

    def __init__(self, seed: int):
        self.r = rng("tarn", seed)
        self.modules: list[Module] = []
        self.size = 0
        self._names = [f"{a}.{b}" for a in _NOUNS for b in _NOUNS if a != b]
        self.r.shuffle(self._names)
        self._functions: list[list[Function]] = [[] for _ in range(_LEVELS)]
        self._types: list[list[tuple[Module, str]]] = [[] for _ in range(4)]
        # In a program without faults, every lock is only taken while lower ones are held.
        self._rank: dict[str, float] = {}
        self._orders: set[tuple[str, str]] = set()

    def text(self) -> str:
        return "".join(map(show, sorted(self.modules, key=lambda module: module.place)))

    def importable(self, level: int) -> Function:
        """Most calls go one level down. A planted fault draws its function the same way, so it leaves no trace."""
        below = level - 1 if self.r.random() < 0.75 else self.r.randrange(level)
        return self.r.choice(self._functions[below])

    def grow(self, size: int) -> None:
        # A planted fault may have turned round the order of two locks that nobody took the usual way so far.
        self._orders = Checker().orders(self.modules)
        while True:
            module = self._module()
            added = len(show(module))
            if self.size + added > size:
                return
            self.modules.append(module)
            self._functions[module.level] += module.functions
            for name, target in module.types.items():
                self._types[0 if isinstance(target, str) else self._links(module, name)].append((module, name))
            self.size += added

    @staticmethod
    def _links(module: Module, name: str) -> int:
        """How many other modules one has to look into for the unit of a type."""
        links = 0
        while not isinstance(target := module.types[name], str):
            links += 1
            module, name = target
        return links

    def _module(self) -> Module:
        r, checker = self.r, Checker()
        level = r.randrange(_LEVELS) if self.modules else 0
        level = min(level, next((n for n, known in enumerate(self._functions) if not known), level))
        if not self._rank or r.random() < 0.25:
            self._rank[self._names.pop().replace(".", "")] = r.random()
        module = Module(self._names.pop(), level, r.choice(list(self._rank)), r.random())
        for name in r.sample(_TYPES, 3):
            pool = self._types[links - 1] if (links := r.randrange(4)) else None
            module.types[name] = r.choice(pool) if pool else r.choice(("metre", "foot"))
        aliases = r.sample(_VERBS, 6) if level else []
        module.uses = {alias: self.importable(level) for alias in aliases}
        for name in r.sample([verb for verb in _VERBS if verb not in aliases], r.randint(4, 6)):
            function = Function(module, name, r.choice(list(module.types)), r.random() < 0.5)
            self._fill(function, checker)
            module.functions.append(function)
        return module

    def _fill(self, function: Function, checker: Checker) -> None:
        """Statements at random, but none that would be a fault."""
        r, module, closed = self.r, function.module, False
        unit = checker.unit(module, function.type)
        for _ in range(r.randint(3, 5)):
            kind = r.choices(("read", "close", "emit", "call", "hold"), (3, 0.6, 0.7, 7, 2))[0]
            if closed:
                kind = "emit"
            alias = ""
            if kind in ("call", "hold"):
                fitting = [name for name, callee in module.uses.items() if checker.unit(callee.module, callee.type) == unit
                           and not (function.quiet and checker.effects(callee).emits)
                           and (kind == "call" or all(self._rank[lock] > self._rank[module.lock] and (lock, module.lock) not in self._orders
                                                      for lock in checker.effects(callee).takes))]
                kind, alias = (kind, r.choice(fitting)) if fitting else ("read", "")
                closed |= bool(alias) and checker.effects(module.uses[alias]).closes
            if kind == "emit" and function.quiet:
                continue
            closed |= kind == "close"
            function.body.append((kind, alias))
        if not function.body:
            function.body.append(("read", ""))


def _tree(function: Function) -> set[Function]:
    """Everything that one has to read to be sure about a function, itself included."""
    seen, waiting = {function}, [function]
    while waiting:
        for callee in waiting.pop().callees():
            if callee not in seen:
                seen.add(callee)
                waiting.append(callee)
    return seen


def _steps(function: Function, does: Callable[[Function], bool]) -> int:
    """How many calls lie between a function and the nearest one that does it itself."""
    seen, steps = {function}, 0
    while not any(map(does, seen)):
        steps += 1
        seen |= {callee for item in seen for callee in item.callees()}
    return steps


def _distance(kind: str, function: Function, callee: Function) -> int:
    """How many functions or types away the reason for a fault is."""
    if kind == "unit":
        return 1 + Program._links(callee.module, callee.type)
    return 1 + _steps(callee, lambda item: any(own == {"closed": "close", "quiet": "emit"}[kind] for own, _ in item.body))


def _uses_after_call(function: Function) -> bool:
    kinds = [kind for kind, _ in function.body]
    first = next((index for index, (_, alias) in enumerate(function.body) if alias), len(kinds))
    return any(kind != "emit" for kind in kinds[first + 1:])


# What a reader of the function alone could take for the fault.
_SUSPICIOUS: dict[str, Callable[[Function], bool]] = {
    "closed": _uses_after_call, "unit": lambda function: any(function.callees()),
    "quiet": lambda function: function.quiet and any(function.callees()),
}


@dataclass
class Planter:
    """Puts faults into a finished program, each into a module of its own."""

    program: Program
    taken: set[Module] = field(default_factory=set)
    # Every fault with the local name that brought it in, and what this name stood for before.
    faults: dict[Fault, tuple[Module, str, Function]] = field(default_factory=dict)

    def _free(self, low: float, high: float) -> Iterator[Module]:
        for _ in range(_TRIES):
            module = self.program.r.choice(self.program.modules)
            if module.uses and module not in self.taken and low <= module.place < high:
                yield module
        raise RuntimeError("no place for a fault")

    def _keep(self, fault: Fault, module: Module, alias: str, before: Function) -> bool:
        """Whether the whole program has just this fault more, and every older one still goes away by itself."""
        faults = {*self.faults, fault}
        if check(self.program.modules) != faults:
            return False
        for older, (place, name, harmless) in self.faults.items():
            planted, place.uses[name] = place.uses[name], harmless
            alone = check(self.program.modules) == faults - {older}
            place.uses[name] = planted
            if not alone:
                return False
        self.faults[fault] = module, alias, before
        self.taken.add(module)
        return True

    def function(self, kind: str, place: tuple[float, float], distances: range, trees: range) -> Function:
        for module in self._free(*place):
            alias, callee = self.program.r.choice(list(module.uses)), self.program.importable(module.level)
            before, module.uses[alias] = module.uses[alias], callee
            checker = Checker()
            faulty = [(function, faults) for function in module.functions if (faults := checker.faults(function))]
            if len(faulty) == 1 and faulty[0][1] == {kind}:
                function = faulty[0][0]
                nearby = Checker(lambda other: abs(other.place - module.place) <= _FAR)
                if (len(_tree(function)) in trees and _distance(kind, function, callee) in distances
                        and not nearby.faults(function) and self._keep((kind, function.title), module, alias, before)):
                    return function
            module.uses[alias] = before
        raise AssertionError

    def deadlock(self, place: tuple[float, float], distances: range) -> tuple[str, str]:
        orders = Checker().orders(self.program.modules)
        for module in self._free(*place):
            held = [alias for function in module.functions for kind, alias in function.body if kind == "hold"]
            callee = self.program.importable(module.level)
            wanted = {lock for lock in Checker().effects(callee).takes if (lock, module.lock) in orders}
            if not held or len(wanted) != 1:
                continue
            lock, = wanted
            nearby = Checker(lambda other: abs(other.place - module.place) <= _FAR)
            steps = 1 + _steps(callee, lambda item: item.module.lock == lock and any(kind == "hold" for kind, _ in item.body))
            if steps not in distances or lock in nearby.effects(callee).takes:
                continue
            alias = self.program.r.choice(held)
            before, module.uses[alias] = module.uses[alias], callee
            pair = min(lock, module.lock), max(lock, module.lock)
            if self._keep(("deadlock", " ".join(pair)), module, alias, before):
                return pair
            module.uses[alias] = before
        raise AssertionError

    def twin(self, kind: str, faulty: Function, place: tuple[float, float]) -> Function:
        """The function without a fault that looks as suspicious and takes most nearly as much reading."""
        size, checker = len(_tree(faulty)), Checker()
        alike = [function for module in self.program.modules
                 if module.uses and module not in self.taken and place[0] <= module.place < place[1]
                 for function in module.functions if _SUSPICIOUS[kind](function) and not checker.faults(function)
                 and function.quiet == faulty.quiet and abs(len(function.body) - len(faulty.body)) <= 1]
        function = min(alike, key=lambda item: abs(len(_tree(item)) - size))
        self.taken.add(function.module)
        return function


def _places(r, count: int) -> list[tuple[float, float]]:
    """Every part of the text gets one."""
    places = [(index / count, (index + 1) / count) for index in range(count)]
    r.shuffle(places)
    return places


@dataclass(frozen=True)
class Puzzle:
    program: Program
    # In the order of the question, with the fault or "ok".
    named: list[tuple[Function, str]]
    faulty: list[Function]
    deadlocks: list[tuple[str, str]]


def plant(seed: int) -> Puzzle:
    """The shortest program with all of its faults."""
    program = Program(seed)
    program.grow(SIZES[64] - _around())
    r, planter = program.r, Planter(program)
    named = []
    # The named functions are the same work at every length: about a dozen functions to read for each.
    for kind, place, other in zip(_KINDS * 2, _places(r, 6), _places(r, 6), strict=True):
        function = planter.function(kind, place, range(3, 5) if kind == "unit" else range(2, 9), range(7, 25))
        named += [(function, kind), (planter.twin(kind, function, other), "ok")]
    r.shuffle(named)
    places = _places(r, 8)
    faulty = [planter.function(kind, places.pop(), distances, range(2, 25))
              for kind in _KINDS for distances in (range(1, 2), range(2, 4))]
    deadlocks = [planter.deadlock(places.pop(), distances) for distances in (range(1, 2), range(2, 4))]
    return Puzzle(program, named, faulty, deadlocks)


def _questions(puzzle: Puzzle | None) -> str:
    names = [function.title for function, _ in puzzle.named] if puzzle else ["wharf.wharf.hoist"] * 12
    example = {**{str(number): None for number in range(1, 13)}, "faulty": ["a.b.f"], "deadlocks": [["k", "l"]]}
    return (
        'QUESTIONS\n\n1. Judge these 12 functions. Each is "ok" or has one of the faults "closed", "unit" and "quiet".\n'
        + "".join(f"  {number:<2}  {name}\n" for number, name in enumerate(names, 1))
        + "2. The rest of the program has exactly 8 more faults: 6 other functions with one of these three faults, and "
          "2 deadlocks. Find them.\n\n"
          "Question 1 counts for 60 percent. A right verdict earns a point, a wrong one costs a point, and null costs nothing.\n"
          "Question 2 counts for 40 percent. A fault that is there earns a point, and a false report costs a point."
        + ending(example))


def _around() -> int:
    """The characters around a program, at most."""
    return len(RULES) + len(_questions(None))


def make(seed: int) -> Item:
    """The seeds go through the programs at the first length, then at the next one."""
    length = list(SIZES)[seed // PROGRAMS]
    puzzle = plant(seed % PROGRAMS)
    for longer in SIZES:
        if 64 < longer <= length:
            puzzle.program.grow(SIZES[longer] - _around())
    answer = {
        **{str(number): verdict for number, (_, verdict) in enumerate(puzzle.named, 1)},
        "faulty": sorted(function.title for function in puzzle.faulty), "deadlocks": sorted(map(list, puzzle.deadlocks)),
    }
    named = {str(number): function.title for number, (function, _) in enumerate(puzzle.named, 1)}
    return Item(RULES + puzzle.program.text() + _questions(puzzle), {}, grader="diagnostics",
                reference={"named": named, "answer": answer}, level=length, seconds=3600)
