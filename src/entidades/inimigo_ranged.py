"""
Inimigo Ranged (Atirador Blaster) — Protocolo: Batata
Inimigo com canhão frontal de disparo de projéteis e chassi ferrugem.
"""

import math
import random
from src.entidades.inimigo_base import InimigoBase
from src.entidades.projetil import Projetil
from src.utils.constantes import (
    INIMIGO_RANGED_HP, INIMIGO_RANGED_VELOCIDADE,
    INIMIGO_RANGED_DANO, INIMIGO_RANGED_COOLDOWN_ATAQUE,
    INIMIGO_RANGED_COOLDOWN_TIRO, INIMIGO_RANGED_XP,
    INIMIGO_RANGED_DISTANCIA_STANDOFF, INIMIGO_RANGED_DISTANCIA_TIRO,
    INIMIGO_RANGED_CHANCE_DROP_ARMA,
)
from src.utils.math_utils import distancia, vetor_direcao, lerp
from src.utils.traducao import t


class InimigoRanged(InimigoBase):
    nome_exibicao = t("combate_entidades", "inim_ranged")
    """
    Inimigo armado com canhão balístico que mantém distância de tiro (stand-off de 300px)
    e dispara periodicamente projéteis vermelhos no jogador a cada 0.95s em alcance <= 480px.
    Possui tabela de loot enriquecida (30% drop de arma, 15% drop de equipamento).
    """

    def __init__(
        self,
        x: float,
        y: float,
        hp: int = INIMIGO_RANGED_HP,
        velocidade: float = INIMIGO_RANGED_VELOCIDADE,
        dano_contato: int = INIMIGO_RANGED_DANO,
        cooldown_contato: float = INIMIGO_RANGED_COOLDOWN_ATAQUE,
        xp_valor: int = INIMIGO_RANGED_XP,
        distancia_standoff: float = INIMIGO_RANGED_DISTANCIA_STANDOFF,
        distancia_tiro_max: float = INIMIGO_RANGED_DISTANCIA_TIRO,
        cooldown_tiro: float = INIMIGO_RANGED_COOLDOWN_TIRO,
        dano_projetil: int = 10,
        vel_projetil: float = 390.0,
        is_elite: bool = False,
        nome_elite: str = "",
        modo_homing: bool = False,
    ):
        super().__init__(
            x=x,
            y=y,
            hp=hp,
            velocidade=velocidade,
            dano_contato=dano_contato,
            cooldown_contato=cooldown_contato,
            xp_valor=xp_valor,
            score_valor=200,
            largura=42,
            altura=42,
            sprite_key="inimigo_ranged",
            is_elite=is_elite,
            nome_elite=nome_elite
        )

        self.distancia_standoff = float(distancia_standoff)
        self.distancia_tiro_max = float(distancia_tiro_max)
        self.cooldown_tiro = float(cooldown_tiro)
        self.timer_tiro = 0.0
        self.dano_projetil = int(dano_projetil)
        self.vel_projetil = float(vel_projetil)
        self.rajada_tripla: bool = False
        self.modo_homing: bool = bool(modo_homing)
        self.projeteis_pendentes: list[Projetil] = []
        self._ultima_pos_alvo: tuple[float, float] = None
        self._vel_alvo_estimada: tuple[float, float] = (0.0, 0.0)

        # Tabela de loot enriquecida
        self.loot_enriquecido = True
        self.chance_drop_arma = float(INIMIGO_RANGED_CHANCE_DROP_ARMA)
        self.chance_drop_equipamento = 0.15

    def update(self, dt: float, pos_alvo: tuple[float, float], vel_alvo: tuple[float, float] = None):
        """
        Atualiza a posição do inimigo respeitando a distância de stand-off (280px)
        e gerencia o timer de disparo com previsão de movimento da batata.
        """
        if not self.vivo:
            return

        cx = self.x + self.largura / 2.0
        cy = self.y + self.altura / 2.0
        tx, ty = pos_alvo

        # Estima velocidade do alvo se não fornecida explicitamente
        if vel_alvo is not None:
            self._vel_alvo_estimada = vel_alvo
        elif self._ultima_pos_alvo is not None and dt > 0.001:
            vx_est = (tx - self._ultima_pos_alvo[0]) / dt
            vy_est = (ty - self._ultima_pos_alvo[1]) / dt
            self._vel_alvo_estimada = (vx_est, vy_est)
        self._ultima_pos_alvo = (tx, ty)

        dx = tx - cx
        dy = ty - cy
        dist = math.hypot(dx, dy)
        if dist > 1e-6:
            ux, uy = dx / dist, dy / dist
        else:
            ux, uy = 0.0, 0.0

        # Comportamento de Movimentação: stand-off a 280px
        if dist > self.distancia_standoff:
            vx = ux * self.velocidade + self.vx_knockback
            vy = uy * self.velocidade + self.vy_knockback
        else:
            # Stand-off: interrompe o avanço direto em direção ao jogador
            vx = self.vx_knockback
            vy = self.vy_knockback

        self.x += vx * dt
        self.y += vy * dt

        # Decaimento suave do knockback
        self.vx_knockback = lerp(self.vx_knockback, 0.0, min(1.0, 10.0 * dt))
        self.vy_knockback = lerp(self.vy_knockback, 0.0, min(1.0, 10.0 * dt))

        # Atualiza cooldown individual de contato
        if self.cooldown_contato_atual > 0.0:
            self.cooldown_contato_atual = max(0.0, self.cooldown_contato_atual - dt)

        # Atualiza flash visual de hit
        if self.flash_timer > 0.0:
            self.flash_timer = max(0.0, self.flash_timer - dt)

        # Comportamento de Disparo: dispara a cada 1.2s se dentro de 350px com lead targeting
        self.timer_tiro += dt
        if self.timer_tiro >= self.cooldown_tiro:
            if dist <= self.distancia_tiro_max:
                self.disparar(pos_alvo, vel_alvo=self._vel_alvo_estimada)
            self.timer_tiro = 0.0

    def disparar(self, pos_alvo: tuple[float, float], vel_alvo: tuple[float, float] = None) -> Projetil:
        """Gera e enfileira um novo projétil inimigo com previsão de movimento (Lead Target) e imperfeição."""
        cx = self.x + self.largura / 2.0
        cy = self.y + self.altura / 2.0
        tx, ty = pos_alvo

        dist = distancia(cx, cy, tx, ty)
        t_voo = dist / max(1.0, self.vel_projetil)
        vx_alvo, vy_alvo = vel_alvo if vel_alvo is not None else self._vel_alvo_estimada

        # Se o alvo está em movimento, compensa parcialmente o vetor de deslocamento (~0.50x)
        if abs(vx_alvo) > 1.0 or abs(vy_alvo) > 1.0:
            pred_x = tx + vx_alvo * t_voo * 0.50
            pred_y = ty + vy_alvo * t_voo * 0.50
            base_dir_x, base_dir_y = vetor_direcao(cx, cy, pred_x, pred_y)
            if base_dir_x == 0.0 and base_dir_y == 0.0:
                base_dir_x = 1.0
            ang_base = math.atan2(base_dir_y, base_dir_x)
            ang_disp = ang_base + random.uniform(-0.03, 0.03)
            dir_x = math.cos(ang_disp)
            dir_y = math.sin(ang_disp)
        else:
            base_dir_x, base_dir_y = vetor_direcao(cx, cy, tx, ty)
            if base_dir_x == 0.0 and base_dir_y == 0.0:
                base_dir_x = 1.0
            dir_x, dir_y = base_dir_x, base_dir_y

        ang_central = math.atan2(dir_y, dir_x)
        homing = bool(getattr(self, "modo_homing", False))
        tam = 20 if homing else 10
        offset_centro = tam / 2.0

        if getattr(self, "rajada_tripla", False):
            offsets = [-0.28, 0.0, 0.28]
            primeiro_proj = None
            for off in offsets:
                ang_tiro = ang_central + off
                p_dir_x = math.cos(ang_tiro)
                p_dir_y = math.sin(ang_tiro)
                proj = Projetil(
                    x=cx - offset_centro,
                    y=cy - offset_centro,
                    dir_x=p_dir_x,
                    dir_y=p_dir_y,
                    velocidade=float(getattr(self, "vel_projetil", 390.0)),
                    dano=self.dano_projetil,
                    tempo_vida=3.5,
                    dono="inimigo",
                    largura=tam,
                    altura=tam,
                    sprite_key="projetil_inimigo",
                    nao_parriavel=homing,
                    homing_ativo=homing,
                    nao_desviavel=False,
                )
                self.projeteis_pendentes.append(proj)
                if primeiro_proj is None:
                    primeiro_proj = proj
            return primeiro_proj
        else:
            vel_tiro = float(getattr(self, "vel_projetil", 287.5))
            proj = Projetil(
                x=cx - offset_centro,
                y=cy - offset_centro,
                dir_x=dir_x,
                dir_y=dir_y,
                velocidade=vel_tiro,
                dano=self.dano_projetil,
                tempo_vida=3.5,
                dono="inimigo",
                largura=tam,
                altura=tam,
                sprite_key="projetil_inimigo",
                nao_parriavel=homing,
                homing_ativo=homing,
                nao_desviavel=False,
            )
            self.projeteis_pendentes.append(proj)
            return proj

    def obter_projeteis_pendentes(self) -> list[Projetil]:
        """Retorna e limpa a fila de projéteis disparados pelo inimigo."""
        projeteis = list(self.projeteis_pendentes)
        self.projeteis_pendentes.clear()
        return projeteis

