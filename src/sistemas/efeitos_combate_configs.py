"""
Efeitos de Combate de Configurações — Protocolo: Batata
Handlers de configurações não-neutras (balística, flick-shot, inércia, pinhata, clarão, polaridade, GC, ping, wireframe).
"""

from collections import deque
import math
from typing import Any, Optional

from src.sistemas.config_efeitos import ModificadoresGameplay
from src.sistemas.efeitos_combate_base import (
    ContextoCombate,
    EfeitoCombate,
    _aplicar_dano_entidade,
    _aplicar_stun_entidade,
    _eh_boss,
    _eh_elite_ou_miniboss,
    _recarregar_municao_arma,
    _reduzir_cd_parry,
)
from src.utils import constantes as _const
from src.utils.math_utils import normalizar_vetor


class EfeitoZoomBalistica(EfeitoCombate):
    id_efeito = "zoom_balistica"
    prioridade = 20

    def __init__(self, mods: ModificadoresGameplay):
        self.balistica_longa = bool(mods.zoom_balistica_longa)
        self.queima_roupa_mult = float(mods.zoom_queima_roupa_mult)
        self.execucao_cd_red = float(mods.zoom_execucao_cd_red)
        self.execucao_limiar_hp = float(mods.zoom_execucao_limiar_hp)

    def ao_impacto(self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None) -> dict | None:
        res: dict[str, Any] = {}
        if self.balistica_longa and fonte is not None:
            ox = getattr(fonte, "x_origem", getattr(ctx.jogador, "x", 0.0))
            oy = getattr(fonte, "y_origem", getattr(ctx.jogador, "y", 0.0))
            ax = getattr(alvo, "x", 0.0)
            ay = getattr(alvo, "y", 0.0)
            dist = math.hypot(ax - ox, ay - oy)
            if dist <= 120.0:
                res["dano_mult"] = self.queima_roupa_mult
            else:
                bonus = min(0.45, ((dist - 120.0) / 480.0) * 0.45)
                res["dano_mult"] = 1.0 + bonus
                if (
                    dist >= 320.0
                    and hasattr(fonte, "perfuracoes_restantes")
                    and not getattr(fonte, "_zoom_perf_aplicada", False)
                ):
                    fonte.perfuracoes_restantes += 1
                    fonte._zoom_perf_aplicada = True

        if self.execucao_limiar_hp > 0.0:
            if not _eh_boss(alvo) and not _eh_elite_ou_miniboss(alvo):
                hp = getattr(alvo, "hp", 0)
                hp_max = max(1, getattr(alvo, "hp_max", 1))
                if 0 < hp and (hp / hp_max) < self.execucao_limiar_hp:
                    res["executar"] = True
                    res["dano_extra"] = int(hp)

        return res or None

    def ao_abate(self, ctx: ContextoCombate, inimigo: Any, fonte: Any = None) -> None:
        if self.execucao_cd_red > 0.0 and ctx.jogador is not None:
            if hasattr(ctx.jogador, "dash_cooldown_restante"):
                ctx.jogador.dash_cooldown_restante = max(
                    0.0, ctx.jogador.dash_cooldown_restante - self.execucao_cd_red
                )
            _reduzir_cd_parry(ctx, delta=self.execucao_cd_red)


class EfeitoFlickShot(EfeitoCombate):
    id_efeito = "flick_shot"
    prioridade = 25

    def __init__(self):
        self.flick_pronto: bool = False
        self._ang_anterior: Optional[float] = None
        self._estava_movendo: bool = False

    def registrar_movimento_mira(self, ang_atual: float, movendo: bool) -> None:
        if self._ang_anterior is not None:
            delta = abs((ang_atual - self._ang_anterior + math.pi) % (2.0 * math.pi) - math.pi)
            if delta > math.radians(45.0):
                self.flick_pronto = True
        if self._estava_movendo and not movendo:
            self.flick_pronto = True
        self._ang_anterior = ang_atual
        self._estava_movendo = movendo

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        if not self.flick_pronto or not projeteis:
            return []
        self.flick_pronto = False
        for p in projeteis:
            if getattr(p, "eh_replica", False):
                continue
            if hasattr(p, "velocidade"):
                p.velocidade *= 2.0
            if hasattr(p, "perfuracoes_restantes"):
                p.perfuracoes_restantes += 1
            if hasattr(p, "dano"):
                p.dano = max(1, int(round(p.dano * 1.35)))
        return []


