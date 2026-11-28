"""
Pipeline B+ de Hooks Seletivos de Combate — Protocolo: Batata
Instancia APENAS os handlers das configurações não-neutras ativas e dos
1..3 Chips de Firmware equipados, despachando eventos em ordem determinística.
"""

from dataclasses import dataclass
import math
from typing import Any, Optional


def _eh_boss(obj: Any) -> bool:
    return bool(getattr(obj, "is_boss", False) or getattr(obj, "eh_boss", False))


def obter_bandas_vsync_y(base_y: float, altura_total: float = 720.0) -> tuple[float, float]:
    """Retorna as 2 posições Y simétricas das bandas ativas de VSync tear."""
    h = max(1.0, float(altura_total))
    y1 = float(base_y) % h
    y2 = (y1 + h * 0.5) % h
    return (y1, y2)


def _eh_elite_ou_miniboss(obj: Any) -> bool:
    return bool(
        getattr(obj, "is_elite", False)
        or getattr(obj, "eh_elite", False)
        or getattr(obj, "eh_miniboss", False)
    )


def _aplicar_dano_entidade(
    alvo: Any,
    dano: int,
    ctx: Optional["ContextoCombate"] = None,
    origem: str = "efeito",
    ignorar_blindagem: bool = False,
) -> int:
    dano_int = max(0, int(dano))
    estava_vivo = bool(getattr(alvo, "vivo", True))
    dano_ef = dano_int
    if hasattr(alvo, "receber_dano"):
        try:
            ret = alvo.receber_dano(dano_int, ignorar_blindagem=ignorar_blindagem, fonte=origem)
        except TypeError:
            ret = alvo.receber_dano(dano_int)
        if isinstance(ret, (int, float)):
            dano_ef = int(ret)
    elif hasattr(alvo, "sofrer_dano"):
        alvo.sofrer_dano(dano_int)
    elif hasattr(alvo, "hp"):
        alvo.hp = max(0, int(alvo.hp) - dano_int)
        if alvo.hp <= 0:
            alvo.vivo = False

    if ctx is not None and ctx.cena is not None:
        if dano_ef > 0 and hasattr(ctx.cena, "dano_total_causado"):
            ctx.cena.dano_total_causado = int(getattr(ctx.cena, "dano_total_causado", 0)) + dano_ef
        if estava_vivo and not getattr(alvo, "vivo", True) and hasattr(ctx.cena, "_registrar_abate_inimigo"):
            ctx.cena._registrar_abate_inimigo(alvo, ctx.mods, origem=origem)
    return dano_ef


def _reduzir_cd_parry(ctx: Optional["ContextoCombate"], delta: float = 0.0, fator: float = 1.0) -> None:
    if ctx is None or ctx.jogador is None:
        return
    arma_melee = getattr(ctx.jogador, "arma_melee", None)
    if arma_melee is None:
        armas = getattr(ctx.jogador, "armas", None)
        if armas:
            arma_melee = armas[0]
    if arma_melee is not None and hasattr(arma_melee, "tempo_recarga_restante"):
        cd = float(arma_melee.tempo_recarga_restante)
        if fator != 1.0:
            cd *= float(fator)
        if delta > 0.0:
            cd -= float(delta)
        arma_melee.tempo_recarga_restante = max(0.0, cd)


def _aplicar_stun_entidade(alvo: Any, duracao: float) -> None:
    dur = float(duracao)
    if not _eh_boss(alvo):
        if hasattr(alvo, "slow_timer"):
            alvo.slow_timer = max(float(getattr(alvo, "slow_timer", 0.0)), dur)
        if hasattr(alvo, "slow_fator"):
            alvo.slow_fator = 0.0
    if hasattr(alvo, "atordoado_timer"):
        alvo.atordoado_timer = max(float(getattr(alvo, "atordoado_timer", 0.0)), dur)


def _recarregar_municao_arma(arma: Any, fracao: float) -> None:
    if arma is None:
        return
    mmax = int(getattr(arma, "municao_max", 0) or 0)
    if mmax <= 0:
        return
    inc = max(1, int(round(mmax * float(fracao))))
    if hasattr(arma, "municao_atual"):
        arma.municao_atual = min(mmax, int(arma.municao_atual) + inc)
    elif hasattr(arma, "municao"):
        arma.municao = min(mmax, int(arma.municao) + inc)


def _distancia_ponto_segmento(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> float:
    vx = bx - ax
    vy = by - ay
    comp2 = vx * vx + vy * vy
    if comp2 <= 1e-6:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / comp2))
    proj_x = ax + t * vx
    proj_y = ay + t * vy
    return math.hypot(px - proj_x, py - proj_y)


@dataclass
class ContextoCombate:
    """Contexto compartilhado entre GameplayScene/Mixins e o Pipeline B+."""
    cena: Any
    jogador: Any
    inimigos: list
    projeteis: list
    drops: list
    particulas: Any = None
    mods: Any = None
    sistema_conquistas: Any = None
    hologramas: list | None = None
    tempo_sobrevivencia: float = 0.0
    profundidade_recursao: int = 0


class EfeitoCombate:
    """Interface base leve para handlers do Pipeline B+."""
    prioridade: int = 50
    id_efeito: str = ""

    def ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        pass

    def ao_dash(
        self,
        ctx: ContextoCombate,
        origem: tuple[float, float],
        destino: tuple[float, float],
    ) -> None:
        pass

    def ao_dash_evasao(self, ctx: ContextoCombate, evento: Any = None) -> None:
        pass

    def ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        pass

    def ao_disparo(self, ctx: ContextoCombate, arma: Any, projeteis: list) -> list:
        return []

    def ao_impacto(
        self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None
    ) -> dict | None:
        return None

    def ao_abate(self, ctx: ContextoCombate, inimigo: Any, fonte: Any = None) -> None:
        pass

    def ao_dano_recebido(
        self, ctx: ContextoCombate, quantidade: int, fonte: Any = None
    ) -> None:
        pass

    def ao_pos_render_mundo(
        self, ctx: ContextoCombate, superficie: Any, camera: Any = None
    ) -> None:
        pass
