"""
Grade Espacial Leve (Spatial Grid) — Protocolo: Batata
Acelera consultas de colisão AABB e radial em `_atualizar_projeteis_e_colisoes()`
preservando 100% da ordem determinística da lista `inimigos` e suportando entidades
multi-célula e deslocamentos inline por knockback.
"""

import math


class SpatialGrid:
    """Grade espacial uniforme 2D com deduplicação por carimbo monotônico."""

    def __init__(self, cell_size: float = 96.0):
        self.cell_size: float = max(16.0, float(cell_size))
        self.inv_cell_size: float = 1.0 / self.cell_size
        self._cells: dict[tuple[int, int], list[tuple[int, object]]] = {}
        self._spans: dict[int, tuple[int, int, int, int, int]] = {}
        self._seen: list[int] = []
        self._query_id: int = 0

    def limpar(self) -> None:
        self._cells.clear()
        self._spans.clear()

    def construir(self, inimigos: list) -> None:
        """Indexa todos os inimigos vivos por span completo de células ocupadas."""
        self._cells.clear()
        self._spans.clear()
        n = len(inimigos)
        if len(self._seen) < n:
            self._seen.extend([0] * (n - len(self._seen)))

        inv = self.inv_cell_size
        floor = math.floor
        cells = self._cells
        spans = self._spans

        for idx, inim in enumerate(inimigos):
            if not getattr(inim, "vivo", True):
                continue
            x0 = float(inim.x)
            y0 = float(inim.y)
            w = float(getattr(inim, "largura", 28))
            h = float(getattr(inim, "altura", 28))
            c0 = floor(x0 * inv)
            c1 = floor((x0 + w) * inv)
            r0 = floor(y0 * inv)
            r1 = floor((y0 + h) * inv)
            spans[id(inim)] = (idx, c0, c1, r0, r1)
            entry = (idx, inim)
            for cx in range(c0, c1 + 1):
                for cy in range(r0, r1 + 1):
                    chave = (cx, cy)
                    bucket = cells.get(chave)
                    if bucket is None:
                        cells[chave] = [entry]
                    else:
                        bucket.append(entry)

    def atualizar(self, inimigo) -> None:
        """Re-indexa um inimigo após knockback inline se ele cruzou borda de célula."""
        info = self._spans.get(id(inimigo))
        if info is None:
            return
        idx, old_c0, old_c1, old_r0, old_r1 = info
        inv = self.inv_cell_size
        floor = math.floor
        x0 = float(inimigo.x)
        y0 = float(inimigo.y)
        w = float(getattr(inimigo, "largura", 28))
        h = float(getattr(inimigo, "altura", 28))
        nc0 = floor(x0 * inv)
        nc1 = floor((x0 + w) * inv)
        nr0 = floor(y0 * inv)
        nr1 = floor((y0 + h) * inv)
        if nc0 == old_c0 and nc1 == old_c1 and nr0 == old_r0 and nr1 == old_r1:
            return

        cells = self._cells
        entry = (idx, inimigo)
        for cx in range(old_c0, old_c1 + 1):
            for cy in range(old_r0, old_r1 + 1):
                bucket = cells.get((cx, cy))
                if bucket:
                    try:
                        bucket.remove(entry)
                    except ValueError:
                        pass

        self._spans[id(inimigo)] = (idx, nc0, nc1, nr0, nr1)
        for cx in range(nc0, nc1 + 1):
            for cy in range(nr0, nr1 + 1):
                chave = (cx, cy)
                bucket = cells.get(chave)
                if bucket is None:
                    cells[chave] = [entry]
                else:
                    bucket.append(entry)

    def consultar_aabb(self, x0: float, y0: float, x1: float, y1: float) -> list:
        """Retorna inimigos nas células que intersectam [x0, x1] x [y0, y1], deduplicados e em ordem de lista."""
        if not self._cells:
            return []
        inv = self.inv_cell_size
        floor = math.floor
        c0 = floor(x0 * inv)
        c1 = floor(x1 * inv)
        r0 = floor(y0 * inv)
        r1 = floor(y1 * inv)

        self._query_id += 1
        qid = self._query_id
        seen = self._seen
        cells = self._cells
        encontrados: list[tuple[int, object]] = []

        for cx in range(c0, c1 + 1):
            for cy in range(r0, r1 + 1):
                bucket = cells.get((cx, cy))
                if not bucket:
                    continue
                for idx, inim in bucket:
                    if seen[idx] != qid:
                        seen[idx] = qid
                        encontrados.append((idx, inim))

        if len(encontrados) > 1:
            encontrados.sort(key=lambda pair: pair[0])
        return [inim for _, inim in encontrados]

    def consultar_raio(self, cx: float, cy: float, raio: float) -> list:
        """Retorna inimigos nas células que intersectam o quadrado circunscrito ao círculo."""
        r = max(0.0, float(raio))
        return self.consultar_aabb(cx - r, cy - r, cx + r, cy + r)
