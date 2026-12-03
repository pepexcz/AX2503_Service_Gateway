"""Mock of the LinuxCNC ``hal`` Python module for automated tests on Windows."""
HAL_BIT, HAL_FLOAT, HAL_S32, HAL_U32 = 1, 2, 3, 4
HAL_IN, HAL_OUT, HAL_IO = 16, 32, 48


class component:
    def __init__(self, name):
        self.name = name
        self.pins = {}
        self.dirs = {}
        self.is_ready = False

    def newpin(self, name, typ, direction):
        if self.is_ready:
            raise RuntimeError("pins must be created before ready()")
        if name in self.pins:
            raise ValueError(f"duplicate pin {name}")
        self.pins[name] = 0 if typ in (HAL_U32, HAL_S32) else (0.0 if typ == HAL_FLOAT else False)
        self.dirs[name] = direction

    def ready(self):
        self.is_ready = True

    def __getitem__(self, k):
        return self.pins[k]

    def __setitem__(self, k, v):
        if self.dirs[k] == HAL_IN:
            raise RuntimeError("cannot write input pin")
        self.pins[k] = v

    def exit(self):
        pass
