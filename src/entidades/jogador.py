"""
Entidade do Jogador (Batata) — Protocolo: Batata
Controla o avatar principal do jogo, movimento com normalização diagonal,
mira virtual, recebimento de dano, inventário de armas e renderização.
"""

import os
from collections import OrderedDict
import math
import pygame
from src.utils.constantes import (
    JOGADOR_HP_MAX_PADRAO, JOGADOR_VELOCIDADE_PADRAO,
    JOGADOR_LARGURA, JOGADOR_ALTURA, JOGADOR_COOLDOWN_DANO_FLASH,
    JOGADOR_INVULNERABILIDADE_TEMPO,
    DASH_DURACAO, DASH_MULT_VEL, DASH_IFRAMES_BASE, DASH_COOLDOWN,
    obter_caminho_asset, VERDE_CURA, VERMELHO_HP
)
from src.utils.math_utils import normalizar_vetor, clamp
from src.utils.traducao import t
from src.equipamentos.drone_suporte import DroneSuporte


class Jogador:
    """
    Representa o avatar da Batata controlada pelo jogador.
    """
    _sprite_idle = None
    _sprite_dano = None
    _sprite_flip_cache = {}
    _arma_sprite_cache = {}
    _flash_cache = {}
    _ghost_surf_cache = {}
    _aura_cache = {}

    def __init__(
        self,
        x: float,
        y: float,
        hp_max: int = JOGADOR_HP_MAX_PADRAO,
        velocidade: float = JOGADOR_VELOCIDADE_PADRAO
    ):
        self.x = float(x)
        self.y = float(y)
        self.largura = int(JOGADOR_LARGURA)
        self.altura = int(JOGADOR_ALTURA)
        self.width = self.largura
        self.height = self.altura

        self.hp_max = int(hp_max)
        self.hp = int(hp_max)
        self.velocidade_base = float(velocidade)
        self.velocidade_atual = float(velocidade)
        self.mult_vel_config = 1.0
        self.mult_dano_config = 1.0

        self.buff_dano_timer = 0.0
        self.buff_vel_timer = 0.0
        self.buff_cadencia_timer = 0.0
        self.buff_resistencia_timer = 0.0
        self.escudo_ativo = False
        self.escudo_sobrevida = 0
        self.evento_cura_drone = 0
        self.anim_timer = 0.0
        self.andando_frame = False
        # Movimento secundário contínuo dirigido por dt (bobbing senoidal, inclinação de strafe ±5°, mira contínua)
        self.walk_phase = 0.0
        self.bob_amplitude = 0.0
        self.bob_offset_y = 0.0
        self.tilt_graus = 0.0
        self.aim_angle = 0.0
        self.aim_angle_alvo = 0.0
        self.abates_overvolt_contador = 0
        self.timer_sem_atirar_refrig = 0.0
        self.pulso_frio_pronto = False
        self.coprocessador_escudo_timer = 0.0

        self.vivo = True
        self.ultima_causa_morte = ""
        self.vx_knockback = 0.0
        self.vy_knockback = 0.0
        self.facing_right = True
        self.flash_dano_timer = 0.0
        self.invulnerabilidade_timer = 0.0

        # Inventário de armas inicial (Slot 1: Melee, Slot 2: Pistola, Slot 3: Especial)
        from src.armas.melee import Melee
        from src.armas.pistola import Pistola
        from src.sistemas.sistema_xp import SistemaXP
        self.armas = [Melee(), Pistola()]
        self.arma_especial = None
        self.arma_especial_secundaria = None
        self.drones = []
        self.slot_ativo = 2  # Padrão: Slot 2 (Pistola)
        self.sistema_xp = SistemaXP()

        # Módulos de Upgrade de BIOS
        self.overclocks_adquiridos = set()
        self.multithreading = False
        self.coprocessadores_angulos = [0.0, 3.14159]
        self.refrigeracao_nitrogenio = False
        self.overvolt = False
        self.bios_modding = False
        self.slot_especial_secundario_ativo = False
        self.protecao_surtos = False
        self.escudo_fatal_pronto = False
        self.escudo_fatal_invuln_timer = 0.0
        self.escudo_fatal_cooldown = 0.0
        self.kernel_panic_trigger = False
        self.upgrade_barramento = False
        self.fila_disparos_echo = []

        # Fix 5.2: fps_stutter_dodge & motion_blur_ghosting
        self.fps_stutter_dodge = False
        self.stutter_freeze_timer = 0.0
        self.motion_blur_ghosting = False
        self.rastro_posicoes = []
        self._rastro_timer = 0.0

        # Fix 5.3: keybinds_overdrive_dash & mira uma_mao
        self.keybinds_overdrive_dash = False
        self.overdrive_dash_cooldown = 0.0
        self.overdrive_pulse_trigger = False
        self._ult_dir_x = 0.0
        self._ult_dir_y = 0.0
        self.ultima_dir_dx = 0.0
        self.ultima_dir_dy = -1.0
        self.dir_movimento = (0.0, -1.0)

        # Dash Direcional Permanente (desbloqueado via parries)
        self.dash_desbloqueado: bool = False
        self.dash_ativo_timer: float = 0.0
        self.dash_cooldown_restante: float = 0.0
        self.dash_dir: tuple[float, float] = (1.0, 0.0)
        self.dash_stutter_trigger: bool = False
        self.dash_iframes_timer: float = 0.0
        self.dash_evasao_disponivel: bool = False
        self.dash_id_atual: int = 0
        self.dash_cargas_max: int = 1
        self.dash_cargas_atuais: int = 1
        self.dash_recarga_mult: float = 1.0
        self.dash_cooldown_mult_config: float = 1.0
        self.cadencia_movimento_continuo_mult: float = 1.0
        self.em_movimento_real: bool = False
        self.dash_sem_iframes: bool = False
        self.dash_alcance_mult: float = 1.0
        self.enraizado_timer: float = 0.0
        self.riposte_invuln_timer: float = 0.0
        self.slot1_id: str = "chave_manutencao"
        self.slot2_id: str = "pistola"

        # Estado Exposto (punição de whiff no parry / duelo) e Controles de Tanque
        self.exposed_timer: float = 0.0
        self.exposed_mult: float = 1.25
        self.dano_recebido_mult: float = 1.0
        self.controles_tanque: bool = False
        self._tanque_ativo_anterior: bool = False
        self.angulo_tanque: float = -math.pi / 2.0
        self.tanque_avancando: bool = False
        self.tanque_parado: bool = True

    def atualizar_modo_tanque(self, ativo: bool):
        """Alterna Controles de Tanque escalando hp_max (250 <-> 150) e hp atual proporcionalmente."""
        ativo_bool = bool(ativo)
        self.controles_tanque = ativo_bool
        if ativo_bool == self._tanque_ativo_anterior:
            return
        old_max = max(1, int(self.hp_max))
        extra_surtos = 50 if getattr(self, "protecao_surtos", False) else 0
        new_max = (250 if ativo_bool else int(JOGADOR_HP_MAX_PADRAO)) + extra_surtos
        self.hp_max = new_max
        if self.vivo:
            self.hp = max(1, min(new_max, int(round(self.hp * (new_max / float(old_max))))))
        self._tanque_ativo_anterior = ativo_bool

    @property
    def em_dash_iframes(self) -> bool:
        return self.dash_iframes_timer > 0.0

    def consumir_just_dodge(self) -> bool:
        if self.em_dash_iframes and self.dash_evasao_disponivel:
            self.dash_evasao_disponivel = False
            return True
        return False

    def _calcular_dash_cooldown_efetivo(self) -> float:
        mult_cfg = max(0.1, float(getattr(self, "dash_cooldown_mult_config", 1.0)))
        mult_rec = max(0.1, float(getattr(self, "dash_recarga_mult", 1.0)))
        return float(DASH_COOLDOWN) * mult_cfg / mult_rec

    def reduzir_cooldown_dash_e_parry(self, segundos: float) -> None:
        """Reduz cooldown do Dash e do Parry (Slot 1) em segundos (configs 150%/200%)."""
        red = max(0.0, float(segundos))
        if red <= 0.0:
            return
        if getattr(self, "dash_cooldown_restante", 0.0) > 0.0:
            self.dash_cooldown_restante = max(0.0, self.dash_cooldown_restante - red)
        armas_j = getattr(self, "armas", None) or []
        if armas_j and hasattr(armas_j[0], "tempo_recarga_restante"):
            armas_j[0].tempo_recarga_restante = max(0.0, float(armas_j[0].tempo_recarga_restante) - red)

    def iniciar_dash(self, dx: float, dy: float, mods=None) -> bool:
        """
        Aciona o Dash direcional permanente se desbloqueado e fora de cooldown.
        Concede i-frames base (0.35s) acumulando com motion_blur_ghosting (+0.20s)
        e fps_stutter_dodge (+0.15s + dash_stutter_trigger para congelar inimigos por 0.15s).
        """
        if not self.vivo or not self.dash_desbloqueado:
            return False
        if self.dash_ativo_timer > 0.0:
            return False
        if self.dash_cargas_max > 1:
            if self.dash_cargas_atuais <= 0:
                return False
            self.dash_cargas_atuais -= 1
            if self.dash_cooldown_restante <= 0.0:
                self.dash_cooldown_restante = self._calcular_dash_cooldown_efetivo()
        else:
            if self.dash_cooldown_restante > 0.0:
                return False
            self.dash_cargas_atuais = 0
            self.dash_cooldown_restante = self._calcular_dash_cooldown_efetivo()

        ndx, ndy = normalizar_vetor(float(dx), float(dy))
        if ndx == 0.0 and ndy == 0.0:
            ux = float(getattr(self, "ultima_dir_dx", 0.0))
            uy = float(getattr(self, "ultima_dir_dy", 0.0))
            ndx, ndy = normalizar_vetor(ux, uy)
        if ndx == 0.0 and ndy == 0.0:
            ndx, ndy = (1.0 if self.facing_right else -1.0, 0.0)

        self.dash_dir = (ndx, ndy)
        self.dash_ativo_timer = float(DASH_DURACAO)
        self.dash_id_atual += 1

        iframes = float(DASH_IFRAMES_BASE)

        tem_motion_blur = bool(getattr(self, "motion_blur_ghosting", False))
        tem_fps_stutter = bool(getattr(self, "fps_stutter_dodge", False))
        if mods is not None:
            if isinstance(mods, dict):
                tem_motion_blur = tem_motion_blur or bool(mods.get("motion_blur_ghosting", False))
                tem_fps_stutter = tem_fps_stutter or bool(mods.get("fps_stutter_dodge", False))
            else:
                tem_motion_blur = tem_motion_blur or bool(getattr(mods, "motion_blur_ghosting", False))
                tem_fps_stutter = tem_fps_stutter or bool(getattr(mods, "fps_stutter_dodge", False))

        if tem_motion_blur:
            iframes += 0.08
        if tem_fps_stutter:
            iframes += 0.06
            self.dash_stutter_trigger = True

        if getattr(self, "dash_sem_iframes", False):
            self.dash_iframes_timer = 0.0
            self.dash_evasao_disponivel = False
        else:
            self.dash_iframes_timer = max(self.dash_iframes_timer, iframes)
            self.dash_evasao_disponivel = True
            self.invulnerabilidade_timer = max(self.invulnerabilidade_timer, iframes)
        return True

    def aplicar_knockback(self, dir_x: float, dir_y: float, forca: float):
        """Aplica impulso suave de repulsão (ex: Rocket-Jump, Bass Push) decaindo ao longo dos frames."""
        self.vx_knockback += float(dir_x) * float(forca)
        self.vy_knockback += float(dir_y) * float(forca)

    def aplicar_pulso_magnetico(self, drops: list):
        """Puxa instantaneamente os drops ativos na arena (exceto cápsulas de escolha) para a Batata."""
        if not drops:
            return
        cx = self.x + self.largura / 2.0
        cy = self.y + self.altura / 2.0
        for drop in drops:
            if getattr(drop, "tipo", "") == "capsula_powerup":
                continue
            if getattr(drop, "ativo", False) and not getattr(drop, "coletado", False):
                drop.x = cx - getattr(drop, "largura", 16) / 2.0
                drop.y = cy - getattr(drop, "altura", 16) / 2.0

    @property
    def drone(self):
        return self.drones[0] if self.drones else None

    @drone.setter
    def drone(self, val):
        if val is None:
            self.drones.clear()
        else:
            self.drones = [val]

    def adicionar_drone(self, novo_drone):
        """
        Adiciona um novo drone ao enxame ou evolui (MK-I -> MK-II -> MK-III) um drone ativo do mesmo tipo,
        mantendo no máximo 3 unidades físicas orbitando a Batata (1 de cada classe).
        """
        if novo_drone is not None:
            for d in self.drones:
                if getattr(d, "ativo", False) and type(d) is type(novo_drone):
                    if hasattr(d, "evoluir_mk"):
                        d.evoluir_mk()
                    d.tempo_vida = max(float(getattr(d, "tempo_vida", 30.0)), float(getattr(novo_drone, "tempo_vida", 30.0)))
                    d.tempo_restante = d.tempo_vida
                    return
            if self.drones:
                novo_drone.angulo_orbita = (self.drones[-1].angulo_orbita + (2.0 * math.pi / 3.0)) % (2.0 * math.pi)
            self.drones.append(novo_drone)

    @property
    def xp(self) -> int:
        return self.sistema_xp.xp_atual

    @xp.setter
    def xp(self, valor: int):
        self.sistema_xp.xp_atual = int(valor)

    @property
    def nivel(self) -> int:
        return self.sistema_xp.nivel

    @nivel.setter
    def nivel(self, valor: int):
        self.sistema_xp.nivel = int(valor)

    @property
    def xp_proximo(self) -> int:
        return self.sistema_xp.xp_para_proximo_nivel()

    def ganhar_xp(self, quantidade: int, mult_xp: float = 1.0) -> list[int]:
        """Adiciona XP ao jogador e retorna lista de níveis subidos."""
        return self.sistema_xp.adicionar_xp(quantidade, mult_xp)

    def aplicar_overclock(self, mod_id: str):
        """Aplica os efeitos permanentes do módulo de Overclock à Batata."""
        if not mod_id:
            return
        overclocks_conhecidos = {
            "multithreading",
            "refrigeracao",
            "overvolt",
            "bios_modding",
            "protecao_surtos",
            "upgrade_barramento",
        }
        if mod_id not in overclocks_conhecidos or mod_id in self.overclocks_adquiridos:
            return

        self.overclocks_adquiridos.add(mod_id)

        if mod_id == "multithreading":
            self.multithreading = True
            self.coprocessadores_angulos = [0.0, 3.14159]
        elif mod_id == "refrigeracao":
            self.refrigeracao_nitrogenio = True
            self.timer_sem_atirar_refrig = 0.0
            self.pulso_frio_pronto = False
        elif mod_id == "overvolt":
            self.overvolt = True
        elif mod_id == "bios_modding":
            self.bios_modding = True
        elif mod_id == "protecao_surtos":
            self.protecao_surtos = True
            self.hp_max += 50
            self.hp = min(self.hp_max, self.hp + 50)
            self.escudo_fatal_pronto = True
            self.escudo_fatal_invuln_timer = 0.0
            self.escudo_fatal_cooldown = 0.0
        elif mod_id == "upgrade_barramento":
            self.upgrade_barramento = True

    def equipar_arma_especial(self, nova_arma):
        """
        Equipa uma arma especial nos slots do jogador com escalonamento de dano imediato
        e suporte a Dual-Wield de BIOS Modding.
        """
        if nova_arma is None:
            return

        if not hasattr(nova_arma, "_dano_original"):
            nova_arma._dano_original = nova_arma.dano
        nova_arma.dano = int(round(nova_arma._dano_original * getattr(self, "mult_dano_config", 1.0)))

        if not getattr(self, "bios_modding", False) or self.arma_especial is None:
            nova_arma.slot = 3
            self.arma_especial = nova_arma
            self.slot_ativo = 3
            self.slot_especial_secundario_ativo = False
        else:
            nova_arma.slot = 2
            if len(self.armas) > 1:
                self.armas[1] = nova_arma
            else:
                self.armas.append(nova_arma)
            self.arma_especial_secundaria = nova_arma
            self.slot_ativo = 2
            self.slot_especial_secundario_ativo = False

    def _criar_arma_slot2(self):
        """Instancia a arma configurada para o Slot 2 (Pistola ou SMGCompacta)."""
        if getattr(self, "slot2_id", "pistola") == "smg_compacta":
            from src.armas.smg_compacta import SMGCompacta
            arma = SMGCompacta()
        else:
            from src.armas.pistola import Pistola
            arma = Pistola()
        arma._dano_original = arma.dano
        arma.dano = int(round(arma._dano_original * getattr(self, "mult_dano_config", 1.0)))
        return arma

    def aplicar_loadout(self, slot1_id: str = "chave_manutencao", slot2_id: str = "pistola") -> None:
        """Aplica o loadout inicial nos Slots 1 e 2 preservando multiplicadores."""
        self.slot1_id = str(slot1_id or "chave_manutencao")
        self.slot2_id = str(slot2_id or "pistola")
        if self.slot1_id == "bastao_choque":
            from src.armas.bastao_choque import BastaoChoque
            arma1 = BastaoChoque()
        else:
            from src.armas.melee import Melee
            arma1 = Melee()
        arma1._dano_original = arma1.dano
        arma1.dano = int(round(arma1._dano_original * getattr(self, "mult_dano_config", 1.0)))
        arma2 = self._criar_arma_slot2()
        self.armas = [arma1, arma2]

    def selecionar_slot(self, slot: int):
        """Alterna a arma ativa para o slot 1, 2 ou 3. Se BIOS Modding ativo e já no Slot 3, alterna entre 3A e 3B."""
        if slot == 3:
            if (
                getattr(self, "bios_modding", False)
                and self.arma_especial_secundaria is not None
                and len(self.armas) > 1
                and not getattr(self.armas[1], "municao_infinita", False)
                and self.arma_especial is not None
            ):
                self.arma_especial, self.armas[1] = self.armas[1], self.arma_especial
                self.arma_especial.slot = 3
                self.armas[1].slot = 2
                self.arma_especial_secundaria = self.armas[1]
                self.slot_ativo = 3
                self.slot_especial_secundario_ativo = not getattr(self, "slot_especial_secundario_ativo", False)
            elif self.slot_ativo == 3 and getattr(self, "bios_modding", False):
                self.slot_especial_secundario_ativo = not getattr(self, "slot_especial_secundario_ativo", False)
                if self.arma_especial_secundaria is not None:
                    # Alterna as duas armas especiais
                    self.arma_especial, self.arma_especial_secundaria = self.arma_especial_secundaria, self.arma_especial
                self.slot_ativo = 3
            else:
                self.slot_especial_secundario_ativo = False
                self.slot_ativo = 3
        elif slot in (1, 2):
            self.slot_ativo = slot
            self.slot_especial_secundario_ativo = False

    def obter_arma_ativa(self):
        """Retorna a instância da arma correspondente ao slot_ativo atual."""
        if self.slot_ativo == 1:
            for arma in self.armas:
                if getattr(arma, "slot", None) == 1:
                    return arma
            return self.armas[0] if self.armas else None
        elif self.slot_ativo == 2:
            for arma in self.armas:
                if getattr(arma, "slot", None) == 2:
                    return arma
            return self.armas[1] if len(self.armas) > 1 else (self.armas[0] if self.armas else None)
        elif self.slot_ativo == 3:
            return self.arma_especial
        return None

    @classmethod
    def _carregar_sprites(cls):
        if cls._sprite_idle is None:
            try:
                caminho_idle = obter_caminho_asset("jogador_idle")
                if os.path.isfile(caminho_idle):
                    cls._sprite_idle = pygame.image.load(caminho_idle).convert_alpha()
            except Exception:
                cls._sprite_idle = None

        if cls._sprite_dano is None:
            try:
                caminho_dano = obter_caminho_asset("jogador_dano")
                if os.path.isfile(caminho_dano):
                    cls._sprite_dano = pygame.image.load(caminho_dano).convert_alpha()
            except Exception:
                cls._sprite_dano = None

    def processar_input(
        self,
        teclado,
        mouse,
        dt: float,
        config_sistema=None,
        limite_arena: tuple[float, float] = (1600.0, 1200.0),
        camera=None
    ):
        """
        Processa teclas de movimento (WASD, Setas, Presets ou Autopilot Mouse), seleção de armas (1, 2, 3),
        normaliza movimento diagonal e restringe o jogador aos limites da arena.
        """
        if not self.vivo:
            return

        dx = 0.0
        dy = 0.0

        # Verifica modo de movimento pelo mouse (Config 10) e Presets de teclas (Config 11)
        mov_mouse = False
        preset_teclas = "padrao"
        if config_sistema is not None:
            if hasattr(config_sistema, "obter_valor"):
                mov_mouse = (config_sistema.obter_valor("movimento_mouse") in (True, "Ligado", "ligado", "1"))
                preset_teclas = str(config_sistema.obter_valor("keybinds")).lower()
            elif isinstance(config_sistema, dict):
                mov_mouse = (config_sistema.get("movimento_mouse") in (True, "Ligado", "ligado", "1"))
                preset_teclas = str(config_sistema.get("keybinds", "padrao")).lower()

        if teclado is not None:
            # Troca de armas via teclas numéricas 1, 2 e 3
            if hasattr(teclado, "key_down") and teclado.key_down("1"):
                self.selecionar_slot(1)
            elif hasattr(teclado, "key_down") and teclado.key_down("2"):
                self.selecionar_slot(2)
            elif hasattr(teclado, "key_down") and teclado.key_down("3"):
                self.selecionar_slot(3)

        if mov_mouse and preset_teclas != "uma_mao" and mouse is not None:
            try:
                mx, my = mouse.get_position()
                if camera is not None and hasattr(camera, "obter_mouse_mundo"):
                    mx, my = camera.obter_mouse_mundo(mx, my)
                elif camera is not None:
                    mx += camera.x
                    my += camera.y
                cx = self.x + self.largura / 2.0
                cy = self.y + self.altura / 2.0
                dist_mouse = math.hypot(mx - cx, my - cy)
                if dist_mouse > 8.0:
                    dx = (mx - cx) / dist_mouse
                    dy = (my - cy) / dist_mouse
            except Exception:
                pass
        elif getattr(self, "controles_tanque", False) and teclado is not None:
            rot_vel = 3.2
            dt_rot = max(0.0, float(dt))
            if teclado.key_pressed("a") or teclado.key_pressed("left") or teclado.key_pressed("LEFT"):
                self.angulo_tanque -= rot_vel * dt_rot
            if teclado.key_pressed("d") or teclado.key_pressed("right") or teclado.key_pressed("RIGHT"):
                self.angulo_tanque += rot_vel * dt_rot
            avanco = 0.0
            if teclado.key_pressed("w") or teclado.key_pressed("up") or teclado.key_pressed("UP"):
                avanco += 1.0
            if teclado.key_pressed("s") or teclado.key_pressed("down") or teclado.key_pressed("DOWN"):
                avanco -= 1.0
            self.tanque_avancando = (avanco > 0.0)
            self.tanque_parado = (avanco == 0.0)
            if avanco != 0.0:
                dx = math.cos(self.angulo_tanque) * avanco
                dy = math.sin(self.angulo_tanque) * avanco
        elif teclado is not None:
            if preset_teclas == "invertido":
                if teclado.key_pressed("a") or teclado.key_pressed("left") or teclado.key_pressed("LEFT"):
                    dx += 1.0
                if teclado.key_pressed("d") or teclado.key_pressed("right") or teclado.key_pressed("RIGHT"):
                    dx -= 1.0
                if teclado.key_pressed("w") or teclado.key_pressed("up") or teclado.key_pressed("UP"):
                    dy += 1.0
                if teclado.key_pressed("s") or teclado.key_pressed("down") or teclado.key_pressed("DOWN"):
                    dy -= 1.0
            elif preset_teclas == "arrow_keys":
                if teclado.key_pressed("left") or teclado.key_pressed("LEFT"):
                    dx -= 1.0
                if teclado.key_pressed("right") or teclado.key_pressed("RIGHT"):
                    dx += 1.0
                if teclado.key_pressed("up") or teclado.key_pressed("UP"):
                    dy -= 1.0
                if teclado.key_pressed("down") or teclado.key_pressed("DOWN"):
                    dy += 1.0
            elif preset_teclas == "uma_mao":
                # QWER: Q (esquerda), W (cima), E (baixo), R (direita)
                if teclado.key_pressed("q") or teclado.key_pressed("Q"):
                    dx -= 1.0
                if teclado.key_pressed("r") or teclado.key_pressed("R"):
                    dx += 1.0
                if teclado.key_pressed("w") or teclado.key_pressed("W"):
                    dy -= 1.0
                if teclado.key_pressed("e") or teclado.key_pressed("E"):
                    dy += 1.0
            elif preset_teclas == "pesadelo":
                # IJKL: J (esquerda), L (direita), I (cima), K (baixo)
                if teclado.key_pressed("j") or teclado.key_pressed("J"):
                    dx -= 1.0
                if teclado.key_pressed("l") or teclado.key_pressed("L"):
                    dx += 1.0
                if teclado.key_pressed("i") or teclado.key_pressed("I"):
                    dy -= 1.0
                if teclado.key_pressed("k") or teclado.key_pressed("K"):
                    dy += 1.0
            else:
                # Padrão WASD + Setas
                if teclado.key_pressed("a") or teclado.key_pressed("left") or teclado.key_pressed("LEFT"):
                    dx -= 1.0
                if teclado.key_pressed("d") or teclado.key_pressed("right") or teclado.key_pressed("RIGHT"):
                    dx += 1.0
                if teclado.key_pressed("w") or teclado.key_pressed("up") or teclado.key_pressed("UP"):
                    dy -= 1.0
                if teclado.key_pressed("s") or teclado.key_pressed("down") or teclado.key_pressed("DOWN"):
                    dy += 1.0

        # Normalização diagonal exata (dx, dy * 0.7071 ou vetor unitário)
        if not mov_mouse and dx != 0.0 and dy != 0.0:
            dx *= 0.70710678118
            dy *= 0.70710678118

        # Fix 5.3: keybinds_overdrive_dash (direction-reversal dash impulse & shockwave trigger)
        self.dir_movimento_atual = (dx, dy)
        if dx != 0.0 or dy != 0.0:
            self.ultima_dir_dx = dx
            self.ultima_dir_dy = dy
            self.dir_movimento = (dx, dy)
            if getattr(self, "keybinds_overdrive_dash", False) and getattr(self, "overdrive_dash_cooldown", 0.0) <= 0.0:
                ult_x = getattr(self, "_ult_dir_x", 0.0)
                ult_y = getattr(self, "_ult_dir_y", 0.0)
                if (ult_x != 0.0 or ult_y != 0.0) and (dx * ult_x + dy * ult_y) < -0.35:
                    self.x += dx * 32.0
                    self.y += dy * 32.0
                    self.overdrive_dash_cooldown = 2.5
                    self.overdrive_pulse_trigger = True
                    if getattr(self, "motion_blur_ghosting", False):
                        self.invulnerabilidade_timer = max(self.invulnerabilidade_timer, 0.15)
            self._ult_dir_x, self._ult_dir_y = dx, dy
        else:
            # No modo uma_mao (100% teclado), dispara para cima (0.0, -1.0) quando parado
            self.dir_movimento = (0.0, -1.0)

        # Atualiza posição com velocidade por segundo (ou impulso de Dash direcional ativo)
        dt_pos = max(0.0, float(dt))
        x_antes_mov = self.x
        y_antes_mov = self.y
        if getattr(self, "enraizado_timer", 0.0) > 0.0:
            dx = 0.0
            dy = 0.0
            move_x, move_y = 0.0, 0.0
            self.andando_frame = False
        elif self.dash_ativo_timer > 0.0:
            move_x, move_y = self.dash_dir
            self.andando_frame = True
            self.anim_timer += dt_pos
            alcance_mult = float(getattr(self, "dash_alcance_mult", 1.0))
            self.x += move_x * self.velocidade_atual * float(DASH_MULT_VEL) * alcance_mult * dt_pos
            self.y += move_y * self.velocidade_atual * float(DASH_MULT_VEL) * alcance_mult * dt_pos
        else:
            move_x, move_y = dx, dy
            self.andando_frame = (dx != 0.0 or dy != 0.0)
            if self.andando_frame:
                self.anim_timer += dt_pos
            self.x += dx * self.velocidade_atual * dt_pos
            self.y += dy * self.velocidade_atual * dt_pos

        # Boundary clamping estrito dentro dos limites da arena
        max_x = max(0.0, float(limite_arena[0]) - self.largura)
        max_y = max(0.0, float(limite_arena[1]) - self.altura)
        self.x = clamp(self.x, 0.0, max_x)
        self.y = clamp(self.y, 0.0, max_y)
        desloc_sq = (self.x - x_antes_mov) ** 2 + (self.y - y_antes_mov) ** 2
        self.em_movimento_real = (desloc_sq > 0.25) or (self.dash_ativo_timer > 0.0)

        # Movimento secundário contínuo dirigido por dt (walk bob senoidal e tilt de strafe ±5°)
        if self.andando_frame:
            self.walk_phase = (self.walk_phase + dt_pos * 12.0) % (2.0 * math.pi)
            fator_amp = 1.0 - math.exp(-16.0 * dt_pos)
            self.bob_amplitude += (1.0 - self.bob_amplitude) * fator_amp
        else:
            fator_amp = 1.0 - math.exp(-14.0 * dt_pos)
            self.bob_amplitude += (0.0 - self.bob_amplitude) * fator_amp
        self.bob_offset_y = math.sin(self.walk_phase) * 2.5 * self.bob_amplitude

        tilt_alvo = clamp(-move_x * 5.0, -5.0, 5.0)
        fator_tilt = 1.0 - math.exp(-14.0 * dt_pos)
        self.tilt_graus = clamp(self.tilt_graus + (tilt_alvo - self.tilt_graus) * fator_tilt, -5.0, 5.0)

        # Orientação visual (facing) e ângulo contínuo de mira da arma em direção ao cursor
        cx_j = self.x + self.largura / 2.0
        cy_j = self.y + self.altura / 2.0
        if preset_teclas == "uma_mao":
            if dx < 0:
                self.facing_right = False
            elif dx > 0:
                self.facing_right = True
            self.aim_angle_alvo = math.atan2(self.dir_movimento[1], self.dir_movimento[0])
        elif mouse is not None:
            try:
                mx, my = mouse.get_position()
                if camera is not None and hasattr(camera, "obter_mouse_mundo"):
                    mx, my = camera.obter_mouse_mundo(mx, my)
                elif camera is not None:
                    mx += camera.x
                    my += camera.y
                # Se mouse estiver à esquerda do centro do jogador, vira para a esquerda
                if mx < cx_j:
                    self.facing_right = False
                else:
                    self.facing_right = True
                self.aim_angle_alvo = math.atan2(my - cy_j, mx - cx_j)
            except Exception:
                if dx < 0:
                    self.facing_right = False
                elif dx > 0:
                    self.facing_right = True
                if move_x != 0.0 or move_y != 0.0:
                    self.aim_angle_alvo = math.atan2(move_y, move_x)
        else:
            if dx < 0:
                self.facing_right = False
            elif dx > 0:
                self.facing_right = True
            if move_x != 0.0 or move_y != 0.0:
                self.aim_angle_alvo = math.atan2(move_y, move_x)

        if preset_teclas != "uma_mao" and mouse is not None:
            self.aim_angle = self.aim_angle_alvo
        else:
            diff_ang = (self.aim_angle_alvo - self.aim_angle + math.pi) % (2.0 * math.pi) - math.pi
            fator_aim = 1.0 - math.exp(-22.0 * dt_pos)
            self.aim_angle += diff_ang * fator_aim

    def receber_dano(self, quantidade: int, causa_morte: str = ""):
        """Aplica dano ao jogador, aciona flash visual, registra causa da morte e testa condição de morte."""
        if not self.vivo or getattr(self, "modo_deus", False) or getattr(self, "invulneravel", False):
            return

        if int(quantidade) <= 0:
            return

        if self.invulnerabilidade_timer > 0.0 or getattr(self, "riposte_invuln_timer", 0.0) > 0.0:
            return

        if self.escudo_ativo:
            self.escudo_ativo = False
            self.invulnerabilidade_timer = 4.0
            self.flash_dano_timer = JOGADOR_COOLDOWN_DANO_FLASH
            try:
                from PPlay.sound import Sound
                sfx = Sound(obter_caminho_asset("sfx_dano_jogador"))
                sfx.play()
            except Exception:
                pass
            return

        dano_a_aplicar = int(quantidade)
        if getattr(self, "dano_recebido_mult", 1.0) != 1.0:
            dano_a_aplicar = max(1, int(round(dano_a_aplicar * float(self.dano_recebido_mult))))
        if getattr(self, "exposed_timer", 0.0) > 0.0:
            dano_a_aplicar = max(1, int(round(dano_a_aplicar * float(getattr(self, "exposed_mult", 1.25)))))
        if self.buff_resistencia_timer > 0.0:
            dano_a_aplicar = max(1, int(round(dano_a_aplicar * 0.92)))
        mult_def_ef = float(getattr(self, "mult_dano_recebido_efeitos", 1.0))
        if mult_def_ef != 1.0:
            dano_a_aplicar = max(1, int(round(dano_a_aplicar * mult_def_ef)))

        # Barreira de Sobrevida (Drone de Cura quando vida cheia)
        if getattr(self, "escudo_sobrevida", 0) > 0:
            absorvido = min(self.escudo_sobrevida, dano_a_aplicar)
            self.escudo_sobrevida -= absorvido
            dano_a_aplicar -= absorvido
            if dano_a_aplicar <= 0:
                self.flash_dano_timer = JOGADOR_COOLDOWN_DANO_FLASH
                self.invulnerabilidade_timer = max(self.invulnerabilidade_timer, float(JOGADOR_INVULNERABILIDADE_TEMPO))
                return True

        # Proteção contra Surtos (Escudo Fatal: mitiga dano letal, 4s invuln + recupera 50% HP + 60s cooldown pós-invuln)
        if dano_a_aplicar >= self.hp and getattr(self, "protecao_surtos", False) and getattr(self, "escudo_fatal_pronto", False):
            self.escudo_fatal_pronto = False
            self.escudo_fatal_invuln_timer = 4.0
            self.invulnerabilidade_timer = 4.0
            self.flash_dano_timer = JOGADOR_COOLDOWN_DANO_FLASH
            self.hp = max(1, self.hp_max // 2)
            self.kernel_panic_trigger = True
            try:
                from PPlay.sound import Sound
                sfx = Sound(obter_caminho_asset("sfx_dano_jogador"))
                sfx.play()
            except Exception:
                pass
            return

        self.hp = max(0, self.hp - dano_a_aplicar)
        self.flash_dano_timer = JOGADOR_COOLDOWN_DANO_FLASH

        if self.hp <= 0:
            self.vivo = False
            self.ultima_causa_morte = causa_morte or t("ui_geral", "causa_padrao")
            try:
                from PPlay.sound import Sound
                sfx = Sound(obter_caminho_asset("sfx_morte_jogador"))
                sfx.play()
            except Exception:
                pass
        else:
            invuln_base = float(JOGADOR_INVULNERABILIDADE_TEMPO)
            if getattr(self, "fps_stutter_dodge", False):
                self.stutter_freeze_timer = 0.15
                invuln_base += 0.08
            if getattr(self, "motion_blur_ghosting", False):
                invuln_base += 0.10
            self.invulnerabilidade_timer = max(self.invulnerabilidade_timer, invuln_base)
            try:
                from PPlay.sound import Sound
                sfx = Sound(obter_caminho_asset("sfx_dano_jogador"))
                sfx.play()
            except Exception:
                pass

    def curar(self, quantidade: int):
        """Restaura HP do jogador até o teto de hp_max."""
        if not self.vivo:
            return
        self.hp = min(self.hp_max, self.hp + int(quantidade))

    def obter_buffs_ativos(self) -> list[dict]:
        """Retorna lista de dicionários com informações de todos os buffs ativos para o HUD."""
        ativos = []
        if self.buff_dano_timer > 0.0:
            ativos.append({
                "id": "dano",
                "nome": t("combate_entidades", "buff_dano"),
                "timer": self.buff_dano_timer,
                "duracao": 15.0,
                "cor": (255, 90, 90),
                "cor_bg": (60, 20, 20)
            })
        if self.buff_cadencia_timer > 0.0:
            ativos.append({
                "id": "cadencia",
                "nome": t("combate_entidades", "buff_cadencia"),
                "timer": self.buff_cadencia_timer,
                "duracao": 15.0,
                "cor": (220, 110, 255),
                "cor_bg": (50, 15, 60)
            })
        if self.buff_vel_timer > 0.0:
            ativos.append({
                "id": "velocidade",
                "nome": t("combate_entidades", "buff_vel"),
                "timer": self.buff_vel_timer,
                "duracao": 15.0,
                "cor": (255, 220, 70),
                "cor_bg": (55, 45, 15)
            })
        if self.buff_resistencia_timer > 0.0:
            ativos.append({
                "id": "resistencia",
                "nome": t("combate_entidades", "buff_defesa"),
                "timer": self.buff_resistencia_timer,
                "duracao": 15.0,
                "cor": (80, 220, 120),
                "cor_bg": (15, 50, 25)
            })
        if getattr(self, "escudo_ativo", False):
            ativos.append({
                "id": "escudo",
                "nome": t("combate_entidades", "buff_escudo_ativo"),
                "timer": 999.0,
                "duracao": 999.0,
                "cor": (100, 220, 255),
                "cor_bg": (20, 45, 65)
            })
        if self.invulnerabilidade_timer > 0.0:
            ativos.append({
                "id": "invulnerabilidade",
                "nome": t("combate_entidades", "buff_invuln", segundos=self.invulnerabilidade_timer),
                "timer": self.invulnerabilidade_timer,
                "duracao": 4.0,
                "cor": (100, 220, 255),
                "cor_bg": (20, 45, 65)
            })
        if getattr(self, "protecao_surtos", False):
            if getattr(self, "escudo_fatal_pronto", False):
                ativos.append({
                    "id": "surto",
                    "nome": t("combate_entidades", "buff_disjuntor_pronto"),
                    "timer": 999.0,
                    "duracao": 999.0,
                    "cor": (140, 255, 160),
                    "cor_bg": (20, 60, 30)
                })
            elif getattr(self, "escudo_fatal_invuln_timer", 0.0) > 0.0:
                ativos.append({
                    "id": "surto",
                    "nome": t("combate_entidades", "buff_surto_invuln", segundos=self.escudo_fatal_invuln_timer),
                    "timer": self.escudo_fatal_invuln_timer,
                    "duracao": 4.0,
                    "cor": (255, 215, 0),
                    "cor_bg": (60, 50, 10)
                })
            else:
                ativos.append({
                    "id": "surto",
                    "nome": t("combate_entidades", "buff_surto_cd", segundos=int(round(self.escudo_fatal_cooldown))),
                    "timer": self.escudo_fatal_cooldown,
                    "duracao": 60.0,
                    "cor": (180, 180, 200),
                    "cor_bg": (40, 40, 50)
                })
        if getattr(self, "refrigeracao_nitrogenio", False):
            timer_frio = float(getattr(self, "timer_sem_atirar_refrig", 0.0))
            carga_pct = min(100, int(round((timer_frio / 1.5) * 100)))
            ativos.append({
                "id": "refrigeracao",
                "nome": t("combate_entidades", "buff_onda_fria", pct=carga_pct),
                "timer": timer_frio,
                "duracao": 1.5,
                "cor": (140, 220, 255),
                "cor_bg": (15, 35, 55)
            })
        return ativos

    def update(self, dt: float, drops: list = None, inimigos: list = None):
        """Atualiza timers de flash de dano, knockback suave, armas, buffs temporários e drone companheiro."""
        if abs(self.vx_knockback) > 1.0 or abs(self.vy_knockback) > 1.0:
            self.x += self.vx_knockback * dt
            self.y += self.vy_knockback * dt
            fator_decay = 0.85 ** (dt * 60.0)
            self.vx_knockback *= fator_decay
            self.vy_knockback *= fator_decay
        else:
            self.vx_knockback = 0.0
            self.vy_knockback = 0.0

        if self.flash_dano_timer > 0.0:
            self.flash_dano_timer = max(0.0, self.flash_dano_timer - dt)

        if self.invulnerabilidade_timer > 0.0:
            self.invulnerabilidade_timer = max(0.0, self.invulnerabilidade_timer - dt)

        if getattr(self, "stutter_freeze_timer", 0.0) > 0.0:
            self.stutter_freeze_timer = max(0.0, self.stutter_freeze_timer - dt)

        if getattr(self, "exposed_timer", 0.0) > 0.0:
            self.exposed_timer = max(0.0, self.exposed_timer - dt)

        if getattr(self, "overdrive_dash_cooldown", 0.0) > 0.0:
            self.overdrive_dash_cooldown = max(0.0, self.overdrive_dash_cooldown - dt)

        if getattr(self, "dash_ativo_timer", 0.0) > 0.0:
            self.dash_ativo_timer = max(0.0, self.dash_ativo_timer - dt)

        if getattr(self, "dash_iframes_timer", 0.0) > 0.0:
            self.dash_iframes_timer = max(0.0, self.dash_iframes_timer - dt)
            if self.dash_iframes_timer <= 0.0:
                self.dash_evasao_disponivel = False
        else:
            self.dash_evasao_disponivel = False

        if getattr(self, "enraizado_timer", 0.0) > 0.0:
            self.enraizado_timer = max(0.0, self.enraizado_timer - dt)

        if getattr(self, "riposte_invuln_timer", 0.0) > 0.0:
            self.riposte_invuln_timer = max(0.0, self.riposte_invuln_timer - dt)

        if getattr(self, "dash_cooldown_restante", 0.0) > 0.0:
            self.dash_cooldown_restante = max(0.0, self.dash_cooldown_restante - dt)
            if self.dash_cooldown_restante <= 0.0 and self.dash_cargas_atuais < self.dash_cargas_max:
                self.dash_cargas_atuais += 1
                if self.dash_cargas_atuais < self.dash_cargas_max:
                    self.dash_cooldown_restante = self._calcular_dash_cooldown_efetivo()
        elif getattr(self, "dash_cargas_atuais", 1) < getattr(self, "dash_cargas_max", 1):
            self.dash_cargas_atuais += 1
            if self.dash_cargas_atuais < self.dash_cargas_max:
                self.dash_cooldown_restante = self._calcular_dash_cooldown_efetivo()

        if getattr(self, "motion_blur_ghosting", False):
            self._rastro_timer = getattr(self, "_rastro_timer", 0.0) + dt
            if self._rastro_timer >= 0.03:
                self._rastro_timer = 0.0
                if not hasattr(self, "rastro_posicoes"):
                    self.rastro_posicoes = []
                self.rastro_posicoes.append((self.x, self.y, self.facing_right))
                if len(self.rastro_posicoes) > 5:
                    self.rastro_posicoes.pop(0)
        else:
            if getattr(self, "rastro_posicoes", None):
                self.rastro_posicoes.clear()
            self._rastro_timer = 0.0

        if self.buff_dano_timer > 0.0:
            self.buff_dano_timer = max(0.0, self.buff_dano_timer - dt)

        if self.buff_vel_timer > 0.0:
            self.buff_vel_timer = max(0.0, self.buff_vel_timer - dt)

        if self.buff_cadencia_timer > 0.0:
            self.buff_cadencia_timer = max(0.0, self.buff_cadencia_timer - dt)

        if self.buff_resistencia_timer > 0.0:
            self.buff_resistencia_timer = max(0.0, self.buff_resistencia_timer - dt)

        # Atualiza timer do escudo fatal de Proteção contra Surtos
        if getattr(self, "escudo_fatal_invuln_timer", 0.0) > 0.0:
            self.escudo_fatal_invuln_timer = max(0.0, self.escudo_fatal_invuln_timer - dt)
            if self.escudo_fatal_invuln_timer == 0.0:
                self.escudo_fatal_cooldown = 60.0
        elif getattr(self, "escudo_fatal_cooldown", 0.0) > 0.0:
            self.escudo_fatal_cooldown = max(0.0, self.escudo_fatal_cooldown - dt)
            if self.escudo_fatal_cooldown == 0.0:
                self.escudo_fatal_pronto = True

        # Multithreading: atualiza ângulos de rotação dos 2 coprocessadores e recarga do escudo orbital (4s)
        if getattr(self, "coprocessador_escudo_timer", 0.0) > 0.0:
            self.coprocessador_escudo_timer = max(0.0, self.coprocessador_escudo_timer - dt)
        if getattr(self, "multithreading", False):
            if not hasattr(self, "coprocessadores_angulos"):
                self.coprocessadores_angulos = [0.0, 3.14159]
            self.coprocessadores_angulos[0] = (self.coprocessadores_angulos[0] + 2.5 * dt) % (2.0 * 3.14159265)
            self.coprocessadores_angulos[1] = (self.coprocessadores_angulos[1] + 2.5 * dt) % (2.0 * 3.14159265)

        # Refrigeração a Nitrogênio: +20% cadência base e onda de frio após 1.5s sem atirar
        mult_refrigeracao = 1.0
        if getattr(self, "refrigeracao_nitrogenio", False):
            mult_refrigeracao = 1.20
            self.timer_sem_atirar_refrig = getattr(self, "timer_sem_atirar_refrig", 0.0) + dt
            if self.timer_sem_atirar_refrig >= 1.5:
                self.timer_sem_atirar_refrig = 0.0
                self.pulso_frio_pronto = True

        mult_mov_cont = (
            float(getattr(self, "cadencia_movimento_continuo_mult", 1.0))
            if getattr(self, "em_movimento_real", False)
            else 1.0
        )
        mult_cadencia = (
            mult_refrigeracao
            * (1.08 if self.buff_cadencia_timer > 0.0 else 1.0)
            * float(getattr(self, "mult_cadencia_efeitos", 1.0))
            * float(getattr(self, "mult_cadencia_vsync", 1.0))
            * mult_mov_cont
        )
        dt_armas = dt * mult_cadencia

        for arma in self.armas:
            arma.update(dt_armas)

        # Fallback de Munição no Slot 2 para arma configurada no Slot 2
        if len(self.armas) > 1:
            arma_slot_2 = self.armas[1]
            if not getattr(arma_slot_2, "municao_infinita", False) and getattr(arma_slot_2, "municao_atual", 1) <= 0:
                self.armas[1] = self._criar_arma_slot2()
                self.arma_especial_secundaria = None

        if self.arma_especial is not None:
            self.arma_especial.update(dt_armas)
            # Regra de Esgotamento de Munição (Slot 3 Lifecycle)
            if self.arma_especial.municao_atual <= 0:
                if (
                    getattr(self, "bios_modding", False)
                    and getattr(self, "arma_especial_secundaria", None) is not None
                    and self.arma_especial_secundaria != self.arma_especial
                ):
                    self.arma_especial = self.arma_especial_secundaria
                    self.arma_especial.slot = 3
                    if len(self.armas) > 1 and not getattr(self.armas[1], "municao_infinita", False):
                        self.armas[1] = self._criar_arma_slot2()
                    self.arma_especial_secundaria = None
                    self.slot_especial_secundario_ativo = False
                else:
                    self.arma_especial = None
                    self.slot_especial_secundario_ativo = False
                    if self.slot_ativo == 3:
                        self.slot_ativo = 2

        if getattr(self, "arma_especial_secundaria", None) is not None:
            if self.arma_especial_secundaria != self.arma_especial and self.arma_especial_secundaria != (self.armas[1] if len(self.armas) > 1 else None):
                self.arma_especial_secundaria.update(dt_armas)
            if self.arma_especial_secundaria.municao_atual <= 0:
                self.arma_especial_secundaria = None

        # Atualização dos Drones Companheiros (Slot 4 - Múltiplos Drones Simultâneos)
        novos_projeteis_drone = []
        drones_vivos = []
        mult_vel_suporte = 1.0

        for d in self.drones:
            if not getattr(d, "ativo", False) or getattr(d, "tempo_restante", 0.0) <= 0.0 or getattr(d, "hp", 0) <= 0:
                continue
            drones_vivos.append(d)

            # Aplica bônus cumulativo de velocidade de drones de suporte
            if isinstance(d, DroneSuporte):
                mult_vel_suporte *= (1.0 + getattr(d, "bonus_velocidade", 0.15))

            res = d.update(dt, jogador=self, drops=drops, inimigos=inimigos)
            if isinstance(res, list):
                novos_projeteis_drone.extend(res)

        self.drones = drones_vivos
        self.recalcular_velocidade()

        return novos_projeteis_drone

    def recalcular_velocidade(self, mult_vel_config: float = None):
        """
        Recalcula a velocidade atual do jogador considerando modificadores de config,
        buffs temporários (1.08), upgrade de barramento (1.40) e drones de suporte (teto de 2.0x).
        """
        if mult_vel_config is not None:
            self.mult_vel_config = float(mult_vel_config)

        mult_vel_suporte = 1.0
        for d in self.drones:
            if getattr(d, "ativo", False) and getattr(d, "tempo_restante", 0.0) > 0.0 and getattr(d, "hp", 0) > 0:
                if isinstance(d, DroneSuporte):
                    mult_vel_suporte *= (1.0 + getattr(d, "bonus_velocidade", 0.15))

        # Teto seguro para multiplicador de suporte (máx 2.0x)
        mult_vel_suporte = min(2.0, mult_vel_suporte)

        mult_buff_vel = 1.08 if getattr(self, "buff_vel_timer", 0.0) > 0.0 else 1.0
        mult_barramento = 1.15 if getattr(self, "upgrade_barramento", False) else 1.0
        mult_config = getattr(self, "mult_vel_config", 1.0)
        mult_efeitos = float(getattr(self, "mult_vel_efeitos", 1.0))

        self.velocidade_atual = self.velocidade_base * mult_vel_suporte * mult_config * mult_buff_vel * mult_barramento * mult_efeitos

    def get_rect(self) -> tuple[float, float, int, int]:
        """Retorna caixa delimitadora (x, y, w, h)."""
        return (self.x, self.y, self.largura, self.altura)

    @classmethod
    def _obter_sprite_arma(cls, arma) -> pygame.Surface | None:
        if arma is None:
            return None
        chave = getattr(arma, "sprite_key", None) or getattr(arma, "icone_asset", None)
        if not chave:
            nome_cls = type(arma).__name__.lower()
            mapa_cls = {
                "melee": "arma_melee",
                "bastaochoque": "arma_bastao_choque",
                "pistola": "arma_pistola",
                "smgcompacta": "arma_smg_compacta",
                "minigun": "arma_minigun",
                "shotgun": "arma_shotgun",
                "rifleassalto": "arma_rifle",
                "lancafoguetes": "arma_foguetes",
                "lancagranadas": "arma_granadas",
                "railgun": "arma_railgun",
                "riflearco": "arma_rifle_arco",
                "lancachamas": "arma_lanca_chamas",
            }
            chave = mapa_cls.get(nome_cls)
        if not chave:
            return None
        if chave not in cls._arma_sprite_cache:
            surf = None
            try:
                caminho = obter_caminho_asset(chave)
                if os.path.isfile(caminho):
                    surf = pygame.image.load(caminho).convert_alpha()
            except Exception:
                surf = None
            if surf is None:
                try:
                    from src.utils import pixel_art_sprites
                    fn = getattr(pixel_art_sprites, "obter_sprite_arma", None)
                    if callable(fn):
                        surf = fn(chave)
                except Exception:
                    surf = None
            if surf is not None:
                cls._arma_sprite_cache[chave] = surf
            return surf
        return cls._arma_sprite_cache[chave]

    _rot_sprite_cache: OrderedDict = OrderedDict()

    @classmethod
    def _obter_sprite_transformado(
        cls,
        surf: pygame.Surface,
        flip_x: bool = False,
        flip_y: bool = False,
        ang_graus: float = 0.0,
        flash_dano: bool = False,
    ) -> pygame.Surface:
        ang_q = int(round(float(ang_graus))) % 360
        chave = (id(surf), bool(flip_x), bool(flip_y), ang_q, bool(flash_dano))
        cached = cls._rot_sprite_cache.get(chave)
        if cached is not None:
            cls._rot_sprite_cache.move_to_end(chave)
            return cached
        s_out = pygame.transform.flip(surf, flip_x, flip_y) if (flip_x or flip_y) else surf
        if flash_dano:
            s_out = s_out.copy()
            s_out.fill((255, 90, 90, 0), special_flags=pygame.BLEND_RGBA_ADD)
        if ang_q != 0:
            s_out = pygame.transform.rotate(s_out, float(ang_q))
        cls._rot_sprite_cache[chave] = s_out
        if len(cls._rot_sprite_cache) > 1024:
            cls._rot_sprite_cache.popitem(last=False)
        return s_out

    def desenhar(self, janela, camera=None):
        """Renderiza o avatar da batata e seus drones ativos com suporte a câmera, efeito de dano e modo low_graphics."""
        draw_x = camera.transform_x(self.x) if camera else self.x
        draw_y = camera.transform_y(self.y) if camera else self.y
        screen = getattr(janela, "screen", janela)
        is_low_graphics = getattr(janela, "low_graphics", False)

        if not is_low_graphics:
            self._carregar_sprites()
            sprite_base = self._sprite_dano if (self.flash_dano_timer > 0.0 and self._sprite_dano) else self._sprite_idle
        else:
            sprite_base = None

        # Bobbing vertical senoidal contínuo dirigido por dt
        draw_y_bob = draw_y - abs(float(getattr(self, "bob_offset_y", 0.0)))

        display_inited = pygame.display.get_init()

        # Efeito de Afterimage / Ghosting para Motion Blur (Config 6)
        if getattr(self, "motion_blur_ghosting", False) and getattr(self, "rastro_posicoes", None):
            for i, (rx, ry, r_facing) in enumerate(self.rastro_posicoes):
                rdx = camera.transform_x(rx) if camera else rx
                rdy = camera.transform_y(ry) if camera else ry
                alpha = int(40 + (i + 1) * (90 / max(1, len(self.rastro_posicoes))))
                if sprite_base is not None and not is_low_graphics:
                    sw, sh = sprite_base.get_width(), sprite_base.get_height()
                    blit_rx = int(rdx + (self.largura - sw) // 2)
                    blit_ry = int(rdy + (self.altura - sh) // 2)
                    if display_inited:
                        tipo_sprite = "dano" if (self.flash_dano_timer > 0.0 and self._sprite_dano) else "idle"
                        cache_key = (tipo_sprite, bool(r_facing), alpha)
                        if cache_key not in self._ghost_surf_cache:
                            base_flip = sprite_base if r_facing else pygame.transform.flip(sprite_base, True, False)
                            ghost_surf = base_flip.copy()
                            ghost_surf.set_alpha(alpha)
                            self._ghost_surf_cache[cache_key] = ghost_surf
                        else:
                            ghost_surf = self._ghost_surf_cache[cache_key]
                        screen.blit(ghost_surf, (blit_rx, blit_ry))
                    else:
                        ghost_surf = pygame.transform.flip(sprite_base, True, False) if not r_facing else sprite_base.copy()
                        ghost_surf.set_alpha(alpha)
                        screen.blit(ghost_surf, (blit_rx, blit_ry))
                else:
                    if display_inited:
                        cache_key = ("fallback_ghost", self.largura, self.altura, alpha)
                        if cache_key not in self._ghost_surf_cache:
                            ghost_surf = pygame.Surface((self.largura, self.altura), pygame.SRCALPHA)
                            ghost_surf.fill((190, 150, 90, alpha))
                            self._ghost_surf_cache[cache_key] = ghost_surf
                        else:
                            ghost_surf = self._ghost_surf_cache[cache_key]
                        screen.blit(ghost_surf, (int(rdx), int(rdy)))
                    else:
                        ghost_surf = pygame.Surface((self.largura, self.altura), pygame.SRCALPHA)
                        ghost_surf.fill((190, 150, 90, alpha))
                        screen.blit(ghost_surf, (int(rdx), int(rdy)))

        if is_low_graphics:
            cor = (255, 80, 80) if self.flash_dano_timer > 0.0 else (210, 165, 85)
            ix, iy = int(draw_x), int(draw_y)
            pygame.draw.rect(screen, cor, (ix, iy, self.largura, self.altura), border_radius=6)
            pygame.draw.rect(screen, (80, 50, 20), (ix, iy, self.largura, self.altura), width=2, border_radius=6)
            olho_x = ix + self.largura - 8 if self.facing_right else ix + 6
            olho_y = iy + 8
            pygame.draw.circle(screen, (30, 30, 30), (olho_x, olho_y), 3)
        elif sprite_base is not None:
            # Sombra pixelada sob os pés da Batata
            pygame.draw.ellipse(
                screen,
                (10, 12, 18),
                (int(draw_x + 4), int(draw_y + self.altura - 5), max(8, self.largura - 8), 6)
            )
            sw, sh = sprite_base.get_width(), sprite_base.get_height()
            blit_x = int(draw_x + (self.largura - sw) // 2)
            blit_y = int(draw_y_bob + (self.altura - sh) // 2)

            tilt = float(getattr(self, "tilt_graus", 0.0))
            flash_ativo = self.flash_dano_timer > 0.0
            surface_to_draw = self._obter_sprite_transformado(
                sprite_base,
                flip_x=(not self.facing_right),
                ang_graus=(tilt if abs(tilt) > 0.15 else 0.0),
                flash_dano=flash_ativo,
            )
            if abs(tilt) > 0.15:
                rot_rect = surface_to_draw.get_rect(
                    center=(int(round(draw_x + self.largura / 2.0)), int(round(draw_y_bob + self.altura / 2.0)))
                )
                screen.blit(surface_to_draw, rot_rect.topleft)
            else:
                screen.blit(surface_to_draw, (blit_x, blit_y))

            # Arma equipada com rotação contínua suave em direção ao cursor
            arma_ativa = self.obter_arma_ativa()
            arma_surf = self._obter_sprite_arma(arma_ativa)
            if arma_surf is not None:
                ang = float(getattr(self, "aim_angle", 0.0))
                cos_a = math.cos(ang)
                sin_a = math.sin(ang)
                arma_rot = self._obter_sprite_transformado(
                    arma_surf,
                    flip_y=(cos_a < 0.0),
                    ang_graus=-math.degrees(ang),
                )
                ancora_x = draw_x + self.largura / 2.0 + cos_a * 14.0
                ancora_y = draw_y_bob + self.altura / 2.0 + sin_a * 14.0
                arma_rect = arma_rot.get_rect(center=(int(round(ancora_x)), int(round(ancora_y))))
                screen.blit(arma_rot, arma_rect.topleft)

            # Anel hexagonal de Casco Eletrostático (buff_resistencia_timer > 0)
            if getattr(self, "buff_resistencia_timer", 0.0) > 0.0:
                cx_e = draw_x + self.largura / 2.0
                cy_e = draw_y_bob + self.altura / 2.0
                pts_hex = [
                    (int(cx_e + math.cos(i * math.pi / 3.0) * 22), int(cy_e + math.sin(i * math.pi / 3.0) * 22))
                    for i in range(6)
                ]
                pygame.draw.polygon(screen, (80, 220, 120), pts_hex, width=1)
        else:
            # Fallback visual
            cor = (255, 80, 80) if self.flash_dano_timer > 0.0 else (190, 150, 90)
            pygame.draw.rect(
                screen,
                cor,
                (int(draw_x), int(draw_y), self.largura, self.altura),
                border_radius=8
            )

        # Anel vermelho pulsante quando Exposto (punição de whiff / duelo)
        if getattr(self, "exposed_timer", 0.0) > 0.0:
            cx_exp = draw_x + self.largura / 2.0
            cy_exp = draw_y + self.altura / 2.0
            pygame.draw.circle(screen, (239, 68, 68), (int(cx_exp), int(cy_exp)), 24, 2)

        # Seta direcional rotativa dos Controles de Tanque
        if getattr(self, "controles_tanque", False):
            cx_t = draw_x + self.largura / 2.0
            cy_t = draw_y + self.altura / 2.0
            ang_t = float(getattr(self, "angulo_tanque", -math.pi / 2.0))
            ponta_x = cx_t + math.cos(ang_t) * 32.0
            ponta_y = cy_t + math.sin(ang_t) * 32.0
            base_x = cx_t + math.cos(ang_t) * 18.0
            base_y = cy_t + math.sin(ang_t) * 18.0
            perp_x = -math.sin(ang_t) * 6.0
            perp_y = math.cos(ang_t) * 6.0
            pygame.draw.line(screen, (250, 204, 21), (int(cx_t), int(cy_t)), (int(ponta_x), int(ponta_y)), 2)
            pygame.draw.polygon(
                screen,
                (250, 204, 21),
                [
                    (int(ponta_x), int(ponta_y)),
                    (int(base_x + perp_x), int(base_y + perp_y)),
                    (int(base_x - perp_x), int(base_y - perp_y)),
                ],
            )

        # Multithreading: renderiza 2 mini-coprocessadores orbitais
        if getattr(self, "multithreading", False):
            cx = draw_x + self.largura / 2.0
            cy = draw_y + self.altura / 2.0
            raio_orbita = 34.0
            for ang in getattr(self, "coprocessadores_angulos", [0.0, 3.14159]):
                px = cx + math.cos(ang) * raio_orbita
                py = cy + math.sin(ang) * raio_orbita
                pygame.draw.circle(screen, (0, 240, 255), (int(px), int(py)), 5)
                pygame.draw.circle(screen, (255, 255, 255), (int(px), int(py)), 2)

        # Renderiza todos os drones ativos no enxame
        for d in self.drones:
            if getattr(d, "ativo", False):
                d.desenhar(janela, camera)
