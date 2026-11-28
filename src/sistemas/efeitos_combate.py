"""
Pipeline B+ de Hooks Seletivos de Combate — Protocolo: Batata
Facade pública: mantém GerenciadorEfeitosCombate e reexporta todos os handlers
e helpers dos submódulos especializados sem quebrar contratos de importação.
"""

from typing import Any, Optional

from src.sistemas.config_efeitos import ModificadoresGameplay
from src.sistemas.efeitos_combate_base import (
    ContextoCombate,
    EfeitoCombate,
    _aplicar_dano_entidade,
    _aplicar_stun_entidade,
    _distancia_ponto_segmento,
    _eh_boss,
    _eh_elite_ou_miniboss,
    _recarregar_municao_arma,
    _reduzir_cd_parry,
    obter_bandas_vsync_y,
)
from src.sistemas.efeitos_combate_configs import (
    EfeitoBulletHellFuel,
    EfeitoClaraoFotossensivel,
    EfeitoFlickShot,
    EfeitoGarbageCollector,
    EfeitoInerciaCinetica,
    EfeitoLatenciaPing,
    EfeitoModoWireframe,
    EfeitoPinhataHardware,
    EfeitoPolaridadeInvertida,
    EfeitoZoomBalistica,
)
from src.sistemas.efeitos_combate_firmware import (
    FirmwareAdrenalinaOverclock,
    FirmwareCanhoesPerimetrais,
    FirmwareGatilhoDuplo,
    FirmwareOverclockTermico,
    FirmwareRecargaTatica,
    FirmwareResetVoraz,
    FirmwareSandboxIsolada,
    FirmwareSobrecargaEstrutural,
)
from src.sistemas.efeitos_combate_movimento import (
    EfeitoDashProtocolo,
    EfeitoDashRastro,
    EfeitoParryAvancado,
)

__all__ = [
    "ContextoCombate",
    "EfeitoBulletHellFuel",
    "EfeitoClaraoFotossensivel",
    "EfeitoCombate",
    "EfeitoDashProtocolo",
    "EfeitoDashRastro",
    "EfeitoFlickShot",
    "EfeitoGarbageCollector",
    "EfeitoInerciaCinetica",
    "EfeitoLatenciaPing",
    "EfeitoModoWireframe",
    "EfeitoParryAvancado",
    "EfeitoPinhataHardware",
    "EfeitoPolaridadeInvertida",
    "EfeitoZoomBalistica",
    "FirmwareAdrenalinaOverclock",
    "FirmwareCanhoesPerimetrais",
    "FirmwareGatilhoDuplo",
    "FirmwareOverclockTermico",
    "FirmwareRecargaTatica",
    "FirmwareResetVoraz",
    "FirmwareSandboxIsolada",
    "FirmwareSobrecargaEstrutural",
    "GerenciadorEfeitosCombate",
    "_aplicar_dano_entidade",
    "_aplicar_stun_entidade",
    "_distancia_ponto_segmento",
    "_eh_boss",
    "_eh_elite_ou_miniboss",
    "_recarregar_municao_arma",
    "_reduzir_cd_parry",
    "obter_bandas_vsync_y",
]


