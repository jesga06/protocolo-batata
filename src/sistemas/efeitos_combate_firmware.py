"""
Efeitos de Combate de Chips de Firmware — Protocolo: Batata
Handlers dos 8 Chips de Firmware equipáveis pela cota 2-4-6.
"""

import math
from typing import Any, Optional

from src.entidades.projetil import Projetil
from src.sistemas.efeitos_combate_base import (
    ContextoCombate,
    EfeitoCombate,
    _aplicar_dano_entidade,
    _eh_boss,
    _eh_elite_ou_miniboss,
    _recarregar_municao_arma,
    _reduzir_cd_parry,
)
from src.utils import constantes as _const


class FirmwareGatilhoDuplo(EfeitoCombate):
    id_efeito = "gatilho_duplo"
    prioridade = 60

    def __init__(self):
        self.pronto: bool = False

    def ao_dash(self, ctx: ContextoCombate, origem: tuple[float, float], destino: tuple[float, float]) -> None:
        self.pronto = True
        if ctx.jogador is not None and hasattr(ctx.jogador, "dash_cooldown_restante"):
            ctx.jogador.dash_cooldown_restante = max(0.0, ctx.jogador.dash_cooldown_restante - 0.4)

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        self.pronto = True

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        if not self.pronto or not projeteis or ctx.profundidade_recursao >= 1:
            return []
        self.pronto = False
        p = projeteis[0]
        if getattr(p, "eh_replica", False):
            return []
        rep = Projetil(
            x=p.x,
            y=p.y,
            dir_x=p.dir_x,
            dir_y=p.dir_y,
            velocidade=p.velocidade,
            dano=max(1, int(round(p.dano * 0.60))),
            tempo_vida=p.tempo_vida,
            dono="jogador",
            cor=(255, 180, 70),
        )
        rep.eh_replica = True
        return [rep]


class FirmwareRecargaTatica(EfeitoCombate):
    id_efeito = "recarga_tatica"
    prioridade = 61

    def __init__(self):
        self.contador_dash: int = 0
        self.pilhas_blindagem: int = 0
        self.timer_blindagem: float = 0.0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        if self.timer_blindagem > 0.0:
            self.timer_blindagem = max(0.0, self.timer_blindagem - float(dt))
            if self.timer_blindagem == 0.0:
                self.pilhas_blindagem = 0

    def ao_dash(self, ctx: ContextoCombate, origem: tuple[float, float], destino: tuple[float, float]) -> None:
        self.contador_dash += 1
        if self.contador_dash >= 3:
            self.contador_dash = 0
            self.pilhas_blindagem = min(3, self.pilhas_blindagem + 1)
            self.timer_blindagem = 4.0
            arma_esp = getattr(ctx.jogador, "arma_especial", None)
            _recarregar_municao_arma(arma_esp, 0.25)


class FirmwareAdrenalinaOverclock(EfeitoCombate):
    id_efeito = "adrenalina_overclock"
    prioridade = 62

    def __init__(self):
        self.timer: float = 0.0
        self.abates_recentes: int = 0
        self.janela_abates: float = 0.0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if self.timer > 0.0:
            self.timer = max(0.0, self.timer - dt)
        if self.janela_abates > 0.0:
            self.janela_abates = max(0.0, self.janela_abates - dt)
            if self.janela_abates == 0.0:
                self.abates_recentes = 0

    def ao_abate(self, ctx: ContextoCombate, inimigo: Any, fonte: Any = None) -> None:
        if _eh_elite_ou_miniboss(inimigo) or getattr(inimigo, "is_caixa_som", False):
            self.timer = 3.5
            return
        self.abates_recentes += 1
        self.janela_abates = 3.0
        if self.abates_recentes >= 5:
            self.abates_recentes = 0
            self.timer = 3.5


