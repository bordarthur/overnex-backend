"""Textos do botão "i" dos cartões: o que o gráfico mostra e como ler.

Fixos por cartão (não dependem do cliente nem do mês), em texto puro. Vêm das fixtures do
front (campo `explicacao`) e precisam bater com a regra de verdade do cartão: texto que
descreve outra conta fica de fora até ser corrigido (o cartão sai sem o botão).

Os textos que dependem do mês, do período ou da comparação vêm do próprio cartão (ex.: a
rampa, o mapa e os indicadores da Equipe comercial, que descrevem a regra de verdade, e o
mês a mês e os maiores desvios do Resultado).

Os painéis no padrão M3.8 (Vendas, Clientes, Receber e pagar, Carteira, Estoque, Compras,
Compra × preço e Logística) trazem as explicações deles e ficam vazios aqui.
"""

from collections.abc import Mapping

from app.telas.paineis.contrato import Cartao, TelaPainel

EXPLICACOES: Mapping[TelaPainel, Mapping[str, str]] = {
    # padrão M3.8: os cartões vd- trazem os textos deles (app/telas/paineis/vendas.py)
    "vendas": {},
    "equipe-comercial": {
        "ranking": (
            "Do maior para o menor atingimento. A barra é a projeção do mês e o traço é a meta "
            "de cada vendedor; por isso as metas aparecem em lugares diferentes."
        ),
        "atingimento-6-meses": (
            "Percentual da meta em cada mês. Azul, amarelo e vermelho seguem o farol. "
            "Vendedores novos são comparados com a curva de rampa, não com a meta cheia."
        ),
    },
    # padrão M3.8: os cartões cl- trazem os textos deles (app/telas/paineis/clientes.py)
    "clientes": {},
    # padrão M3.8: os cartões trazem os textos deles (app/telas/paineis/carteira.py)
    "carteira": {},
    # padrão M3.8: os cartões trazem os textos deles (app/telas/paineis/compras.py)
    "compras": {},
    # padrão M3.8: os cartões trazem os textos deles (app/telas/paineis/compra_preco.py)
    "compra-preco": {},
    "resultado": {
        "ponto-equilibrio": (
            "É quanto a empresa precisa vender para pagar todos os custos. Sai da conta despesas "
            "fixas ÷ margem de contribuição. A folga mostra quanto as vendas podem cair antes de "
            "dar prejuízo."
        ),
        # o cartão só sai contra o orçado (ver resultado.py)
        "ponte-ebitda": (
            "Começa no EBITDA orçado e soma ou subtrai o efeito de cada grupo de contas até "
            "chegar no realizado. Barra azul ajudou; vermelha atrapalhou."
        ),
        "dre-cascata": (
            "Mostra o caminho de cada real vendido: da receita bruta, tira deduções, custos e "
            "despesas até sobrar o lucro."
        ),
        "dre-gerencial": (
            "A DRE pelo plano de contas, com orçado e diferença. Clique numa linha para abrir o "
            "nível seguinte. A chave “Só desvios” esconde o que está dentro do orçado e deixa só "
            "as linhas em atenção ou críticas. Análise vertical sobre a receita bruta."
        ),
        "tabela-financeira": (
            "Os principais indicadores dos últimos 12 meses lado a lado. Cada célula é comparada "
            "com a média do próprio indicador: azul está melhor que a média, vermelho está pior. "
            "Serve para ver tendência, não para ler número a número."
        ),
    },
    "fluxo-caixa": {
        "saldo-projetado": (
            "Quanto vai ter no caixa no fim de cada dia dos próximos 60 dias. Parte do saldo da "
            "DFC no último dia com caixa e soma o que vence a receber e a pagar. Em “Lançados + "
            "provisões”, entra também a média do que ainda não foi lançado."
        ),
        "origem-projecao": (
            "De onde vem cada real da projeção: o que já está lançado no sistema e o que é "
            "estimado pela média. Riscado é o que não entra no saldo da visão escolhida."
        ),
        "semana-a-semana": (
            "Entradas e saídas previstas em cada semana, o saldo no último dia e o menor saldo "
            "dentro da semana, que mostra o aperto antes de o dinheiro entrar."
        ),
        "provisoes": (
            "O que a empresa costuma receber e pagar por mês, menos o que já está lançado. É o "
            "que completa a visão “Lançados + provisões”. Quem vê este painel pode mudar, e a "
            "mudança vale para todos."
        ),
        "pago-lancado": (
            "Compara o que a empresa pagou em cada mês com o que já está lançado para os "
            "próximos. Pouco lançado nos próximos 30 dias quer dizer que faltam contas no "
            "sistema, e o caixa “só lançados” parece melhor do que vai ser."
        ),
        "para-onde-vai": (
            "As saídas previstas para os próximos 30 dias, por grupo: o que já está lançado no "
            "sistema mais as provisões pela média. A barra mostra quanto cada grupo pesa no total "
            "previsto."
        ),
        "geracao-caixa": (
            "Quanto a operação, os investimentos e os financiamentos geraram ou consumiram de "
            "caixa em cada mês que já passou."
        ),
        "fluxo-realizado": (
            "O que entrou e saiu de fato, mês a mês, do saldo inicial ao saldo final."
        ),
    },
    # padrão M3.8: os cartões rp- trazem os textos deles (app/telas/paineis/receber_pagar.py)
    "receber-pagar": {},
    # os textos que citam o mês ou o período (folha-por-setor, turnover-por-setor e
    # produtividade-por-setor) vêm do cartão (app/telas/paineis/pessoas.py)
    "pessoas": {
        "faturamento-por-colaborador": (
            "O faturamento do mês é dividido pelo número de colaboradores. O tracejado indica a "
            "média do período."
        ),
        "setor-mes-a-mes": (
            "Os valores são pessoas na folha de cada mês. Compare meses dentro do mesmo setor. "
            "Cada gráfico tem sua própria escala."
        ),
        "cargos-salarios": (
            "O salário médio resume a remuneração por cargo. O custo mensal inclui encargos. A "
            "identificação individual depende da permissão do perfil."
        ),
        "admissoes-turnover": (
            "Escolha o setor para atualizar os dois gráficos. As colunas mostram entradas e "
            "saídas. A linha mostra a rotatividade mensal em percentual."
        ),
        "tempo-de-casa": (
            "Cada percentual representa a parcela da equipe naquela faixa de permanência, "
            "contada desde o primeiro mês na folha."
        ),
    },
    # padrão M3.8: os cartões trazem os textos deles (app/telas/paineis/estoque.py)
    "estoque": {},
    # a tela ainda não tem regra (o DW não tem as entregas): os textos da fixture do front
    # entram com ela, conferidos contra a conta de verdade
    # padrão M3.8: os cartões trazem os textos deles (app/telas/paineis/logistica.py)
    "logistica": {},
}


def com_explicacao(tela: TelaPainel, cartoes: list[Cartao]) -> list[Cartao]:
    """Os cartões com o texto do "i" de cada um, quando há texto para o id."""
    textos = EXPLICACOES[tela]
    return [
        c.model_copy(update={"explicacao": textos[c.id]}) if c.id in textos else c for c in cartoes
    ]