class GerenciadorEfeitosCombate:
    """Orquestra o despacho seletivo de hooks do Pipeline B+ em ordem determinística."""

    def __init__(self):
        self.efeitos: list[EfeitoCombate] = []
        self._mapa_efeitos: dict[str, EfeitoCombate] = {}

    def reconstruir(
        self,
        mods: ModificadoresGameplay,
        firmwares_equipados: list[str] | None = None,
    ) -> None:
        """
        Instancia APENAS os handlers das configs não-neutras ativas e firmwares equipados,
        preservando instâncias compatíveis já ativas (ex: progresso de RAM do Garbage Collector ao abrir Configs).
        """
        anteriores = dict(self._mapa_efeitos)
        ativos: list[EfeitoCombate] = []

        if mods.zoom_balistica_longa or mods.zoom_execucao_cd_red > 0.0:
            ant = anteriores.get("zoom_balistica")
            if isinstance(ant, EfeitoZoomBalistica):
                ant.balistica_longa = bool(mods.zoom_balistica_longa)
                ant.queima_roupa_mult = float(mods.zoom_queima_roupa_mult)
                ant.execucao_cd_red = float(mods.zoom_execucao_cd_red)
                ant.execucao_limiar_hp = float(mods.zoom_execucao_limiar_hp)
                ativos.append(ant)
            else:
                ativos.append(EfeitoZoomBalistica(mods))

        if mods.flick_shot_ativo:
            ant = anteriores.get("flick_shot")
            ativos.append(ant if isinstance(ant, EfeitoFlickShot) else EfeitoFlickShot())
        if mods.inimigos_ranged_bullet_hell:
            ant = anteriores.get("inimigos_ranged_bullet_hell")
            ativos.append(ant if isinstance(ant, EfeitoBulletHellFuel) else EfeitoBulletHellFuel())
        if mods.inercia_cinetica_nivel > 0:
            ant = anteriores.get("inercia_cinetica")
            if isinstance(ant, EfeitoInerciaCinetica):
                ant.nivel = max(1, int(mods.inercia_cinetica_nivel))
                ant.raio_colisao = 36.0 if ant.nivel == 1 else 48.0
                ativos.append(ant)
            else:
                ativos.append(EfeitoInerciaCinetica(mods.inercia_cinetica_nivel))
        if mods.pinhata_hardware_nivel > 0:
            ant = anteriores.get("pinhata_hardware")
            if isinstance(ant, EfeitoPinhataHardware):
                ant.nivel = max(1, int(mods.pinhata_hardware_nivel))
                ativos.append(ant)
            else:
                ativos.append(EfeitoPinhataHardware(mods.pinhata_hardware_nivel))
        if mods.clarao_fotossensivel:
            ant = anteriores.get("clarao_fotossensivel")
            ativos.append(ant if isinstance(ant, EfeitoClaraoFotossensivel) else EfeitoClaraoFotossensivel())
        if mods.polaridade_invertida:
            ant = anteriores.get("polaridade_invertida")
            ativos.append(ant if isinstance(ant, EfeitoPolaridadeInvertida) else EfeitoPolaridadeInvertida())
        if mods.garbage_collector:
            ant = anteriores.get("garbage_collector")
            ativos.append(ant if isinstance(ant, EfeitoGarbageCollector) else EfeitoGarbageCollector())
        if mods.latencia_ping:
            ant = anteriores.get("latencia_ping")
            ativos.append(ant if isinstance(ant, EfeitoLatenciaPing) else EfeitoLatenciaPing())
        if mods.modo_wireframe:
            ant = anteriores.get("modo_wireframe")
            ativos.append(ant if isinstance(ant, EfeitoModoWireframe) else EfeitoModoWireframe())
        if mods.dash_protocolo != "padrao":
            ant = anteriores.get("dash_protocolo")
            if isinstance(ant, EfeitoDashProtocolo) and ant.modo == mods.dash_protocolo:
                ativos.append(ant)
            else:
                ativos.append(EfeitoDashProtocolo(mods.dash_protocolo))
        if mods.dash_rastro != "padrao":
            ant = anteriores.get("dash_rastro")
            if isinstance(ant, EfeitoDashRastro) and ant.modo == mods.dash_rastro:
                ativos.append(ant)
            else:
                ativos.append(EfeitoDashRastro(mods.dash_rastro))
        if mods.parry_precisao == "postura_riposte" or mods.parry_efeito in (
            "firewall_estatico",
            "ventoinha_360",
        ):
            ant = anteriores.get("parry_avancado")
            if isinstance(ant, EfeitoParryAvancado):
                ant.precisao = mods.parry_precisao
                ant.efeito = mods.parry_efeito
                ativos.append(ant)
            else:
                ativos.append(EfeitoParryAvancado(mods.parry_precisao, mods.parry_efeito))

        fabrica_firmwares = {
            "gatilho_duplo": FirmwareGatilhoDuplo,
            "recarga_tatica": FirmwareRecargaTatica,
            "adrenalina_overclock": FirmwareAdrenalinaOverclock,
            "canhoes_perimetrais": FirmwareCanhoesPerimetrais,
            "sobrecarga_estrutural": FirmwareSobrecargaEstrutural,
            "overclock_termico": FirmwareOverclockTermico,
            "sandbox_isolada": FirmwareSandboxIsolada,
            "reset_voraz": FirmwareResetVoraz,
        }
        for chip_id in firmwares_equipados or []:
            cls = fabrica_firmwares.get(chip_id)
            if cls is not None:
                ant = anteriores.get(chip_id)
                ativos.append(ant if isinstance(ant, cls) else cls())

        ativos.sort(key=lambda e: e.prioridade)
        self.efeitos = ativos
        self._mapa_efeitos = {e.id_efeito: e for e in ativos}

    def obter_efeito(self, id_efeito: str) -> Optional[EfeitoCombate]:
        """Lookup O(1) do handler ativo pelo id_efeito canônico."""
        return self._mapa_efeitos.get(id_efeito)

    def obter_mult_cadencia(self) -> float:
        """Consolida multiplicadores dinâmicos de cadência de disparo dos efeitos B+ ativos."""
        mult = 1.0
        gc = self._mapa_efeitos.get("garbage_collector")
        if gc is not None and getattr(gc, "buff_cadencia_timer", 0.0) > 0.0:
            mult *= 1.40
        rastro = self._mapa_efeitos.get("dash_rastro")
        if rastro is not None and getattr(rastro, "sobreaquecimento_timer", 0.0) > 0.0:
            mult *= 0.75
        adr = self._mapa_efeitos.get("adrenalina_overclock")
        if adr is not None and getattr(adr, "timer", 0.0) > 0.0:
            mult *= 1.0 + 0.35 * (float(adr.timer) / 3.5)
        oc_term = self._mapa_efeitos.get("overclock_termico")
        if oc_term is not None and getattr(oc_term, "carga_residual", 0.0) > 0.0:
            mult *= 1.0 + 0.30 * float(oc_term.carga_residual)
        return mult

    def obter_mult_velocidade(self) -> float:
        """Consolida multiplicadores dinâmicos de velocidade do jogador dos efeitos B+ ativos."""
        mult = 1.0
        pol = self._mapa_efeitos.get("polaridade_invertida")
        if pol is not None and getattr(pol, "surto_timer", 0.0) > 0.0:
            mult *= 1.25
        adr = self._mapa_efeitos.get("adrenalina_overclock")
        if adr is not None and getattr(adr, "timer", 0.0) > 0.0:
            mult *= 1.0 + 0.45 * (float(adr.timer) / 3.5)
        return mult

    def obter_mult_dano_recebido(self) -> float:
        """Consolida redução de dano recebido de efeitos B+ (ex: Recarga Tática)."""
        mult = 1.0
        rec = self._mapa_efeitos.get("recarga_tatica")
        if rec is not None and getattr(rec, "pilhas_blindagem", 0) > 0:
            mult *= 0.92 ** int(rec.pilhas_blindagem)
        return mult

    def disparar_ao_tick(self, ctx: ContextoCombate, dt: float) -> None:
        for e in self.efeitos:
            e.ao_tick(ctx, dt)

    def disparar_ao_dash(
        self,
        ctx: ContextoCombate,
        origem: tuple[float, float],
        destino: tuple[float, float],
    ) -> None:
        for e in self.efeitos:
            e.ao_dash(ctx, origem, destino)

    def disparar_ao_dash_evasao(self, ctx: ContextoCombate, evento: Any = None) -> None:
        for e in self.efeitos:
            e.ao_dash_evasao(ctx, evento)

    def disparar_ao_parry(self, ctx: ContextoCombate, projeteis_rebatidos: list) -> None:
        for e in self.efeitos:
            e.ao_parry(ctx, projeteis_rebatidos)

    def disparar_ao_disparo(
        self, ctx: ContextoCombate, arma: Any, projeteis: list
    ) -> list:
        """
        Despacha ao_disparo com guarda anti-recursão estrita:
        bloqueia se profundidade_recursao >= 1 ou se todos os projéteis forem réplicas.
        """
        if ctx.profundidade_recursao >= 1:
            return []
        if projeteis and all(
            getattr(p, "eh_replica", False) or getattr(p, "origem_holograma", False)
            for p in projeteis
        ):
            return []

        extras: list = []
        for e in self.efeitos:
            novos = e.ao_disparo(ctx, arma, projeteis)
            if novos:
                extras.extend(novos)
        return extras

    def disparar_ao_impacto(
        self, ctx: ContextoCombate, alvo: Any, dano: int, fonte: Any = None
    ) -> dict:
        consolidado: dict[str, Any] = {}
        for e in self.efeitos:
            res = e.ao_impacto(ctx, alvo, dano, fonte)
            if res:
                consolidado.update(res)
        return consolidado

    def disparar_ao_abate(
        self, ctx: ContextoCombate, inimigo: Any, fonte: Any = None
    ) -> None:
        for e in self.efeitos:
            e.ao_abate(ctx, inimigo, fonte)

    def disparar_ao_dano_recebido(
        self, ctx: ContextoCombate, quantidade: int, fonte: Any = None
    ) -> None:
        for e in self.efeitos:
            e.ao_dano_recebido(ctx, quantidade, fonte)

    def disparar_ao_pos_render_mundo(
        self, ctx: ContextoCombate, superficie: Any, camera: Any = None
    ) -> None:
        for e in self.efeitos:
            e.ao_pos_render_mundo(ctx, superficie, camera)