class FirmwareCanhoesPerimetrais(EfeitoCombate):
    id_efeito = "canhoes_perimetrais"
    prioridade = 63

    def __init__(self):
        self.setores_cd: list[float] = [0.0] * 6

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        for i in range(6):
            if self.setores_cd[i] > 0.0:
                self.setores_cd[i] = max(0.0, self.setores_cd[i] - float(dt))

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        if not projeteis or ctx.profundidade_recursao >= 1:
            return []
        p = projeteis[0]
        if getattr(p, "eh_replica", False):
            return []
        ang = math.atan2(p.dir_y, p.dir_x) % (2.0 * math.pi)
        setor = int((ang / (2.0 * math.pi)) * 6) % 6
        if self.setores_cd[setor] <= 0.0:
            self.setores_cd[setor] = 4.0
            n_pellets = max(1, int(getattr(_const, "SHOTGUN_PELLETS", 9)) // 2)
            spread = float(getattr(_const, "SHOTGUN_SPREAD_ANGULO", 0.45))
            dano_pellet = max(1, int(getattr(_const, "SHOTGUN_DANO", 10)))
            vel_pellet = float(getattr(_const, "SHOTGUN_VELOCIDADE_PROJETIL", 540.0))
            kb_pellet = 10.5 * 1.5
            meio_leque = spread / 2.0
            passo = spread / (n_pellets - 1) if n_pellets > 1 else 0.0
            reps: list[Projetil] = []
            for i in range(n_pellets):
                offset = (-meio_leque + i * passo) if n_pellets > 1 else 0.0
                cos_o = math.cos(offset)
                sin_o = math.sin(offset)
                dx = p.dir_x * cos_o - p.dir_y * sin_o
                dy = p.dir_x * sin_o + p.dir_y * cos_o
                rep = Projetil(
                    x=p.x,
                    y=p.y,
                    dir_x=dx,
                    dir_y=dy,
                    velocidade=vel_pellet,
                    dano=dano_pellet,
                    tempo_vida=1.2,
                    dono="jogador",
                    largura=6,
                    altura=6,
                    cor=(255, 110, 40),
                    knockback_forca=kb_pellet,
                )
                rep.eh_replica = True
                rep.aplicar_queimadura = 3.0
                reps.append(rep)
            return reps
        return []

    def ao_pos_render_mundo(self, ctx: ContextoCombate, superficie: Any, camera: Any = None) -> None:
        if ctx.jogador is None or superficie is None:
            return
        import pygame
        jx = float(getattr(ctx.jogador, "x", 0.0)) + float(getattr(ctx.jogador, "largura", 32)) * 0.5
        jy = float(getattr(ctx.jogador, "y", 0.0)) + float(getattr(ctx.jogador, "altura", 32)) * 0.5
        cx = int(round(camera.transform_x(jx))) if camera else int(round(jx))
        cy = int(round(camera.transform_y(jy))) if camera else int(round(jy))
        raio = 40
        rect = pygame.Rect(cx - raio, cy - raio, raio * 2, raio * 2)
        passo = (2.0 * math.pi) / 6.0
        folga = 0.08
        for i in range(6):
            a0 = i * passo + folga
            a1 = (i + 1) * passo - folga
            cd = self.setores_cd[i]
            if cd <= 0.0:
                pygame.draw.arc(superficie, (255, 130, 45), rect, -a1, -a0, 3)
                ang_mid = (a0 + a1) * 0.5
                p1 = (cx + int(round(math.cos(ang_mid) * (raio + 2))), cy + int(round(math.sin(ang_mid) * (raio + 2))))
                p2 = (cx + int(round(math.cos(ang_mid) * (raio + 8))), cy + int(round(math.sin(ang_mid) * (raio + 8))))
                pygame.draw.line(superficie, (255, 185, 90), p1, p2, 2)
            else:
                pygame.draw.arc(superficie, (70, 80, 95), rect, -a1, -a0, 2)
                prog = max(0.0, min(1.0, 1.0 - (cd / 4.0)))
                if prog > 0.02:
                    a_prog = a0 + (a1 - a0) * prog
                    pygame.draw.arc(superficie, (200, 95, 35), rect, -a_prog, -a0, 2)


class FirmwareSobrecargaEstrutural(EfeitoCombate):
    id_efeito = "sobrecarga_estrutural"
    prioridade = 64

    def __init__(self):
        self.ultimo_alvo_id: Optional[int] = None
        self.acertos_consecutivos: int = 0

    def ao_impacto(self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None) -> dict | None:
        aid = id(alvo)
        if aid == self.ultimo_alvo_id:
            self.acertos_consecutivos += 1
        else:
            self.ultimo_alvo_id = aid
            self.acertos_consecutivos = 1

        eh_pesado = (
            "blindado" in getattr(alvo, "sprite_key", "")
            or "tank" in getattr(alvo, "sprite_key", "")
            or _eh_elite_ou_miniboss(alvo)
            or _eh_boss(alvo)
        )
        if self.acertos_consecutivos >= 3 or eh_pesado:
            self.acertos_consecutivos = 0
            hp_max = max(1, getattr(alvo, "hp_max", 50))
            return {
                "dano_extra": max(5, int(round(hp_max * 0.12))),
                "vulneravel": True,
                "vulneravel_mult": 1.20,
            }
        return None


class FirmwareOverclockTermico(EfeitoCombate):
    id_efeito = "overclock_termico"
    prioridade = 65

    def __init__(self):
        self.carga_residual: float = 0.0
        self.timer: float = 0.0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        if self.timer > 0.0:
            self.timer = max(0.0, self.timer - float(dt))
            if self.timer == 0.0:
                self.carga_residual = 0.0

    def ao_dano_recebido(self, ctx: ContextoCombate, quantidade: int, fonte: Any = None) -> None:
        self.carga_residual = min(1.0, self.carga_residual + 0.35)
        self.timer = 5.0

    def _descarregar_onda_frontal(self, ctx: ContextoCombate) -> None:
        if self.carga_residual <= 0.0 or ctx.jogador is None:
            return
        dano_onda = max(18, int(round(45 * self.carga_residual)))
        self.carga_residual = 0.0
        self.timer = 0.0
        jx = float(getattr(ctx.jogador, "x", 0.0)) + float(getattr(ctx.jogador, "largura", 32)) * 0.5
        jy = float(getattr(ctx.jogador, "y", 0.0)) + float(getattr(ctx.jogador, "altura", 32)) * 0.5
        ang_mira = float(getattr(ctx.jogador, "aim_angle", 0.0))
        if hasattr(ctx.jogador, "mira_x") and hasattr(ctx.jogador, "mira_y"):
            ang_mira = math.atan2(float(ctx.jogador.mira_y) - jy, float(ctx.jogador.mira_x) - jx)
        if ctx.particulas is not None and hasattr(ctx.particulas, "emitir_onda_choque"):
            ctx.particulas.emitir_onda_choque(jx, jy, raio_max=150.0, cor=(251, 146, 60))
        for inim in list(ctx.inimigos or []):
            if not getattr(inim, "vivo", True) or getattr(inim, "em_fase", False):
                continue
            ix = float(getattr(inim, "x", 0.0)) + float(getattr(inim, "largura", 28)) * 0.5
            iy = float(getattr(inim, "y", 0.0)) + float(getattr(inim, "altura", 28)) * 0.5
            if math.hypot(ix - jx, iy - jy) <= 155.0:
                ang_i = math.atan2(iy - jy, ix - jx)
                diff = abs((ang_i - ang_mira + math.pi) % (2.0 * math.pi) - math.pi)
                if diff <= math.radians(55.0):
                    _aplicar_dano_entidade(inim, dano_onda, ctx=ctx, origem="overclock_termico", ignorar_blindagem=True)

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        self._descarregar_onda_frontal(ctx)

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        if self.carga_residual > 0.0 and any(
            getattr(p, "sobrecarregado", False) or getattr(p, "critico_nativo", False)
            for p in (projeteis or [])
        ):
            self._descarregar_onda_frontal(ctx)
        return []


class FirmwareSandboxIsolada(EfeitoCombate):
    id_efeito = "sandbox_isolada"
    prioridade = 66

    def __init__(self):
        self.cd_restante: float = 0.0
        self.cupulas: list[dict] = []

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        dt = float(dt)
        if self.cd_restante > 0.0:
            self.cd_restante = max(0.0, self.cd_restante - dt)

        ativas: list[dict] = []
        for c in self.cupulas:
            c["tempo"] -= dt
            if c["tempo"] > 0.0:
                for p in ctx.projeteis:
                    if getattr(p, "dono", "jogador") == "inimigo" and getattr(p, "ativo", True):
                        if math.hypot(p.x - c["x"], p.y - c["y"]) <= c["raio"]:
                            p.ativo = False
                ativas.append(c)
        self.cupulas = ativas

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        if self.cd_restante <= 0.0 and ctx.jogador is not None:
            self.cd_restante = 28.0
            self.cupulas.append(
                {
                    "x": float(getattr(ctx.jogador, "x", 0.0) + getattr(ctx.jogador, "largura", 32) * 0.5),
                    "y": float(getattr(ctx.jogador, "y", 0.0) + getattr(ctx.jogador, "altura", 32) * 0.5),
                    "raio": 95.0,
                    "tempo": 3.5,
                }
            )

    def ao_pos_render_mundo(self, ctx: ContextoCombate, superficie: Any, camera: Any = None) -> None:
        if not self.cupulas or superficie is None:
            return
        import pygame
        for c in self.cupulas:
            cx = int(camera.transform_x(c["x"])) if camera else int(c["x"])
            cy = int(camera.transform_y(c["y"])) if camera else int(c["y"])
            r_c = max(16, int(round(c.get("raio", 95.0))))
            pygame.draw.circle(superficie, (16, 185, 129), (cx, cy), r_c, width=2)
            pygame.draw.circle(superficie, (110, 231, 183), (cx, cy), max(8, r_c - 6), width=1)


class FirmwareResetVoraz(EfeitoCombate):
    id_efeito = "reset_voraz"
    prioridade = 67

    def __init__(self):
        self.janela_ativa: float = 0.0

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        if self.janela_ativa > 0.0:
            self.janela_ativa = max(0.0, self.janela_ativa - float(dt))

    def ao_dash(self, ctx: ContextoCombate, origem: tuple[float, float], destino: tuple[float, float]) -> None:
        self.janela_ativa = 2.0

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        self.janela_ativa = 2.0

    def ao_abate(self, ctx: ContextoCombate, inimigo: Any, fonte: Any = None) -> None:
        if self.janela_ativa > 0.0 and ctx.jogador is not None:
            if hasattr(ctx.jogador, "dash_cooldown_restante"):
                ctx.jogador.dash_cooldown_restante *= 0.5
            _reduzir_cd_parry(ctx, fator=0.5)
