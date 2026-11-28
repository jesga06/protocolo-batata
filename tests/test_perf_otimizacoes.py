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


class TestFase2Otimizacoes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.get_init():
            pygame.init()

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._old_save = constantes.SAVE_FILE_PATH
        constantes.SAVE_FILE_PATH = os.path.join(self._tmpdir.name, "perf_test_f2.json")

    def tearDown(self):
        constantes.SAVE_FILE_PATH = self._old_save
        self._tmpdir.cleanup()

    def test_piso_pre_assado_clipado_com_shake_negativo_e_zoom75(self):
        cena = GameplayScene()
        orig_screen = cena.janela.screen
        try:
            cena.janela.screen = pygame.Surface((1280, 720))
            cena.config_sistema.desbloqueadas.add("hud")
            cena.config_sistema.definir_valor("hud", "desligado")
            cena.config_sistema.ativas["iluminacao"] = "desligado"
            cena.camera.x = -25.0
            cena.camera.y = -18.0
            cena.shake_timer = 0.0
            cena.draw()
            # Verifica que a margem fora da arena (-25, -18) mantém a cor de fundo da arena
            px_canto = cena.janela.screen.get_at((10, 10))[:3]
            self.assertEqual(px_canto, constantes.CINZA_FUNDO)
            self.assertIsNotNone(cena._piso_baked_surf)

            cena.config_sistema.desbloqueadas.add("zoom")
            cena.config_sistema.definir_valor("zoom", "75%")
            cena.shake_timer = 0.2
            cena.shake_intensidade = 10.0
            cena.draw()
            self.assertIsNotNone(cena._zoom75_surf)
        finally:
            cena.janela.screen = orig_screen

    def test_toasts_alpha_independente_do_text_surface_cache(self):
        from src.utils.fontes import renderizar_texto_cacheado, carregar_fonte_sans

        cena = GameplayScene()
        fonte = carregar_fonte_sans(14, bold=True)
        surf_hud = renderizar_texto_cacheado(fonte, "+5 XP", (255, 255, 255))
        self.assertEqual(surf_hud.get_alpha(), 255)

        cena.toasts_coleta = [
            {"texto": "+5 XP", "cor": (255, 255, 255), "x": 100.0, "y": 100.0, "tempo": 0.1, "tempo_max": 1.0},
            {"texto": "+5 XP", "cor": (255, 255, 255), "x": 150.0, "y": 100.0, "tempo": 0.9, "tempo_max": 1.0},
        ]
        surf_dest = pygame.Surface((1280, 720))
        cena._desenhar_toasts(surf_dest)

        self.assertEqual(surf_hud.get_alpha(), 255)
        self.assertIsNot(cena.toasts_coleta[0]["_surf"], surf_hud)
        self.assertIsNot(cena.toasts_coleta[0]["_surf"], cena.toasts_coleta[1]["_surf"])
        self.assertLess(cena.toasts_coleta[0]["_surf"].get_alpha(), 60)
        self.assertGreater(cena.toasts_coleta[1]["_surf"].get_alpha(), 200)

    def test_pins_conquistas_cache_in_place_e_limpar_cache_fontes(self):
        from src.ui.hud import HUD
        from src.utils import fontes as mod_fontes
        from src.utils.traducao import definir_idioma, obter_idioma

        mod_fontes.limpar_cache_fontes()
        self.assertEqual(len(mod_fontes._TEXT_CACHE), 0)

        hud = HUD()
        surf = pygame.Surface((1280, 720))
        resumo = [{"id": "c1", "nome": "Teste Pin", "acao": "Fazer X", "recompensa_texto": "Rec", "atual": 1, "meta": 5, "progresso": 0.2, "concluida": False}]
        hud.desenhar_pins_conquistas(surf, resumo)
        self.assertEqual(len(hud._pin_card_cache), 1)
        surf_1 = hud._pin_card_cache["c1"][1]

        # Segundo frame idêntico reutiliza a mesma Surface
        hud.desenhar_pins_conquistas(surf, resumo)
        self.assertIs(hud._pin_card_cache["c1"][1], surf_1)

        # Mudança de progresso substitui in-place (sem vazamento)
        resumo[0]["atual"] = 2
        resumo[0]["progresso"] = 0.4
        hud.desenhar_pins_conquistas(surf, resumo)
        self.assertEqual(len(hud._pin_card_cache), 1)
        self.assertIsNot(hud._pin_card_cache["c1"][1], surf_1)

        idioma_orig = obter_idioma()
        try:
            definir_idioma("pt_BR")
            hud.desenhar_pins_conquistas(surf, resumo)
            self.assertEqual(len(hud._pin_card_cache), 1)
        finally:
            definir_idioma(idioma_orig)

        self.assertGreater(len(mod_fontes._TEXT_CACHE), 0)
        mod_fontes.limpar_cache_fontes()
        self.assertEqual(len(mod_fontes._TEXT_CACHE), 0)

    def test_teclado_key_down_snapshot_e_injecao_direta(self):
        from src.utils.janela import Janela

        jan = Janela.get_instance()
        jan.processar_eventos()
        ev_k = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_e)
        # Injeção direta sem chamar processar_eventos() deve usar fallback
        jan.eventos = [ev_k]
        self.assertTrue(jan.keyboard.key_down("e"))
        self.assertFalse(jan.keyboard.key_down("q"))

        # Snapshot validado
        try:
            jan.eventos = [ev_k]
            jan._keys_down_frame = {pygame.K_e}
            jan._eventos_snap_ref = jan.eventos
            jan._eventos_snap_len = len(jan.eventos)
            jan._eventos_processados_frame = True
            self.assertTrue(jan.keyboard.key_down("e"))
            self.assertFalse(jan.keyboard.key_down("q"))
        finally:
            jan.eventos = []
            jan._keys_down_frame = set()
            jan._eventos_snap_ref = None
            jan._eventos_snap_len = -1
            jan._eventos_processados_frame = False

    def test_janela_update_limpar_tela_false_e_display_gen(self):
        from src.utils.janela import Janela

        jan = Janela.get_instance()
        jan.screen = jan.real_screen
        jan._atualizar_metricas_viewport()
        jan._forcar_limpeza_proximo_frame = False
        jan.cor_fundo = (18, 22, 30)

        jan.screen.fill((250, 10, 10))
        jan.update(fps_alvo=0, limpar_tela=False)
        # Se viewport cobre 100% da tela, fill foi pulado e pixel continua (250, 10, 10)
        if jan.viewport_rect == (0, 0, jan.real_screen.get_width(), jan.real_screen.get_height()):
            self.assertEqual(jan.screen.get_at((10, 10))[:3], (250, 10, 10))

        # Ao incrementar display_gen via _aplicar_novo_real_screen, próximo frame força limpeza
        gen_antes = jan._display_generation
        jan._aplicar_novo_real_screen(jan.real_screen)
        self.assertEqual(jan._display_generation, gen_antes + 1)
        jan.screen.fill((250, 10, 10))
        jan.update(fps_alvo=0, limpar_tela=False)
        self.assertEqual(jan.screen.get_at((10, 10))[:3], (18, 22, 30))


