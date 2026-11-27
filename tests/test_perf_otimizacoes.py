"""
Testes de Regressão de Otimizações de Performance — Protocolo: Batata
Cobre invariantes críticas das Fases 1–5 (SpatialGrid, caches, renderização, FFT/áudio, input/IA).
"""

import os
import tempfile
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from src.cenas.gameplay import GameplayScene
from src.entidades.inimigo_padrao import InimigoPadrao
from src.entidades.inimigos.geladeira_tsunami import GeladeiraTsunami
from src.entidades.projetil import Projetil
from src.sistemas.config_sistema import GerenciadorConfiguracoes
from src.sistemas.spatial_grid import SpatialGrid
from src.utils import constantes


class TestFase1Otimizacoes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.get_init():
            pygame.init()

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._old_save = constantes.SAVE_FILE_PATH
        constantes.SAVE_FILE_PATH = os.path.join(self._tmpdir.name, "perf_test_save.json")

    def tearDown(self):
        constantes.SAVE_FILE_PATH = self._old_save
        self._tmpdir.cleanup()

    def test_spatial_grid_multicell_corner_hit_and_no_duplicate_aoe(self):
        boss = GeladeiraTsunami(x=90.0, y=90.0)
        boss.hp = boss.hp_max = 5000
        grid = SpatialGrid(cell_size=96.0)
        grid.construir([boss])

        # Canto inferior direito da Geladeira (multi-célula)
        self.assertGreater(boss.largura, 96)
        cx_canto = boss.x + boss.largura - 4.0
        cy_canto = boss.y + boss.altura - 4.0
        cands = grid.consultar_aabb(cx_canto, cy_canto, cx_canto + 8.0, cy_canto + 8.0)
        self.assertEqual(cands, [boss])

        # Raio cobrindo várias células não deve duplicar o boss
        cands_raio = grid.consultar_raio(140.0, 160.0, 180.0)
        self.assertEqual(len(cands_raio), 1)
        self.assertIs(cands_raio[0], boss)

    def test_fogo_amigo_atinge_jogador_com_zero_inimigos(self):
        cena = GameplayScene()
        cena.inimigos = []
        cena.config_sistema.desbloqueadas.add("fogo_amigo")
        cena.config_sistema.definir_valor("fogo_amigo", "ligado")
        mods = cena.config_sistema.obter_modificadores()
        self.assertTrue(mods.auto_dano)

        hp_antes = cena.jogador.hp
        proj = Projetil(
            x=cena.jogador.x + 4.0,
            y=cena.jogador.y + 4.0,
            dir_x=1.0,
            dir_y=0.0,
            velocidade=200.0,
            dano=15,
            tempo_vida=1.0,
            dono="jogador",
            largura=8,
            altura=8,
        )
        proj.tempo_vida_restante = 0.5  # > 0.20s decorrido -> elegível para auto_dano
        proj._x_ant = proj.x
        proj._y_ant = proj.y
        cena.projeteis = [proj]

        cena._atualizar_projeteis_e_colisoes(
            dt=0.016,
            mods=mods,
            cutscene_congelada=False,
            centro_jogador_x=cena.jogador.x + cena.jogador.largura / 2.0,
            centro_jogador_y=cena.jogador.y + cena.jogador.altura / 2.0,
            crit_chance=0.0,
            crit_mult=2.0,
            val_ilum=False,
            mult_dano_inim_base=1.0,
        )
        self.assertLess(cena.jogador.hp, hp_antes)

    def test_explosivo_expira_com_zero_candidatos_swept_mas_detona_em_raio(self):
        cena = GameplayScene()
        inim = InimigoPadrao(x=540.0, y=500.0)
        inim.hp = inim.hp_max = 200
        cena.inimigos = [inim]

        # Granada distante da AABB swept, mas dentro de raio_explosao=90px do inimigo
        proj = Projetil(
            x=500.0,
            y=500.0,
            dir_x=1.0,
            dir_y=0.0,
            velocidade=0.0,
            dano=40,
            tempo_vida=1.0,
            dono="jogador",
            largura=8,
            altura=8,
            explosivo=True,
            raio_explosao=90.0,
        )
        proj.tempo_vida_restante = 0.0
        proj.requer_detonacao_ao_expirar = True
        proj._x_ant = proj.x
        proj._y_ant = proj.y
        cena.projeteis = [proj]

        mods = cena.config_sistema.obter_modificadores()
        cena._atualizar_projeteis_e_colisoes(
            dt=0.016,
            mods=mods,
            cutscene_congelada=False,
            centro_jogador_x=cena.jogador.x + 16.0,
            centro_jogador_y=cena.jogador.y + 16.0,
            crit_chance=0.0,
            crit_mult=2.0,
            val_ilum=False,
            mult_dano_inim_base=1.0,
        )
        self.assertLess(inim.hp, 200)
        self.assertFalse(proj.ativo)

    def test_knockback_inline_cruza_celula_96px_mantem_colisao_no_mesmo_frame(self):
        cena = GameplayScene()
        # Inimigo próximo à borda x=96px (célula 0)
        inim = InimigoPadrao(x=70.0, y=200.0)
        inim.hp = inim.hp_max = 500
        cena.inimigos = [inim]

        # Pellet 1 empurra inimigo para x > 96 (célula 1); Pellet 2 está em x=110 (célula 1)
        p1 = Projetil(x=72.0, y=205.0, dir_x=1.0, dir_y=0.0, velocidade=0.0, dano=10, tempo_vida=1.0, knockback_forca=100.0)
        p1._x_ant, p1._y_ant = p1.x, p1.y
        p2 = Projetil(x=112.0, y=205.0, dir_x=1.0, dir_y=0.0, velocidade=0.0, dano=10, tempo_vida=1.0)
        p2._x_ant, p2._y_ant = p2.x, p2.y
        cena.projeteis = [p1, p2]

        mods = cena.config_sistema.obter_modificadores()
        cena._atualizar_projeteis_e_colisoes(
            dt=0.016,
            mods=mods,
            cutscene_congelada=False,
            centro_jogador_x=cena.jogador.x + 16.0,
            centro_jogador_y=cena.jogador.y + 16.0,
            crit_chance=0.0,
            crit_mult=2.0,
            val_ilum=False,
            mult_dano_inim_base=1.0,
        )
        self.assertEqual(inim.hp, 480)

    def test_substepping_multiplo_com_spawn_mid_frame(self):
        cena = GameplayScene()
        cena.config_sistema.desbloqueadas.add("velocidade_jogo")
        cena.config_sistema.definir_valor("velocidade_jogo", "200%")
        cena.inimigos = []
        # Força >= 3 substeps (2.0 * 0.08 = 0.16s -> ceil(0.16 / 0.05) = 4 substeps)
        cena.loop(dt=0.08)
        self.assertGreater(cena.tempo_sobrevivencia, 0.14)

    def test_config_cache_reflete_mutacoes_diretas(self):
        cfg = GerenciadorConfiguracoes()
        m0 = cfg.obter_modificadores()
        self.assertFalse(m0.modo_wireframe)

        # Mutação direta sem passar por definir_valor()
        cfg.desbloqueadas.add("modo_wireframe")
        cfg.ativas["modo_wireframe"] = "ligado"
        m1 = cfg.obter_modificadores()
        self.assertTrue(m1.modo_wireframe)

        # Mutação direta em sistema_conquistas.recompensas
        cfg.sistema_conquistas.recompensas.setdefault("configuracao", set()).add("latencia_ping")
        cfg.ativas["latencia_ping"] = "ligado"
        m2 = cfg.obter_modificadores()
        self.assertTrue(m2.latencia_ping)

    def test_wireframe_toggle_restaura_tiros_echo_pendentes(self):
        cena = GameplayScene()
        cena.config_sistema.desbloqueadas.add("modo_wireframe")
        cena.config_sistema.definir_valor("modo_wireframe", "ligado")
        mods_on = cena.config_sistema.obter_modificadores()

        p_echo = Projetil(100.0, 100.0, largura=10, altura=10)
        cena.projeteis = [p_echo]
        cena._sincronizar_hitboxes_wireframe(mods_on)
        self.assertGreater(p_echo.largura, 10)

        # Move para tiros_echo_pendentes e desliga wireframe
        cena.projeteis = []
        cena.tiros_echo_pendentes = [{"timer": 0.05, "projeteis": [p_echo]}]
        cena.config_sistema.definir_valor("modo_wireframe", "desligado")
        mods_off = cena.config_sistema.obter_modificadores()
        cena._sincronizar_hitboxes_wireframe(mods_off)

        self.assertEqual(p_echo.largura, 10)
        self.assertEqual(p_echo.altura, 10)
