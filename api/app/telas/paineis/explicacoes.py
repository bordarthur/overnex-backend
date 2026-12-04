"""Textos do botão "i" dos cartões: o que o gráfico mostra e como ler.

Fixos por cartão (não dependem do cliente nem do mês), em texto puro. Vêm das fixtures do
front (campo `explicacao`) e precisam bater com a regra de verdade do cartão: texto que
descreve outra conta fica de fora até ser corrigido (o cartão sai sem o botão).

Fora por enquanto, porque a regra do back é outra (ver TODO.md):
- vendas/fatores-meta: o back decompõe em clientes × venda por cliente, não em três fatores;
- equipe-comercial/destaques-mes: "Precisa de apoio" é o menor atingimento, não quem está
  em queda há 3 meses; e podem sair menos de quatro cartões;
- equipe-comercial/rampa: a curva usa os 5 vendedores atuais com melhor atingimento nos
  últimos 6 meses, não "quem começou bem";
- equipe-comercial/mapa-produtividade: o tamanho da bolha é o valor vendido (R$), não o
  volume;
- equipe-comercial/report-equipe: não é o mesmo report do BI (sem Mix, por enquanto);
- clientes/atendimentos-ticket: cita outubro; o mês muda, e a última barra só é projeção
  com o mês em aberto;
- compras/sugestao, compras/compras-mes e compras/volume-prazo: citam números do mockup (o
  caixa mínimo de R$ 500 mil, a mediana de R$ 2,51 mi, os 31 dias dos clientes), e o
  compras-mes fala em orçamento, que o DW não tem;
- carteira/entraram-sairam e carteira/retencao: falam em "primeira compra", e o mart guarda só
  13 meses de vendas; no back, entrou quem comprou depois de 90 dias ou mais sem comprar
  (novo ou de volta), e a safra é o mês dessa entrada.
"""

from collections.abc import Mapping

from app.telas.paineis.contrato import Cartao, TelaPainel