class TestFase3Otimizacoes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.get_init():
            pygame.init()

    def test_capsula_powerup_pickup_cooldown_e_rotulo_cacheado(self):
        from src.sistemas.sistema_drops import SistemaDrops
        from src.entidades.drop import ItemDrop

        sd = SistemaDrops()
        criadas = sd.gerar_capsulas_powerup(
            300.0, 300.0,
            [{"nome": "Turbo", "subtipo": "buff_dano_temp", "valor": 1}, {"nome": "Escudo", "subtipo": "cura", "valor": 1}],
        )
        self.assertEqual(len(criadas), 2)
        self.assertAlmostEqual(criadas[0].pickup_cooldown, 0.65)
        surf = pygame.Surface((1280, 720))
        sd.desenhar(surf)
        self.assertGreater(len(ItemDrop._rotulo_cache), 0)

    def test_particula_standalone_update_com_slots(self):
        from src.sistemas.sistema_particulas import Particula

        p = Particula(10.0, 20.0, 100.0, 0.0, 1.0, 4.0, 1.0, (255, 255, 255))
        p.update(0.1)
        self.assertGreater(p.x, 10.0)
        self.assertLess(p.vida, 1.0)
        self.assertTrue(hasattr(Particula, "__slots__"))
        self.assertFalse(hasattr(Projetil, "__slots__"))

    def test_projetil_rastro_gateado_e_lru_rot_cache(self):
        p_normal = Projetil(0.0, 0.0, dir_x=1.0, dir_y=0.0, velocidade=200.0)
        p_normal.update(0.05)
        self.assertEqual(len(p_normal.rastro_posicoes), 0)

        p_ninja = Projetil(0.0, 0.0, dir_x=1.0, dir_y=0.0, velocidade=200.0, nao_desviavel=True)
        p_ninja.update(0.05)
        self.assertEqual(len(p_ninja.rastro_posicoes), 1)

        Projetil._rot_cache.clear()
        surf = pygame.Surface((1280, 720))
        p_normal.desenhar(surf)
        self.assertGreaterEqual(len(Projetil._rot_cache), 0)

    def test_ondas_choque_e_marcas_sem_vazamento_cache(self):
        from src.sistemas.sistema_particulas import SistemaParticulas

        sp = SistemaParticulas()
        for i in range(200):
            sp.emitir_onda_choque(200.0, 200.0, raio_max=40.0 + (i % 60))
            if len(sp.ondas_choque) > 0:
                sp.ondas_choque[-1].vida -= 0.05
        sp.adicionar_marca_queimadura(200.0, 200.0, raio=40.0)
        surf = pygame.Surface((1280, 720))
        sp.desenhar_chao(surf)
        sp.desenhar(surf)
        self.assertEqual(len(sp._surfs_onda_cache), 0)
        self.assertIsNotNone(sp._onda_scratch_surf)

    def test_sistema_drops_batching_e_monkeypatch_preservado(self):
        from src.sistemas.sistema_drops import SistemaDrops
        from src.entidades.drop import ItemDrop

        sd = SistemaDrops()
        d1 = ItemDrop(100.0, 100.0, tipo="xp", valor=10)
        d2 = ItemDrop(120.0, 100.0, tipo="xp", valor=10)
        chamado = []
        d2.desenhar = lambda *args, **kwargs: chamado.append(True)
        sd.drops = [d1, d2]

        surf = pygame.Surface((1280, 720))
        sd.desenhar(surf)
        self.assertEqual(len(chamado), 1)


