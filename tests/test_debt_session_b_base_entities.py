"""
Testes unitários diretos para módulos base sem cobertura direta ([D-006]):
- DroneBase (src/equipamentos/drone_base.py)
- ArmaBase (src/armas/arma_base.py)
- CuboCriogenico (src/entidades/cubo_criogenico.py)
"""

import math
import os
import sys
import unittest
from types import SimpleNamespace
import pygame

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.armas.arma_base import ArmaBase
from src.entidades.cubo_criogenico import CuboCriogenico
from src.equipamentos.drone_base import DroneBase


class _ArmaStub(ArmaBase):
    def disparar(self, origem_x: float, origem_y: float, destino_x: float, destino_y: float) -> list:
        if not self.pode_atirar():
            return []
        self.tempo_recarga_restante = self.cooldown
        if not self.municao_infinita:
            self.municao_atual = max(0, self.municao_atual - 1)
        return [{"origem": (origem_x, origem_y), "destino": (destino_x, destino_y)}]


class TestDroneBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def test_orbital_position_and_angle_wrap(self):
        drone = DroneBase(
            nome="Drone",
            tempo_vida=30.0,
            raio_orbita=48.0,
            velocidade_angular=math.pi,
            largura=24,
            altura=24,
        )
        jogador = SimpleNamespace(x=100.0, y=200.0, largura=32, altura=32)
        drone.update(1.0, jogador=jogador)
        self.assertAlmostEqual(drone.angulo_orbita, math.pi, places=5)
        cx, cy = 116.0, 216.0
        self.assertAlmostEqual(drone.x, cx + 48.0 * math.cos(math.pi) - 12.0, places=4)
        self.assertAlmostEqual(drone.y, cy + 48.0 * math.sin(math.pi) - 12.0, places=4)

        drone.update(1.5, jogador=jogador)
        self.assertAlmostEqual(drone.angulo_orbita, (2.5 * math.pi) % (2.0 * math.pi), places=5)

    def test_evoluir_mk_caps_at_3_and_refreshes_lifetime(self):
        drone = DroneBase(tempo_vida=30.0)
        drone.tempo_restante = 5.0
        drone.evoluir_mk()
        self.assertEqual(drone.nivel_mk, 2)
        self.assertAlmostEqual(drone.tempo_restante, 30.0)

        drone.tempo_restante = 2.0
        drone.evoluir_mk()
        self.assertEqual(drone.nivel_mk, 3)
        self.assertAlmostEqual(drone.tempo_restante, 30.0)

        drone.evoluir_mk()
        self.assertEqual(drone.nivel_mk, 3)

    def test_receber_dano_and_lifetime_expiration_deactivate(self):
        d1 = DroneBase(hp=2, tempo_vida=10.0)
        d1.receber_dano(1)
        self.assertEqual(d1.hp, 1)
        self.assertTrue(d1.ativo)
        d1.receber_dano(5)
        self.assertEqual(d1.hp, 0)
        self.assertFalse(d1.ativo)

        d2 = DroneBase(hp=1, tempo_vida=1.0)
        d2.update(1.0)
        self.assertFalse(d2.ativo)

    def test_get_rect_and_headless_draw(self):
        drone = DroneBase(largura=24, altura=24)
        drone.x = 50.0
        drone.y = 60.0
        self.assertEqual(drone.get_rect(), (50.0, 60.0, 24, 24))
        surf = pygame.Surface((320, 240))
        drone.desenhar(SimpleNamespace(screen=surf, largura=320, altura=240, low_graphics=True))
        drone.desenhar(SimpleNamespace(screen=surf, largura=320, altura=240, low_graphics=False))


class TestArmaBase(unittest.TestCase):
    def test_cooldown_decrement_and_excedente_cap(self):
        arma = _ArmaStub(nome="Stub", dano=10, cooldown=0.5, municao_infinita=True)
        arma.cooldown_atual = 0.3
        self.assertAlmostEqual(arma.cooldown_atual, 0.3)

        arma.update(0.1)
        self.assertAlmostEqual(arma.tempo_recarga_restante, 0.2)
        self.assertAlmostEqual(arma._recarga_excedente, 0.0)

        arma.update(0.35)
        self.assertAlmostEqual(arma.tempo_recarga_restante, 0.0)
        self.assertAlmostEqual(arma._recarga_excedente, 0.15)

        # Excedente é limitado a 2 * cooldown (1.0s)
        arma.update(5.0)
        self.assertAlmostEqual(arma._recarga_excedente, 1.0)

    def test_pode_atirar_gating_cooldown_and_ammo(self):
        arma = _ArmaStub(nome="Stub", dano=10, cooldown=0.5, municao_infinita=False, municao_max=2)
        self.assertTrue(arma.pode_atirar())
        self.assertEqual(arma.atualizar_fluxo(0.016, True, 0, 0, 10, 0, []), [])

        self.assertEqual(len(arma.disparar(0, 0, 10, 0)), 1)
        self.assertEqual(arma.municao_atual, 1)
        self.assertFalse(arma.pode_atirar())

        arma.update(0.6)
        self.assertTrue(arma.pode_atirar())
        self.assertEqual(len(arma.disparar(0, 0, 10, 0)), 1)
        self.assertEqual(arma.municao_atual, 0)
        arma.update(1.0)
        self.assertFalse(arma.pode_atirar())


class TestCuboCriogenico(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def test_movement_knockback_decay_and_dead_noop(self):
        cubo = CuboCriogenico(x=100.0, y=100.0)
        cubo.vx_knockback = 200.0
        cubo.update(0.1, pos_alvo=(300.0, 117.0))
        self.assertGreater(cubo.x, 100.0)
        self.assertLess(cubo.vx_knockback, 200.0)

        x_antes = cubo.x
        cubo.vivo = False
        cubo.update(0.5, pos_alvo=(500.0, 117.0))
        self.assertEqual(cubo.x, x_antes)

    def test_cryo_projectile_emission_range_and_drain(self):
        cubo_longe = CuboCriogenico(x=0.0, y=0.0)
        cubo_longe.timer_tiro = 2.5
        cubo_longe.update(0.1, pos_alvo=(900.0, 0.0))
        self.assertEqual(cubo_longe.obter_projeteis_pendentes(), [])

        cubo_perto = CuboCriogenico(x=100.0, y=100.0)
        cubo_perto.timer_tiro = 2.35
        cubo_perto.update(0.1, pos_alvo=(300.0, 117.0))
        projs = cubo_perto.obter_projeteis_pendentes()
        self.assertEqual(len(projs), 1)
        self.assertTrue(projs[0].criogenico)
        self.assertEqual(projs[0].dono, "inimigo")
        self.assertEqual(cubo_perto.obter_projeteis_pendentes(), [])


if __name__ == "__main__":
    unittest.main()