EXPLICACOES: Mapping[TelaPainel, Mapping[str, str]] = {
    "vendas": {
        "andamento-mes": (
            "A régua mostra o mês inteiro: vendido, o que falta no ritmo atual e o que falta "
            "para a meta. O gráfico mostra o acumulado por dia útil; as faixas cinzas são os "
            "dias sem venda."
        ),
        "ritmo-dia": (
            "Cada barra é o que foi vendido num dia útil. A linha cinza é a meta diária "
            "original; a amarela é quanto precisa vender por dia daqui para frente para bater "
            "a meta. Se a amarela está acima da cinza, a empresa está atrasada."
        ),
        "canais": (
            "Mostra a projeção de cada canal contra a soma das metas dos vendedores dele. O "
            "traço na barra é 100% da meta."
        ),
    },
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
    "clientes": {
        "faixas-valor": (
            "Divide os atendimentos pelo valor de cada venda e mostra quanto cada faixa pesa no "
            "movimento e na receita."
        ),
        "curva-abc": (
            "Ordena os itens do que mais vende para o que menos vende. A curva A são os poucos "
            "itens que fazem 80% da receita; a C, os muitos que fazem pouco. Serve para "
            "qualquer negócio: prato, peça, serviço."
        ),
        "cruzamento-abc": (
            "Compara a curva de receita com a curva de margem de cada item. O canto vermelho "
            "são itens que vendem muito e deixam pouco: o primeiro lugar para rever preço ou "
            "custo."
        ),
    },
    "carteira": {
        "matriz-rfv": (
            "Cada cliente ganha uma nota de 1 a 5 em recência (dias desde a última compra), "
            "frequência (pedidos diferentes em 12 meses) e valor (quanto comprou em 12 meses), "
            "pela posição entre todos os clientes: os 20% melhores levam 5. As linhas juntam "
            "frequência e valor; as colunas são a recência. Cada combinação cai num segmento, e "
            "cada segmento tem uma ação."
        ),
        "clientes-segmento": (
            "O segmento e a ação vêm da Matriz RFV. O vendedor é o do cadastro do cliente; quando"
            ' o cadastro está vazio, vale o vendedor da última venda. "Sem comprar" fica âmbar a '
            "partir de 2 vezes o ciclo normal do cliente e vermelho a partir de 3 vezes."
        ),
        "sem-comprar": (
            "O ciclo é a média dos intervalos entre as compras do cliente nos últimos 12 meses; "
            "só tem ciclo quem fez 3 compras ou mais. O alerta começa quando os dias sem comprar "
            "passam de 2 vezes o ciclo; a partir de 3 vezes, a ligação é para hoje. Com 90 dias "
            "sem comprar o cliente sai da carteira ativa e passa para a Inatividade."
        ),
        "inatividade": (
            "Agrupa os clientes pelo tempo desde a última compra e mostra quanto cada grupo "
            "comprava por mês quando estava ativo. Até 90 dias o cliente ainda é da carteira "
            "ativa; depois disso conta como saído."
        ),
        "presenca-cidade": (
            "Mostra onde estão as vendas da empresa, cidade a cidade, pelo endereço do cadastro "
            "do cliente. Compara só as vendas da própria empresa: não é participação no mercado "
            "da cidade."
        ),
        "curva-abc-clientes": (
            "Ordena os clientes do que mais comprou para o que menos comprou em 12 meses. A curva"
            " A são os poucos que fazem 70% da receita; a C, os muitos que fazem pouco. A margem "
            "de cada curva mostra se os grandes compram mais barato."
        ),
        "devolucoes-cliente": (
            "Soma as devoluções de cada cliente nos últimos 3 meses e compara com o que ele "
            "comprou no mesmo período. O motivo principal é o que mais pesou em valor. Âmbar a "
            "partir de 2% das compras; vermelho a partir de 5%."
        ),
    },
    "compras": {
        "concentracao": (
            "Fornecedores do que mais vende para a empresa para o que menos vende, com a "
            "participação de cada um nas compras dos últimos 12 meses e a soma acumulada. Poucos "
            "fornecedores com muito peso dão poder de negociação, mas também risco se um deles "
            "falhar."
        ),
        "negociar-prazo": (
            "Cada 10 dias a mais de prazo deixam no caixa o que a empresa compra do fornecedor em "
            "10 dias, sem custo financeiro. Conta: compras por mês ÷ 30 × 10."
        ),
    },
    "compra-preco": {
        "preco-custo": (
            "Cada linha mostra quanto o preço médio e o custo médio subiram desde o primeiro mês "
            "do gráfico, sempre na mesma cesta de itens: item novo ou que saiu fica fora, para a "
            "troca de mix não parecer reajuste. Quando o custo sobe mais que o preço, a margem "
            "cai, e é isso que a faixa de baixo mostra. Escolhendo um item, o gráfico passa a "
            "mostrar o preço e o custo em reais. O último mês pode estar aberto: vai até o dia "
            "da carga."
        ),
        "itens": (
            "Custo e preço médios do item no mês da carga contra o mesmo mês do ano anterior, e "
            'a variação dos últimos 3 meses. "Efeito na margem" é quanto a margem de hoje rende, '
            "por mês, a mais ou a menos que a de um ano antes, sobre a venda média dos últimos 3 "
            "meses. O fornecedor principal é o de quem o item foi mais comprado em 12 meses. A "
            "lista começa pelo item que mais perdeu em reais."
        ),
        "fornecedores": (
            "Cada bolha é um fornecedor. Para a direita, mais comprado em 12 meses; para cima, "
            "maior alta do custo de compra dos itens que vêm dele. A linha vertical é a mediana "
            "do volume; a horizontal, a alta do custo da empresa no mesmo período. Vermelho: "
            "repassou menos de 55% da alta ao preço; âmbar: de 55% a 90%; azul: 90% ou mais."
        ),
        "margem-alvo": (
            "Preço para o alvo = custo de hoje ÷ (1 − margem-alvo). A margem-alvo de cada seção é "
            "a média dos seus últimos 12 meses. A coluna do custo mostra o caminho inverso: quanto "
            "o custo de compra teria de cair com o preço de hoje. A ordem começa pela seção mais "
            "longe do alvo."
        ),
        "devolucoes-motivo": (
            "Soma o valor das notas de devolução dos últimos 3 meses pelo motivo registrado na "
            "devolução."
        ),
        "devolucoes-produto": (
            "Valor devolvido de cada produto nos últimos 3 meses e quanto isso é do que ele vendeu "
            "no período. Âmbar a partir de 2% das vendas; vermelho a partir de 5%. O motivo "
            "principal é o que mais pesou em valor."
        ),
    },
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
        "geracao-caixa": (
            "Quanto a operação, os investimentos e os financiamentos geraram ou consumiram de "
            "caixa em cada mês que já passou."
        ),
        "fluxo-realizado": (
            "O que entrou e saiu de fato, mês a mês, do saldo inicial ao saldo final."
        ),
    },
    "receber-pagar": {
        "inadimplencia-safra": (
            "Para cada mês de vencimento, mostra quanto ainda estava em aberto um tempo fixo "
            "depois. Assim um mês recente não parece pior só porque ainda não deu tempo de os "
            "clientes pagarem."
        ),
    },
    # a fixture ainda não tem texto para nenhum cartão
    "pessoas": {},
    "estoque": {
        "matriz-bcg": (
            "Cada bolha é uma família dos principais produtos (os que fazem 80% do faturamento "
            "de 12 meses); clique para ver os produtos dela. Para a direita, mais giro: o custo "
            "vendido por mês dividido pelo estoque de hoje a custo. Para cima, mais margem "
            "bruta. O tamanho é o faturamento de 12 meses. As linhas tracejadas são as medianas "
            "de todos os principais produtos e não mudam com os filtros. Com a Seção, só as "
            "famílias dela; com a Classe BCG, os produtos da classe. Produto sem estoque hoje "
            "fica na borda direita."
        ),
        "acoes-bcg": (
            "Quantos dos principais produtos caem em cada quadrante, quanto faturaram em 12 "
            "meses e quanto têm em estoque hoje, a custo. Respeita o filtro de seção. O estoque "
            "fica vermelho quando os Abacaxis passam de 20% do estoque ou quando alguma Estrela "
            "está abaixo do mínimo (menos da metade dos dias ideais de cobertura)."
        ),
        "real-ideal": (
            "A barra é o estoque de hoje, a custo. O traço preto é o ideal: a venda média por "
            "dia (custo vendido em 12 meses ÷ 365) vezes os dias de estoque ideais da empresa. "
            "Azul até o ideal; laranja até 1,5 vez o ideal; vermelho acima disso ou abaixo do "
            "mínimo (metade do ideal). Quando tudo na linha é vendido a peso, os quilos em "
            "estoque vêm embaixo do valor."
        ),
        "saude-estoque": (
            "Zerado: sem saldo. Abaixo do mínimo: cobertura abaixo de metade dos dias ideais. "
            "Ideal: entre o mínimo e 1,5 vez o ideal. Excesso: acima de 1,5 vez o ideal. "
            "Parado: 90 dias ou mais sem venda. Conta todos os produtos com estoque ou venda, "
            "não só os principais."
        ),
        "criticos": (
            "Os principais produtos (curva A do faturamento) com cobertura abaixo de metade dos "
            "dias ideais. O em trânsito são os pedidos de compra ainda sem recebimento; a "
            "segunda linha diz para quantos dias de cobertura o produto vai quando eles "
            "chegarem."
        ),
        "excesso-parados": (
            "Excesso: principal produto com mais de 1,5 vez o ideal; o dinheiro preso é o que "
            "passa do ideal, em reais a custo. Parado: produto com estoque e sem venda há 90 "
            "dias ou mais (vale o estoque inteiro). A ação sai da Classe BCG do produto."
        ),
    },
    # a tela ainda não tem regra (o DW não tem as entregas): os textos da fixture do front
    # entram com ela, conferidos contra a conta de verdade
    "logistica": {},
}


def com_explicacao(tela: TelaPainel, cartoes: list[Cartao]) -> list[Cartao]:
    """Os cartões com o texto do "i" de cada um, quando há texto para o id."""
    textos = EXPLICACOES[tela]
    return [
        c.model_copy(update={"explicacao": textos[c.id]}) if c.id in textos else c for c in cartoes
    ]