class EfeitoBulletHellFuel(EfeitoCombate):
    id_efeito = "inimigos_ranged_bullet_hell"
    prioridade = 30

    def __init__(self):
        self.proximo_tiro_sobrecarregado: bool = False

    def _carregar(self, ctx: ContextoCombate) -> None:
        self.proximo_tiro_sobrecarregado = True
        if ctx.jogador is not None and hasattr(ctx.jogador, "dash_cooldown_restante"):
            ctx.jogador.dash_cooldown_restante = max(0.0, ctx.jogador.dash_cooldown_restante - 0.8)
        _reduzir_cd_parry(ctx, delta=0.8)

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        self._carregar(ctx)

    def ao_dash_evasao(self, ctx: ContextoCombate, evento: Any = None) -> None:
        self._carregar(ctx)

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        if not self.proximo_tiro_sobrecarregado or not projeteis:
            return []
        self.proximo_tiro_sobrecarregado = False
        for p in projeteis:
            if getattr(p, "eh_replica", False):
                continue
            p.sobrecarregado = True
            p.dano = max(1, int(round(getattr(p, "dano", 10) * 1.35)))
        return []


class EfeitoInerciaCinetica(EfeitoCombate):
    id_efeito = "inercia_cinetica"
    prioridade = 35

    def __init__(self, nivel: int = 1):
        self.nivel = max(1, int(nivel))
        self.raio_colisao = 36.0 if self.nivel == 1 else 48.0
        self._dash_id: int = 0
        self._empurrados_no_dash: set[int] = set()
        self._abates_boliche_dash: int = 0

    def ao_dash(
        self,
        ctx: ContextoCombate,
        origem: tuple[float, float],
        destino: tuple[float, float],
    ) -> None:
        self._dash_id += 1
        self._empurrados_no_dash.clear()
        self._abates_boliche_dash = 0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        inimigos = ctx.inimigos
        if not inimigos:
            return

        # Boliche de Dash: jogador em dash empurra inimigos tocados lateralmente, atordoa e ativa derrapagem cinética
        jog = ctx.jogador
        if jog is not None and float(getattr(jog, "dash_ativo_timer", 0.0)) > 0.0:
            jx = float(getattr(jog, "x", 0.0)) + float(getattr(jog, "largura", 42)) * 0.5
            jy = float(getattr(jog, "y", 0.0)) + float(getattr(jog, "altura", 42)) * 0.5
            ddx, ddy = getattr(jog, "dash_dir", (1.0, 0.0))
            ddx, ddy = normalizar_vetor(float(ddx), float(ddy))
            if ddx == 0.0 and ddy == 0.0:
                ddx = 1.0
            px_lat, py_lat = -ddy, ddx
            raio_jog = max(float(getattr(jog, "largura", 42)), float(getattr(jog, "altura", 42))) * 0.6 + 24.0
            forca_boliche = 460.0 if self.nivel == 1 else 620.0

            for inim in inimigos:
                if not getattr(inim, "vivo", True) or _eh_boss(inim):
                    continue
                if id(inim) in self._empurrados_no_dash:
                    continue
                ix = float(getattr(inim, "x", 0.0)) + float(getattr(inim, "largura", 32)) * 0.5
                iy = float(getattr(inim, "y", 0.0)) + float(getattr(inim, "altura", 32)) * 0.5
                raio_inim = max(float(getattr(inim, "largura", 32)), float(getattr(inim, "altura", 32))) * 0.45
                if math.hypot(ix - jx, iy - jy) <= raio_jog + raio_inim:
                    self._empurrados_no_dash.add(id(inim))
                    lado = px_lat * (ix - jx) + py_lat * (iy - jy)
                    sinal = 1.0 if lado >= 0.0 else -1.0
                    nx_lat, ny_lat = px_lat * sinal, py_lat * sinal
                    if hasattr(inim, "aplicar_knockback"):
                        inim.aplicar_knockback(nx_lat, ny_lat, forca_boliche)
                    else:
                        inim.vx_knockback = nx_lat * forca_boliche
                        inim.vy_knockback = ny_lat * forca_boliche
                    _aplicar_stun_entidade(inim, 0.75)
                    inim.em_derrapagem_cinetica = True

        # Guarda O(K * N): itera SOMENTE sobre inimigos em derrapagem cinética
        derrapando = [
            e
            for e in inimigos
            if getattr(e, "vivo", True)
            and (
                getattr(e, "em_derrapagem_cinetica", False)
                or math.hypot(
                    getattr(e, "vx_knockback", 0.0),
                    getattr(e, "vy_knockback", 0.0),
                )
                >= 140.0
            )
        ]
        if not derrapando:
            return

        for src in derrapando:
            sx = getattr(src, "x", 0.0) + getattr(src, "largura", 32) * 0.5
            sy = getattr(src, "y", 0.0) + getattr(src, "altura", 32) * 0.5
            vel_kb = math.hypot(
                getattr(src, "vx_knockback", 0.0),
                getattr(src, "vy_knockback", 0.0),
            )
            hp_ref = max(int(getattr(src, "hp", 0) or 0), int(getattr(src, "hp_max", 20) or 20))
            mult_hp = 0.50 if self.nivel == 1 else 0.80
            dano_col_base = max(8, int(round(hp_ref * mult_hp)) + int(vel_kb * (0.08 if self.nivel == 1 else 0.12)))

            for dst in inimigos:
                if dst is src or not getattr(dst, "vivo", True):
                    continue
                if getattr(dst, "_boliche_cd", 0.0) > 0.0:
                    continue
                dx = (getattr(dst, "x", 0.0) + getattr(dst, "largura", 32) * 0.5) - sx
                dy = (getattr(dst, "y", 0.0) + getattr(dst, "altura", 32) * 0.5) - sy
                dist = math.hypot(dx, dy)
                if dist <= self.raio_colisao:
                    dst._boliche_cd = 0.25
                    dano_col = min(dano_col_base, 250) if _eh_boss(dst) else dano_col_base
                    estava_vivo_dst = bool(getattr(dst, "vivo", True))
                    _aplicar_dano_entidade(dst, dano_col, ctx=ctx, origem="boliche")
                    if estava_vivo_dst and not getattr(dst, "vivo", True):
                        self._abates_boliche_dash += 1
                    nx, ny = normalizar_vetor(dx, dy)
                    if hasattr(dst, "aplicar_knockback"):
                        dst.aplicar_knockback(nx, ny, vel_kb * 0.65)
                    if self.nivel >= 2:
                        dst.em_derrapagem_cinetica = True
            if getattr(src, "em_derrapagem_cinetica", False) and vel_kb < 40.0 and getattr(src, "slow_timer", 0.0) <= 0.0:
                src.em_derrapagem_cinetica = False

        for e in inimigos:
            if getattr(e, "_boliche_cd", 0.0) > 0.0:
                e._boliche_cd = max(0.0, e._boliche_cd - float(dt))

        if self._abates_boliche_dash >= 3:
            if ctx.cena is not None and hasattr(ctx.cena, "_emitir_evento_conquista"):
                ctx.cena._emitir_evento_conquista(
                    "abate_boliche", self._abates_boliche_dash, {"abates_golpe": self._abates_boliche_dash}
                )
            elif ctx.sistema_conquistas is not None:
                ctx.sistema_conquistas.registrar_evento(
                    "abate_boliche", self._abates_boliche_dash, {"abates_golpe": self._abates_boliche_dash}
                )


