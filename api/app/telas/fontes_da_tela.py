"""As famílias de tabela do mart que cada tela lê, pela rota da tela (`/api/telas/<tela>`).

Prefixos como em app.core.tabelas.da_familia. Servem a duas coisas: a coluna "Usada por" da
aba Prontidão dos dados da Gestão (app/admin/catalogo.py) e o aviso de fonte atrasada no topo
de cada tela (app/telas/moldura.py, `aviso_de_atraso`; auditoria de 16/12/2026, OV-03).
REGRA PROVISÓRIA, tirada dos montadores: se uma tela passar a ler outra tabela, ajuste aqui.
"""

USA: dict[str, tuple[str, ...]] = {
    "visao-geral": ("f_vendas_", "f_metas_", "f_receitas_", "f_despesas_", "f_lancamentos_"),
    "vendas": ("f_vendas_", "f_metas_", "d_bitem_"),
    "equipe-comercial": ("f_vendas_", "f_metas_", "d_vendedor_"),
    "clientes": ("f_vendas_", "d_bitem_"),
    "carteira": ("f_vendas_", "d_cliente_", "d_vendedor_", "f_devolucao_"),
    "resultado": ("f_lancamentos_", "f_orcamento_", "f_despesas_", "f_devolucao_", "f_vendas_"),
    "receber-pagar": ("f_receitas_", "f_despesas_", "d_cliente_", "d_fornecedor_", "d_vendedor_"),
    "fluxo-caixa": ("f_fluxo_", "f_receitas_", "f_despesas_"),
    "pessoas": ("f_folha_", "f_vendas_"),
    "estoque": ("f_estoque_", "f_vendas_", "d_bitem_"),
    "compras": (
        "f_compras_",
        "f_estoque_",
        "f_vendas_",
        "d_bitem_",
        "d_fornecedor_",
        "f_receitas_",
        "f_despesas_",
        "f_fluxo_",
    ),
    "compra-preco": ("f_vendas_", "d_bitem_", "f_compras_", "d_fornecedor_", "f_devolucao_"),
    "logistica": (
        "f_entregas_",
        "d_rotas_",
        "d_veiculos_",
        "d_motorista_",
        "f_vendas_",
        "d_cliente_",
        "f_devolucao_",
        "f_lancamentos_",
        "f_folha_",
    ),
}
