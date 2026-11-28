"""
Efeitos de Combate de Movimento e Parry — Protocolo: Batata
Handlers de dash_protocolo, dash_rastro e parry avançado (Firewall, Ventoinha 360°, Postura Riposte).
"""

from collections import deque
import math
from typing import Any, Optional

from src.entidades.holograma import EntidadeHolograma
from src.sistemas.efeitos_combate_base import (
    ContextoCombate,
    EfeitoCombate,
    _aplicar_dano_entidade,
    _aplicar_stun_entidade,
    _distancia_ponto_segmento,
    _eh_boss,
)
from src.utils.math_utils import normalizar_vetor


class EfeitoDashProtocolo(EfeitoCombate):
    id_efeito = "dash_protocolo"
    prioridade = 18

    def __init__(self, modo: str):
        self.modo = modo
        self.snapshots: deque[tuple[float, float, int]] = deque(maxlen=30)
        self._amostra_timer: float = 0.0
        self.sombra_ativa: Optional[EntidadeHolograma] = None
        self.linhas_eletricas: list[dict] = []
        self._ultima_janela_parry_sombra: int = -1
        self._sombra_parry_timer: float = 0.0
        self._sombra_parry_ang: float = 0.0
        self._sombra_parry_ja_atingidos_melee: set[int] = set()

    def tem_sombra_pronta_troca(self) -> bool:
        return (
            self.modo == "sombra_espelho"
            and self.sombra_ativa is not None
            and bool(getattr(self.sombra_ativa, "vivo", False))
        )

    def _resolver_alvo_mira(
        self,
        ctx: ContextoCombate,
        ox: float,
        oy: float,
        projeteis: list | None = None,
        ang_fallback: Optional[float] = None,
    ) -> tuple[float, float]:
        alvo_cena = getattr(ctx.cena, "_ultimo_mouse_mundo", None) if ctx.cena is not None else None
        if isinstance(alvo_cena, (tuple, list)) and len(alvo_cena) >= 2:
            return (float(alvo_cena[0]), float(alvo_cena[1]))
        if ctx.jogador is not None and hasattr(ctx.jogador, "mira_x") and hasattr(ctx.jogador, "mira_y"):
            return (float(ctx.jogador.mira_x), float(ctx.jogador.mira_y))
        if ang_fallback is not None:
            return (ox + math.cos(float(ang_fallback)) * 220.0, oy + math.sin(float(ang_fallback)) * 220.0)
        if ctx.jogador is not None and hasattr(ctx.jogador, "aim_angle"):
            ang = float(getattr(ctx.jogador, "aim_angle", 0.0))
            return (ox + math.cos(ang) * 220.0, oy + math.sin(ang) * 220.0)
        if projeteis:
            for p in projeteis:
                if not getattr(p, "origem_holograma", False) and not getattr(p, "eh_replica", False):
                    dx = float(getattr(p, "dir_x", 1.0))
                    dy = float(getattr(p, "dir_y", 0.0))
                    return (ox + dx * 220.0, oy + dy * 220.0)
        return (ox + 100.0, oy)

    def _tentar_parry_sombra(
        self,
        ctx: ContextoCombate,
        alcance: float = 105.0,
        ang_mira: Optional[float] = None,
    ) -> list:
        if self.sombra_ativa is None or not self.sombra_ativa.vivo:
            return []
        sx_c = self.sombra_ativa.x + self.sombra_ativa.largura * 0.5
        sy_c = self.sombra_ativa.y + self.sombra_ativa.altura * 0.5
        alvo_x, alvo_y = self._resolver_alvo_mira(ctx, sx_c, sy_c, ang_fallback=ang_mira)
        dx, dy = normalizar_vetor(alvo_x - sx_c, alvo_y - sy_c)
        if dx == 0.0 and dy == 0.0:
            dx, dy = 1.0, 0.0

        rebatidos_sombra: list = []
        for p in ctx.projeteis:
            if not getattr(p, "ativo", False) or getattr(p, "dono", "jogador") == "jogador":
                continue
            if getattr(p, "nao_parriavel", False):
                continue
            if getattr(p, "origem_holograma", False) or getattr(p, "eh_replica", False):
                continue
            pcx = float(getattr(p, "x", 0.0)) + float(getattr(p, "largura", 8)) * 0.5
            pcy = float(getattr(p, "y", 0.0)) + float(getattr(p, "altura", 8)) * 0.5
            if math.hypot(pcx - sx_c, pcy - sy_c) <= alcance:
                p.dono = "jogador"
                p.dir_x = dx
                p.dir_y = dy
                p.velocidade = float(getattr(p, "velocidade", 300.0)) * 1.5
                p.dano = max(1, int(round(getattr(p, "dano", 1) * 3.0 * float(self.sombra_ativa.dano_mult))))
                p.refletido_parry = True
                p.parried = True
                p.origem_holograma = True
                p.eh_replica = True
                p.cor = (80, 230, 255)
                p.tempo_vida = max(float(getattr(p, "tempo_vida", 0.0)), 2.0)
                p.tempo_vida_restante = max(float(getattr(p, "tempo_vida_restante", 0.0)), 2.0)
                if hasattr(p, "alvos_atingidos"):
                    p.alvos_atingidos.clear()
                rebatidos_sombra.append(p)
        return rebatidos_sombra

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if self.linhas_eletricas:
            self.linhas_eletricas = [
                ln for ln in self.linhas_eletricas if (ln.__setitem__("tempo", ln["tempo"] - dt) or True) and ln["tempo"] > 0.0
            ]

        if self.modo == "propulsor_instavel" and ctx.jogador is not None:
            ctx.jogador.dash_cargas_max = 2
            ctx.jogador.dash_recarga_mult = 1.35
            ctx.jogador.dash_sem_iframes = True
        elif self.modo == "rollback_estado" and ctx.jogador is not None:
            self._amostra_timer += dt
            if not self.snapshots or self._amostra_timer >= 0.10:
                if self._amostra_timer >= 0.10:
                    self._amostra_timer = max(0.0, self._amostra_timer - 0.10)
                self.snapshots.append(
                    (
                        float(getattr(ctx.jogador, "x", 0.0)),
                        float(getattr(ctx.jogador, "y", 0.0)),
                        int(getattr(ctx.jogador, "hp", 100)),
                    )
                )
        if self.sombra_ativa is not None and not self.sombra_ativa.vivo:
            self.sombra_ativa = None
            self._sombra_parry_timer = 0.0
        elif self._sombra_parry_timer > 0.0:
            self._sombra_parry_timer = max(0.0, self._sombra_parry_timer - dt)
            if self.modo == "sombra_espelho" and self.sombra_ativa is not None and ctx.profundidade_recursao < 1:
                self._tentar_parry_sombra(ctx, ang_mira=self._sombra_parry_ang)

    def ao_dash(
        self,
        ctx: ContextoCombate,
        origem: tuple[float, float],
        destino: tuple[float, float],
    ) -> None:
        if self.modo == "teleporte_buffer" and ctx.jogador is not None:
            if ctx.cena is not None:
                larg = float(getattr(ctx.jogador, "largura", 32))
                alt = float(getattr(ctx.jogador, "altura", 32))
                arena_w = float(getattr(ctx.cena, "largura_arena", 2240.0))
                arena_h = float(getattr(ctx.cena, "altura_arena", 1560.0))
                dest_cx = max(larg * 0.5, min(arena_w - larg * 0.5, float(destino[0])))
                dest_cy = max(alt * 0.5, min(arena_h - alt * 0.5, float(destino[1])))
                ctx.jogador.x = dest_cx - larg * 0.5
                ctx.jogador.y = dest_cy - alt * 0.5
                if hasattr(ctx.jogador, "dash_ativo_timer"):
                    ctx.jogador.dash_ativo_timer = 0.0
                destino_efetivo = (dest_cx, dest_cy)
            else:
                ctx.jogador.x = float(destino[0])
                ctx.jogador.y = float(destino[1])
                destino_efetivo = destino

            if hasattr(ctx.jogador, "dash_cooldown_restante"):
                ctx.jogador.dash_cooldown_restante = float(ctx.jogador.dash_cooldown_restante) + 0.6
            self.linhas_eletricas.append(
                {"origem": origem, "destino": destino_efetivo, "tempo": 0.35, "duracao": 0.35}
            )
            for inim in ctx.inimigos:
                if not getattr(inim, "vivo", True):
                    continue
                ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 32) * 0.5
                iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 32) * 0.5
                if _distancia_ponto_segmento(ix, iy, origem[0], origem[1], destino_efetivo[0], destino_efetivo[1]) <= 40.0:
                    _aplicar_dano_entidade(inim, 28, ctx=ctx, origem="blink")

        elif self.modo == "sombra_espelho" and ctx.jogador is not None:
            if self.sombra_ativa is not None and self.sombra_ativa.vivo:
                sx, sy = self.sombra_ativa.x, self.sombra_ativa.y
                self.sombra_ativa.x, self.sombra_ativa.y = ctx.jogador.x, ctx.jogador.y
                ctx.jogador.x, ctx.jogador.y = sx, sy
                if hasattr(ctx.jogador, "dash_ativo_timer"):
                    ctx.jogador.dash_ativo_timer = 0.0
            else:
                sx_spawn = float(destino[0]) - 16.0
                sy_spawn = float(destino[1]) - 16.0
                if ctx.cena is not None:
                    arena_w = float(getattr(ctx.cena, "largura_arena", 2240.0))
                    arena_h = float(getattr(ctx.cena, "altura_arena", 1560.0))
                    sx_spawn = max(0.0, min(arena_w - 32.0, sx_spawn))
                    sy_spawn = max(0.0, min(arena_h - 32.0, sy_spawn))
                sombra = EntidadeHolograma(
                    x=sx_spawn,
                    y=sy_spawn,
                    modo="sombra",
                    duracao=3.5,
                    dano_mult=0.55,
                )
                self.sombra_ativa = sombra
                if ctx.hologramas is not None:
                    ctx.hologramas.append(sombra)
                # 1o toque de Sombra Espelho nao move Cleiton nem consome cooldown antes da troca
                if hasattr(ctx.jogador, "dash_ativo_timer"):
                    ctx.jogador.dash_ativo_timer = 0.0
                if hasattr(ctx.jogador, "dash_cooldown_restante"):
                    ctx.jogador.dash_cooldown_restante = 0.0
                if hasattr(ctx.jogador, "dash_cargas_atuais") and hasattr(ctx.jogador, "dash_cargas_max"):
                    ctx.jogador.dash_cargas_atuais = ctx.jogador.dash_cargas_max

        elif self.modo == "rollback_estado" and ctx.jogador is not None and self.snapshots:
            rx, ry, rhp = self.snapshots[0]
            ctx.jogador.x = rx
            ctx.jogador.y = ry
            if hasattr(ctx.jogador, "dash_ativo_timer"):
                ctx.jogador.dash_ativo_timer = 0.0
            if hasattr(ctx.jogador, "dash_cooldown_restante"):
                ctx.jogador.dash_cooldown_restante = max(float(ctx.jogador.dash_cooldown_restante), 3.2)
            hp_atual = int(getattr(ctx.jogador, "hp", rhp))
            if rhp > hp_atual:
                hp_max = int(getattr(ctx.jogador, "hp_max", rhp))
                cura = int(round((rhp - hp_atual) * 0.5))
                ctx.jogador.hp = min(hp_max, hp_atual + cura)
            # Onda de choque na chegada
            cx = rx + getattr(ctx.jogador, "largura", 32) * 0.5
            cy = ry + getattr(ctx.jogador, "altura", 32) * 0.5
            for inim in ctx.inimigos:
                if not getattr(inim, "vivo", True):
                    continue
                ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 32) * 0.5
                iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 32) * 0.5
                dx, dy = ix - cx, iy - cy
                if math.hypot(dx, dy) <= 140.0:
                    _aplicar_dano_entidade(inim, 30, ctx=ctx, origem="rollback")
                    if hasattr(inim, "aplicar_knockback"):
                        nx, ny = normalizar_vetor(dx, dy)
                        inim.aplicar_knockback(nx, ny, 320.0)

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        if (
            self.modo != "sombra_espelho"
            or self.sombra_ativa is None
            or not self.sombra_ativa.vivo
            or ctx.profundidade_recursao >= 1
        ):
            return []
        sx_c = self.sombra_ativa.x + self.sombra_ativa.largura * 0.5
        sy_c = self.sombra_ativa.y + self.sombra_ativa.altura * 0.5
        alvo_x, alvo_y = self._resolver_alvo_mira(ctx, sx_c, sy_c, projeteis=projeteis)
        return self.sombra_ativa.replicar_disparo(projeteis, alvo_x, alvo_y, max_replicas=12)

    def ao_parry(
        self,
        ctx: ContextoCombate,
        projeteis_rebatidos: list,
        ang_mira: Optional[float] = None,
        apenas_ativacao: bool = False,
    ) -> None:
        if (
            self.modo != "sombra_espelho"
            or self.sombra_ativa is None
            or not self.sombra_ativa.vivo
            or ctx.profundidade_recursao >= 1
        ):
            return
        sx_c = self.sombra_ativa.x + self.sombra_ativa.largura * 0.5
        sy_c = self.sombra_ativa.y + self.sombra_ativa.altura * 0.5
        arma_melee = getattr(ctx.jogador, "arma_melee", None) if ctx.jogador is not None else None
        alcance = float(getattr(arma_melee, "parry_alcance", 105.0)) if arma_melee is not None else 105.0
        janela_id = int(getattr(arma_melee, "parry_janela_id", -1)) if arma_melee is not None else -1

        alvo_x, alvo_y = self._resolver_alvo_mira(ctx, sx_c, sy_c, ang_fallback=ang_mira)
        ang_sombra = math.atan2(alvo_y - sy_c, alvo_x - sx_c)
        self._sombra_parry_ang = ang_sombra

        nova_janela = (janela_id == -1) or (janela_id != self._ultima_janela_parry_sombra)
        if nova_janela:
            self._ultima_janela_parry_sombra = janela_id
            self._sombra_parry_ja_atingidos_melee.clear()
            dur = float(getattr(arma_melee, "parry_duracao", 0.25)) if arma_melee is not None else 0.25
            self._sombra_parry_timer = max(self._sombra_parry_timer, dur)
            if ctx.particulas is not None:
                if hasattr(ctx.particulas, "adicionar_arco_parry"):
                    ctx.particulas.adicionar_arco_parry(
                        sx_c,
                        sy_c,
                        ang_sombra,
                        raio=alcance,
                        arco_graus=160.0,
                        mostrar_texto=False,
                        cor=(80, 230, 255),
                    )
                if hasattr(ctx.particulas, "emitir_onda_choque"):
                    ctx.particulas.emitir_onda_choque(sx_c, sy_c, raio_max=alcance, cor=(80, 230, 255))
            dano_onda_sombra = max(1, int(round(20 * float(self.sombra_ativa.dano_mult))))
            for inim in list(ctx.inimigos):
                if not getattr(inim, "vivo", True) or getattr(inim, "em_fase", False) or _eh_boss(inim):
                    continue
                if id(inim) in self._sombra_parry_ja_atingidos_melee:
                    continue
                ix = float(getattr(inim, "x", 0.0)) + float(getattr(inim, "largura", 28)) * 0.5
                iy = float(getattr(inim, "y", 0.0)) + float(getattr(inim, "altura", 28)) * 0.5
                dist_i = math.hypot(ix - sx_c, iy - sy_c)
                if dist_i <= alcance:
                    self._sombra_parry_ja_atingidos_melee.add(id(inim))
                    if dist_i > 1e-4 and hasattr(inim, "aplicar_knockback"):
                        inim.aplicar_knockback((ix - sx_c) / dist_i, (iy - sy_c) / dist_i, 240.0)
                    _aplicar_dano_entidade(inim, dano_onda_sombra, ctx=ctx, origem="sombra_parry")
                    _aplicar_stun_entidade(inim, 0.35)

        rebatidos_sombra = self._tentar_parry_sombra(ctx, alcance=alcance, ang_mira=ang_mira)
        if rebatidos_sombra:
            if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_faiscas"):
                ctx.particulas.emitir_faiscas(sx_c, sy_c, cor=(80, 230, 255), qtd=6)
            if ctx.cena is not None:
                audio = getattr(ctx.cena, "sistema_audio", None)
                if audio is not None and hasattr(audio, "tocar_parry_clang"):
                    audio.tocar_parry_clang(pitch_mult=1.18)

    def ao_pos_render_mundo(self, ctx: ContextoCombate, superficie: Any, camera: Any = None) -> None:
        if superficie is None:
            return
        import pygame
        for ln in self.linhas_eletricas:
            ox, oy = ln["origem"]
            dx, dy = ln["destino"]
            tx1 = int(camera.transform_x(ox)) if camera else int(ox)
            ty1 = int(camera.transform_y(oy)) if camera else int(oy)
            tx2 = int(camera.transform_x(dx)) if camera else int(dx)
            ty2 = int(camera.transform_y(dy)) if camera else int(dy)
            dur = max(0.01, float(ln.get("duracao", 0.35)))
            ratio = max(0.0, min(1.0, float(ln.get("tempo", 0.0)) / dur))
            w_ext = max(3, int(round(9 * ratio)))
            pygame.draw.line(superficie, (56, 189, 248), (tx1, ty1), (tx2, ty2), width=w_ext)
            pygame.draw.line(superficie, (240, 252, 255), (tx1, ty1), (tx2, ty2), width=max(1, w_ext // 2))
            r_pt = max(3, int(round(10 * ratio)))
            pygame.draw.circle(superficie, (56, 189, 248), (tx1, ty1), r_pt, width=2)
            pygame.draw.circle(superficie, (240, 252, 255), (tx2, ty2), r_pt, width=2)
        if self._sombra_parry_timer > 0.0 and self.sombra_ativa is not None and self.sombra_ativa.vivo:
            sx_c = self.sombra_ativa.x + self.sombra_ativa.largura * 0.5
            sy_c = self.sombra_ativa.y + self.sombra_ativa.altura * 0.5
            tx = int(camera.transform_x(sx_c)) if camera else int(sx_c)
            ty = int(camera.transform_y(sy_c)) if camera else int(sy_c)
            pygame.draw.circle(superficie, (80, 230, 255), (tx, ty), 32, width=2)


class EfeitoDashRastro(EfeitoCombate):
    id_efeito = "dash_rastro"
    prioridade = 22

    def __init__(self, modo: str):
        self.modo = modo
        self.sobreaquecimento_timer: float = 0.0
        self.zonas_fogo: list[dict] = []
        self.vortices: list[dict] = []
        self.vortices_vacuo: list[dict] = self.vortices
        self.subprocessos_pendentes: list[dict] = []
        self.feixes_subprocesso: list[dict] = []

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if self.sobreaquecimento_timer > 0.0:
            self.sobreaquecimento_timer = max(0.0, self.sobreaquecimento_timer - dt)

        if self.modo == "vacuo_io" and ctx.jogador is not None:
            ctx.jogador.dash_alcance_mult = 0.75
        elif self.modo == "subprocesso_atrasado" and ctx.jogador is not None:
            ctx.jogador.dash_alcance_mult = 0.85

        # Zonas incandescentes de exaustao_termica
        if self.zonas_fogo:
            ativas: list[dict] = []
            for z in self.zonas_fogo:
                z["tempo"] -= dt
                z["tick"] -= dt
                if z["tempo"] > 0.0:
                    if z["tick"] <= 0.0:
                        z["tick"] = 0.35
                        for inim in ctx.inimigos:
                            if not getattr(inim, "vivo", True):
                                continue
                            ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 32) * 0.5
                            iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 32) * 0.5
                            if math.hypot(ix - z["x"], iy - z["y"]) <= z["raio"]:
                                _aplicar_dano_entidade(inim, 8, ctx=ctx, origem="exaustao_termica")
                                if hasattr(inim, "vulneravel_timer"):
                                    inim.vulneravel_timer = max(float(getattr(inim, "vulneravel_timer", 0.0)), 1.5)
                                    inim.vulneravel_mult = max(float(getattr(inim, "vulneravel_mult", 1.0)), 1.25)
                    ativas.append(z)
            self.zonas_fogo = ativas

        # Vórtices de vacuo_io
        if self.vortices:
            v_ativos: list[dict] = []
            for v in self.vortices:
                v["tempo"] -= dt
                if v["tempo"] > 0.0:
                    for inim in ctx.inimigos:
                        if not getattr(inim, "vivo", True) or _eh_boss(inim):
                            continue
                        ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 32) * 0.5
                        iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 32) * 0.5
                        dx, dy = v["x"] - ix, v["y"] - iy
                        dist = math.hypot(dx, dy)
                        if 8.0 < dist <= v["raio"]:
                            nx, ny = normalizar_vetor(dx, dy)
                            inim.x = float(inim.x) + nx * 160.0 * dt
                            inim.y = float(inim.y) + ny * 160.0 * dt
                            if ctx.cena is not None and hasattr(ctx.cena, "_clamp_entidade_arena"):
                                ctx.cena._clamp_entidade_arena(inim)
                    for d in ctx.drops or []:
                        if getattr(d, "coletado", False) or not getattr(d, "ativo", True):
                            continue
                        if getattr(d, "tipo", "") in ("overclock", "powerup"):
                            continue
                        dx_d = v["x"] - (float(getattr(d, "x", 0.0)) + float(getattr(d, "largura", 16)) * 0.5)
                        dy_d = v["y"] - (float(getattr(d, "y", 0.0)) + float(getattr(d, "altura", 16)) * 0.5)
                        dist_d = math.hypot(dx_d, dy_d)
                        if 8.0 < dist_d <= v["raio"]:
                            nxd, nyd = normalizar_vetor(dx_d, dy_d)
                            d.x = float(d.x) + nxd * 220.0 * dt
                            d.y = float(d.y) + nyd * 220.0 * dt
                    v_ativos.append(v)
            self.vortices[:] = v_ativos

        if self.feixes_subprocesso:
            self.feixes_subprocesso[:] = [
                {**f, "tempo": f["tempo"] - dt}
                for f in self.feixes_subprocesso
                if f["tempo"] - dt > 0.0
            ]

        # Subprocesso atrasado (dispara após 0.75s indo até a posição atual do jogador)
        if self.subprocessos_pendentes:
            restantes: list[dict] = []
            for sp in self.subprocessos_pendentes:
                sp["tempo"] -= dt
                if sp["tempo"] <= 0.0:
                    ox, oy = sp["origem"]
                    if (
                        ctx.jogador is not None
                        and hasattr(ctx.jogador, "x")
                        and hasattr(ctx.jogador, "y")
                    ):
                        dx = float(ctx.jogador.x) + float(getattr(ctx.jogador, "largura", 32)) * 0.5
                        dy = float(ctx.jogador.y) + float(getattr(ctx.jogador, "altura", 32)) * 0.5
                    else:
                        dx, dy = sp["destino"]
                    for inim in ctx.inimigos:
                        if not getattr(inim, "vivo", True):
                            continue
                        ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 32) * 0.5
                        iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 32) * 0.5
                        if _distancia_ponto_segmento(ix, iy, ox, oy, dx, dy) <= 40.0:
                            _aplicar_dano_entidade(inim, 30, ctx=ctx, origem="subprocesso_atrasado")
                            _aplicar_stun_entidade(inim, 1.1)
                    self.feixes_subprocesso.append({
                        "origem": (ox, oy),
                        "destino": (dx, dy),
                        "tempo": 0.35,
                        "duracao": 0.35,
                    })
                else:
                    restantes.append(sp)
            self.subprocessos_pendentes = restantes

    def ao_dash(
        self,
        ctx: ContextoCombate,
        origem: tuple[float, float],
        destino: tuple[float, float],
    ) -> None:
        if self.modo == "exaustao_termica":
            self.sobreaquecimento_timer = 1.2
            mx = (origem[0] + destino[0]) * 0.5
            my = (origem[1] + destino[1]) * 0.5
            for px, py in (origem, (mx, my), destino):
                self.zonas_fogo.append({"x": px, "y": py, "raio": 48.0, "tempo": 3.5, "tick": 0.0})
        elif self.modo == "vacuo_io":
            self.vortices.append({"x": float(origem[0]), "y": float(origem[1]), "raio": 95.0, "tempo": 3.5})
        elif self.modo == "subprocesso_atrasado":
            if ctx.jogador is not None and hasattr(ctx.jogador, "dash_cooldown_restante"):
                ctx.jogador.dash_cooldown_restante = float(ctx.jogador.dash_cooldown_restante) + 0.4
            self.subprocessos_pendentes.append({"origem": origem, "destino": destino, "tempo": 0.75})
        elif self.modo == "thread_fantasma":
            clone = EntidadeHolograma(
                x=origem[0],
                y=origem[1],
                modo="clone_agro",
                duracao=2.5,
                hp=80,
                raio_agro=280.0,
            )
            if ctx.hologramas is not None:
                ctx.hologramas.append(clone)