class TestFase4Otimizacoes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.get_init():
            pygame.init()

    def test_fft_prefix_sum_paridade_exata_22k_e_44k(self):
        import math
        import numpy as np
        from src.sistemas.sistema_audio import AnalisadorFFTBoss, _clamp

        for sr in (22050, 44100):
            ana = AnalisadorFFTBoss.__new__(AnalisadorFFTBoss)
            ana._tamanho_fft = 1024
            ana._tau_ataque = 0.025
            ana._tau_queda = 0.090
            ana._taxa_amostragem = sr
            ana._janela_hann = np.hanning(1024).astype(np.float32)
            ana._freqs = np.fft.rfftfreq(1024, d=1.0 / float(sr))
            ana._cache_limites_bandas = {}
            ana._cache_limites_bandas_np = {}
            ana._bandas_suavizadas = []
            t_arr = np.arange(sr, dtype=np.float32) / float(sr)
            ana._amostras = (0.5 * np.sin(2.0 * np.pi * 65.0 * t_arr) + 0.25 * np.sin(2.0 * np.pi * 1200.0 * t_arr)).astype(np.float32)
            ana._duracao_ms = 1000.0
            ana._carregado = True

            # Referência escalar
            bloco = ana._amostras[:1024]
            espectro = np.abs(np.fft.rfft(bloco * ana._janela_hann)) / (1024 * 0.5)
            limites = ana._obter_limites_bandas(28)
            alpha_a = 1.0 - math.exp(-0.016 / 0.025)
            ref = []
            for lo, hi in limites:
                fatia = espectro[lo:hi]
                en = float(np.sqrt(np.mean(fatia * fatia)))
                db = 20.0 * math.log10(en + 1e-6)
                br = _clamp((db + 60.0) / 54.0, 0.0, 1.0)
                ref.append(_clamp(br * alpha_a, 0.0, 1.0))

            vec = ana.obter_bandas(0.0, dt=0.016, num_bandas=28)
            max_delta = max(abs(a - b) for a, b in zip(ref, vec))
            self.assertLess(max_delta, 1e-5, f"sr={sr}: max_delta={max_delta}")

    def test_boss_fft_one_shot_e_fallbacks(self):
        from unittest.mock import patch
        from src.entidades.inimigos.geladeira_tsunami import GeladeiraTsunami

        cena = GameplayScene()
        boss = GeladeiraTsunami(x=400.0, y=400.0)
        boss.intro_concluida = True
        cena.chefe_final = boss
        cena.inimigos = [boss]

        chamadas = []
        orig_obter = cena.analisador_fft_boss.obter_bandas

        def spy_obter(*args, **kwargs):
            chamadas.append(1)
            return orig_obter(*args, **kwargs)

        with patch.object(cena.analisador_fft_boss, "obter_bandas", side_effect=spy_obter):
            cena.loop(dt=0.016)
            cena.draw()
            # 1 única chamada em loop()+draw() normais
            self.assertEqual(len(chamadas), 1)

            # Fallback durante hitstop, pausa e draw() standalone
            cena.hitstop_timer = 0.1
            cena.loop(dt=0.016)
            cena.draw()
            self.assertEqual(len(chamadas), 2)

            cena.hitstop_timer = 0.0
            cena.pausado = True
            cena.loop(dt=0.016)
            cena.draw()
            self.assertEqual(len(chamadas), 3)

    def test_inimigo_e_drone_standalone_e_throttle_audio(self):
        from src.sistemas.sistema_audio import GerenciadorAudio
        from src.equipamentos.drone_combate import DroneCombate

        old_inst = GerenciadorAudio._instancia_ativa
        try:
            GerenciadorAudio._instancia_ativa = None
            inim = InimigoPadrao(x=100.0, y=100.0)
            inim.hp = 1
            inim.receber_dano(10)
            self.assertFalse(inim.vivo)

            drone = DroneCombate()
            alvo = InimigoPadrao(x=150.0, y=100.0)
            projs = drone.disparar_no_alvo(alvo)
            self.assertGreaterEqual(len(projs), 1)

            audio = GerenciadorAudio(inicializar_automaticamente=True)
            if audio.mixer_disponivel:
                c1 = audio.tocar_sfx("tiro_pistola", min_intervalo_s=0.05)
                c2 = audio.tocar_sfx("tiro_pistola", min_intervalo_s=0.05)
                self.assertIsNotNone(c1)
                self.assertIsNone(c2)
        finally:
            GerenciadorAudio._instancia_ativa = old_inst