class EfeitoPinhataHardware(EfeitoCombate):
    id_efeito = "pinhata_hardware"
    prioridade = 40

    def __init__(self, nivel: int = 1):
        self.nivel = max(1, int(nivel))

    def ao_impacto(self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None) -> dict | None:
        hp = getattr(alvo, "hp", 0)
        hp_pos = max(0, int(hp) - max(0, int(dano)))
        hp_max = max(1, getattr(alvo, "hp_max", 1))
        perdido_ratio = 1.0 - (hp_pos / hp_max)
        marcos = getattr(alvo, "_pinhata_marcos", None)
        if marcos is None:
            marcos = set()
            alvo._pinhata_marcos = marcos

        liberou = 0
        if perdido_ratio >= 0.33 and 1 not in marcos:
            marcos.add(1)
            liberou += self.nivel
        if perdido_ratio >= 0.66 and 2 not in marcos:
            marcos.add(2)
            liberou += self.nivel

        if liberou > 0:
            return {"micro_sucata": liberou}
        return None


class EfeitoClaraoFotossensivel(EfeitoCombate):
    id_efeito = "clarao_fotossensivel"
    prioridade = 42

    def __init__(self):
        self.clarao_timer: float = 0.0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        if self.clarao_timer > 0.0:
            self.clarao_timer = max(0.0, self.clarao_timer - float(dt))

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        self.clarao_timer = 0.6
        return []

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        self.clarao_timer = 0.8

    def ao_impacto(self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None) -> dict | None:
        if self.clarao_timer > 0.0 and not getattr(alvo, "_revelado_clarao", False):
            alvo._revelado_clarao = True
            _aplicar_stun_entidade(alvo, 0.35)
            return {"critico_forcado": True, "stun": 0.35}
        return None


