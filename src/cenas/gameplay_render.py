"""
Pipeline de Renderização, Câmera/VSync/Iluminação, HUD In-World e Overlays — Protocolo: Batata
Extraído de GameplayScene como mixin behavior-preserving (GameplayRenderMixin).
"""

from collections import OrderedDict
import math
import os
import random
import pygame
from src.armas.pistola import Pistola
from src.armas.melee import Melee
from src.utils.constantes import (
    LARGURA_TELA, ALTURA_TELA, DASH_COOLDOWN,
    BRANCO, CINZA_FUNDO, VERMELHO_HP, VERDE_CURA,
    AMARELO_XP, AZUL_CIANO, DOURADO, LARANJA_ALERTA, ROXO_ACENTO,
)
from src.utils.fontes import carregar_fonte_sans, carregar_fonte_mono, renderizar_texto_cacheado
from src.utils.math_utils import clamp
from src.sistemas.config_dados import CONFIGURACOES_GAMEPLAY
from src.sistemas.efeitos_combate import ContextoCombate, obter_bandas_vsync_y
from src.utils.traducao import t


def _criar_surf_opaca(size: tuple[int, int], ref_screen=None) -> pygame.Surface:
    """Cria Surface opaca compatível com o formato de pixel de `ref_screen`."""
    if isinstance(ref_screen, pygame.Surface):
        try:
            return pygame.Surface(size, 0, ref_screen)
        except Exception:
            pass
    surf = pygame.Surface(size)
    if pygame.display.get_init() and pygame.display.get_surface() is not None:
        try:
            return surf.convert()
        except pygame.error:
            pass
    return surf


def _criar_surf_alpha(size: tuple[int, int]) -> pygame.Surface:
    """Cria Surface com alpha por pixel aplicando convert_alpha() quando o display existir."""
    surf = pygame.Surface(size, pygame.SRCALPHA)
    if pygame.display.get_init() and pygame.display.get_surface() is not None:
        try:
            return surf.convert_alpha()
        except pygame.error:
            pass
    return surf


_CORES_MIRA_MAP = {
    "ciano": (34, 211, 238),
    "branco": (255, 255, 255),
    "ouro": (251, 191, 36),
    "verde": (74, 222, 128),
    "magenta": (232, 121, 249),
}


