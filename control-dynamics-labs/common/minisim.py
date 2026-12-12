"""
minisim.py - a tiny Simulink in about 120 lines, to see what a block-diagram tool does inside.

Plain idea: a block diagram is a set of boxes ("blocks") joined by arrows
("signals"). Every time step the tool does two passes:

    1. OUTPUT pass: ask every block for its output, in an order where each
       block's inputs are already known (left to right along the arrows).
    2. UPDATE pass: let every block with memory (integrators, lags) move its
       memory forward by dt, using the inputs it just saw.

A feedback loop is fine as long as some block in the loop has memory: its
output depends only on its memory, so it can speak first and break the
circle. A loop of memory-less blocks (only gains and sums) has no place to
start. Simulink stops with the error "algebraic loop", and so does this file.

Java bridge: Block is an abstract class with output(t) and update(t, dt).
The Diagram holds a List<Block> and sorts it like a build tool sorts
dependencies (a topological sort, the same thing Maven does with modules).
"""


class AlgebraicLoopError(RuntimeError):
    pass


class Block:
    has_memory = False          # True = output depends only on internal state

    def __init__(self, name):
        self.name = name
        self.inputs = []
        self.y = 0.0

    def connect(self, *sources):
        self.inputs = list(sources)
        return self

    def u(self, i=0):
        return self.inputs[i].y

    def output(self, t):        # compute self.y
        pass

    def update(self, t, dt):    # move memory forward one step
        pass


class Step(Block):
    def __init__(self, name, height=1.0, at=0.0):
        super().__init__(name)
        self.height, self.at = height, at

    def output(self, t):
        self.y = self.height if t >= self.at else 0.0


class Gain(Block):
    def __init__(self, name, k):
        super().__init__(name)
        self.k = k

    def output(self, t):
        self.y = self.k * self.u()


class Sum(Block):
    """signs='+-' means y = input0 - input1 (the circle with + and - in a diagram)."""

    def __init__(self, name, signs="+-"):
        super().__init__(name)
        self.signs = signs

    def output(self, t):
        self.y = sum((1 if s == "+" else -1) * b.y for s, b in zip(self.signs, self.inputs))


class Integrator(Block):
    """1/s : adds up its input over time (like a bank balance adding up deposits)."""
    has_memory = True

    def __init__(self, name, initial=0.0):
        super().__init__(name)
        self.state = initial

    def output(self, t):
        self.y = self.state

    def update(self, t, dt):
        self.state += self.u() * dt     # forward Euler, Simulink's "ode1" solver


class FirstOrderLag(Block):
    """K/(tau*s + 1): follows its input with a delay-like smoothing (the engine lag)."""
    has_memory = True

    def __init__(self, name, tau, k=1.0):
        super().__init__(name)
        self.tau, self.k, self.state = tau, k, 0.0

    def output(self, t):
        self.y = self.state

    def update(self, t, dt):
        self.state += dt * (self.k * self.u() - self.state) / self.tau


class Scope(Block):
    """Records its input every step, like Simulink's Scope block."""

    def __init__(self, name):
        super().__init__(name)
        self.t, self.data = [], []

    def output(self, t):
        self.y = self.u()
        self.t.append(t)
        self.data.append(self.y)


class Diagram:
    def __init__(self, blocks):
        self.blocks = self._sort(blocks)

    @staticmethod
    def _sort(blocks):
        """Order blocks so each one's inputs are computed before it (Kahn's topological sort).
        A block with memory does not need its inputs to produce its output."""
        needs = {b: ([] if b.has_memory else list(b.inputs)) for b in blocks}
        ordered = []
        while needs:
            ready = [b for b, deps in needs.items() if all(d in ordered for d in deps)]
            if not ready:
                names = ", ".join(b.name for b in needs)
                raise AlgebraicLoopError(f"algebraic loop: no block with memory between {names}")
            for b in ready:
                ordered.append(b)
                del needs[b]
        return ordered

    def run(self, t_end, dt):
        n = int(round(t_end / dt))
        for k in range(n + 1):
            t = k * dt
            for b in self.blocks:
                b.output(t)
            for b in self.blocks:
                b.update(t, dt)
