"""
Testes de caracterização pré-refatoração para hotspots críticos ([D-001], [D-002]):
- GameplayScene._executar_passo_simulacao
- GameplayCombateMixin._atualizar_projeteis_e_colisoes
"""

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import pygame

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.cenas.gameplay import GameplayScene
from src.entidades.inimigo_padrao import InimigoPadrao
from src.entidades.projetil import Projetil


class _CharacterizationBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.font.init()

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.temp_save = os.path.join(self._tmpdir.name, "save.json")
        self._p1 = patch("src.utils.constantes.SAVE_FILE_PATH", self.temp_save)
        self._p2 = patch("src.cenas.gameplay.SAVE_FILE_PATH", self.temp_save)
        self._p1.start()
        self._p2.start()

    def tearDown(self):
        self._p2.stop()
        self._p1.stop()
        self._tmpdir.cleanup()


class TestSimulacaoCharacterization(_CharacterizationBase):
    def test_tempo_sobrevivencia_respects_freeze_and_cutscene_flags(self):
        cena = GameplayScene()
        t0 = cena.tempo_sobrevivencia

        cena._executar_passo_simulacao(
            dt=0.5, dt_real_step=0.5, dt_real_frame=0.5, mods=None, vel_jogo_mult=1.0,
            cutscene_congelada=True, timer_congelado=False, permitir_eventos_borda=False, bass_energy_frame=0.0,
        )
        self.assertAlmostEqual(cena.tempo_sobrevivencia, t0)

        cena._executar_passo_simulacao(
            dt=0.5, dt_real_step=0.5, dt_real_frame=0.5, mods=None, vel_jogo_mult=1.0,
            cutscene_congelada=False, timer_congelado=True, permitir_eventos_borda=False, bass_energy_frame=0.0,
        )
        self.assertAlmostEqual(cena.tempo_sobrevivencia, t0)

        cena._executar_passo_simulacao(
            dt=0.5, dt_real_step=0.5, dt_real_frame=0.5, mods=None, vel_jogo_mult=1.0,
            cutscene_congelada=False, timer_congelado=False, permitir_eventos_borda=False, bass_energy_frame=0.0,
        )
        self.assertAlmostEqual(cena.tempo_sobrevivencia, t0 + 0.5)

    def test_multithreading_echo_release_and_cutscene_pause(self):
        cena = GameplayScene()
        proj_echo = Projetil(x=100.0, y=100.0, dir_x=1.0, dir_y=0.0, dono="jogador")
        cena.tiros_echo_pendentes = [{"timer": 0.05, "projeteis": [proj_echo]}]
        cena.projeteis = []

        cena._executar_passo_simulacao(
            dt=0.1, dt_real_step=0.1, dt_real_frame=0.1, mods=None, vel_jogo_mult=1.0,
            cutscene_congelada=True, timer_congelado=True, permitir_eventos_borda=False, bass_energy_frame=0.0,
        )
        self.assertEqual(len(cena.projeteis), 0)
        self.assertEqual(len(cena.tiros_echo_pendentes), 1)

        cena._executar_passo_simulacao(
            dt=0.1, dt_real_step=0.1, dt_real_frame=0.1, mods=None, vel_jogo_mult=1.0,
            cutscene_congelada=False, timer_congelado=False, permitir_eventos_borda=False, bass_energy_frame=0.0,
        )
        self.assertIn(proj_echo, cena.projeteis)
        self.assertEqual(len(cena.tiros_echo_pendentes), 0)

    def test_kernel_panic_trigger_freezes_arena_and_clears_enemy_projectiles(self):
        cena = GameplayScene()
        inim = InimigoPadrao(x=600.0, y=600.0)
        inim.cooldown_contato_atual = 0.0
        cena.inimigos = [inim]
        p_jog = Projetil(x=100.0, y=100.0, dir_x=1.0, dir_y=0.0, dono="jogador")
        p_inim = Projetil(x=200.0, y=200.0, dir_x=-1.0, dir_y=0.0, dono="inimigo")
        cena.projeteis = [p_jog, p_inim]
        cena.jogador.kernel_panic_trigger = True

        cena._executar_passo_simulacao(
            dt=0.0, dt_real_step=0.0, dt_real_frame=0.0, mods=None, vel_jogo_mult=1.0,
            cutscene_congelada=False, timer_congelado=False, permitir_eventos_borda=False, bass_energy_frame=0.0,
        )
        self.assertFalse(cena.jogador.kernel_panic_trigger)
        self.assertAlmostEqual(cena.arena_freeze_timer, 4.0)
        self.assertIn(p_jog, cena.projeteis)
        self.assertNotIn(p_inim, cena.projeteis)
        self.assertGreaterEqual(inim.cooldown_contato_atual, 4.0)

    def test_boss_defeat_sets_vitoria_and_counts_kill_once(self):
        cena = GameplayScene()
        cena.vitoria = False
        cena.jogador.vivo = True
        abates_antes = cena.abates
        pontos_antes = cena.pontos
        cena.chefe_final = SimpleNamespace(vivo=False, score_valor=5000)

        with patch.object(cena, "_acionar_vitoria") as mock_vic:
            cena._executar_passo_simulacao(
                dt=0.016, dt_real_step=0.016, dt_real_frame=0.016, mods=None, vel_jogo_mult=1.0,
                cutscene_congelada=False, timer_congelado=False, permitir_eventos_borda=False, bass_energy_frame=0.0,
            )
            mock_vic.assert_called_once()
        self.assertTrue(cena.vitoria)
        self.assertTrue(cena.chefe_final._abate_contabilizado)
        self.assertEqual(cena.abates, abates_antes + 1)
        self.assertEqual(cena.pontos, pontos_antes + 5000)