class EfeitoPolaridadeInvertida(EfeitoCombate):
    id_efeito = "polaridade_invertida"
    prioridade = 44

    def __init__(self):
        self.surto_timer: float = 0.0

    def ativar_surto(self) -> None:
        self.surto_timer = 2.0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        if self.surto_timer > 0.0:
            self.surto_timer = max(0.0, self.surto_timer - float(dt))

    def ao_impacto(self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None) -> dict | None:
        eh_blindado = "blindado" in getattr(alvo, "sprite_key", "") or getattr(alvo, "blindado", False)
        extra = int(round(dano * 0.40)) if eh_blindado else 0
        if self.surto_timer > 0.0:
            extra += int(round(dano * 0.25))
        if extra > 0:
            return {"dano_extra": extra}
        return None


class EfeitoGarbageCollector(EfeitoCombate):
    id_efeito = "garbage_collector"
    prioridade = 15

    def __init__(self):
        self.ram_progresso: float = 0.0
        self.disparos_travados: bool = False
        self.pausa_restante: float = 0.0
        self.buff_cadencia_timer: float = 0.0
        self.ondas_gc: list[dict] = []

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if self.ondas_gc:
            self.ondas_gc = [
                {**o, "tempo": o["tempo"] - dt}
                for o in self.ondas_gc
                if o["tempo"] - dt > 0.0
            ]
        if self.buff_cadencia_timer > 0.0:
            self.buff_cadencia_timer = max(0.0, self.buff_cadencia_timer - dt)

        if self.disparos_travados:
            self.pausa_restante -= dt
            if self.pausa_restante <= 0.0:
                self.disparos_travados = False
                self.pausa_restante = 0.0
                self.ram_progresso = 0.0
                self.buff_cadencia_timer = 4.0
                apagados = self._limpar_projeteis_proximos(ctx)
                _recarregar_municao_arma(getattr(ctx.jogador, "arma_especial", None), 0.15)
                if apagados > 0:
                    if ctx.cena is not None and hasattr(ctx.cena, "_emitir_evento_conquista"):
                        ctx.cena._emitir_evento_conquista(
                            "coleta_gc_projeteis",
                            apagados,
                            {"projeteis_apagados": apagados},
                        )
                    elif ctx.sistema_conquistas is not None:
                        ctx.sistema_conquistas.registrar_evento(
                            "coleta_gc_projeteis",
                            apagados,
                            {"projeteis_apagados": apagados},
                        )
            return

        self.ram_progresso = min(1.0, self.ram_progresso + dt / 12.0)
        if self.ram_progresso >= 1.0:
            self.disparos_travados = True
            self.pausa_restante = 0.8

    def _limpar_projeteis_proximos(self, ctx: ContextoCombate) -> int:
        if ctx.jogador is None:
            return 0
        jx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
        jy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
        raio_gc = 460.0
        self.ondas_gc.append({"x": jx, "y": jy, "raio": raio_gc, "tempo": 0.45, "duracao": 0.45})
        if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_onda_choque"):
            ctx.particulas.emitir_onda_choque(jx, jy, raio_max=raio_gc, cor=(52, 211, 153))
        if not ctx.projeteis:
            return 0
        apagados = 0
        for p in ctx.projeteis:
            if getattr(p, "dono", "jogador") == "inimigo" and getattr(p, "ativo", True):
                px = getattr(p, "x", 0.0) + getattr(p, "largura", 8) * 0.5
                py = getattr(p, "y", 0.0) + getattr(p, "altura", 8) * 0.5
                if math.hypot(px - jx, py - jy) <= raio_gc:
                    p.ativo = False
                    apagados += 1
                    if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_faiscas"):
                        ctx.particulas.emitir_faiscas(px, py, cor=(52, 211, 153), qtd=2)
        return apagados

    def ao_pos_render_mundo(self, ctx: ContextoCombate, superficie: Any, camera: Any = None) -> None:
        if not self.ondas_gc or superficie is None:
            return
        import pygame
        for o in self.ondas_gc:
            dur = max(0.01, float(o.get("duracao", 0.45)))
            prog = 1.0 - max(0.0, min(1.0, float(o.get("tempo", 0.0)) / dur))
            rx = int(camera.transform_x(o["x"])) if camera else int(o["x"])
            ry = int(camera.transform_y(o["y"])) if camera else int(o["y"])
            r_atual = max(8, int(round(o["raio"] * prog)))
            pygame.draw.circle(superficie, (52, 211, 153), (rx, ry), r_atual, width=2)