def _gerar_surface_mira_alto_contraste(tam_px: int, cor_rgb: tuple[int, int, int]) -> pygame.Surface:
    """Gera retícula nítida com contorno preto espesso + núcleo colorido de alto contraste."""
    tam = max(16, int(tam_px))
    surf = pygame.Surface((tam, tam), pygame.SRCALPHA)
    c = tam // 2
    raio = max(5, int(round(tam * 0.30)))
    ext = max(raio + 3, int(round(tam * 0.44)))
    gap = max(2, raio // 2)
    borda = max(3, int(round(tam * 0.12)))
    traco = max(1, borda - 2)
    # Contorno externo preto em anel e cruz
    pygame.draw.circle(surf, (8, 12, 20, 245), (c, c), raio, width=borda)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        pygame.draw.line(
            surf,
            (8, 12, 20, 245),
            (c + dx * gap, c + dy * gap),
            (c + dx * ext, c + dy * ext),
            width=borda,
        )
    # Núcleo colorido de alto contraste
    pygame.draw.circle(surf, cor_rgb, (c, c), raio, width=traco)
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        pygame.draw.line(
            surf,
            cor_rgb,
            (c + dx * gap, c + dy * gap),
            (c + dx * ext, c + dy * ext),
            width=traco,
        )
    # Ponto central branco com borda preta
    pygame.draw.circle(surf, (8, 12, 20, 255), (c, c), max(2, traco + 1))
    pygame.draw.circle(surf, (255, 255, 255, 255), (c, c), max(1, traco))
    return surf


class GameplayRenderMixin:
    """
    Mixin responsável pelo pipeline de renderização, HUD in-world e overlays
    de pausa, vitória e game over da GameplayScene.
    """

    @staticmethod
    def _obter_viewport_nativo(screen) -> tuple[int, int, int, int, float]:
        """Calcula (ox, oy, vw, vh, scale) a partir do tamanho real da superfície de destino."""
        sw, sh = screen.get_size() if hasattr(screen, "get_size") else (LARGURA_TELA, ALTURA_TELA)
        if sw < 1 or sh < 1:
            return 0, 0, LARGURA_TELA, ALTURA_TELA, 1.0
        scale = min(sw / float(LARGURA_TELA), sh / float(ALTURA_TELA))
        vw = max(1, int(round(LARGURA_TELA * scale)))
        vh = max(1, int(round(ALTURA_TELA * scale)))
        ox = (sw - vw) // 2
        oy = (sh - vh) // 2
        return ox, oy, vw, vh, scale

    def _obter_fonte(self, chave: str, scale: float) -> pygame.font.Font:
        """Retorna fonte em DPI nativo cacheada por (chave, px_size) sem alocação por frame."""
        if abs(scale - 1.0) < 1e-4:
            return self._fontes[chave]
        familia, tam_logico, bold = self._fontes_spec[chave]
        px = max(8, int(round(tam_logico * scale)))
        cache_k = (chave, px)
        cache = self._fontes_nativas_cache
        if cache_k in cache:
            if isinstance(cache, OrderedDict):
                cache.move_to_end(cache_k)
            return cache[cache_k]
        if familia == "mono" or "mono" in str(familia).lower():
            cache[cache_k] = carregar_fonte_mono(px, bold=bold)
        else:
            cache[cache_k] = carregar_fonte_sans(px, bold=bold)
        while len(cache) > 64:
            if isinstance(cache, OrderedDict):
                cache.popitem(last=False)
            else:
                del cache[next(iter(cache))]
        return cache[cache_k]

    def _escalar_surf_nativa(self, surf: pygame.Surface | None, w: int, h: int) -> pygame.Surface | None:
        if surf is None:
            return None
        w = max(1, int(w))
        h = max(1, int(h))
        if surf.get_width() == w and surf.get_height() == h:
            return surf
        cache = getattr(self.janela, "sprite_scale_cache", None) if hasattr(self, "janela") and self.janela else None
        if cache is not None:
            return cache.obter(surf, w, h)
        return pygame.transform.scale(surf, (w, h))

    @staticmethod
    def _cor_wireframe_projetil(proj) -> tuple[int, int, int]:
        """Resolve a cor distinta da linha wireframe para tiros normais e especiais."""
        if getattr(proj, "nao_desviavel", False):
            return (232, 121, 249)  # Shuriken Ninja (magenta não-desviável)
        if getattr(proj, "eh_impressora", False):
            return (255, 110, 40)   # Núcleo de Sobrecarga da Impressora
        if getattr(proj, "nao_parriavel", False):
            return (255, 55, 75)    # Míssil industrial não-parriável
        if getattr(proj, "criogenico", False):
            return (125, 240, 255)  # Projétil criogênico (Boss)
        if getattr(proj, "refletido_parry", False) or getattr(proj, "parried", False):
            return (80, 255, 220)   # Projétil aparado por Parry
        if getattr(proj, "explosivo", False):
            return (255, 195, 45) if getattr(proj, "fragmentar", False) else (255, 135, 35)
        if getattr(proj, "sobrecarregado", False):
            return (56, 189, 248)   # 4º tiro sobrecarregado
        if getattr(proj, "superaquecido", False) or getattr(proj, "perfurante", False):
            return (250, 204, 21)   # Superaquecido / Perfurante
        if getattr(proj, "homing_ativo", False):
            return (192, 132, 252)  # Teleguiado
        if getattr(proj, "dono", "jogador") == "inimigo":
            return (244, 63, 94)    # Tiro inimigo comum
        cor_p = getattr(proj, "cor", None)
        if isinstance(cor_p, (tuple, list)) and len(cor_p) >= 3:
            return (int(cor_p[0]), int(cor_p[1]), int(cor_p[2]))
        return (210, 245, 255)      # Tiro jogador comum

    def _desenhar_wireframe_drops(self, world_surf: pygame.Surface) -> None:
        cores_drop = {
            "xp": (250, 204, 21),
            "cura": (74, 222, 128),
            "arma": (56, 189, 248),
            "equipamento": (34, 211, 238),
            "overclock": (249, 115, 22),
            "powerup": (232, 121, 249),
            "micro_sucata": (253, 224, 71),
        }
        for dr in getattr(self.sistema_drops, "drops", []):
            if not getattr(dr, "ativo", True):
                continue
            dx = int(round(self.camera.transform_x(dr.x)))
            dy = int(round(self.camera.transform_y(dr.y)))
            dw = max(6, int(round(getattr(dr, "largura", 14))))
            dh = max(6, int(round(getattr(dr, "altura", 14))))
            cor = cores_drop.get(getattr(dr, "tipo", "xp"), (220, 220, 220))
            cx = dx + dw // 2
            cy = dy + dh // 2
            pts = [(cx, dy), (dx + dw, cy), (cx, dy + dh), (dx, cy)]
            pygame.draw.polygon(world_surf, cor, pts, width=1)

    def _desenhar_wireframe_inimigo(self, world_surf: pygame.Surface, inim) -> None:
        ix = int(round(self.camera.transform_x(inim.x)))
        iy = int(round(self.camera.transform_y(inim.y)))
        iw = max(8, int(round(getattr(inim, "largura", 24))))
        ih = max(8, int(round(getattr(inim, "altura", 24))))
        if getattr(inim, "is_boss", False):
            cor = (244, 63, 94)
            esp = 2
        elif getattr(inim, "is_elite", False):
            cor = (250, 204, 21)
            esp = 2
        elif getattr(inim, "is_ninja", False):
            cor = (232, 121, 249)
            esp = 2
        elif getattr(inim, "em_fase", False):
            cor = (90, 120, 145)
            esp = 1
        elif "impressora" in type(inim).__name__.lower():
            cor = (255, 130, 50)
            esp = 1
        elif "blindado" in type(inim).__name__.lower():
            cor = (148, 163, 184)
            esp = 2
        else:
            cor = (34, 211, 238)
            esp = 1
        pygame.draw.rect(world_surf, cor, (ix, iy, iw, ih), width=esp)
        hp = float(getattr(inim, "hp", 1))
        hp_max = max(1.0, float(getattr(inim, "hp_max", hp)))
        if hp < hp_max:
            frac = max(0.0, min(1.0, hp / hp_max))
            pygame.draw.line(world_surf, (60, 75, 90), (ix, iy - 5), (ix + iw, iy - 5), width=2)
            pygame.draw.line(world_surf, cor, (ix, iy - 5), (ix + int(round(iw * frac)), iy - 5), width=2)

    def _desenhar_wireframe_jogador(self, world_surf: pygame.Surface, cx_mundo: float, cy_mundo: float) -> None:
        if not getattr(self.jogador, "vivo", True):
            return
        jx = int(round(self.camera.transform_x(self.jogador.x)))
        jy = int(round(self.camera.transform_y(self.jogador.y)))
        jw = max(10, int(round(getattr(self.jogador, "largura", 32))))
        jh = max(10, int(round(getattr(self.jogador, "altura", 32))))
        em_dash = float(getattr(self.jogador, "dash_timer", 0.0)) > 0.0
        cor_j = (255, 255, 255) if em_dash else (56, 189, 248)
        pygame.draw.rect(world_surf, cor_j, (jx, jy, jw, jh), width=2)
        cx_t = int(round(self.camera.transform_x(cx_mundo)))
        cy_t = int(round(self.camera.transform_y(cy_mundo)))
        ang = float(getattr(self.jogador, "aim_angle", 0.0))
        pygame.draw.line(
            world_surf,
            cor_j,
            (cx_t, cy_t),
            (int(round(cx_t + math.cos(ang) * (jw * 0.7))), int(round(cy_t + math.sin(ang) * (jh * 0.7)))),
            width=2,
        )
        for dr in getattr(self.jogador, "drones", []):
            if not getattr(dr, "ativo", True):
                continue
            dx = int(round(self.camera.transform_x(dr.x)))
            dy = int(round(self.camera.transform_y(dr.y)))
            dw = max(8, int(round(getattr(dr, "largura", 20))))
            dh = max(8, int(round(getattr(dr, "altura", 20))))
            tipo_dr = str(getattr(dr, "tipo", "")).lower()
            cor_d = (74, 222, 128) if "cura" in tipo_dr else ((244, 63, 94) if "combate" in tipo_dr else (56, 189, 248))
            pygame.draw.rect(world_surf, cor_d, (dx, dy, dw, dh), width=1)

    def _desenhar_wireframe_projetil(self, world_surf: pygame.Surface, proj) -> None:
        px = int(round(self.camera.transform_x(proj.x)))
        py = int(round(self.camera.transform_y(proj.y)))
        pw = max(4, int(round(getattr(proj, "largura", 8))))
        ph = max(4, int(round(getattr(proj, "altura", 8))))
        cor = self._cor_wireframe_projetil(proj)
        cx = px + pw // 2
        cy = py + ph // 2
        if getattr(proj, "nao_desviavel", False) or getattr(proj, "explosivo", False):
            pygame.draw.rect(world_surf, cor, (px, py, pw, ph), width=2)
            pygame.draw.line(world_surf, cor, (px, py), (px + pw, py + ph), width=1)
            pygame.draw.line(world_surf, cor, (px + pw, py), (px, py + ph), width=1)
        elif getattr(proj, "eh_impressora", False) or getattr(proj, "criogenico", False):
            r = max(3, min(pw, ph) // 2)
            pygame.draw.rect(world_surf, cor, (px, py, pw, ph), width=1)
            pygame.draw.circle(world_surf, cor, (cx, cy), r, width=2)
        else:
            pygame.draw.rect(world_surf, cor, (px, py, pw, ph), width=2)

    def draw(self):
        screen = self.janela.screen
        self._carregar_assets_cenario()
        ox, oy, vw, vh, scale = self._obter_viewport_nativo(screen)
        scr_w, scr_h = screen.get_size() if hasattr(screen, "get_size") else (LARGURA_TELA, ALTURA_TELA)

        disp_gen = getattr(self.janela, "_display_generation", 0) if hasattr(self, "janela") and self.janela else 0
        if isinstance(screen, pygame.Surface):
            screen_fmt = (disp_gen, screen.get_bitsize(), screen.get_masks())
        else:
            screen_fmt = (disp_gen, None, None)
        if getattr(self, "_render_buffers_fmt", None) != screen_fmt:
            self._zoom75_surf = None
            self._world_canvas_surf = None
            self._world_scaled_surf = None
            self._vsync_strip_surf = None
            self._inv_surf = None
            self._motion_blur_surf = None
            self._fog_surf = None
            self._overlay_surf = None
            self._hud_stats_pill_surf = None
            self._piso_baked_surf = None
            self._piso_baked_key = None
            if hasattr(self, "_zoom_crop_cache"):
                self._zoom_crop_cache.clear()
            if hasattr(self, "_res_surf_cache"):
                self._res_surf_cache.clear()
            self._render_buffers_fmt = screen_fmt

        # Propagação da flag graficos_qualidade == "baixa"
        baixa_qualidade = (str(self.config_sistema.obter_valor("graficos_qualidade")).lower() == "baixa") if hasattr(self, "config_sistema") and self.config_sistema else False
        if hasattr(self, "janela") and self.janela:
            self.janela.low_graphics = baixa_qualidade
        if hasattr(self, "sistema_particulas") and self.sistema_particulas:
            self.sistema_particulas.low_graphics = baixa_qualidade

        mods = self.config_sistema.obter_modificadores() if hasattr(self, "config_sistema") and self.config_sistema else None
        modo_wireframe = bool(getattr(mods, "modo_wireframe", False)) if mods is not None else False
        if hasattr(self, "_sincronizar_hitboxes_wireframe"):
            self._sincronizar_hitboxes_wireframe(mods)

        # =========================================================================
        # CAMADA 1: ESPAÇO DO MUNDO (TRANSFORMADO PELA CÂMERA, COM SUPORTE A DPI NATIVO E ZOOM 75%)
        # =========================================================================
        val_zoom = str(self.config_sistema.obter_valor("zoom")) if hasattr(self, "config_sistema") and self.config_sistema else "100%"
        cam_orig_x = self.camera.x
        cam_orig_y = self.camera.y
        cam_orig_w = getattr(self.camera, "largura", LARGURA_TELA)
        cam_orig_h = getattr(self.camera, "altura", ALTURA_TELA)
        jan_orig_w = getattr(self.janela, "largura", LARGURA_TELA)
        jan_orig_h = getattr(self.janela, "altura", ALTURA_TELA)

        precisa_canvas_mundo = (val_zoom == "75%") or (vw != LARGURA_TELA) or (vh != ALTURA_TELA) or (ox != 0) or (oy != 0)
        if val_zoom == "75%":
            view_w, view_h, cam_base_x, cam_base_y = self._obter_viewport_zoom75()
            if self._zoom75_surf is None or self._zoom75_surf.get_size() != (view_w, view_h):
                self._zoom75_surf = _criar_surf_opaca((view_w, view_h), screen)
            world_surf = self._zoom75_surf
            self.camera.x = cam_base_x
            self.camera.y = cam_base_y
            self.camera.largura = view_w
            self.camera.altura = view_h
            self.janela.screen = world_surf
            self.janela.largura = view_w
            self.janela.altura = view_h
        elif precisa_canvas_mundo:
            view_w, view_h = LARGURA_TELA, ALTURA_TELA
            if self._world_canvas_surf is None or self._world_canvas_surf.get_size() != (LARGURA_TELA, ALTURA_TELA):
                self._world_canvas_surf = _criar_surf_opaca((LARGURA_TELA, ALTURA_TELA), screen)
            world_surf = self._world_canvas_surf
            self.janela.screen = world_surf
        else:
            view_w, view_h = LARGURA_TELA, ALTURA_TELA
            world_surf = screen

        # Screen Shake: aplica jitter temporário à câmera durante renderização do mundo
        if self.shake_timer > 0.0 and self.shake_intensidade > 0.0:
            self.camera.x += random.uniform(-self.shake_intensidade, self.shake_intensidade)
            self.camera.y += random.uniform(-self.shake_intensidade, self.shake_intensidade)

        # Renderização do piso pré-assado clipado aos limites da arena (ou grade técnica em wireframe / baixa qualidade)
        tile_tam = 64 if modo_wireframe else 32
        piso_key = (
            view_w, view_h, tile_tam, modo_wireframe, baixa_qualidade,
            id(self._tile_piso) if (not baixa_qualidade and not modo_wireframe) else 0,
            screen_fmt,
        )
        if getattr(self, "_piso_baked_key", None) != piso_key or getattr(self, "_piso_baked_surf", None) is None:
            bw_piso = view_w + tile_tam * 2
            bh_piso = view_h + tile_tam * 2
            baked = _criar_surf_opaca((bw_piso, bh_piso), world_surf)
            baked.fill((8, 12, 18) if modo_wireframe else CINZA_FUNDO)
            if self._tile_piso is not None and not baixa_qualidade and not modo_wireframe:
                for bx in range(0, bw_piso, tile_tam):
                    for by in range(0, bh_piso, tile_tam):
                        baked.blit(self._tile_piso, (bx, by))
            else:
                cor_grade = (20, 58, 72) if modo_wireframe else (28, 32, 42)
                for bx in range(0, bw_piso, tile_tam):
                    for by in range(0, bh_piso, tile_tam):
                        pygame.draw.rect(baked, cor_grade, (bx, by, tile_tam, tile_tam), 1)
            self._piso_baked_surf = baked
            self._piso_baked_key = piso_key

        cam_ix = int(math.floor(self.camera.x))
        cam_iy = int(math.floor(self.camera.y))
        max_fx = (int(self.largura_arena) // tile_tam) * tile_tam
        max_fy = (int(self.altura_arena) // tile_tam) * tile_tam
        dst_x0 = max(0, -cam_ix)
        dst_y0 = max(0, -cam_iy)
        dst_x1 = min(view_w, max_fx - cam_ix)
        dst_y1 = min(view_h, max_fy - cam_iy)

        if dst_x0 > 0 or dst_y0 > 0 or dst_x1 < view_w or dst_y1 < view_h:
            world_surf.fill((8, 12, 18) if modo_wireframe else CINZA_FUNDO)

        if dst_x1 > dst_x0 and dst_y1 > dst_y0:
            src_x = (cam_ix + dst_x0) % tile_tam
            src_y = (cam_iy + dst_y0) % tile_tam
            world_surf.blit(
                self._piso_baked_surf,
                (dst_x0, dst_y0),
                area=pygame.Rect(src_x, src_y, dst_x1 - dst_x0, dst_y1 - dst_y0),
            )

        # Linhas delimitadoras da arena
        borda_x0 = self.camera.transform_x(0)
        borda_y0 = self.camera.transform_y(0)
        pygame.draw.rect(world_surf, AZUL_CIANO, (borda_x0, borda_y0, self.largura_arena, self.altura_arena), width=3)

        # Decais persistentes no piso (cápsulas de latão e marcas de queimadura) abaixo das entidades
        if hasattr(self.sistema_particulas, "desenhar_chao"):
            self.sistema_particulas.desenhar_chao(world_surf, cam_x=self.camera.x, cam_y=self.camera.y, scale=1.0)

        # Posição virtual do cursor do mouse em coordenadas de mundo (respeitando keybinds e zoom)
        val_keybinds_draw = str(self.config_sistema.obter_valor("keybinds")).lower() if hasattr(self, "config_sistema") and self.config_sistema else "padrao"
        cx_mundo = self.jogador.x + self.jogador.largura / 2.0
        cy_mundo = self.jogador.y + self.jogador.altura / 2.0
        if val_keybinds_draw == "uma_mao":
            dir_mov_d = getattr(self.jogador, "dir_movimento", (0.0, -1.0))
            dmx, dmy = float(dir_mov_d[0]), float(dir_mov_d[1])
            if dmx == 0.0 and dmy == 0.0:
                dmx, dmy = 0.0, -1.0
            mouse_mundo_x = cx_mundo + dmx * 160.0
            mouse_mundo_y = cy_mundo + dmy * 160.0
        else:
            try:
                mx, my = self.mouse.get_position()
                if val_keybinds_draw == "pesadelo":
                    my = ALTURA_TELA - my
            except Exception:
                mx, my = (LARGURA_TELA / 2.0, ALTURA_TELA / 2.0)
            # Restaura temporariamente camera.x/y base para _obter_mouse_mundo
            _cur_cx, _cur_cy = self.camera.x, self.camera.y
            self.camera.x, self.camera.y = cam_orig_x, cam_orig_y
            mouse_mundo_x, mouse_mundo_y = self._obter_mouse_mundo(mx, my)
            self.camera.x, self.camera.y = _cur_cx, _cur_cy

        # Indicador de alcance Melee quando empunhada (Antes do golpe - Cone direcional)
        arma_ativa = self.jogador.obter_arma_ativa()
        if (isinstance(arma_ativa, Melee) or getattr(arma_ativa, "slot", None) == 1) and self.jogador.vivo:
            raio = getattr(arma_ativa, "alcance", 84.0)
            arco = getattr(arma_ativa, "arco_graus", 45.0)
            cx_tela = int(self.camera.transform_x(cx_mundo))
            cy_tela = int(self.camera.transform_y(cy_mundo))

            ang_centro = math.atan2(mouse_mundo_y - cy_mundo, mouse_mundo_x - cx_mundo)
            meio_arco = math.radians(arco / 2.0)

            surf_dim = int(raio * 2 + 16)
            if surf_dim not in self._melee_surf_cache:
                self._melee_surf_cache[surf_dim] = pygame.Surface((surf_dim, surf_dim), pygame.SRCALPHA)
            surf_alcance = self._melee_surf_cache[surf_dim]
            surf_alcance.fill((0, 0, 0, 0))
            s_cx = surf_dim // 2
            s_cy = surf_dim // 2

            pontos_setor = [(s_cx, s_cy)]
            num_seg = 12
            for step in range(num_seg + 1):
                ang = ang_centro - meio_arco + (2.0 * meio_arco * step / num_seg)
                px = s_cx + math.cos(ang) * raio
                py = s_cy + math.sin(ang) * raio
                pontos_setor.append((px, py))

            pygame.draw.polygon(surf_alcance, (0, 220, 255, 25), pontos_setor)
            pygame.draw.polygon(surf_alcance, (0, 220, 255, 80), pontos_setor, width=1)
            world_surf.blit(surf_alcance, (cx_tela - s_cx, cy_tela - s_cy))

        # Efeitos visuais de golpe Melee (Depois / Durante o golpe - Slash Fan)
        for ef in self.efeitos_melee:
            raio_base = ef["alcance"]
            arco = ef.get("arco_graus", 45.0)
            ang_centro = ef.get("angulo", 0.0)
            cx_tela = int(self.camera.transform_x(ef["x"]))
            cy_tela = int(self.camera.transform_y(ef["y"]))

            progresso = 1.0 - max(0.0, ef["tempo"] / ef["tempo_total"])
            alpha = int(240 * (1.0 - progresso))
            raio_atual = raio_base * (0.4 + 0.6 * progresso)
            meio_arco = math.radians(arco / 2.0)

            surf_dim = int(raio_base * 2 + 16)
            if surf_dim not in self._melee_surf_cache:
                self._melee_surf_cache[surf_dim] = pygame.Surface((surf_dim, surf_dim), pygame.SRCALPHA)
            surf_golpe = self._melee_surf_cache[surf_dim]
            surf_golpe.fill((0, 0, 0, 0))
            s_cx = surf_dim // 2
            s_cy = surf_dim // 2

            pontos_fan = [(s_cx, s_cy)]
            num_seg = 12
            for step in range(num_seg + 1):
                ang = ang_centro - meio_arco + (2.0 * meio_arco * step / num_seg)
                px = s_cx + math.cos(ang) * raio_atual
                py = s_cy + math.sin(ang) * raio_atual
                pontos_fan.append((px, py))

            pygame.draw.polygon(surf_golpe, (255, 215, 0, alpha // 3), pontos_fan)
            pygame.draw.polygon(surf_golpe, (255, 255, 255, alpha), pontos_fan, width=2)
            world_surf.blit(surf_golpe, (cx_tela - s_cx, cy_tela - s_cy))

        # Zonas de Efeito no Piso (Poças de Gelo, Zonas de Estase, Zonas de Fogo, Trilhas de Plasma, Aura de Cura e Lasers)
        for pg in self.pocas_gelo:
            px_t = int(self.camera.transform_x(pg["x"]))
            py_t = int(self.camera.transform_y(pg["y"]))
            r_pg = int(pg["raio"])
            pygame.draw.circle(world_surf, (45, 110, 165), (px_t, py_t), r_pg)
            pygame.draw.circle(world_surf, (130, 220, 255), (px_t, py_t), r_pg, width=2)

        for ze in self.zonas_estase:
            zx_t = int(self.camera.transform_x(ze["x"]))
            zy_t = int(self.camera.transform_y(ze["y"]))
            r_ze = int(ze["raio"])
            pygame.draw.circle(world_surf, (20, 75, 120), (zx_t, zy_t), r_ze, width=2)
            pygame.draw.circle(world_surf, (56, 189, 248), (zx_t, zy_t), max(4, int(r_ze * 0.65)), width=1)

        for zf in self.zonas_fogo:
            fx_t = int(self.camera.transform_x(zf["x"]))
            fy_t = int(self.camera.transform_y(zf["y"]))
            r_zf = int(zf["raio"])
            pygame.draw.circle(world_surf, (95, 32, 12), (fx_t, fy_t), r_zf)
            pygame.draw.circle(world_surf, (255, 115, 25), (fx_t, fy_t), r_zf, width=2)

        # Estados visuais de EfeitoDashRastro (zonas de fogo, vórtices de vácuo, subprocesso pendente e feixe de stun)
        efeito_dash = (
            self.efeitos_combate._mapa_efeitos.get("dash_rastro")
            if getattr(self, "efeitos_combate", None) is not None and hasattr(self.efeitos_combate, "_mapa_efeitos")
            else None
        )
        if efeito_dash is not None:
            for zf_d in getattr(efeito_dash, "zonas_fogo", []):
                fx_d = int(self.camera.transform_x(zf_d["x"]))
                fy_d = int(self.camera.transform_y(zf_d["y"]))
                r_zfd = max(8, int(zf_d.get("raio", 48.0)))
                pygame.draw.circle(world_surf, (115, 36, 12), (fx_d, fy_d), r_zfd)
                pygame.draw.circle(world_surf, (255, 130, 30), (fx_d, fy_d), r_zfd, width=2)
                pygame.draw.circle(world_surf, (255, 210, 80), (fx_d, fy_d), max(4, r_zfd // 2), width=1)

            for vv in getattr(efeito_dash, "vortices_vacuo", []):
                vx_d = int(self.camera.transform_x(vv["x"]))
                vy_d = int(self.camera.transform_y(vv["y"]))
                r_vv = max(12, int(vv.get("raio", 180.0)))
                fase_vv = float(vv.get("tempo", 0.0)) * 8.0
                pygame.draw.circle(world_surf, (34, 211, 238), (vx_d, vy_d), r_vv, width=1)
                pygame.draw.circle(world_surf, (125, 240, 255), (vx_d, vy_d), max(8, int(r_vv * 0.55)), width=2)
                for seg_v in range(3):
                    ang_v0 = fase_vv + seg_v * (2.0 * math.pi / 3.0)
                    r_esp = max(10, int(r_vv * (0.35 + 0.2 * seg_v)))
                    rect_esp = pygame.Rect(vx_d - r_esp, vy_d - r_esp, r_esp * 2, r_esp * 2)
                    pygame.draw.arc(world_surf, (56, 189, 248), rect_esp, ang_v0, ang_v0 + 1.4, width=2)

            for sp in getattr(efeito_dash, "subprocessos_pendentes", []):
                ox_s = int(self.camera.transform_x(sp["origem"][0]))
                oy_s = int(self.camera.transform_y(sp["origem"][1]))
                if getattr(self, "jogador", None) is not None:
                    alvo_x = float(self.jogador.x) + float(getattr(self.jogador, "largura", 32)) * 0.5
                    alvo_y = float(self.jogador.y) + float(getattr(self.jogador, "altura", 32)) * 0.5
                else:
                    alvo_x, alvo_y = sp["destino"]
                dx_s = int(self.camera.transform_x(alvo_x))
                dy_s = int(self.camera.transform_y(alvo_y))
                frac_sp = max(0.0, min(1.0, float(sp.get("tempo", 0.0)) / 0.75))
                pygame.draw.line(world_surf, (56, 189, 248), (ox_s, oy_s), (dx_s, dy_s), width=1)
                pygame.draw.circle(world_surf, (125, 240, 255), (ox_s, oy_s), 12, width=1)
                rect_sp = pygame.Rect(ox_s - 16, oy_s - 16, 32, 32)
                pygame.draw.arc(world_surf, (250, 204, 21), rect_sp, 0.0, max(0.1, 2.0 * math.pi * frac_sp), width=2)

            for fx_sp in getattr(efeito_dash, "feixes_subprocesso", []):
                ox_f = int(self.camera.transform_x(fx_sp["origem"][0]))
                oy_f = int(self.camera.transform_y(fx_sp["origem"][1]))
                dx_f = int(self.camera.transform_x(fx_sp["destino"][0]))
                dy_f = int(self.camera.transform_y(fx_sp["destino"][1]))
                dur_f = max(0.01, float(fx_sp.get("duracao", 0.35)))
                ratio_f = max(0.0, min(1.0, float(fx_sp.get("tempo", 0.0)) / dur_f))
                w_fx = max(3, int(round(10 * ratio_f)))
                pygame.draw.line(world_surf, (56, 189, 248), (ox_f, oy_f), (dx_f, dy_f), width=w_fx)
                pygame.draw.line(world_surf, (255, 255, 255), (ox_f, oy_f), (dx_f, dy_f), width=max(1, w_fx // 2))
                pygame.draw.circle(world_surf, (125, 240, 255), (dx_f, dy_f), max(4, int(round(12 * ratio_f))), width=2)

        for tp in self.trilhas_plasma:
            tx1 = int(self.camera.transform_x(tp["x1"]))
            ty1 = int(self.camera.transform_y(tp["y1"]))
            tx2 = int(self.camera.transform_x(tp["x2"]))
            ty2 = int(self.camera.transform_y(tp["y2"]))
            ratio = max(0.0, min(1.0, tp["tempo"] / max(0.01, tp["tempo_max"])))
            w_outer = max(2, int(round(7 * ratio)))
            w_core = max(1, int(round(3 * ratio)))
            pygame.draw.line(world_surf, (34, 211, 238), (tx1, ty1), (tx2, ty2), width=w_outer)
            pygame.draw.line(world_surf, (255, 255, 255), (tx1, ty1), (tx2, ty2), width=w_core)
            pygame.draw.circle(world_surf, (34, 211, 238), (tx1, ty1), max(3, int(8 * ratio)))

        # Aura circular sob a Batata ao receber pulso de cura (Opção C)
        if self.aura_cura_timer > 0.0 and self.jogador.vivo:
            cx_ac = int(self.camera.transform_x(cx_mundo))
            cy_ac = int(self.camera.transform_y(self.jogador.y + self.jogador.altura - 3))
            r_ac = int(16 + (0.65 - self.aura_cura_timer) * 18.0)
            pygame.draw.ellipse(world_surf, (74, 222, 128), (cx_ac - r_ac, cy_ac - r_ac // 2, r_ac * 2, max(6, r_ac)), width=2)

        # Feixe verde do Drone de Cura e Mira Laser pontilhada do Drone de Combate (Opção C)
        for dr_v in getattr(self.jogador, "drones", []):
            if not getattr(dr_v, "ativo", False):
                continue
            dcx_t = int(self.camera.transform_x(dr_v.x + dr_v.largura / 2.0))
            dcy_t = int(self.camera.transform_y(dr_v.y + dr_v.altura / 2.0))
            if getattr(dr_v, "feixe_cura_timer", 0.0) > 0.0:
                jcx_t = int(self.camera.transform_x(cx_mundo))
                jcy_t = int(self.camera.transform_y(cy_mundo))
                pygame.draw.line(world_surf, (74, 222, 128), (dcx_t, dcy_t), (jcx_t, jcy_t), width=3)
                pygame.draw.line(world_surf, (220, 255, 230), (dcx_t, dcy_t), (jcx_t, jcy_t), width=1)
            alv_d = getattr(dr_v, "alvo_atual", None)
            if alv_d is not None and getattr(alv_d, "vivo", False):
                acx_t = int(self.camera.transform_x(alv_d.x + getattr(alv_d, "largura", 28) / 2.0))
                acy_t = int(self.camera.transform_y(alv_d.y + getattr(alv_d, "altura", 28) / 2.0))
                for s_pt in range(0, 7, 2):
                    f1 = s_pt / 7.0
                    f2 = (s_pt + 1) / 7.0
                    p1 = (int(dcx_t + (acx_t - dcx_t) * f1), int(dcy_t + (acy_t - dcy_t) * f1))
                    p2 = (int(dcx_t + (acx_t - dcx_t) * f2), int(dcy_t + (acy_t - dcy_t) * f2))
                    pygame.draw.line(world_surf, (244, 63, 94), p1, p2, width=1)

        # Drops de itens e gemas de XP no chão da arena (pausando pisca durante Boss)
        is_boss_lutando_draw = (self.chefe_final is not None and self.chefe_final.vivo)
        if modo_wireframe:
            self._desenhar_wireframe_drops(world_surf)
            for inimigo in self.inimigos:
                if getattr(inimigo, "vivo", True):
                    self._desenhar_wireframe_inimigo(world_surf, inimigo)
            self._desenhar_wireframe_jogador(world_surf, cx_mundo, cy_mundo)
        else:
            self.sistema_drops.desenhar(self.janela, self.camera, pausar_despawn=is_boss_lutando_draw)

            # Inimigos
            for inimigo in self.inimigos:
                inimigo.desenhar(self.janela, self.camera)

            # Jogador
            self.jogador.desenhar(self.janela, self.camera)

        # Brilho ciano pulsante no cano quando Slot 2 (Pistola) está com 4º tiro sobrecarregado pronto
        if self.jogador.vivo and getattr(self.jogador, "slot_ativo", 0) == 2 and isinstance(arma_ativa, Pistola) and getattr(arma_ativa, "esta_carregada", False):
            ang_cano = float(getattr(self.jogador, "aim_angle", math.atan2(mouse_mundo_y - cy_mundo, mouse_mundo_x - cx_mundo)))
            bx_t = int(round(self.camera.transform_x(cx_mundo + math.cos(ang_cano) * 20.0)))
            by_t = int(round(self.camera.transform_y(cy_mundo + math.sin(ang_cano) * 20.0)))
            pulso_cano = 0.5 + 0.5 * math.sin(pygame.time.get_ticks() * 0.015) if pygame.display.get_init() else 1.0
            r_glow = int(round(5 + pulso_cano * 4))
            pygame.draw.circle(world_surf, (56, 189, 248), (bx_t, by_t), r_glow, width=2)
            pygame.draw.circle(world_surf, (220, 250, 255), (bx_t, by_t), max(2, r_glow // 2))

        # Projéteis (tiros do jogador primeiro; projéteis inimigos sempre acima de inimigos, Boss e jogador)
        if modo_wireframe:
            for proj in self.projeteis:
                if getattr(proj, "dono", "jogador") != "inimigo":
                    self._desenhar_wireframe_projetil(world_surf, proj)
            for proj in self.projeteis:
                if getattr(proj, "dono", "jogador") == "inimigo":
                    self._desenhar_wireframe_projetil(world_surf, proj)
        else:
            for proj in self.projeteis:
                if getattr(proj, "dono", "jogador") != "inimigo":
                    proj.desenhar(self.janela, self.camera)
            for proj in self.projeteis:
                if getattr(proj, "dono", "jogador") == "inimigo":
                    proj.desenhar(self.janela, self.camera)

        # Partículas de combate (faíscas, ondas de choque, bursts e detritos)
        self.sistema_particulas.desenhar(self.janela, self.camera)

        # Hologramas (sombra_espelho / clone_agro)
        for holo in getattr(self, "hologramas", []):
            if hasattr(holo, "desenhar"):
                holo.desenhar(world_surf, self.camera)

        # Arma contínua: Rifle de Arco (feixe elétrico travado em feixe_destino)
        arma_cont = self.jogador.obter_arma_ativa() if (self.jogador.vivo and hasattr(self.jogador, "obter_arma_ativa")) else None
        if arma_cont is not None and getattr(arma_cont, "eh_continua", False):
            eh_arco = "arco" in str(getattr(arma_cont, "id_arma", "")).lower() or "rifle_arco" in str(type(arma_cont).__name__).lower()
            if eh_arco and getattr(arma_cont, "feixe_ativo", False):
                orig_w = getattr(
                    arma_cont,
                    "feixe_origem",
                    (self.jogador.x + self.jogador.largura / 2.0, self.jogador.y + self.jogador.altura / 2.0),
                )
                ox_c = self.camera.transform_x(orig_w[0])
                oy_c = self.camera.transform_y(orig_w[1])
                dest_w = getattr(arma_cont, "feixe_destino", None)
                if dest_w is not None:
                    dx_c = self.camera.transform_x(dest_w[0])
                    dy_c = self.camera.transform_y(dest_w[1])
                else:
                    ang_c = float(getattr(self.jogador, "aim_angle", 0.0))
                    alc = float(getattr(arma_cont, "alcance", 380.0))
                    dx_c = ox_c + math.cos(ang_c) * alc
                    dy_c = oy_c + math.sin(ang_c) * alc
                vx_f = dx_c - ox_c
                vy_f = dy_c - oy_c
                comp_f = math.hypot(vx_f, vy_f)
                nx_f = -vy_f / comp_f if comp_f > 1e-6 else 0.0
                ny_f = vx_f / comp_f if comp_f > 1e-6 else 0.0
                pts = [(int(ox_c), int(oy_c))]
                tick_arco = int(self.tempo_sobrevivencia * 90)
                num_segs = 6
                for seg in range(1, num_segs):
                    frac = seg / float(num_segs)
                    jitter = (((seg * 13 + tick_arco) % 13) - 6) * 1.3
                    px_b = ox_c + vx_f * frac + nx_f * jitter
                    py_b = oy_c + vy_f * frac + ny_f * jitter
                    pts.append((int(px_b), int(py_b)))
                pts.append((int(dx_c), int(dy_c)))
                pygame.draw.lines(world_surf, (56, 189, 248), False, pts, width=5)
                pygame.draw.lines(world_surf, (224, 248, 255), False, pts, width=2)
                # Faíscas de impacto no destino travado
                ix_d, iy_d = int(dx_c), int(dy_c)
                pygame.draw.circle(world_surf, (56, 189, 248), (ix_d, iy_d), 6, width=2)
                pygame.draw.circle(world_surf, (224, 248, 255), (ix_d, iy_d), 3)
                for sp_i in range(4):
                    sp_ang = (tick_arco * 0.25) + sp_i * (math.pi * 0.5)
                    sp_r = 8 + ((tick_arco + sp_i * 3) % 5)
                    pygame.draw.line(
                        world_surf,
                        (224, 248, 255),
                        (ix_d, iy_d),
                        (int(ix_d + math.cos(sp_ang) * sp_r), int(iy_d + math.sin(sp_ang) * sp_r)),
                        width=1,
                    )
            else:
                eh_chamas = "chamas" in str(getattr(arma_cont, "id_arma", "")).lower() or "chamas" in str(type(arma_cont).__name__).lower()
                if eh_chamas and getattr(arma_cont, "fluxo_ativo", False):
                    orig_c = getattr(
                        arma_cont,
                        "fluxo_origem",
                        (self.jogador.x + self.jogador.largura / 2.0, self.jogador.y + self.jogador.altura / 2.0),
                    )
                    ox_c = self.camera.transform_x(orig_c[0])
                    oy_c = self.camera.transform_y(orig_c[1])
                    ang_c = float(getattr(arma_cont, "fluxo_angulo", getattr(self.jogador, "aim_angle", 0.0)))
                    alc_c = float(getattr(arma_cont, "fluxo_alcance", getattr(arma_cont, "alcance", 195.0)))
                    meio_arco = math.radians(float(getattr(arma_cont, "arco_graus", 55.0)) * 0.5)
                    raio_buf = int(math.ceil(alc_c)) + 8
                    diam_buf = raio_buf * 2
                    surf_cone = getattr(self, "_surf_cone_chama", None)
                    if surf_cone is None or surf_cone.get_width() < diam_buf:
                        surf_cone = pygame.Surface((diam_buf, diam_buf), pygame.SRCALPHA)
                        self._surf_cone_chama = surf_cone
                    surf_cone.fill((0, 0, 0, 0))
                    cx_b = surf_cone.get_width() // 2
                    cy_b = surf_cone.get_height() // 2
                    pts_cone = [(cx_b, cy_b)]
                    passos_cone = 12
                    for i_c in range(passos_cone + 1):
                        a_i = ang_c - meio_arco + (2.0 * meio_arco * i_c / float(passos_cone))
                        pts_cone.append((int(cx_b + math.cos(a_i) * alc_c), int(cy_b + math.sin(a_i) * alc_c)))
                    pygame.draw.polygon(surf_cone, (255, 115, 30, 34), pts_cone)
                    pygame.draw.polygon(surf_cone, (255, 185, 70, 58), pts_cone, width=1)
                    world_surf.blit(surf_cone, (int(ox_c - cx_b), int(oy_c - cy_b)))

        # Hooks visuais B+ (latencia_ping fantasma, sandbox_isolada, firewall_estatico, etc.)
        if getattr(self, "efeitos_combate", None) is not None and getattr(self.efeitos_combate, "efeitos", True):
            ctx_render = ContextoCombate(
                cena=self,
                jogador=self.jogador,
                inimigos=self.inimigos,
                projeteis=self.projeteis,
                drops=getattr(self.sistema_drops, "drops", []),
                particulas=self.sistema_particulas,
                mods=mods,
                sistema_conquistas=getattr(self, "sistema_conquistas", None),
                hologramas=getattr(self, "hologramas", None),
                tempo_sobrevivencia=getattr(self, "tempo_sobrevivencia", 0.0),
            )
            self.efeitos_combate.disparar_ao_pos_render_mundo(ctx_render, world_surf, camera=self.camera)

        # Barra de HP in-world flutuando abaixo do jogador
        hud_visivel = (self.gerenciador_config.obter_valor("hud") != "desligado")
        if hud_visivel:
            self._desenhar_hp_in_world()

        # Restaura a câmera e a janela antes dos efeitos de pós-processamento de tela e HUD
        if val_zoom == "75%":
            self.janela.largura = jan_orig_w
            self.janela.altura = jan_orig_h
            self.camera.largura = cam_orig_w
            self.camera.altura = cam_orig_h
        self.janela.screen = screen
        self.camera.x = cam_orig_x
        self.camera.y = cam_orig_y

        # Fonte de mundo para projeção na viewport nativa (ox, oy, vw, vh)
        fonte_mundo = world_surf

        # Viewport Zoom (Config 9: zoom in 125%, 150%; 75% já renderizado com FOV expandido)
        if val_zoom in ("125%", "150%"):
            z = 1.25 if val_zoom == "125%" else 1.50
            crop_w = int(LARGURA_TELA / z)
            crop_h = int(ALTURA_TELA / z)
            pj_cx = int(self.camera.transform_x(self.jogador.x + self.jogador.largura / 2.0))
            pj_cy = int(self.camera.transform_y(self.jogador.y + self.jogador.altura / 2.0))
            crop_x = clamp(pj_cx - crop_w // 2, 0, LARGURA_TELA - crop_w)
            crop_y = clamp(pj_cy - crop_h // 2, 0, ALTURA_TELA - crop_h)
            crop_key = (crop_w, crop_h)
            if crop_key not in self._zoom_crop_cache:
                self._zoom_crop_cache[crop_key] = _criar_surf_opaca(crop_key, screen)
            crop_surf = self._zoom_crop_cache[crop_key]
            crop_surf.blit(fonte_mundo, (0, 0), area=pygame.Rect(crop_x, crop_y, crop_w, crop_h))
            fonte_mundo = crop_surf

        # Resolução / Pixelation do Mundo (Config 3: 75%, 50%, 25% — escala offscreen + blit nearest-neighbor; HUD nítido por cima)
        val_res = str(self.config_sistema.obter_valor("resolucao")) if hasattr(self, "config_sistema") and self.config_sistema else "100%"
        mapa_fator_res = {"100%": 1.0, "75%": 0.75, "50%": 0.50, "25%": 0.25}
        fator_res = mapa_fator_res.get(val_res, float(getattr(self.janela, "escala_resolucao_mundo", 1.0)))
        if fator_res < 0.999:
            small_w = max(10, int(round(LARGURA_TELA * fator_res)))
            small_h = max(10, int(round(ALTURA_TELA * fator_res)))
            res_key = (small_w, small_h)
            if res_key not in self._res_surf_cache:
                self._res_surf_cache[res_key] = _criar_surf_opaca(res_key, screen)
            small_surf = self._res_surf_cache[res_key]
            pygame.transform.scale(fonte_mundo, res_key, small_surf)
            fonte_mundo = small_surf

        # Projeta o passe do mundo na viewport nativa (ox, oy, vw, vh) com nearest-neighbor limpo
        if fonte_mundo is not screen:
            if ox == 0 and oy == 0 and vw == scr_w and vh == scr_h:
                pygame.transform.scale(fonte_mundo, (vw, vh), screen)
            else:
                if self._world_scaled_surf is None or self._world_scaled_surf.get_size() != (vw, vh):
                    self._world_scaled_surf = _criar_surf_opaca((vw, vh), screen)
                pygame.transform.scale(fonte_mundo, (vw, vh), self._world_scaled_surf)
                screen.blit(self._world_scaled_surf, (ox, oy))

        # Sincronização Vertical (Config 4: vsync == "desligado" -> 2 bandas horizontais simétricas alinhadas à física)
        mods = self.config_sistema.obter_modificadores() if hasattr(self, "config_sistema") and self.config_sistema else None
        if getattr(mods, "vsync_tear_refraction", False) and not self.boss_cutscene_ativa:
            y1_b, y2_b = obter_bandas_vsync_y(getattr(self, "vsync_tear_y", 0.0), ALTURA_TELA)
            strip_h = max(6, int(round(14 * scale)))
            if self._vsync_strip_surf is None or self._vsync_strip_surf.get_size() != (vw, strip_h):
                self._vsync_strip_surf = _criar_surf_opaca((vw, strip_h), screen)
            lw1 = max(1, int(round(2 * scale)))
            bandas = [
                (oy + int(round(y1_b * scale)), max(6, int(round(18 * scale)))),
                (oy + int(round(y2_b * scale)), -max(6, int(round(16 * scale)))),
            ]
            for ty, shift_signed in bandas:
                band_y = max(oy, ty - strip_h // 2)
                band_h = min(strip_h, (oy + vh) - band_y)
                abs_shift = abs(shift_signed)
                if band_h > 0 and vw > abs_shift:
                    self._vsync_strip_surf.blit(screen, (0, 0), area=pygame.Rect(ox, band_y, vw, band_h))
                    if shift_signed >= 0:
                        screen.blit(self._vsync_strip_surf, (ox + abs_shift, band_y), area=pygame.Rect(0, 0, vw - abs_shift, band_h))
                    else:
                        screen.blit(self._vsync_strip_surf, (ox, band_y), area=pygame.Rect(abs_shift, 0, vw - abs_shift, band_h))
                pygame.draw.line(screen, (56, 189, 248), (ox, max(oy, ty)), (ox + vw, max(oy, ty)), width=lw1)

        # Iluminação Dinâmica / Fog of War (Config 18) - renderizado sobre (ox, oy, vw, vh) antes do HUD
        val_ilum = self.config_sistema.obter_valor("iluminacao") if hasattr(self, "config_sistema") and self.config_sistema else "desligado"
        if val_ilum in (True, "Ligado", "ligado", "1"):
            if self._fog_surf is None or self._fog_surf.get_size() != (vw, vh):
                self._fog_surf = _criar_surf_alpha((vw, vh))
            fog = self._fog_surf
            fog.fill((8, 10, 15, 235))
            if val_zoom == "75%":
                fov_w, fov_h, cam75_x, cam75_y = self._obter_viewport_zoom75()
                pj_cx = int(round((self.jogador.x + self.jogador.largura / 2.0 - cam75_x) * (vw / float(fov_w))))
                pj_cy = int(round((self.jogador.y + self.jogador.altura / 2.0 - cam75_y) * (vh / float(fov_h))))
            elif val_zoom in ("125%", "150%"):
                z = 1.25 if val_zoom == "125%" else 1.50
                crop_w = int(LARGURA_TELA / z)
                crop_h = int(ALTURA_TELA / z)
                raw_cx = int(self.camera.transform_x(self.jogador.x + self.jogador.largura / 2.0))
                raw_cy = int(self.camera.transform_y(self.jogador.y + self.jogador.altura / 2.0))
                crop_x = clamp(raw_cx - crop_w // 2, 0, LARGURA_TELA - crop_w)
                crop_y = clamp(raw_cy - crop_h // 2, 0, ALTURA_TELA - crop_h)
                pj_cx = int(round((raw_cx - crop_x) * z * scale))
                pj_cy = int(round((raw_cy - crop_y) * z * scale))
            else:
                pj_cx = int(round(self.camera.transform_x(self.jogador.x + self.jogador.largura / 2.0) * scale))
                pj_cy = int(round(self.camera.transform_y(self.jogador.y + self.jogador.altura / 2.0) * scale))
            pygame.draw.circle(fog, (0, 0, 0, 80), (pj_cx, pj_cy), max(10, int(round(195 * scale))))
            pygame.draw.circle(fog, (0, 0, 0, 0), (pj_cx, pj_cy), max(8, int(round(170 * scale))))
            screen.blit(fog, (ox, oy))

        # =========================================================================
        # CAMADA 2: ESPAÇO DA TELA (SCREEN-SPACE HUD EM DPI NATIVO)
        # =========================================================================
        self._desenhar_hud_tela(hud_visivel=hud_visivel, viewport=(ox, oy, vw, vh, scale))

        # Cores Invertidas (Config 17) - renderizado antes dos modais, sobre toda a viewport nativa
        val_cores = self.config_sistema.obter_valor("cores_invertidas") if hasattr(self, "config_sistema") and self.config_sistema else "desligado"
        if val_cores in (True, "Ligado", "ligado", "1"):
            if self._inv_surf is None or self._inv_surf.get_size() != (vw, vh):
                self._inv_surf = _criar_surf_opaca((vw, vh), screen)
            inv_surf = self._inv_surf
            inv_surf.fill((255, 255, 255))
            inv_surf.blit(screen, (0, 0), area=pygame.Rect(ox, oy, vw, vh), special_flags=pygame.BLEND_SUB)
            screen.blit(inv_surf, (ox, oy))

        # Overlays modais de Level Up, Overclock, Menu de Configurações, Debug, Vitória, Game Over e Pausa
        if self.modal_overclock.ativo or self.modal_overclock.tempo_transicao_saida > 0.0:
            self.modal_overclock.draw(screen)
        elif self.modal_level_up.ativo or getattr(self.modal_level_up, "tempo_transicao_saida", 0.0) > 0.0:
            self.modal_level_up.draw(screen)
        elif self.menu_configs.ativo:
            self.menu_configs.draw(screen)
        elif hasattr(self, "menu_conquistas") and self.menu_conquistas is not None and self.menu_conquistas.ativo:
            self.menu_conquistas.draw(screen)
        elif hasattr(self, "menu_debug") and self.menu_debug.ativo:
            self.menu_debug.draw(screen)
        elif self.vitoria:
            self._desenhar_overlay_vitoria()
        elif self.game_over:
            self._desenhar_overlay_game_over()
        elif self.pausado:
            self._desenhar_overlay_pausa()

        # Overlay da Cutscene do Chefe Final (Queda de Energia c/ Holofote -> Equalizadores FFT)
        if self.boss_cutscene_ativa and self.overlay_cutscene_alpha > 0:
            if self._overlay_surf is None or self._overlay_surf.get_size() != (scr_w, scr_h):
                self._overlay_surf = pygame.Surface((scr_w, scr_h), pygame.SRCALPHA)
            r, g, b = self.overlay_cutscene_cor
            self._overlay_surf.fill((r, g, b, int(self.overlay_cutscene_alpha)))
            screen.blit(self._overlay_surf, (0, 0))

        # Equalizador FFT ao vivo da Geladeira Tsunami (bordas superior e inferior da viewport nativa)
        mostrar_fft_boss = (
            (self.boss_cutscene_ativa and self.boss_cutscene_fase == "musica_in")
            or (self.chefe_final is not None and getattr(self.chefe_final, "vivo", False) and not self.boss_cutscene_ativa)
        )
        if mostrar_fft_boss and hasattr(self, "analisador_fft_boss") and self.analisador_fft_boss is not None:
            if getattr(self, "_boss_fft_frame_pronto", False) and getattr(self, "_boss_fft_bandas_frame", None) is not None:
                bandas = self._boss_fft_bandas_frame
                self._boss_fft_frame_pronto = False
            else:
                pos_ms = -1
                try:
                    if pygame.mixer.get_init():
                        pos_ms = pygame.mixer.music.get_pos()
                except Exception:
                    pos_ms = -1
                if pos_ms is None or pos_ms < 0:
                    pos_ms = (self.boss_cutscene_timer if self.boss_cutscene_ativa else self.tempo_sobrevivencia) * 1000.0
                bandas = self.analisador_fft_boss.obter_bandas(
                    float(pos_ms),
                    dt=float(getattr(self, "_ultimo_dt_draw", 1.0 / 60.0)),
                    num_bandas=28
                )
            num_barras = len(bandas)
            if num_barras > 0:
                passo_x = vw / float(num_barras)
                gap_b = max(2, int(round(4 * scale)))
                larg_b = max(4, int(passo_x) - gap_b)
                raio_b = max(1, int(round(2 * scale)))
                for idx_b, amp in enumerate(bandas):
                    bx = ox + int(idx_b * passo_x) + gap_b // 2
                    alt_b = max(4, int(round((6.0 + clamp(float(amp), 0.0, 1.0) * 40.0) * scale)))
                    cor_eq = ROXO_ACENTO if idx_b % 2 == 0 else (56, 189, 248)
                    pygame.draw.rect(screen, cor_eq, (bx, oy, larg_b, alt_b), border_radius=raio_b)
                    pygame.draw.rect(screen, cor_eq, (bx, oy + vh - alt_b, larg_b, alt_b), border_radius=raio_b)

        # Banners estilo Steam de conquistas/desbloqueios (sempre visíveis sobre gameplay e HUD)
        if (
            getattr(self, "banners_desbloqueio", None)
            and hasattr(self, "hud")
            and self.hud is not None
            and hasattr(self.hud, "desenhar_banners_desbloqueio")
        ):
            self.hud.desenhar_banners_desbloqueio(screen, self.banners_desbloqueio, viewport=(ox, oy, vw, vh, scale))

        # Motion Blur (Config 6: motion_blur == "ligado") aplicado sobre TODA a tela (mundo, inimigos, projéteis, HUD e modais)
        val_blur = str(self.config_sistema.obter_valor("motion_blur")).lower() if hasattr(self, "config_sistema") and self.config_sistema else "desligado"
        if val_blur in ("ligado", "true", "1") and not self.boss_cutscene_ativa:
            if self._motion_blur_surf is None or self._motion_blur_surf.get_size() != (scr_w, scr_h):
                self._motion_blur_surf = _criar_surf_opaca((scr_w, scr_h), screen)
                self._motion_blur_surf.set_alpha(155)
                self._motion_blur_surf.blit(screen, (0, 0))
            else:
                screen.blit(self._motion_blur_surf, (0, 0))
                self._motion_blur_surf.blit(screen, (0, 0))
        elif self._motion_blur_surf is not None:
            self._motion_blur_surf = None

    def _desenhar_hp_in_world(self):
        """Desenha a barra de HP em Pixel Art Limpo (Opção A) abaixo da batata, com extensão azul da Barreira de Sobrevida."""
        if not self.jogador.vivo:
            return

        centro_x = self.jogador.x + float(self.jogador.largura) / 2.0
        base_y = self.jogador.y + float(self.jogador.altura) + 5.0

        bar_w = 34
        bar_h = 6
        bar_x = int(self.camera.transform_x(centro_x) - bar_w // 2)
        bar_y = int(self.camera.transform_y(base_y))

        # Moldura pixelada escura (#0f172a)
        pygame.draw.rect(self.janela.screen, (15, 23, 42), (bar_x, bar_y, bar_w, bar_h))

        # Preenchimento verde nítido
        proporcao = clamp(self.jogador.hp / float(max(1, self.jogador.hp_max)), 0.0, 1.0)
        fill_w = int((bar_w - 2) * proporcao)
        if fill_w > 0:
            pygame.draw.rect(self.janela.screen, VERDE_CURA, (bar_x + 1, bar_y + 1, fill_w, bar_h - 2))

        # Barreira de Sobrevida (Drone de Cura quando vida cheia) em azul ciano
        escudo_val = int(getattr(self.jogador, "escudo_sobrevida", 0))
        if escudo_val > 0:
            esc_w = max(2, int((bar_w - 2) * clamp(escudo_val / 25.0, 0.0, 1.0)))
            pygame.draw.rect(self.janela.screen, (56, 189, 248), (bar_x + 1, bar_y - 2, esc_w, 2))

        next_y = bar_y + bar_h + 1
        sub_h = 4

        # Barra de carregamento do Dash (apenas quando desbloqueado)
        if bool(getattr(self.jogador, "dash_desbloqueado", False)):
            cd_rest = max(0.0, float(getattr(self.jogador, "dash_cooldown_restante", 0.0)))
            ativo_t = max(0.0, float(getattr(self.jogador, "dash_ativo_timer", 0.0)))
            pronto_dash = (cd_rest <= 0.0 and ativo_t <= 0.0)
            prog_dash = 1.0 if pronto_dash else clamp(1.0 - (cd_rest / max(0.01, float(DASH_COOLDOWN))), 0.0, 1.0)
            cor_dash = (34, 211, 238) if pronto_dash else (30, 110, 140)
            pygame.draw.rect(self.janela.screen, (15, 23, 42), (bar_x, next_y, bar_w, sub_h))
            fill_dash = int((bar_w - 2) * prog_dash)
            if fill_dash > 0:
                pygame.draw.rect(self.janela.screen, cor_dash, (bar_x + 1, next_y + 1, fill_dash, sub_h - 2))
            next_y += sub_h + 1

        # Barra de munição APENAS para armas finitas, ou Calor da SMG no mesmo slot (removendo barra amarela estática)
        arma_ativa = self.jogador.obter_arma_ativa() if hasattr(self.jogador, "obter_arma_ativa") else None
        if arma_ativa is not None:
            municao_inf = bool(getattr(arma_ativa, "municao_infinita", True))
            municao_max = int(getattr(arma_ativa, "municao_max", 0))
            municao_atual = int(getattr(arma_ativa, "municao_atual", 0))
            if getattr(arma_ativa, "usa_calor", False) and hasattr(self, "hud") and self.hud is not None and hasattr(self.hud, "desenhar_barra_calor_in_world"):
                self.hud.desenhar_barra_calor_in_world(self.janela.screen, bar_x, next_y + 1, bar_w, arma_ativa)
                next_y += 7
            elif not municao_inf and municao_max > 0:
                prog_mun = clamp(municao_atual / float(municao_max), 0.0, 1.0)
                cor_mun = DOURADO if prog_mun > 0.25 else VERMELHO_HP
                pygame.draw.rect(self.janela.screen, (15, 23, 42), (bar_x, next_y, bar_w, sub_h))
                fill_mun = int((bar_w - 2) * prog_mun)
                if fill_mun > 0:
                    pygame.draw.rect(self.janela.screen, cor_mun, (bar_x + 1, next_y + 1, fill_mun, sub_h - 2))
                next_y += sub_h + 1

        # Barra fina de recarga do Quick-Parry sob o jogador APENAS enquanto em cooldown
        arma_parry = self._obter_arma_melee() if hasattr(self, "_obter_arma_melee") else None
        if arma_parry is not None:
            cd_p = max(0.0, float(getattr(arma_parry, "tempo_recarga_restante", 0.0)))
            if cd_p > 0.0:
                cd_max_p = max(
                    0.01,
                    float(getattr(arma_parry, "ultimo_parry_cd_total", getattr(arma_parry, "cooldown", 0.6))),
                )
                prog_p = clamp(1.0 - (cd_p / cd_max_p), 0.0, 1.0)
                parry_h = 3
                pygame.draw.rect(self.janela.screen, (15, 23, 42), (bar_x, next_y, bar_w, parry_h))
                fill_p = int((bar_w - 2) * prog_p)
                if fill_p > 0:
                    pygame.draw.rect(self.janela.screen, DOURADO, (bar_x + 1, next_y + 1, fill_p, parry_h - 2))

    def _resolver_icone_arma(self, arma, chave_padrao: str | None = None):
        """Resolve o sprite do ícone priorizando `arma.icone_asset` antes do fallback legado por nome."""
        if arma is not None:
            icone_chave = getattr(arma, "icone_asset", None)
            if icone_chave:
                img = self._obter_sprite_icone(icone_chave)
                if img is not None:
                    return img
            nome_arma = getattr(arma, "nome", "")
            if "Minigun" in nome_arma:
                return self._obter_sprite_icone("arma_minigun")
            if "Escopeta" in nome_arma or "Shotgun" in nome_arma:
                return self._obter_sprite_icone("arma_shotgun")
            if "Arco" in nome_arma:
                return self._obter_sprite_icone("arma_rifle_arco")
            if "Chamas" in nome_arma:
                return self._obter_sprite_icone("arma_lanca_chamas")
            if "Bastão" in nome_arma or "Choque" in nome_arma:
                return self._obter_sprite_icone("arma_bastao_choque")
            if "SMG" in nome_arma:
                return self._obter_sprite_icone("arma_smg_compacta")
            if "Rifle" in nome_arma:
                return self._obter_sprite_icone("arma_rifle")
            if "Railgun" in nome_arma:
                return self._obter_sprite_icone("arma_railgun")
            if "Foguetes" in nome_arma:
                return self._obter_sprite_icone("arma_foguetes")
            if "Granadas" in nome_arma:
                return self._obter_sprite_icone("arma_granadas")
        if chave_padrao:
            return self._obter_sprite_icone(chave_padrao)
        return None

    def _desenhar_hud_tela(self, hud_visivel: bool = True, viewport: tuple | None = None):
        """Renderiza o HUD fixo na tela em DPI nativo: inventário, vitais, telemetria e botão de configurações."""
        screen = self.janela.screen
        vp = viewport if viewport is not None else self._obter_viewport_nativo(screen)
        ox, oy, vw, vh, s = vp
        px_x = lambda lx: ox + int(round(lx * s))
        px_y = lambda ly: oy + int(round(ly * s))
        px_s = lambda v: max(1, int(round(v * s)))

        if hud_visivel:
            # Paleta Cyber-Office local
            cor_card = (17, 24, 39)
            cor_elevado = (30, 41, 59)
            cor_borda_sutil = (51, 65, 85)
            cor_ciano = (34, 211, 238)
            cor_roxo = (168, 85, 247)
            cor_ouro = (251, 191, 36)
            cor_carmesim = (239, 68, 68)
            cor_muted = (148, 163, 184)

            # 0. Painel compacto de Vitais no topo esquerdo (HP numérico + Overshield + Dash + Timer de Parry)
            if hasattr(self, "hud") and self.hud is not None and hasattr(self.hud, "desenhar_painel_vitais"):
                arma_parry_hud = self._obter_arma_melee() if hasattr(self, "_obter_arma_melee") else None
                self.hud.desenhar_painel_vitais(screen, self.jogador, visivel=hud_visivel, arma_melee=arma_parry_hud, viewport=vp)
            if hasattr(self, "hud") and self.hud is not None:
                if hasattr(self, "sistema_conquistas") and self.sistema_conquistas is not None and hasattr(self.hud, "desenhar_pins_conquistas"):
                    self.hud.desenhar_pins_conquistas(screen, self.sistema_conquistas.obter_resumo_fixadas(), visivel=hud_visivel, viewport=vp)
                if hasattr(self, "efeitos_combate") and self.efeitos_combate is not None and hasattr(self.hud, "desenhar_barra_ram_gc"):
                    efeito_gc = self.efeitos_combate.obter_efeito("garbage_collector")
                    if efeito_gc is not None:
                        self.hud.desenhar_barra_ram_gc(screen, efeito_gc, visivel=hud_visivel, viewport=vp)

            # 1. Slots de inventário ([1]-[4] + [3B]) no Top-Left (16, 14, 54x54 lógico)
            slot_tam_l = 54
            slot_y_l = 14
            slot_tam = px_s(slot_tam_l)
            icone_dim = px_s(34)
            raio_slot = max(2, int(round(4 * s)))
            slot_ativo = getattr(self.jogador, "slot_ativo", 2)

            fonte_slots = self._obter_fonte("slots", s)
            fonte_municao = self._obter_fonte("municao", s)
            ticks_hud = pygame.time.get_ticks() if pygame.display.get_init() else 0

            for i in range(4):
                sx = px_x(16 + i * (slot_tam_l + 6))
                sy = px_y(slot_y_l)
                slot_num = i + 1
                is_ativo = (slot_num == slot_ativo)

                # Verifica estado de sobrecarga da Pistola no Slot 2
                arma_slot2_ref = self.jogador.armas[1] if (i == 1 and hasattr(self.jogador, "armas") and len(self.jogador.armas) > 1) else None
                pistola_carregada = bool(isinstance(arma_slot2_ref, Pistola) and getattr(arma_slot2_ref, "esta_carregada", False))

                bg_cor = cor_elevado if is_ativo else cor_card
                if pistola_carregada:
                    borda_cor = cor_ciano if (ticks_hud // 180) % 2 == 0 else (165, 243, 252)
                    borda_largura = max(2, int(round(2 * s)))
                elif is_ativo:
                    borda_cor = cor_ouro
                    borda_largura = max(2, int(round(2 * s)))
                else:
                    borda_cor = cor_borda_sutil
                    borda_largura = max(1, int(round(1 * s)))

                if is_ativo or pistola_carregada:
                    glow_cor = cor_ciano if pistola_carregada else cor_ouro
                    g_off = max(1, int(round(s)))
                    pygame.draw.rect(screen, glow_cor, (sx - g_off, sy - g_off, slot_tam + g_off * 2, slot_tam + g_off * 2), width=g_off, border_radius=raio_slot + 1)

                pygame.draw.rect(screen, bg_cor, (sx, sy, slot_tam, slot_tam), border_radius=raio_slot)
                pygame.draw.rect(screen, borda_cor, (sx, sy, slot_tam, slot_tam), width=borda_largura, border_radius=raio_slot)

                # Badge de atalho monospace [1]..[4] no canto superior esquerdo
                num_surf = renderizar_texto_cacheado(fonte_slots, f"[{slot_num}]", cor_ciano if pistola_carregada else (cor_ouro if is_ativo else cor_muted))
                screen.blit(num_surf, (sx + max(2, int(round(3 * s))), sy + max(1, int(round(2 * s)))))

                # Ícone do slot
                icone_img = None
                texto_badge = None
                cor_badge = BRANCO

                if i == 0:
                    arma_slot1 = getattr(self.jogador, "arma_melee", None)
                    icone_img = self._resolver_icone_arma(arma_slot1, "arma_melee")
                elif i == 1:
                    arma_slot2 = arma_slot2_ref
                    if arma_slot2 is not None:
                        icone_img = self._resolver_icone_arma(arma_slot2, "arma_pistola")
                        if not getattr(arma_slot2, "municao_infinita", False) and hasattr(arma_slot2, "municao_atual"):
                            mun2 = getattr(arma_slot2, "municao_atual", 0)
                            texto_badge = str(mun2)
                            cor_badge = cor_ouro if mun2 > 5 else cor_carmesim
                    else:
                        icone_img = self._obter_sprite_icone("arma_pistola")
                elif i == 2:
                    if self.jogador.arma_especial:
                        icone_img = self._resolver_icone_arma(self.jogador.arma_especial)

                        mun = getattr(self.jogador.arma_especial, "municao_atual", 0)
                        texto_badge = str(mun)
                        cor_badge = cor_ouro if mun > 5 else cor_carmesim
                elif i == 3:
                    drones_ativos = getattr(self.jogador, "drones", [])
                    if drones_ativos:
                        primeiro_drone = drones_ativos[0]
                        nome_d = getattr(primeiro_drone, "nome", "")
                        if "Cura" in nome_d:
                            icone_img = self._obter_sprite_icone("drone_cura")
                        elif "Combate" in nome_d:
                            icone_img = self._obter_sprite_icone("drone_combate")
                        else:
                            icone_img = self._obter_sprite_icone("drone_suporte")

                        menor_tempo = min(int(getattr(d, "tempo_restante", 0)) for d in drones_ativos)
                        if len(drones_ativos) > 1:
                            texto_badge = t("ui_geral", "hud_drone_multi", qtd=len(drones_ativos), segundos=menor_tempo)
                        else:
                            texto_badge = t("ui_geral", "hud_drone_unico", segundos=menor_tempo)
                        cor_badge = cor_ciano

                if icone_img is not None:
                    icone_nativo = self._escalar_surf_nativa(icone_img, icone_dim, icone_dim)
                    screen.blit(icone_nativo, (sx + (slot_tam - icone_dim) // 2, sy + (slot_tam - icone_dim) // 2))

                # Medidor 3-pip ciano de sobrecarga da Pistola no Slot 2 (pips_carga 0..3)
                if i == 1 and isinstance(arma_slot2_ref, Pistola):
                    pips = int(getattr(arma_slot2_ref, "pips_carga", 0))
                    pip_w = px_s(11)
                    pip_h = px_s(4)
                    pip_gap = max(2, int(round(3 * s)))
                    total_pips_w = 3 * pip_w + 2 * pip_gap
                    pip_x0 = sx + (slot_tam - total_pips_w) // 2
                    pip_y = sy + slot_tam - max(4, int(round(6 * s)))
                    for p_idx in range(3):
                        px_p = pip_x0 + p_idx * (pip_w + pip_gap)
                        ativo_pip = (p_idx < pips)
                        cor_pip = (165, 243, 252) if (pistola_carregada and (ticks_hud // 140) % 2 == 0) else (cor_ciano if ativo_pip else (30, 41, 59))
                        pygame.draw.rect(screen, cor_pip, (px_p, pip_y, pip_w, pip_h), border_radius=1)
                        if not ativo_pip:
                            pygame.draw.rect(screen, cor_borda_sutil, (px_p, pip_y, pip_w, pip_h), width=1, border_radius=1)

                if texto_badge is not None:
                    badge_surf = renderizar_texto_cacheado(fonte_municao, texto_badge, cor_badge)
                    badge_rect = badge_surf.get_rect(right=sx + slot_tam - max(2, int(round(2 * s))), bottom=sy + slot_tam - max(1, int(round(s))))
                    sombra_b = renderizar_texto_cacheado(fonte_municao, texto_badge, (0, 0, 0))
                    sh_o = max(1, int(round(s)))
                    screen.blit(sombra_b, (badge_rect.x + sh_o, badge_rect.y + sh_o))
                    screen.blit(badge_surf, badge_rect)

            # Slot 3B secundário (desbloqueado com BIOS Modding)
            if getattr(self.jogador, "bios_modding", False):
                sx3b = px_x(16 + 2 * (slot_tam_l + 6))
                sy3b = px_y(slot_y_l + slot_tam_l + 4)
                pygame.draw.rect(screen, (28, 16, 44), (sx3b, sy3b, slot_tam, slot_tam), border_radius=raio_slot)
                pygame.draw.rect(screen, cor_roxo, (sx3b, sy3b, slot_tam, slot_tam), width=max(1, int(round(s))), border_radius=raio_slot)

                num_surf = renderizar_texto_cacheado(fonte_slots, t("ui_geral", "hud_slot_3b"), (216, 180, 254))
                screen.blit(num_surf, (sx3b + max(2, int(round(3 * s))), sy3b + max(1, int(round(2 * s)))))

                if getattr(self.jogador, "arma_especial_secundaria", None) is not None:
                    icone_img = self._resolver_icone_arma(self.jogador.arma_especial_secundaria)

                    if icone_img:
                        icone_nativo = self._escalar_surf_nativa(icone_img, icone_dim, icone_dim)
                        screen.blit(icone_nativo, (sx3b + (slot_tam - icone_dim) // 2, sy3b + (slot_tam - icone_dim) // 2))

                    mun = getattr(self.jogador.arma_especial_secundaria, "municao_atual", 0)
                    texto_badge = str(mun)
                    cor_badge = cor_ouro if mun > 5 else cor_carmesim
                    badge_surf = renderizar_texto_cacheado(fonte_municao, texto_badge, cor_badge)
                    badge_rect = badge_surf.get_rect(right=sx3b + slot_tam - max(2, int(round(2 * s))), bottom=sy3b + slot_tam - max(1, int(round(s))))
                    sombra_b = renderizar_texto_cacheado(fonte_municao, texto_badge, (0, 0, 0))
                    sh_o = max(1, int(round(s)))
                    screen.blit(sombra_b, (badge_rect.x + sh_o, badge_rect.y + sh_o))
                    screen.blit(badge_surf, badge_rect)

            # 2. Faixa compacta de telemetria no topo central (y=6..26 lógico; expande dinamicamente sob Velocidade do Jogo != 100%)
            minutos = int(self.tempo_sobrevivencia // 60)
            segundos = int(self.tempo_sobrevivencia % 60)
            texto_tempo = f"{minutos:02d}:{segundos:02d}"
            texto_abates = t("ui_geral", "hud_abates", abates=self.abates)
            texto_pontos = t("ui_geral", "hud_pontos", pontos=self.pontos)

            ger_cfg_vel = getattr(self, "gerenciador_config", None) or getattr(self, "config_sistema", None)
            mods_vel = ger_cfg_vel.obter_modificadores() if (ger_cfg_vel is not None and hasattr(ger_cfg_vel, "obter_modificadores")) else None
            vel_mult_hud = float(getattr(mods_vel, "velocidade_jogo_mult", 1.0)) if mods_vel is not None else 1.0
            tempo_real_val = float(getattr(self, "tempo_real_partida", self.tempo_sobrevivencia))
            mostrar_relogio_duplo = bool(
                getattr(self, "velocidade_alterada_na_partida", False)
                or abs(vel_mult_hud - 1.0) >= 1e-3
                or abs(self.tempo_sobrevivencia - tempo_real_val) >= 0.5
            )

            centro_tela_x = ox + vw // 2
            pill_h = px_s(20)
            pill_y = px_y(6)
            raio_pill = max(2, int(round(4 * s)))
            pulso_intro = float(getattr(self, "pulso_assault_intro_timer", 0.0))
            cor_borda_pill = cor_ouro if (pulso_intro > 0.0 and int(pulso_intro * 10) % 2 == 0) else cor_borda_sutil

            abates_surf = renderizar_texto_cacheado(self._obter_fonte("abates", s), texto_abates, cor_ouro)
            pontos_surf = renderizar_texto_cacheado(self._obter_fonte("abates", s), texto_pontos, (226, 232, 240))

            if not mostrar_relogio_duplo:
                pill_w = px_s(340)
                pill_x = centro_tela_x - pill_w // 2
                if self._hud_stats_pill_surf is None or self._hud_stats_pill_surf.get_size() != (pill_w, pill_h):
                    self._hud_stats_pill_surf = _criar_surf_alpha((pill_w, pill_h))
                    pygame.draw.rect(self._hud_stats_pill_surf, (11, 14, 23, 220), (0, 0, pill_w, pill_h), border_radius=raio_pill)
                screen.blit(self._hud_stats_pill_surf, (pill_x, pill_y))
                pygame.draw.rect(screen, cor_borda_pill, (pill_x, pill_y, pill_w, pill_h), width=max(1, int(round(s))), border_radius=raio_pill)

                cy_pill = pill_y + pill_h // 2
                tempo_surf = renderizar_texto_cacheado(self._obter_fonte("tempo", s), texto_tempo, BRANCO)
                screen.blit(tempo_surf, tempo_surf.get_rect(left=pill_x + max(6, int(round(14 * s))), centery=cy_pill))
                screen.blit(abates_surf, abates_surf.get_rect(centerx=centro_tela_x + int(round(4 * s)), centery=cy_pill))
                screen.blit(pontos_surf, pontos_surf.get_rect(right=pill_x + pill_w - max(6, int(round(12 * s))), centery=cy_pill))
            else:
                pct_vel = int(round(vel_mult_hud * 100.0))
                if pct_vel < 100:
                    cor_borda_badge, cor_txt_badge = (34, 211, 238), (34, 211, 238)
                elif pct_vel >= 200:
                    cor_borda_badge, cor_txt_badge = (168, 85, 247), (233, 213, 255)
                elif pct_vel > 100:
                    cor_borda_badge, cor_txt_badge = (245, 158, 11), (245, 158, 11)
                else:
                    cor_borda_badge, cor_txt_badge = cor_borda_sutil, (226, 232, 240)

                fonte_lbl_hud = self._obter_fonte("slots", s)
                fonte_tempo_hud = self._obter_fonte("tempo", s)
                badge_surf = renderizar_texto_cacheado(fonte_lbl_hud, t("ui_geral", "hud_vel_badge", pct=pct_vel), cor_txt_badge)
                badge_pad = max(4, int(round(5 * s)))
                badge_w = badge_surf.get_width() + 2 * badge_pad
                badge_h = max(12, pill_h - max(4, int(round(4 * s))))

                min_r = int(tempo_real_val // 60)
                seg_r = int(tempo_real_val % 60)
                lbl_jogo_surf = renderizar_texto_cacheado(fonte_lbl_hud, t("ui_geral", "hud_tempo_jogo_lbl"), (148, 163, 184))
                val_jogo_surf = renderizar_texto_cacheado(fonte_tempo_hud, texto_tempo, BRANCO)
                lbl_real_surf = renderizar_texto_cacheado(fonte_lbl_hud, t("ui_geral", "hud_tempo_real_lbl"), (148, 163, 184))
                val_real_surf = renderizar_texto_cacheado(fonte_tempo_hud, f"{min_r:02d}:{seg_r:02d}", (34, 211, 238))

                pad_x = max(8, int(round(12 * s)))
                gap = max(6, int(round(9 * s)))
                inner_gap = max(3, int(round(4 * s)))
                bloco_jogo_w = lbl_jogo_surf.get_width() + inner_gap + val_jogo_surf.get_width()
                bloco_real_w = lbl_real_surf.get_width() + inner_gap + val_real_surf.get_width()
                total_w = (
                    pad_x * 2 + badge_w + gap + bloco_jogo_w + gap + 1 + gap + bloco_real_w
                    + gap * 2 + abates_surf.get_width() + gap * 2 + pontos_surf.get_width()
                )
                pill_w = max(px_s(340), min(px_s(760), total_w))
                pill_x = centro_tela_x - pill_w // 2

                if self._hud_stats_pill_surf is None or self._hud_stats_pill_surf.get_size() != (pill_w, pill_h):
                    self._hud_stats_pill_surf = _criar_surf_alpha((pill_w, pill_h))
                    pygame.draw.rect(self._hud_stats_pill_surf, (11, 14, 23, 220), (0, 0, pill_w, pill_h), border_radius=raio_pill)
                screen.blit(self._hud_stats_pill_surf, (pill_x, pill_y))
                pygame.draw.rect(screen, cor_borda_pill, (pill_x, pill_y, pill_w, pill_h), width=max(1, int(round(s))), border_radius=raio_pill)

                cy_pill = pill_y + pill_h // 2
                cur_x = pill_x + pad_x
                b_rect = pygame.Rect(cur_x, cy_pill - badge_h // 2, badge_w, badge_h)
                pygame.draw.rect(screen, (30, 41, 59), b_rect, border_radius=max(2, int(round(3 * s))))
                pygame.draw.rect(screen, cor_borda_badge, b_rect, width=max(1, int(round(s))), border_radius=max(2, int(round(3 * s))))
                screen.blit(badge_surf, badge_surf.get_rect(center=b_rect.center))
                cur_x += badge_w + gap

                screen.blit(lbl_jogo_surf, lbl_jogo_surf.get_rect(left=cur_x, centery=cy_pill))
                cur_x += lbl_jogo_surf.get_width() + inner_gap
                screen.blit(val_jogo_surf, val_jogo_surf.get_rect(left=cur_x, centery=cy_pill))
                cur_x += val_jogo_surf.get_width() + gap

                pygame.draw.line(screen, cor_borda_sutil, (cur_x, pill_y + max(3, int(round(4 * s)))), (cur_x, pill_y + pill_h - max(3, int(round(4 * s)))), width=max(1, int(round(s))))
                cur_x += 1 + gap

                screen.blit(lbl_real_surf, lbl_real_surf.get_rect(left=cur_x, centery=cy_pill))
                cur_x += lbl_real_surf.get_width() + inner_gap
                screen.blit(val_real_surf, val_real_surf.get_rect(left=cur_x, centery=cy_pill))
                cur_x += val_real_surf.get_width() + gap * 2

                screen.blit(abates_surf, abates_surf.get_rect(left=cur_x, centery=cy_pill))
                screen.blit(pontos_surf, pontos_surf.get_rect(right=pill_x + pill_w - pad_x, centery=cy_pill))

            # 3. Barra compacta de Progresso de XP (Top-Center: y=30..41 lógico, 420x11 px)
            if hasattr(self, "hud") and self.hud is not None:
                self.hud.desenhar_barra_xp(screen, self.jogador.sistema_xp, viewport=vp)

            # 4. Barra compacta de Mini-Boss / Chefe Final (Top-Center: y=45..63 lógico, 480x18 px com timer 60s inline)
            if hasattr(self, "hud") and self.hud is not None:
                boss_ativo = self.chefe_final if (self.chefe_final is not None and self.chefe_final.vivo) else next((e for e in self.inimigos if getattr(e, "is_elite", False) and e.vivo), None)
                if boss_ativo is not None:
                    self.hud.desenhar_barra_boss(screen, boss_ativo, visivel=hud_visivel, viewport=vp)

            # 5. Indicadores visuais de Buffs Ativos na Tela (preservados da v1, escalados em DPI nativo)
            self._desenhar_buffs_ativos(screen, viewport=vp)

            # 6. FPS (Top-Right) em ciano monospace sob hud_visivel
            fps_val = int(self.janela.get_fps())
            fonte_fps = self._obter_fonte("fps", s)
            fps_surf = renderizar_texto_cacheado(fonte_fps, t("ui_geral", "hud_fps", fps=fps_val), cor_ciano)
            fps_rect = fps_surf.get_rect(right=px_x(LARGURA_TELA - 56), centery=px_y(32))
            screen.blit(fps_surf, fps_rect)

        # 4.5. Banner de Grace Period do Chefe Final
        self._desenhar_banner_grace_period(screen, viewport=vp)

        # 5. Toasts de Coleta Flutuantes
        self._desenhar_toasts(screen, viewport=vp)

        # 6. Botão de Configurações e engrenagem [C] - sempre visível mesmo com hud="desligado"
        gear_x = px_x(LARGURA_TELA - 48)
        gear_y = px_y(16)
        gear_dim = px_s(32)
        if self._btn_gear_img is not None:
            gear_img = self._escalar_surf_nativa(self._btn_gear_img, gear_dim, gear_dim)
            screen.blit(gear_img, (gear_x, gear_y))
        else:
            pygame.draw.rect(screen, (45, 55, 75), (gear_x, gear_y, gear_dim, gear_dim), border_radius=max(2, int(round(4 * s))))
            fonte_fps = self._obter_fonte("fps", s)
            gear_surf = renderizar_texto_cacheado(fonte_fps, t("ui_geral", "hud_btn_configs"), DOURADO)
            gear_rect = gear_surf.get_rect(centerx=gear_x + gear_dim // 2, centery=gear_y + gear_dim // 2)
            screen.blit(gear_surf, gear_rect)

        # 7. Mira (Crosshair): cursor de hardware de alto contraste (com customização estética e Config Cursor Desabilitado)
        em_combate_ativo = (
            not self.pausado and not self.game_over and not self.vitoria
            and not (self.boss_cutscene_ativa and self.boss_cutscene_fase != "whiteout")
            and not self.menu_configs.ativo and not self.modal_level_up.ativo and not self.modal_overclock.ativo
            and not (hasattr(self, "menu_conquistas") and self.menu_conquistas is not None and self.menu_conquistas.ativo)
            and not (hasattr(self, "menu_debug") and self.menu_debug.ativo)
        )
        val_kb = str(self.config_sistema.obter_valor("keybinds")).lower() if hasattr(self, "config_sistema") and self.config_sistema else "padrao"
        ger_cfg_mira = getattr(self, "gerenciador_config", None) or getattr(self, "config_sistema", None)
        mods_mira = ger_cfg_mira.obter_modificadores() if (ger_cfg_mira is not None and hasattr(ger_cfg_mira, "obter_modificadores")) else None
        mira_oculta = bool(mods_mira is not None and getattr(mods_mira, "mira_oculta_homing", False))
        prefs_mira = getattr(ger_cfg_mira, "preferencias_mira", None) or {}
        cor_nome = str(prefs_mira.get("cor", "ciano")).lower()
        cor_rgb = _CORES_MIRA_MAP.get(cor_nome, _CORES_MIRA_MAP["ciano"])
        try:
            escala_mira = float(prefs_mira.get("escala", 1.0))
        except (TypeError, ValueError):
            escala_mira = 1.0
        escala_mira = max(0.75, min(2.0, escala_mira))

        driver_dummy = getattr(self, "_is_dummy_driver_cached", None)
        if driver_dummy is None:
            driver_dummy = os.environ.get("SDL_VIDEODRIVER", "").strip().lower() == "dummy"
            self._is_dummy_driver_cached = driver_dummy
        usar_cursor_hw = (
            em_combate_ativo
            and self.jogador.vivo
            and not mira_oculta
            and val_kb not in ("uma_mao", "pesadelo")
            and not driver_dummy
            and pygame.display.get_init()
        )
        tam_base_l = max(18, int(round(24 * escala_mira)))
        cache_mira = getattr(self, "_cache_mira_hc", None)
        if cache_mira is None:
            cache_mira = {}
            self._cache_mira_hc = cache_mira

        cursor_hw_aplicado = False
        if usar_cursor_hw:
            try:
                cw = max(14, px_s(tam_base_l))
                chave_hc = (cw, cor_rgb)
                mira_hw = cache_mira.get(chave_hc)
                if mira_hw is None:
                    mira_hw = _gerar_surface_mira_alto_contraste(cw, cor_rgb)
                    cache_mira[chave_hc] = mira_hw
                if getattr(self, "_cursor_hw_cache_key", None) != chave_hc:
                    self._cursor_hw_obj = pygame.cursors.Cursor((cw // 2, cw // 2), mira_hw)
                    self._cursor_hw_cache_key = chave_hc
                if not getattr(self, "_cursor_hw_ativo", False) or getattr(self, "_cursor_hw_key_aplicada", None) != chave_hc:
                    pygame.mouse.set_cursor(self._cursor_hw_obj)
                    self._cursor_hw_key_aplicada = chave_hc
                self._cursor_hw_ativo = True
                if getattr(self, "_ultimo_mouse_visivel", None) is not True:
                    pygame.mouse.set_visible(True)
                    self._ultimo_mouse_visivel = True
                cursor_hw_aplicado = True
            except Exception:
                cursor_hw_aplicado = False

        if not cursor_hw_aplicado:
            if getattr(self, "_cursor_hw_ativo", False):
                try:
                    pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_ARROW)
                except Exception:
                    pass
                self._cursor_hw_ativo = False
            if pygame.display.get_init():
                vis_alvo = not (em_combate_ativo and self.jogador.vivo)
                if getattr(self, "_ultimo_mouse_visivel", None) is not vis_alvo:
                    pygame.mouse.set_visible(vis_alvo)
                    self._ultimo_mouse_visivel = vis_alvo

        if em_combate_ativo and self.jogador.vivo and not cursor_hw_aplicado and not mira_oculta:
            if val_kb == "uma_mao":
                dir_m = getattr(self.jogador, "dir_movimento", (0.0, -1.0))
                dmx, dmy = float(dir_m[0]), float(dir_m[1])
                if dmx == 0.0 and dmy == 0.0:
                    dmx, dmy = 0.0, -1.0
                cx_t = self.camera.transform_x(self.jogador.x + self.jogador.largura / 2.0)
                cy_t = self.camera.transform_y(self.jogador.y + self.jogador.altura / 2.0)
                mira_lx = clamp(cx_t + dmx * 72.0, 0.0, float(LARGURA_TELA))
                mira_ly = clamp(cy_t + dmy * 72.0, 0.0, float(ALTURA_TELA))
            else:
                try:
                    mx_c, my_c = self.mouse.get_position()
                    if val_kb == "pesadelo":
                        my_c = ALTURA_TELA - my_c
                except Exception:
                    mx_c, my_c = LARGURA_TELA // 2, ALTURA_TELA // 2
                mira_lx = clamp(float(mx_c), 0.0, float(LARGURA_TELA))
                mira_ly = clamp(float(my_c), 0.0, float(ALTURA_TELA))

            mira_tx = px_x(mira_lx)
            mira_ty = px_y(mira_ly)
            cw = max(14, px_s(tam_base_l))
            chave_hc = (cw, cor_rgb)
            mira_img = cache_mira.get(chave_hc)
            if mira_img is None:
                mira_img = _gerar_surface_mira_alto_contraste(cw, cor_rgb)
                cache_mira[chave_hc] = mira_img
            screen.blit(mira_img, (mira_tx - cw // 2, mira_ty - cw // 2))

    def _desenhar_banner_grace_period(self, screen, viewport: tuple | None = None):
        """Renderiza o banner centralizado com a contagem regressiva de 10s antes do Chefe Final em DPI nativo."""
        if not self.boss_grace_period_ativo or self.boss_cutscene_ativa:
            return

        ox, oy, vw, _vh, s = viewport if viewport is not None else self._obter_viewport_nativo(screen)
        fonte = self._obter_fonte("grace_banner", s)
        linhas = self.obter_texto_boss_grace_period().split("\n")
        superficies = [renderizar_texto_cacheado(fonte, linha, DOURADO if idx == 0 else BRANCO) for idx, linha in enumerate(linhas)]
        sombras = [renderizar_texto_cacheado(fonte, linha, (10, 5, 20)) for linha in linhas]

        largura_max = max(sf.get_width() for sf in superficies)
        altura_linha = max(sf.get_height() for sf in superficies)
        pad_x = max(12, int(round(24 * s)))
        pad_y = max(6, int(round(12 * s)))
        espaco_linhas = max(3, int(round(6 * s)))

        box_w = largura_max + pad_x * 2
        box_h = len(linhas) * altura_linha + max(0, len(linhas) - 1) * espaco_linhas + pad_y * 2
        centro_x = ox + vw // 2
        box_x = centro_x - box_w // 2
        box_y = oy + int(round(118 * s))

        chave_grace = (box_w, box_h, max(1, int(round(2 * s))), max(4, int(round(8 * s))))
        if getattr(self, "_grace_banner_cache_key", None) != chave_grace:
            painel = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
            painel.fill((18, 12, 30, 205))
            pygame.draw.rect(painel, DOURADO, (0, 0, box_w, box_h), width=chave_grace[2], border_radius=chave_grace[3])
            self._grace_banner_surf = painel
            self._grace_banner_cache_key = chave_grace
        screen.blit(self._grace_banner_surf, (box_x, box_y))

        cur_y = box_y + pad_y
        off_sh = max(1, int(round(s)))
        for surf, sombra in zip(superficies, sombras):
            rect_sombra = sombra.get_rect(centerx=centro_x + off_sh, top=cur_y + off_sh)
            rect_surf = surf.get_rect(centerx=centro_x, top=cur_y)
            screen.blit(sombra, rect_sombra)
            screen.blit(surf, rect_surf)
            cur_y += altura_linha + espaco_linhas

    def _desenhar_toasts(self, screen, viewport: tuple | None = None):
        """Renderiza toasts de coleta flutuantes com clamp horizontal dentro da viewport nativa."""
        ox, oy, vw, _vh, s = viewport if viewport is not None else self._obter_viewport_nativo(screen)
        fonte_toast = self._obter_fonte("toast", s)
        margem = max(8, int(round(12 * s)))
        off_sh = max(1, int(round(s)))
        scale_key = round(s, 4)
        for toast in self.toasts_coleta:
            tx_tela = ox + self.camera.transform_x(toast["x"]) * s
            ty_tela = oy + self.camera.transform_y(toast["y"]) * s
            alpha = int(clamp((toast["tempo"] / max(0.01, toast["tempo_max"])) * 255, 0, 255))

            if toast.get("_surf") is None or toast.get("_surf_scale") != scale_key:
                toast["_surf"] = fonte_toast.render(toast["texto"], True, toast["cor"])
                toast["_sombra"] = fonte_toast.render(toast["texto"], True, (0, 0, 0))
                toast["_surf_scale"] = scale_key
            txt_surf = toast["_surf"]
            txt_sombra = toast["_sombra"]
            txt_surf.set_alpha(alpha)
            txt_sombra.set_alpha(alpha)

            rect = txt_surf.get_rect(centerx=int(round(tx_tela)), centery=int(round(ty_tela)))
            if rect.left < ox + margem:
                rect.left = ox + margem
            if rect.right > ox + vw - margem:
                rect.right = ox + vw - margem
            if rect.left < ox + margem:
                rect.left = ox + margem

            screen.blit(txt_sombra, (rect.x + off_sh, rect.y + off_sh))
            screen.blit(txt_surf, rect)

    def _desenhar_buffs_ativos(self, screen, viewport: tuple | None = None):
        """Renderiza badges e indicadores com timers de todos os buffs ativos abaixo do inventário (DPI nativo)."""
        if not hasattr(self.jogador, "obter_buffs_ativos"):
            return

        buffs = self.jogador.obter_buffs_ativos()
        if not buffs:
            return

        ox, oy, _vw, _vh, s = viewport if viewport is not None else self._obter_viewport_nativo(screen)
        fonte_buff = self._obter_fonte("buff", s)
        fonte_timer = self._obter_fonte("timer", s)

        start_x = ox + int(round(16 * s))
        start_y = oy + int(round(132 * s))
        badge_w = max(60, int(round(152 * s)))
        badge_h = max(12, int(round(22 * s)))
        raio = max(2, int(round(3 * s)))
        borda_w = max(1, int(round(s)))
        passo_y = badge_h + max(2, int(round(3 * s)))

        for b in buffs:
            bg_rect = (start_x, start_y, badge_w, badge_h)
            cor_bg = b.get("cor_bg", (30, 30, 40))
            cor_borda = b.get("cor", (255, 255, 255))
            pygame.draw.rect(screen, cor_bg, bg_rect, border_radius=raio)
            pygame.draw.rect(screen, cor_borda, bg_rect, width=borda_w, border_radius=raio)

            # Barra de progresso do timer
            timer_val = b.get("timer", 0.0)
            duracao_max = b.get("duracao", 15.0)
            if duracao_max > 0.0 and timer_val < 900.0:
                prog = clamp(timer_val / duracao_max, 0.0, 1.0)
                pad_b = max(2, int(round(2 * s)))
                bar_w = int((badge_w - pad_b * 2) * prog)
                if bar_w > 0:
                    pygame.draw.rect(screen, cor_borda, (start_x + pad_b, start_y + badge_h - pad_b, bar_w, max(1, int(round(s)))))

            # Texto do nome do buff
            nome_surf = renderizar_texto_cacheado(fonte_buff, b["nome"], cor_borda)
            screen.blit(nome_surf, (start_x + max(3, int(round(4 * s))), start_y + max(1, int(round(2 * s)))))

            # Texto do timer
            if timer_val < 900.0:
                timer_str = f"{timer_val:.1f}s"
                timer_surf = renderizar_texto_cacheado(fonte_timer, timer_str, BRANCO)
                t_rect = timer_surf.get_rect(right=start_x + badge_w - max(3, int(round(4 * s))), centery=start_y + badge_h // 2 - max(1, int(round(s))))
                screen.blit(timer_surf, t_rect)

            start_y += passo_y

    def _desenhar_overlay_vitoria(self):
        """Overlay modal de vitória projetado em DPI nativo com grade de estatísticas."""
        screen = self.janela.screen
        scr_w, scr_h = screen.get_size() if hasattr(screen, "get_size") else (LARGURA_TELA, ALTURA_TELA)
        vox, voy, vw, vh, s = self._obter_viewport_nativo(screen)
        px_x = lambda lx: vox + int(round(lx * s))
        px_y = lambda ly: voy + int(round(ly * s))
        px_s = lambda v: max(1, int(round(v * s)))

        if self._overlay_surf is None or self._overlay_surf.get_size() != (scr_w, scr_h):
            self._overlay_surf = pygame.Surface((scr_w, scr_h), pygame.SRCALPHA)
        self._overlay_surf.fill((10, 15, 25, 235))
        screen.blit(self._overlay_surf, (0, 0))

        ox = (LARGURA_TELA - 800) // 2
        oy = (ALTURA_TELA - 600) // 2
        cx_tela = vox + vw // 2

        # Painel central estilizado
        painel_rect = pygame.Rect(px_x(ox + 90), px_y(oy + 40), px_s(620), px_s(520))
        pygame.draw.rect(screen, (25, 32, 45), painel_rect, border_radius=max(4, int(round(8 * s))))
        pygame.draw.rect(screen, DOURADO, painel_rect, width=max(1, int(round(2 * s))), border_radius=max(4, int(round(8 * s))))

        # Faixa superior de destaque
        fonte_tit = self._obter_fonte("tit_vit", s)
        tit_surf = fonte_tit.render(t("ui_geral", "vitoria_titulo"), True, DOURADO)
        tit_rect = tit_surf.get_rect(centerx=cx_tela, top=px_y(oy + 60))
        screen.blit(tit_surf, tit_rect)

        minutos = int(self.tempo_sobrevivencia // 60)
        segundos = int(self.tempo_sobrevivencia % 60)
        tempo_str = t("ui_geral", "vitoria_tempo_valor", min=minutos, seg=segundos, tempo_str=f"{self.tempo_sobrevivencia:.1f}")

        fonte_sub = self._obter_fonte("sub_vit", s)
        sub_surf = fonte_sub.render(t("ui_geral", "vitoria_subtitulo", min=minutos, seg=segundos), True, (200, 220, 240))
        sub_rect = sub_surf.get_rect(centerx=cx_tela, top=px_y(oy + 95))
        screen.blit(sub_surf, sub_rect)

        # Quadro de estatísticas internas
        quadro_rect = pygame.Rect(px_x(ox + 120), px_y(oy + 130), px_s(560), px_s(280))
        pygame.draw.rect(screen, (15, 20, 30), quadro_rect, border_radius=max(3, int(round(6 * s))))
        pygame.draw.rect(screen, (45, 60, 80), quadro_rect, width=max(1, int(round(s))), border_radius=max(3, int(round(6 * s))))

        fonte_stat_label = self._obter_fonte("stat_label", s)
        fonte_stat_val = self._obter_fonte("stat_val", s)
        fonte_stat_destaque = self._obter_fonte("stat_destaque", s)

        tempo_real_vit = float(
            self.estatisticas_partida_resultado.get("tempo_real", getattr(self, "tempo_real_partida", self.tempo_sobrevivencia))
        )
        exibir_duplo_vit = bool(
            getattr(self, "velocidade_alterada_na_partida", False)
            or abs(self.tempo_sobrevivencia - tempo_real_vit) >= 0.5
        )
        if exibir_duplo_vit:
            min_r = int(tempo_real_vit // 60)
            seg_r = int(tempo_real_vit % 60)
            tempo_real_str = t("ui_geral", "vitoria_tempo_valor", min=min_r, seg=seg_r, tempo_str=f"{tempo_real_vit:.1f}")
            stats_data = [
                (t("ui_geral", "vitoria_stat_tempo_jogo"), tempo_str, DOURADO),
                (t("ui_geral", "vitoria_stat_tempo_real"), tempo_real_str, (34, 211, 238)),
                (t("ui_geral", "vitoria_stat_abates"), f"{self.abates}", AMARELO_XP),
                (t("ui_geral", "vitoria_stat_dano"), f"{self.dano_total_causado:,}", (255, 100, 100)),
                (
                    t("ui_geral", "vitoria_stat_configs"),
                    t("ui_geral", "vitoria_stat_configs_val", desbloqueadas=len(self.gerenciador_config.desbloqueadas), total_configs=len(CONFIGURACOES_GAMEPLAY)),
                    AZUL_CIANO,
                ),
                (
                    t("ui_geral", "vitoria_stat_mult"),
                    t("ui_geral", "vitoria_stat_mult_val", mult=self.estatisticas_partida_resultado.get("mult_dif", 1.0)),
                    (180, 210, 240),
                ),
            ]
            start_y = oy + 142
            step_y = 28
        else:
            stats_data = [
                (t("ui_geral", "vitoria_stat_tempo"), tempo_str, DOURADO),
                (t("ui_geral", "vitoria_stat_abates"), f"{self.abates}", AMARELO_XP),
                (t("ui_geral", "vitoria_stat_dano"), f"{self.dano_total_causado:,}", (255, 100, 100)),
                (
                    t("ui_geral", "vitoria_stat_configs"),
                    t("ui_geral", "vitoria_stat_configs_val", desbloqueadas=len(self.gerenciador_config.desbloqueadas), total_configs=len(CONFIGURACOES_GAMEPLAY)),
                    AZUL_CIANO,
                ),
                (
                    t("ui_geral", "vitoria_stat_mult"),
                    t("ui_geral", "vitoria_stat_mult_val", mult=self.estatisticas_partida_resultado.get("mult_dif", 1.0)),
                    (180, 210, 240),
                ),
            ]
            start_y = oy + 145
            step_y = 34
        for i, (label, val_str, cor_val) in enumerate(stats_data):
            cur_y = px_y(start_y + i * step_y)
            lbl_surf = fonte_stat_label.render(label, True, (180, 195, 215))
            screen.blit(lbl_surf, (px_x(ox + 140), cur_y))

            val_surf = fonte_stat_val.render(val_str, True, cor_val)
            val_rect = val_surf.get_rect(right=px_x(ox + 660), top=cur_y)
            screen.blit(val_surf, val_rect)

        # Linha de separação
        pygame.draw.line(screen, (50, 65, 85), (px_x(ox + 140), px_y(oy + 315)), (px_x(ox + 660), px_y(oy + 315)), width=max(1, int(round(s))))

        # Pontuação Final
        score_val = self.estatisticas_partida_resultado.get("score_final", self.pontos)
        score_lbl = fonte_stat_destaque.render(t("ui_geral", "vitoria_pontuacao_lbl"), True, DOURADO)
        screen.blit(score_lbl, (px_x(ox + 140), px_y(oy + 330)))

        score_num_surf = fonte_stat_destaque.render(t("ui_geral", "vitoria_pontuacao_val", pontos=score_val), True, DOURADO)
        score_num_rect = score_num_surf.get_rect(right=px_x(ox + 660), top=px_y(oy + 330))
        screen.blit(score_num_surf, score_num_rect)

        # Badge de Recorde Histórico se atingido
        if self.estatisticas_partida_resultado.get("novo_recorde_pontos", False):
            badge_rec_surf = fonte_stat_val.render(t("ui_geral", "vitoria_novo_recorde"), True, AMARELO_XP)
            badge_rec_rect = badge_rec_surf.get_rect(centerx=cx_tela, top=px_y(oy + 375))
            screen.blit(badge_rec_surf, badge_rec_rect)

        # Rodapé com atalhos de navegação
        fonte_btn = self._obter_fonte("btn", s)
        fonte_btn_sub = self._obter_fonte("btn_sub", s)

        btn1_surf = fonte_btn.render(t("ui_geral", "vitoria_btn_jogar"), True, DOURADO)
        screen.blit(btn1_surf, btn1_surf.get_rect(centerx=cx_tela, top=px_y(oy + 430)))

        btn2_surf = fonte_btn_sub.render(t("ui_geral", "vitoria_btn_menu"), True, (200, 210, 225))
        screen.blit(btn2_surf, btn2_surf.get_rect(centerx=cx_tela, top=px_y(oy + 465)))

        btn3_surf = fonte_btn_sub.render(t("ui_geral", "vitoria_btn_configs"), True, AZUL_CIANO)
        screen.blit(btn3_surf, btn3_surf.get_rect(centerx=cx_tela, top=px_y(oy + 498)))

    def _obter_rects_overlay_pausa(self) -> tuple[pygame.Rect, pygame.Rect]:
        """Retorna os retângulos clicáveis de Continuar e Menu Principal no espaço lógico 1280x720."""
        oy = (ALTURA_TELA - 600) // 2
        cx = LARGURA_TELA // 2
        btn_cont_rect = pygame.Rect(cx - 160, oy + 272, 320, 40)
        btn_menu_rect = pygame.Rect(cx - 160, oy + 324, 320, 40)
        return btn_cont_rect, btn_menu_rect

    def _obter_rect_btn_conquistas_pausa(self) -> pygame.Rect:
        """Retorna o retângulo clicável do botão Conquistas & Firmware (somente leitura) no overlay de pausa."""
        oy = (ALTURA_TELA - 600) // 2
        cx = LARGURA_TELA // 2
        return pygame.Rect(cx - 160, oy + 376, 320, 40)

    def _desenhar_overlay_pausa(self):
        """Overlay modal de pausa projetado em DPI nativo com botões alinhados aos hitboxes lógicos."""
        screen = self.janela.screen
        scr_w, scr_h = screen.get_size() if hasattr(screen, "get_size") else (LARGURA_TELA, ALTURA_TELA)
        vox, voy, vw, _vh, s = self._obter_viewport_nativo(screen)
        px_x = lambda lx: vox + int(round(lx * s))
        px_y = lambda ly: voy + int(round(ly * s))
        px_s = lambda v: max(1, int(round(v * s)))

        if self._overlay_surf is None or self._overlay_surf.get_size() != (scr_w, scr_h):
            self._overlay_surf = pygame.Surface((scr_w, scr_h), pygame.SRCALPHA)
        self._overlay_surf.fill((10, 15, 22, 180))
        screen.blit(self._overlay_surf, (0, 0))

        oy = (ALTURA_TELA - 600) // 2
        cx_tela = vox + vw // 2
        fonte_titulo = self._obter_fonte("tit_pausa", s)
        fonte_sub = self._obter_fonte("sub_pausa", s)

        t_surf = fonte_titulo.render(t("ui_geral", "pausa_titulo"), True, DOURADO)
        t_rect = t_surf.get_rect(centerx=cx_tela, top=px_y(oy + 200))
        screen.blit(t_surf, t_rect)

        btn_cont_l, btn_menu_l = self._obter_rects_overlay_pausa()
        btn_conq_l = self._obter_rect_btn_conquistas_pausa()
        btn_cont_rect = pygame.Rect(px_x(btn_cont_l.x), px_y(btn_cont_l.y), px_s(btn_cont_l.w), px_s(btn_cont_l.h))
        btn_menu_rect = pygame.Rect(px_x(btn_menu_l.x), px_y(btn_menu_l.y), px_s(btn_menu_l.w), px_s(btn_menu_l.h))
        btn_conq_rect = pygame.Rect(px_x(btn_conq_l.x), px_y(btn_conq_l.y), px_s(btn_conq_l.w), px_s(btn_conq_l.h))
        raio = max(3, int(round(6 * s)))
        bw = max(1, int(round(s)))

        pygame.draw.rect(screen, (30, 42, 62), btn_cont_rect, border_radius=raio)
        pygame.draw.rect(screen, AZUL_CIANO, btn_cont_rect, width=bw, border_radius=raio)
        c_surf = fonte_sub.render(t("ui_geral", "pausa_btn_continuar"), True, BRANCO)
        screen.blit(c_surf, c_surf.get_rect(center=btn_cont_rect.center))

        pygame.draw.rect(screen, (52, 34, 24), btn_menu_rect, border_radius=raio)
        pygame.draw.rect(screen, LARANJA_ALERTA, btn_menu_rect, width=bw, border_radius=raio)
        m_surf = fonte_sub.render(t("ui_geral", "pausa_btn_menu"), True, DOURADO)
        screen.blit(m_surf, m_surf.get_rect(center=btn_menu_rect.center))

        pygame.draw.rect(screen, (32, 22, 52), btn_conq_rect, border_radius=raio)
        pygame.draw.rect(screen, ROXO_ACENTO, btn_conq_rect, width=bw, border_radius=raio)
        sys_conq_p = getattr(self, "sistema_conquistas", None)
        rotulo_conq = (
            t("ui_geral", "pausa_btn_conquistas_fw")
            if (sys_conq_p is not None and sys_conq_p.recompensas.get("modificador_run"))
            else t("ui_geral", "pausa_btn_conquistas")
        )
        q_surf = fonte_sub.render(rotulo_conq, True, BRANCO)
        screen.blit(q_surf, q_surf.get_rect(center=btn_conq_rect.center))

        if hasattr(self, "banner_dicas") and self.banner_dicas is not None:
            dica_w = px_s(560)
            dica_rect = pygame.Rect(cx_tela - dica_w // 2, btn_conq_rect.bottom + px_s(18), dica_w, px_s(58))
            self.banner_dicas.desenhar(screen, dica_rect, scale=s)

    def _desenhar_overlay_game_over(self):
        """Overlay de fim de jogo projetado em DPI nativo com estatísticas centralizadas."""
        screen = self.janela.screen
        scr_w, scr_h = screen.get_size() if hasattr(screen, "get_size") else (LARGURA_TELA, ALTURA_TELA)
        vox, voy, vw, _vh, s = self._obter_viewport_nativo(screen)
        px_x = lambda lx: vox + int(round(lx * s))
        px_y = lambda ly: voy + int(round(ly * s))
        px_s = lambda v: max(1, int(round(v * s)))

        if self._overlay_surf is None or self._overlay_surf.get_size() != (scr_w, scr_h):
            self._overlay_surf = pygame.Surface((scr_w, scr_h), pygame.SRCALPHA)
        self._overlay_surf.fill((20, 5, 5, 210))
        screen.blit(self._overlay_surf, (0, 0))

        ox = (LARGURA_TELA - 800) // 2
        oy = (ALTURA_TELA - 600) // 2
        cx_tela = vox + vw // 2

        fonte_tit = self._obter_fonte("tit_go", s)
        fonte_sub = self._obter_fonte("sub_go", s)
        fonte_stat = self._obter_fonte("stat_go", s)
        fonte_prompt = self._obter_fonte("prompt_go", s)

        tit_surf = fonte_tit.render(t("ui_geral", "gameover_titulo"), True, VERMELHO_HP)
        screen.blit(tit_surf, tit_surf.get_rect(centerx=cx_tela, top=px_y(oy + 115)))

        sub_surf = fonte_sub.render(t("ui_geral", "gameover_subtitulo"), True, (200, 180, 180))
        screen.blit(sub_surf, sub_surf.get_rect(centerx=cx_tela, top=px_y(oy + 162)))

        causa_str = getattr(self.jogador, "ultima_causa_morte", "") or t("ui_geral", "causa_padrao")
        causa_surf = fonte_stat.render(t("ui_geral", "gameover_causa", causa=causa_str), True, LARANJA_ALERTA)
        screen.blit(causa_surf, causa_surf.get_rect(centerx=cx_tela, top=px_y(oy + 190)))

        minutos = int(self.tempo_sobrevivencia // 60)
        segundos = int(self.tempo_sobrevivencia % 60)

        # Quadro escuro
        quadro_rect = pygame.Rect(px_x(ox + 150), px_y(oy + 225), px_s(500), px_s(210))
        pygame.draw.rect(screen, (28, 15, 20), quadro_rect, border_radius=max(4, int(round(8 * s))))
        pygame.draw.rect(screen, (80, 40, 50), quadro_rect, width=max(1, int(round(s))), border_radius=max(4, int(round(8 * s))))

        tempo_real_go = float(
            self.estatisticas_partida_resultado.get("tempo_real", getattr(self, "tempo_real_partida", self.tempo_sobrevivencia))
        )
        exibir_duplo_go = bool(
            getattr(self, "velocidade_alterada_na_partida", False)
            or abs(self.tempo_sobrevivencia - tempo_real_go) >= 0.5
        )
        if exibir_duplo_go:
            min_r = int(tempo_real_go // 60)
            seg_r = int(tempo_real_go % 60)
            s_jogo = fonte_stat.render(t("ui_geral", "gameover_tempo_jogo_parte", min=minutos, seg=segundos), True, BRANCO)
            s_sep = fonte_stat.render("  |  ", True, (148, 163, 184))
            s_real = fonte_stat.render(t("ui_geral", "gameover_tempo_real_parte", min=min_r, seg=seg_r), True, (34, 211, 238))
            larg_tot = s_jogo.get_width() + s_sep.get_width() + s_real.get_width()
            tx_go = cx_tela - larg_tot // 2
            ty_go = px_y(oy + 242)
            screen.blit(s_jogo, (tx_go, ty_go))
            screen.blit(s_sep, (tx_go + s_jogo.get_width(), ty_go))
            screen.blit(s_real, (tx_go + s_jogo.get_width() + s_sep.get_width(), ty_go))
        else:
            tempo_surf = fonte_stat.render(t("ui_geral", "gameover_tempo", min=minutos, seg=segundos), True, BRANCO)
            screen.blit(tempo_surf, tempo_surf.get_rect(centerx=cx_tela, top=px_y(oy + 242)))

        abates_surf = fonte_stat.render(t("ui_geral", "gameover_abates", abates=self.abates), True, AMARELO_XP)
        screen.blit(abates_surf, abates_surf.get_rect(centerx=cx_tela, top=px_y(oy + 278)))

        dano_surf = fonte_stat.render(t("ui_geral", "gameover_dano", dano=self.dano_total_causado), True, (255, 120, 120))
        screen.blit(dano_surf, dano_surf.get_rect(centerx=cx_tela, top=px_y(oy + 314)))

        score_val = self.estatisticas_partida_resultado.get("score_final", self.pontos)
        pontos_surf = fonte_stat.render(t("ui_geral", "gameover_pontos", pontos=score_val), True, DOURADO)
        screen.blit(pontos_surf, pontos_surf.get_rect(centerx=cx_tela, top=px_y(oy + 350)))

        if self.estatisticas_partida_resultado.get("novo_recorde_pontos", False):
            rec_surf = fonte_stat.render(t("ui_geral", "gameover_novo_recorde"), True, AMARELO_XP)
            screen.blit(rec_surf, rec_surf.get_rect(centerx=cx_tela, top=px_y(oy + 386)))

        prompt_surf = fonte_prompt.render(t("ui_geral", "gameover_prompt"), True, DOURADO)
        screen.blit(prompt_surf, prompt_surf.get_rect(centerx=cx_tela, top=px_y(oy + 458)))
