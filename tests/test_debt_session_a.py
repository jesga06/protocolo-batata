"""
Testes de regressão para dívida técnica Session A ([D-007]):
- Limitação LRU/teto de caches de superfícies de redimensionamento e partículas.
"""

import os
import sys
import unittest
import pygame

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.cenas.gameplay_render import GameplayRenderMixin
from src.sistemas.sistema_particulas import SistemaParticulas
from src.ui.hud import HUD
from src.utils.fontes import carregar_fonte_mono, carregar_fonte_sans


class TestDebtSessionABoundedCaches(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.font.init()

    def test_hud_painel_surf_cache_bounded_lru(self):
        hud = HUD()
        hud._painel_surf_cache.clear()
        s_primeiro = hud._obter_painel_translucido(100, 50, 5)
        for i in range(1, 100):
            if i == 50:
                # Reacessa (100, 50, 5) para mantê-lo recente na LRU
                self.assertIs(hud._obter_painel_translucido(100, 50, 5), s_primeiro)
            hud._obter_painel_translucido(100 + i, 50, 5)
        self.assertLessEqual(len(hud._painel_surf_cache), 64)
        self.assertIn((100, 50, 5), hud._painel_surf_cache)
        self.assertNotIn((101, 50, 5), hud._painel_surf_cache)

    def test_gameplay_render_fontes_nativas_cache_bounded(self):
        class _RenderStub(GameplayRenderMixin):
            pass

        stub = _RenderStub()
        stub._fontes = {"tempo": carregar_fonte_mono(16, bold=True)}
        stub._fontes_spec = {"tempo": ("mono", 16, True)}
        stub._fontes_nativas_cache = {}
        # Ensure carregar_fonte_sans stays imported & valid
        self.assertIsNotNone(carregar_fonte_sans(12, bold=False))

        for i in range(80):
            scale = 1.05 + i * 0.05
            f = stub._obter_fonte("tempo", scale)
            self.assertIsNotNone(f)
        self.assertLessEqual(len(stub._fontes_nativas_cache), 64)

    def test_sistema_particulas_marca_cache_bounded_lru(self):
        sp = SistemaParticulas()
        for i in range(90):
            sp.adicionar_marca_queimadura(200.0, 200.0, raio=10.0 + i)
        surf = pygame.Surface((1280, 720))
        sp.desenhar_chao(surf)
        # MAX_MARCAS (60) + múltiplas passadas com raios extras não devem exceder 64 entradas
        self.assertLessEqual(len(sp._surfs_marca_cache), 64)

        sp.marcas_queimadura.clear()
        for i in range(90, 180):
            sp.adicionar_marca_queimadura(200.0, 200.0, raio=10.0 + i)
        sp.desenhar_chao(surf)
        self.assertLessEqual(len(sp._surfs_marca_cache), 64)


if __name__ == "__main__":
    unittest.main()