class EfeitoLatenciaPing(EfeitoCombate):
    id_efeito = "latencia_ping"
    prioridade = 10

    def __init__(self):
        self.atraso_s: float = float(
            getattr(_const, "LATENCIA_PING_ATRASO_SEGUNDOS", 0.080)
        )
        self._fila_acoes: deque[dict] = deque()
        self._historico_pos: deque[tuple[float, float, float]] = deque(maxlen=64)
        self._relogio_hitbox: float = 0.0
        self._janela_hitbox_s: float = 0.20
        self._hitbox_registrada_externamente: bool = False
        self._ecos_pendentes: list[dict] = []

    def agendar_acao(
        self,
        tipo: str,
        payload: Any = None,
        pos_fantasma: tuple[float, float] = (0.0, 0.0),
        ang_mira: float = 0.0,
    ) -> None:
        self._fila_acoes.append(
            {
                "tipo": str(tipo),
                "payload": payload,
                "pos_fantasma": pos_fantasma,
                "ang_mira": float(ang_mira),
                "tempo_restante": self.atraso_s,
            }
        )

    def consumir_acoes_prontas(self, dt: float) -> list[dict]:
        for acao in self._fila_acoes:
            acao["tempo_restante"] -= float(dt)
        prontas: list[dict] = []
        while self._fila_acoes and self._fila_acoes[0]["tempo_restante"] <= 0.0:
            prontas.append(self._fila_acoes.popleft())
        return prontas

    def registrar_posicao_real(self, cx: float, cy: float, dt_real: float) -> None:
        """Registra posição do jogador em janela temporal real (independente de FPS/sub-stepping)."""
        self._hitbox_registrada_externamente = True
        self._relogio_hitbox += max(0.0, float(dt_real))
        self._historico_pos.append((self._relogio_hitbox, float(cx), float(cy)))
        limite = self._relogio_hitbox - self._janela_hitbox_s
        while len(self._historico_pos) > 1 and self._historico_pos[0][0] < limite:
            self._historico_pos.popleft()

    def obter_pos_hitbox_atrasada(
        self, fallback: Optional[tuple[float, float]] = None
    ) -> Optional[tuple[float, float]]:
        if not self._historico_pos:
            return fallback
        entrada = self._historico_pos[0]
        if len(entrada) == 3:
            return (entrada[1], entrada[2])
        return entrada

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if ctx.jogador is not None and not self._hitbox_registrada_externamente:
            cx = getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5
            cy = getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5
            self._relogio_hitbox += max(0.0, dt)
            self._historico_pos.append((self._relogio_hitbox, float(cx), float(cy)))
            limite = self._relogio_hitbox - self._janela_hitbox_s
            while len(self._historico_pos) > 1 and self._historico_pos[0][0] < limite:
                self._historico_pos.popleft()
        self._hitbox_registrada_externamente = False

        restantes: list[dict] = []
        for eco in self._ecos_pendentes:
            eco["tempo"] -= dt
            if eco["tempo"] <= 0.0:
                alvo = eco["alvo"]
                if getattr(alvo, "vivo", True):
                    _aplicar_dano_entidade(alvo, eco["dano"], ctx=ctx, origem="eco_ping", ignorar_blindagem=True)
            else:
                restantes.append(eco)
        self._ecos_pendentes = restantes

    def ao_impacto(self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None) -> dict | None:
        if fonte == "eco_ping" or getattr(fonte, "eh_eco_ping", False):
            return None
        dano_eco = max(1, int(round(dano * 0.30)))
        self._ecos_pendentes.append({"alvo": alvo, "dano": dano_eco, "tempo": 0.30})
        return None


