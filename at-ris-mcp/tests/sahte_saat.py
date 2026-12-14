"""A clock that never sleeps, for the shared source limit (sinir.py) under test."""


class Saat:
    def __init__(self) -> None:
        self.t = 1000.0
        self.uyunan = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.uyunan += s
        self.t += s


def hizli(ris) -> Saat:
    """Reset RIS's limits onto a fake clock; returns the clock."""
    saat = Saat()
    ris.sinir_sifirla()
    for host in ris.SINIRLAR:
        ris.sinir_al(host, saat=saat.now, uyku=saat.sleep)
    return saat
