"""Logística: entregas (f_entregas), rotas (d_rotas), veículos (d_veiculos) e motoristas
(d_motorista), para o painel Logística (LOG-01).

Cada pedido de venda vira uma entrega. A rota sai da cidade do cliente (na capital, do
bairro). As rotas da capital e da região metropolitana saem todo dia útil, as do interior em
dias fixos da semana. O pedido sai no dia útil seguinte (D+1) quase sempre; uns poucos ficam
para depois (falta de caminhão, pedido grande), e os do interior esperam o próximo dia de
saída da rota. Os pedidos de uma rota que saem no mesmo dia formam uma carga (uma viagem),
dividida em mais de uma se passa da capacidade do maior caminhão. O caminhão da carga é o
menor livre que comporta o peso (a ocupação fica quase sempre entre 60 e 100%); sem caminhão
livre do tamanho, um que leve até 15% acima da capacidade (a sobrecarga) ou, sem ele, o
maior da filial numa viagem a mais. O motorista é
o do caminhão no mês, entre os motoristas da folha da filial.

Entram só as entregas já feitas: a chegada antes de `hoje`. Sorteio por pedido, rota e dia
(sorteio.py): o passado não muda de uma carga para a outra.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from demo.cadastros import Cadastro, Ocupante, Posto
from demo.calendario import inicio_mes, proximo_util, util
from demo.modelo import FORTALEZA, INICIO, RECIFE, Empresa, inflacao
from demo.sorteio import lognormal, rng
from demo.vendas import Pedido

# R$ por kg de mercadoria no MES_BASE (corrigido pela inflação do mês)
REAIS_POR_KG = 11.0
# chance de o pedido da capital sair depois de D+1 (um ou dois dias úteis a mais)
ATRASO = 0.12
ATRASO_LONGO = 0.03
# sem caminhão livre do tamanho, vai um que leve até 15% acima da capacidade
SOBRECARGA_MAX = 1.15


@dataclass(frozen=True)
class Rota:
    nome: str
    empresa: Empresa
    cidades: tuple[str, ...]
    # bairros da capital (vazio: a cidade inteira)
    bairros: tuple[str, ...] = ()
    # dias da semana de saída (0 = segunda); vazio: todo dia útil
    dias: tuple[int, ...] = ()
    # dias de estrada até o cliente (0: chega no dia da saída)
    viagem: int = 0


ROTAS = (
    Rota(
        "Fortaleza Centro",
        FORTALEZA,
        ("Fortaleza",),
        ("Benfica", "Montese", "Parangaba", "Maraponga"),
    ),
    Rota(
        "Fortaleza Leste",
        FORTALEZA,
        ("Fortaleza",),
        ("Aldeota", "Papicu", "Messejana", "Jangurussu"),
    ),
    Rota(
        "Fortaleza Oeste",
        FORTALEZA,
        ("Fortaleza",),
        ("Barra do Ceará", "Antônio Bezerra", "Conjunto Ceará", "Bom Jardim"),
    ),
    Rota("Região Metropolitana", FORTALEZA, ("Caucaia", "Maracanaú")),
    Rota("Sobral", FORTALEZA, ("Sobral",), dias=(1, 3)),
    Rota("Cariri", FORTALEZA, ("Juazeiro do Norte",), dias=(0, 2, 4), viagem=1),
    Rota(
        "Recife Sul",
        RECIFE,
        ("Recife",),
        ("Boa Viagem", "Imbiribeira", "Ibura", "Afogados"),
    ),
    Rota(
        "Recife Norte",
        RECIFE,
        ("Recife",),
        ("Casa Amarela", "Várzea", "Encruzilhada", "Torre", "Cordeiro"),
    ),
    Rota("Jaboatão", RECIFE, ("Jaboatão dos Guararapes",)),
    Rota("Litoral Norte", RECIFE, ("Olinda", "Paulista")),
    Rota("Agreste", RECIFE, ("Caruaru",), dias=(1, 3)),
)


@dataclass(frozen=True)
class Veiculo:
    codigo: str
    tipo: str
    placa: str
    empresa: Empresa
    capacidade: float  # kg
    desde: date = date(2000, 1, 1)


# placas fictícias (OVX: Overnex), sem relação com veículos reais
VEICULOS = (
    Veiculo("101", "Truck", "OVX1A01", FORTALEZA, 12_000.0),
    Veiculo("102", "Toco", "OVX1A02", FORTALEZA, 7_000.0),
    Veiculo("103", "Toco", "OVX1A03", FORTALEZA, 7_000.0),
    Veiculo("104", "Toco", "OVX1A04", FORTALEZA, 7_000.0),
    Veiculo("105", "VUC", "OVX1A05", FORTALEZA, 3_500.0),
    Veiculo("106", "VUC", "OVX1A06", FORTALEZA, 3_500.0),
    Veiculo("201", "Truck", "OVX2B01", RECIFE, 12_000.0),
    Veiculo("202", "Toco", "OVX2B02", RECIFE, 7_000.0),
    Veiculo("203", "Toco", "OVX2B03", RECIFE, 7_000.0),
    Veiculo("204", "VUC", "OVX2B04", RECIFE, 3_500.0),
    Veiculo("205", "VUC", "OVX2B05", RECIFE, 3_500.0, date(2026, 3, 1)),
)


@dataclass(frozen=True)
class Entrega:
    carga: str
    pedido: Pedido
    saida: date
    chegada: date
    veiculo: Veiculo
    motorista: str
    rota: Rota
    peso_pedido: float
    valor_carga: float
    peso_carga: float


def rota_do_cliente(empresa: Empresa, cidade: str, bairro: str) -> Rota:
    for r in ROTAS:
        if r.empresa is empresa and cidade in r.cidades and (not r.bairros or bairro in r.bairros):
            return r
    # bairro da capital fora das listas: a rota central da filial
    return next(r for r in ROTAS if r.empresa is empresa)


def _saida(pedido: Pedido, rota: Rota) -> date:
    """O dia em que o pedido sai do depósito."""
    d = seguinte_util(pedido.data)
    if rota.dias:
        while d.weekday() not in rota.dias or not util(d):
            d += timedelta(days=1)
        return d
    r = rng("saida", pedido.numero)
    sorteio = r.random()
    if sorteio < ATRASO_LONGO:
        d = seguinte_util(seguinte_util(d))
    elif sorteio < ATRASO:
        d = seguinte_util(d)
    return d


def seguinte_util(d: date) -> date:
    """O dia útil depois de `d` (D+1)."""
    return proximo_util(d + timedelta(days=1))


def _peso(pedido: Pedido) -> float:
    r = rng("peso", pedido.numero)
    reais_por_kg = REAIS_POR_KG * inflacao(inicio_mes(pedido.data)) * lognormal(r, 0.25)
    return round(pedido.valor / reais_por_kg, 3)


def _motoristas(cad: Cadastro, empresa: Empresa) -> list[Posto]:
    return [p for p in cad.postos if p.empresa is empresa and p.cargo.nome == "Motorista"]


def _motorista(postos: list[Posto], indice: int, m: date, usados: set[str]) -> str:
    """O motorista do caminhão `indice` no mês: o do posto dele; vago ou já em outra viagem
    no dia, o primeiro livre da filial."""
    ordem = [*postos[indice % len(postos) :], *postos[: indice % len(postos)]]
    for posto in ordem:
        o: Ocupante | None = posto.ocupante(m)
        if o is not None and o.codigo not in usados:
            return o.codigo
    for posto in ordem:  # todos em viagem: o do posto faz a segunda no dia
        o = posto.ocupante(m)
        if o is not None:
            return o.codigo
    return ""


def _empacotar(
    pedidos: list[tuple[Pedido, float]], limite: float
) -> list[list[tuple[Pedido, float]]]:
    """Divide os pedidos de uma rota no dia em cargas de até `limite` kg (na ordem)."""
    cargas: list[list[tuple[Pedido, float]]] = [[]]
    peso = 0.0
    for item in pedidos:
        if cargas[-1] and peso + item[1] > limite:
            cargas.append([])
            peso = 0.0
        cargas[-1].append(item)
        peso += item[1]
    return cargas


def gerar_entregas(cad: Cadastro, pedidos: list[Pedido], hoje: date) -> list[Entrega]:
    """As entregas que chegaram antes de `hoje`, uma por pedido."""
    # dia de saída → rota → pedidos (com o peso), na ordem dos pedidos
    por_dia: dict[date, dict[str, list[tuple[Pedido, float]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    rotas = {r.nome: r for r in ROTAS}
    for p in pedidos:
        rota = rota_do_cliente(p.empresa, p.cliente.cidade, p.cliente.bairro)
        saida = _saida(p, rota)
        if saida + timedelta(days=rota.viagem) >= hoje:
            continue
        por_dia[saida][rota.nome].append((p, _peso(p)))

    entregas: list[Entrega] = []
    for dia in sorted(por_dia):
        m = inicio_mes(dia)
        livres = {e: _frota(e, dia) for e in (FORTALEZA, RECIFE)}
        motoristas_usados: set[str] = set()
        # as rotas de mais peso escolhem o caminhão primeiro
        do_dia = sorted(por_dia[dia].items(), key=lambda kv: -sum(peso for _, peso in kv[1]))
        for nome_rota, da_rota in do_dia:
            rota = rotas[nome_rota]
            frota = livres[rota.empresa]
            maior = max(v.capacidade for v in _frota(rota.empresa, dia))
            for n, carga in enumerate(_empacotar(da_rota, maior * 0.97)):
                peso_carga = round(sum(peso for _, peso in carga), 3)
                veiculo = _escolher(frota, peso_carga, rota.empresa, dia)
                if veiculo in frota:
                    frota.remove(veiculo)
                todos = _frota(rota.empresa, date.max)
                motorista = _motorista(
                    _motoristas(cad, rota.empresa), todos.index(veiculo), m, motoristas_usados
                )
                motoristas_usados.add(motorista)
                numero = f"{rota.empresa.numero}{dia:%y%m%d}{ROTAS.index(rota):02d}{n + 1}"
                valor_carga = round(sum(p.valor for p, _ in carga), 2)
                for p, peso in carga:
                    entregas.append(
                        Entrega(
                            numero,
                            p,
                            dia,
                            dia + timedelta(days=rota.viagem),
                            veiculo,
                            motorista,
                            rota,
                            peso,
                            valor_carga,
                            peso_carga,
                        )
                    )
    return entregas


def _escolher(frota: list[Veiculo], peso: float, empresa: Empresa, dia: date) -> Veiculo:
    """O menor caminhão livre que comporta o peso; sem ele, o livre que leva até
    SOBRECARGA_MAX além da capacidade (a sobrecarga); senão, o maior da filial faz uma
    viagem a mais no dia."""
    cabem = sorted((v for v in frota if v.capacidade >= peso), key=lambda v: v.capacidade)
    if cabem:
        return cabem[0]
    quase = [v for v in frota if v.capacidade * SOBRECARGA_MAX >= peso]
    if quase:
        return max(quase, key=lambda v: v.capacidade)
    return max(_frota(empresa, dia), key=lambda v: v.capacidade)


def _frota(empresa: Empresa, dia: date) -> list[Veiculo]:
    """Os caminhões da filial que já existiam no dia."""
    return [v for v in VEICULOS if v.empresa is empresa and v.desde <= dia]


def motoristas(cad: Cadastro, ate: date) -> list[tuple[Ocupante, Empresa]]:
    """Os motoristas da folha que já trabalharam até o mês de `ate`."""
    m = inicio_mes(ate)
    return [
        (o, p.empresa)
        for e in (FORTALEZA, RECIFE)
        for p in _motoristas(cad, e)
        for o in p.ocupantes
        if o.admissao <= m and o.saida > INICIO
    ]