class EfeitoParryAvancado(EfeitoCombate):
    id_efeito = "parry_avancado"
    prioridade = 24

    def __init__(self, precisao: str, efeito: str):
        self.precisao = precisao
        self.efeito = efeito
        self.barreiras_firewall: list[dict] = []
        self.ventoinha_timer: float = 0.0
        self.cortes_pendentes: int = 0
        self._corte_intervalo: float = 0.0
        self.estocadas_riposte: list[dict] = []
        self.postura_ring_timer: float = 0.0
        self._riposte_inimigos_janela: set[int] = set()

    def _disparar_estocada_riposte(
        self,
        ctx: ContextoCombate,
        jx_c: float,
        jy_c: float,
        ang_mira: Optional[float] = None,
    ) -> None:
        if ang_mira is not None:
            ang = float(ang_mira)
        else:
            alvo_cena = getattr(ctx.cena, "_ultimo_mouse_mundo", None) if ctx.cena is not None else None
            if isinstance(alvo_cena, (tuple, list)) and len(alvo_cena) >= 2:
                ang = math.atan2(float(alvo_cena[1]) - jy_c, float(alvo_cena[0]) - jx_c)
            else:
                ang = float(getattr(ctx.jogador, "aim_angle", 0.0)) if ctx.jogador is not None else 0.0
        alcance = 240.0
        dx_end = jx_c + math.cos(ang) * alcance
        dy_end = jy_c + math.sin(ang) * alcance
        mult_dano = float(getattr(ctx.mods, "dano_armas_mult", 1.0)) if ctx.mods else 1.0
        dano_estocada = max(1, int(round(45 * mult_dano)))
        for inim in ctx.inimigos:
            if not getattr(inim, "vivo", True) or getattr(inim, "em_fase", False):
                continue
            ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 28) * 0.5
            iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 28) * 0.5
            if _distancia_ponto_segmento(ix, iy, jx_c, jy_c, dx_end, dy_end) <= 23.0 + max(getattr(inim, "largura", 28), getattr(inim, "altura", 28)) * 0.3:
                _aplicar_dano_entidade(inim, dano_estocada, ctx=ctx, origem="parry")
                _aplicar_stun_entidade(inim, 1.5)
        self.estocadas_riposte.append(
            {
                "ox": jx_c,
                "oy": jy_c,
                "dx": dx_end,
                "dy": dy_end,
                "tempo": 0.28,
                "duracao": 0.28,
            }
        )

    def _executar_corte_ventoinha(self, ctx: ContextoCombate) -> None:
        if ctx.jogador is None:
            return
        jx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
        jy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
        mult_dano = float(getattr(ctx.mods, "dano_armas_mult", 1.0)) if ctx.mods else 1.0
        dano_corte = max(1, int(round(32 * mult_dano)))
        if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_onda_choque"):
            ctx.particulas.emitir_onda_choque(jx, jy, raio_max=95.0, cor=(125, 240, 255))
        for inim in list(ctx.inimigos):
            if not getattr(inim, "vivo", True) or getattr(inim, "em_fase", False):
                continue
            ix = getattr(inim, "x", 0.0) + getattr(inim, "largura", 32) * 0.5
            iy = getattr(inim, "y", 0.0) + getattr(inim, "altura", 32) * 0.5
            dist = math.hypot(ix - jx, iy - jy)
            raio_hit = 95.0 + max(getattr(inim, "largura", 28), getattr(inim, "altura", 28)) * 0.35
            if dist <= raio_hit:
                dano_ef = _aplicar_dano_entidade(inim, dano_corte)
                if dist > 1e-4 and hasattr(inim, "aplicar_knockback"):
                    inim.aplicar_knockback((ix - jx) / dist, (iy - jy) / dist, 220.0)
                if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_faiscas"):
                    ctx.particulas.emitir_faiscas(ix, iy, cor=(186, 230, 253), qtd=4)
                if ctx.cena is not None:
                    ctx.cena.dano_total_causado = getattr(ctx.cena, "dano_total_causado", 0) + (
                        int(dano_ef) if isinstance(dano_ef, (int, float)) else dano_corte
                    )
                    if not getattr(inim, "vivo", True) and hasattr(ctx.cena, "_registrar_abate_inimigo"):
                        ctx.cena._registrar_abate_inimigo(inim, ctx.mods, origem="parry")

    def _pulverizar_projeteis_ventoinha(self, ctx: ContextoCombate) -> int:
        if ctx.jogador is None:
            return 0
        jx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
        jy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
        pulverizados = 0
        for p in ctx.projeteis:
            if getattr(p, "dono", "jogador") == "inimigo" and getattr(p, "ativo", True):
                if getattr(p, "nao_parriavel", False):
                    continue
                px_c = getattr(p, "x", 0.0) + getattr(p, "largura", 8) * 0.5
                py_c = getattr(p, "y", 0.0) + getattr(p, "altura", 8) * 0.5
                r_p = max(float(getattr(p, "largura", 8)), float(getattr(p, "altura", 8))) * 0.45
                if math.hypot(px_c - jx, py_c - jy) <= 105.0 + r_p:
                    p.ativo = False
                    pulverizados += 1
                    if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_faiscas"):
                        ctx.particulas.emitir_faiscas(px_c, py_c, cor=(224, 242, 254), qtd=4)
        return pulverizados

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if self.postura_ring_timer > 0.0:
            self.postura_ring_timer = max(0.0, self.postura_ring_timer - dt)
            if self.precisao == "postura_riposte" and ctx.jogador is not None:
                jw = float(getattr(ctx.jogador, "largura", 32))
                jh = float(getattr(ctx.jogador, "altura", 32))
                jx_c = float(getattr(ctx.jogador, "x", 0.0)) + jw * 0.5
                jy_c = float(getattr(ctx.jogador, "y", 0.0)) + jh * 0.5
                tocado = False
                for inim in list(ctx.inimigos):
                    if not getattr(inim, "vivo", True) or getattr(inim, "em_fase", False):
                        continue
                    if id(inim) in self._riposte_inimigos_janela:
                        continue
                    iw = float(getattr(inim, "largura", 28))
                    ih = float(getattr(inim, "altura", 28))
                    ix = float(getattr(inim, "x", 0.0)) + iw * 0.5
                    iy = float(getattr(inim, "y", 0.0)) + ih * 0.5
                    if (
                        abs(ix - jx_c) <= jw * 0.5 + iw * 0.5 + 6.0
                        and abs(iy - jy_c) <= jh * 0.5 + ih * 0.5 + 6.0
                    ):
                        self._riposte_inimigos_janela.add(id(inim))
                        tocado = True
                        _aplicar_stun_entidade(inim, 1.5)
                        if hasattr(inim, "aplicar_knockback"):
                            nx, ny = normalizar_vetor(ix - jx_c, iy - jy_c)
                            if nx == 0.0 and ny == 0.0:
                                nx = 1.0
                            inim.aplicar_knockback(nx, ny, 320.0)
                if tocado:
                    arma_melee = getattr(ctx.jogador, "arma_melee", None)
                    if arma_melee is not None:
                        arma_melee.parry_acertou = True
                    self._disparar_estocada_riposte(ctx, jx_c, jy_c)
            if self.postura_ring_timer <= 0.0:
                self._riposte_inimigos_janela.clear()
        if self.estocadas_riposte:
            for est in self.estocadas_riposte:
                est["tempo"] -= dt
            self.estocadas_riposte = [est for est in self.estocadas_riposte if est["tempo"] > 0.0]
        if self.barreiras_firewall:
            restantes: list[dict] = []
            for b in self.barreiras_firewall:
                b["tempo"] -= dt
                if b["tempo"] > 0.0:
                    r_b = max(12.0, float(b.get("raio", 65.0)))
                    ang = float(b.get("ang", 0.0))
                    perp_x, perp_y = -math.sin(ang), math.cos(ang)
                    p1x = float(b["x"]) - perp_x * r_b
                    p1y = float(b["y"]) - perp_y * r_b
                    p2x = float(b["x"]) + perp_x * r_b
                    p2y = float(b["y"]) + perp_y * r_b
                    for p in ctx.projeteis:
                        if getattr(p, "dono", "jogador") == "inimigo" and getattr(p, "ativo", True):
                            px_c = getattr(p, "x", 0.0) + getattr(p, "largura", 8) * 0.5
                            py_c = getattr(p, "y", 0.0) + getattr(p, "altura", 8) * 0.5
                            r_p = max(float(getattr(p, "largura", 8)), float(getattr(p, "altura", 8))) * 0.45
                            if _distancia_ponto_segmento(px_c, py_c, p1x, p1y, p2x, p2y) <= 9.0 + r_p:
                                p.ativo = False
                    restantes.append(b)
            self.barreiras_firewall = restantes

        if self.ventoinha_timer > 0.0:
            self.ventoinha_timer = max(0.0, self.ventoinha_timer - dt)
            self._pulverizar_projeteis_ventoinha(ctx)
            if self.cortes_pendentes > 0:
                self._corte_intervalo -= dt
                if self._corte_intervalo <= 0.0:
                    self._executar_corte_ventoinha(ctx)
                    self.cortes_pendentes -= 1
                    self._corte_intervalo = 0.30

    def ao_parry(
        self,
        ctx: ContextoCombate,
        projeteis_rebatidos: list,
        ang_mira: Optional[float] = None,
        apenas_ativacao: bool = False,
    ) -> None:
        if self.precisao == "postura_riposte" and ctx.jogador is not None:
            ctx.jogador.enraizado_timer = 0.45
            ctx.jogador.riposte_invuln_timer = 0.45
            self.postura_ring_timer = max(self.postura_ring_timer, 0.45)
            if apenas_ativacao:
                self._riposte_inimigos_janela.clear()
            else:
                jx = getattr(ctx.jogador, "x", 0.0)
                jy = getattr(ctx.jogador, "y", 0.0)
                jx_c = jx + getattr(ctx.jogador, "largura", 32) * 0.5
                jy_c = jy + getattr(ctx.jogador, "altura", 32) * 0.5
                for inim in ctx.inimigos:
                    if getattr(inim, "vivo", True):
                        if math.hypot(getattr(inim, "x", 0.0) - jx, getattr(inim, "y", 0.0) - jy) <= 180.0:
                            _aplicar_stun_entidade(inim, 1.5)
                if projeteis_rebatidos:
                    self._disparar_estocada_riposte(ctx, jx_c, jy_c, ang_mira=ang_mira)

        if self.efeito == "firewall_estatico" and ctx.jogador is not None:
            if ctx.cena is not None:
                jx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
                jy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
                ang = float(ang_mira) if ang_mira is not None else float(getattr(ctx.jogador, "aim_angle", 0.0))
                bx = jx + math.cos(ang) * 56.0
                by = jy + math.sin(ang) * 56.0
            else:
                ang = float(ang_mira) if ang_mira is not None else 0.0
                bx = getattr(ctx.jogador, "x", 0.0) + 40.0
                by = getattr(ctx.jogador, "y", 0.0)
            self.barreiras_firewall.append(
                {
                    "x": bx,
                    "y": by,
                    "ang": ang,
                    "raio": 65.0,
                    "tempo": 2.5,
                    "duracao": 2.5,
                }
            )
        elif self.efeito == "ventoinha_360" and ctx.jogador is not None:
            self.ventoinha_timer = 0.6
            self.cortes_pendentes = 1
            self._corte_intervalo = 0.30
            self._executar_corte_ventoinha(ctx)
            pulv = self._pulverizar_projeteis_ventoinha(ctx)
            if pulv > 0 and ctx.cena is not None:
                audio = getattr(ctx.cena, "sistema_audio", None)
                if audio is not None and hasattr(audio, "tocar_parry_clang"):
                    audio.tocar_parry_clang(pitch_mult=1.1)

    def ao_pos_render_mundo(self, ctx: ContextoCombate, superficie: Any, camera: Any = None) -> None:
        if superficie is None:
            return
        import pygame

        for b in self.barreiras_firewall:
            bx = int(camera.transform_x(b["x"])) if camera else int(b["x"])
            by = int(camera.transform_y(b["y"])) if camera else int(b["y"])
            r_b = max(12, int(round(b.get("raio", 65.0))))
            ang = float(b.get("ang", 0.0))
            perp_x, perp_y = -math.sin(ang), math.cos(ang)
            p1 = (int(bx - perp_x * r_b), int(by - perp_y * r_b))
            p2 = (int(bx + perp_x * r_b), int(by + perp_y * r_b))
            pygame.draw.line(superficie, (14, 165, 233), p1, p2, width=10)
            pygame.draw.line(superficie, (186, 230, 253), p1, p2, width=4)
            pygame.draw.circle(superficie, (56, 189, 248), p1, 6, width=2)
            pygame.draw.circle(superficie, (56, 189, 248), p2, 6, width=2)

        if self.ventoinha_timer > 0.0 and ctx.jogador is not None:
            jx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
            jy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
            tx = int(camera.transform_x(jx)) if camera else int(jx)
            ty = int(camera.transform_y(jy)) if camera else int(jy)
            fase = (0.6 - self.ventoinha_timer) * 24.0
            pygame.draw.circle(superficie, (125, 240, 255), (tx, ty), 95, width=2)
            for k in range(4):
                a_p = fase + k * (math.pi * 0.5)
                pygame.draw.line(
                    superficie,
                    (224, 242, 254),
                    (tx, ty),
                    (int(tx + math.cos(a_p) * 92), int(ty + math.sin(a_p) * 92)),
                    width=3,
                )

        if self.postura_ring_timer > 0.0 and ctx.jogador is not None:
            jx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
            jy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
            tx = int(camera.transform_x(jx)) if camera else int(jx)
            ty = int(camera.transform_y(jy)) if camera else int(jy)
            pygame.draw.circle(superficie, (251, 191, 36), (tx, ty), 30, width=2)
            pygame.draw.circle(superficie, (254, 240, 138), (tx, ty), 24, width=1)

        for est in self.estocadas_riposte:
            ox = int(camera.transform_x(est["ox"])) if camera else int(est["ox"])
            oy = int(camera.transform_y(est["oy"])) if camera else int(est["oy"])
            dx = int(camera.transform_x(est["dx"])) if camera else int(est["dx"])
            dy = int(camera.transform_y(est["dy"])) if camera else int(est["dy"])
            razao = max(0.1, min(1.0, float(est["tempo"]) / max(0.01, float(est["duracao"]))))
            larg_ext = max(4, int(round(14 * razao)))
            larg_int = max(2, int(round(6 * razao)))
            pygame.draw.line(superficie, (245, 158, 11), (ox, oy), (dx, dy), width=larg_ext)
            pygame.draw.line(superficie, (254, 249, 195), (ox, oy), (dx, dy), width=larg_int)