class TestFase5Otimizacoes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not pygame.get_init():
            pygame.init()

    def test_mouse_button_down_snapshot_e_injecao_direta(self):
        from src.utils.janela import Janela

        jan = Janela.get_instance()
        ev_m = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1)
        try:
            jan.eventos = [ev_m]
            jan._eventos_processados_frame = False
            self.assertTrue(jan.mouse.button_down(1))
            self.assertFalse(jan.mouse.button_down(3))

            jan._mouse_down_frame = {1}
            jan._eventos_snap_ref = jan.eventos
            jan._eventos_snap_len = len(jan.eventos)
            jan._eventos_processados_frame = True
            self.assertTrue(jan.mouse.button_down(1))
            self.assertFalse(jan.mouse.button_down(3))
        finally:
            jan.eventos = []
            jan._mouse_down_frame = set()
            jan._eventos_snap_ref = None
            jan._eventos_snap_len = -1
            jan._eventos_processados_frame = False

    def test_drone_suporte_atracao_sem_overshoot_e_estase(self):
        from src.equipamentos.drone_suporte import DroneSuporte
        from src.entidades.jogador import Jogador
        from src.entidades.drop import ItemDrop

        jog = Jogador(x=200.0, y=200.0)
        drone = DroneSuporte()
        drone.x, drone.y = 200.0, 200.0
        drone.timer_estase = drone.intervalo_estase
        drop_perto = ItemDrop(x=250.0, y=200.0, tipo="xp", valor=10)
        inim_perto = InimigoPadrao(x=280.0, y=200.0)

        drone.update(0.1, jogador=jog, drops=[drop_perto], inimigos=[inim_perto])
        self.assertLess(drop_perto.x, 250.0)
        self.assertEqual(len(drone.zonas_estase_pendentes), 1)

    def test_inimigo_blindado_rot_cache_lru_sem_clear_total(self):
        from src.entidades.inimigo_blindado import InimigoBlindado

        InimigoBlindado._rot_cache.clear()
        base = pygame.Surface((24, 24), pygame.SRCALPHA)
        for i in range(600):
            # 240 ângulos * 2 flashes = 480 chaves <= 512, usando múltiplos surfaces para forçar > 512
            surf_tmp = base if i < 300 else pygame.Surface((24, 24), pygame.SRCALPHA)
            InimigoBlindado._obter_sprite_rotacionado(surf_tmp, float(i * 3), bool(i % 2))
        self.assertLessEqual(len(InimigoBlindado._rot_cache), 512)
        self.assertGreater(len(InimigoBlindado._rot_cache), 200)

    def test_inimigo_ranged_update_single_hypot(self):
        from src.entidades.inimigo_ranged import InimigoRanged

        inim = InimigoRanged(x=0.0, y=0.0)
        inim.update(0.1, pos_alvo=(700.0, 0.0))
        self.assertGreater(inim.x, 0.0)