class EfeitoModoWireframe(EfeitoCombate):
    id_efeito = "modo_wireframe"
    prioridade = 45
    MULT_HITBOX_INIMIGO: float = 1.30
    MULT_HITBOX_PROJETIL: float = 1.35

    @staticmethod
    def sincronizar_entidade(ent: Any, fator: float) -> None:
        """Escala (ou restaura para 1.0x) a hitbox de uma entidade preservando seu centro."""
        if ent is None or not hasattr(ent, "largura") or not hasattr(ent, "altura"):
            return
        if not hasattr(ent, "_wf_base_dim"):
            ent._wf_base_dim = (float(ent.largura), float(ent.altura))
        escala_atual = float(getattr(ent, "_wf_escala_aplicada", 1.0))
        if abs(escala_atual - float(fator)) < 1e-4:
            return
        bw, bh = ent._wf_base_dim
        nw = max(1, int(round(bw * float(fator))))
        nh = max(1, int(round(bh * float(fator))))
        if hasattr(ent, "x") and hasattr(ent, "y"):
            ent.x -= (nw - float(ent.largura)) * 0.5
            ent.y -= (nh - float(ent.altura)) * 0.5
        ent.largura = nw
        ent.altura = nh
        if hasattr(ent, "width"):
            ent.width = nw
        if hasattr(ent, "height"):
            ent.height = nh
        ent._wf_escala_aplicada = float(fator)