class TestCombateColisoesCharacterization(_CharacterizationBase):
    def test_high_speed_projectile_swept_hit_damages_enemy(self):
        cena = GameplayScene()
        inim = InimigoPadrao(x=300.0, y=200.0, hp=50)
        cena.inimigos = [inim]
        proj = Projetil(x=350.0, y=208.0, dir_x=1.0, dir_y=0.0, velocidade=2000.0, dano=15, dono="jogador")
        proj._x_ant = 250.0
        proj._y_ant = 208.0
        cena.projeteis = [proj]

        cena._atualizar_projeteis_e_colisoes(
            dt=0.05, mods=None, cutscene_congelada=False,
            centro_jogador_x=cena.jogador.x + cena.jogador.largura / 2.0,
            centro_jogador_y=cena.jogador.y + cena.jogador.altura / 2.0,
            crit_chance=0.0, crit_mult=2.0, val_ilum=False, mult_dano_inim_base=1.0,
        )
        self.assertLess(inim.hp, 50)
        self.assertFalse(proj.ativo)

    def test_cutscene_congelada_skips_all_projectile_collisions(self):
        cena = GameplayScene()
        inim = InimigoPadrao(x=300.0, y=200.0, hp=50)
        cena.inimigos = [inim]
        proj = Projetil(x=305.0, y=205.0, dir_x=1.0, dir_y=0.0, velocidade=100.0, dano=15, dono="jogador")
        cena.projeteis = [proj]

        cena._atualizar_projeteis_e_colisoes(
            dt=0.016, mods=None, cutscene_congelada=True,
            centro_jogador_x=cena.jogador.x + cena.jogador.largura / 2.0,
            centro_jogador_y=cena.jogador.y + cena.jogador.altura / 2.0,
            crit_chance=0.0, crit_mult=2.0, val_ilum=False, mult_dano_inim_base=1.0,
        )
        self.assertEqual(inim.hp, 50)
        self.assertTrue(proj.ativo)

    def test_enemy_projectile_hits_player_and_deactivates(self):
        cena = GameplayScene()
        cena.jogador.invulneravel_timer = 0.0
        hp_antes = cena.jogador.hp
        jx = cena.jogador.x + cena.jogador.largura / 2.0
        jy = cena.jogador.y + cena.jogador.altura / 2.0
        proj = Projetil(x=jx - 4.0, y=jy - 4.0, dir_x=1.0, dir_y=0.0, velocidade=100.0, dano=12, dono="inimigo")
        cena.projeteis = [proj]

        cena._atualizar_projeteis_e_colisoes(
            dt=0.016, mods=None, cutscene_congelada=False,
            centro_jogador_x=jx, centro_jogador_y=jy,
            crit_chance=0.0, crit_mult=2.0, val_ilum=False, mult_dano_inim_base=1.0,
        )
        self.assertLess(cena.jogador.hp, hp_antes)
        self.assertFalse(proj.ativo)


if __name__ == "__main__":
    unittest.main()
