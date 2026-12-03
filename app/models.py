class Steam:
    def __init__(self, ti, seq, data) -> None:
        self.id = str(ti) + "-" + str(seq)
        self.data = {}
        self.ti = ti
        self.seq = seq
        for i in range(0, len(data), 2):
            if not self.id in self.data:
                self.data[self.id] = []
            self.data[self.id].append((data[i], data[i + 1]))

    def add(self, data, ti, seq):
        self.seq = seq
        self.ti = ti
        self.id = str(ti) + "-" + str(seq)
        for i in range(0, len(data), 2):
            if not self.id in self.data:
                self.data[self.id] = []
            self.data[self.id].append((data[i], data[i + 1]))
