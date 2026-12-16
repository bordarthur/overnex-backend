"""Carga do tipo 'tabela': o Parquet entra em mart.<tabela_destino> com as mesmas colunas.

1. baixa o Parquet e valida a data do snapshot (falhou → para sem tocar no mart);
2. confere as colunas contra a tabela do mart (criada por migration):
   - coluna da tabela que falta no arquivo → falha;
   - coluna nova no arquivo, ainda sem coluna na tabela → ignorada, com aviso;
   se a fonte tem janela de datas (coluna_data + meses_retidos), só seguem as linhas
   dos últimos N meses (ou com a data vazia), antes de qualquer coisa ir ao banco;
   coluna `date` no mart com texto (ou timestamp) no arquivo é convertida aqui, nos
   formatos da janela (janela.datas_da_coluna): formato desconhecido → falha;
   com de_para_colunas, a coluna do mart vem de outra coluna do arquivo (ou fica vazia, se
   saiu do arquivo); daí em diante, tudo usa os nomes do mart;
   arquivo compartilhado (linhas de vários clientes): antes de tudo, ficam só as linhas
   das empresas mapeadas do cliente; valor sem nenhum cliente no mapa → aviso; nenhuma
   linha do cliente → falha;
3. em UMA transação: temp table + COPY; se a fonte tem coluna de empresa, traduz por
   cfg.mapa_empresa (valor sem mapeamento → falha listando); apaga TODAS as linhas do
   cliente na tabela e insere as do arquivo, numeradas em _linha; se a tabela tem modelo
   de resumo (carga/resumo.py), troca também os totais mensais em mart.resumo_mensal,
   calculados sobre o arquivo INTEIRO, antes da janela;
4. commit só se tudo deu certo. Até o commit, o painel vê os dados anteriores.
"""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import psycopg
import pyarrow as pa
import pyarrow.compute as pc
from psycopg import sql

from carga import janela, resumo
from carga.arquivo import Baixar, Progresso, baixar_e_validar_data, listar_valores
from carga.config import Settings
from carga.db import Conexao, copiar
from carga.erros import ErroCarga
from carga.esquema import COLUNAS_SISTEMA
from carga.fontes import Fonte
from carga.validacao import conferir_colunas


def tipos_da_tabela(conn: Conexao, tabela: str) -> dict[str, str]:
    """Coluna → tipo (information_schema.columns.data_type), na ordem da tabela."""
    return {
        r[0]: r[1]
        for r in conn.execute(
            """
            select column_name, data_type
              from information_schema.columns
             where table_schema = 'mart' and table_name = %s
             order by ordinal_position
            """,
            (tabela,),
        ).fetchall()
    }


def converter_datas(dados: pa.Table, colunas: list[str]) -> pa.Table:
    """As `colunas` (date no mart) que vêm em texto ou timestamp no arquivo viram date32.

    Converter aqui, uma vez por carga, poupa a API de interpretar texto em cada leitura.
    """
    for nome in colunas:
        if pa.types.is_date32(dados.schema.field(nome).type):
            continue
        dados = dados.set_column(
            dados.schema.get_field_index(nome), nome, janela.datas_da_coluna(dados, nome)
        )
    return dados


def origem_das_colunas(
    colunas: list[str], de_para: dict[str, str | None], tabela: str
) -> dict[str, str | None]:
    """Coluna do mart → coluna do arquivo (None = fica vazia), pelo de_para_colunas."""
    desconhecidas = [c for c in de_para if c not in colunas]
    if desconhecidas:
        raise ErroCarga(
            f"cfg.fonte_carga.de_para_colunas cita colunas que não existem em mart.{tabela}: "
            f"{', '.join(desconhecidas)}"
        )
    return {c: de_para.get(c, c) for c in colunas}


def no_formato_do_mart(
    dados: pa.Table, origem: dict[str, str | None], tipos: dict[str, str]
) -> pa.Table:
    """As colunas com os nomes do mart; a que saiu do arquivo vem vazia."""
    return pa.table(
        {
            c: dados.column(o)
            if o is not None
            else pa.nulls(dados.num_rows, pa.date32() if tipos[c] == "date" else pa.string())
            for c, o in origem.items()
        }
    )


def empresas_mapeadas(conn: Conexao, cliente_id: UUID) -> tuple[set[str], set[str]]:
    """Os valores de empresa do cliente e os de todos os clientes, em cfg.mapa_empresa."""
    do_cliente: set[str] = set()
    todos: set[str] = set()
    for origem, eh_do_cliente in conn.execute(
        "select empresa_origem, cliente_id = %s from cfg.mapa_empresa", (cliente_id,)
    ).fetchall():
        todos.add(origem)
        if eh_do_cliente:
            do_cliente.add(origem)
    return do_cliente, todos


@dataclass(frozen=True)
class Separacao:
    dados: pa.Table
    descartadas: int
    # valores que não estão no mapa de cliente nenhum (talvez uma unidade sem cadastro)
    sem_cliente: list[str]
    # linhas desses valores
    linhas_sem_cliente: int
    # linhas com a coluna de empresa vazia (não dá para saber de quem são)
    sem_empresa: int


def separar_do_cliente(
    dados: pa.Table, coluna: str, do_cliente: set[str], todos: set[str]
) -> Separacao:
    """Só as linhas cujo valor de `coluna` é uma empresa do cliente."""
    valores = pc.cast(dados.column(coluna), pa.string())
    manter = pc.fill_null(
        pc.is_in(valores, value_set=pa.array(sorted(do_cliente), pa.string())), pa.scalar(False)
    )
    filtrados = dados.filter(manter)
    distintos = [v for v in pc.unique(valores).to_pylist() if v is not None]
    sem_cliente = sorted(v for v in distintos if v not in todos)
    linhas_sem_cliente = (
        len(valores.filter(pc.is_in(valores, value_set=pa.array(sem_cliente, pa.string()))))
        if sem_cliente
        else 0
    )
    return Separacao(
        dados=filtrados,
        descartadas=dados.num_rows - filtrados.num_rows,
        sem_cliente=sem_cliente,
        linhas_sem_cliente=linhas_sem_cliente,
        sem_empresa=valores.null_count,
    )


def _so_do_cliente(
    conn: Conexao, fonte: Fonte, coluna: str, dados: pa.Table, progresso: Progresso
) -> pa.Table:
    do_cliente, todos = empresas_mapeadas(conn, fonte.cliente_id)
    if not do_cliente:
        raise ErroCarga(
            f"arquivo compartilhado, mas o cliente {fonte.cliente_id} não tem nenhuma empresa "
            "em cfg.mapa_empresa"
        )
    sep = separar_do_cliente(dados, coluna, do_cliente, todos)
    if sep.dados.num_rows == 0:
        raise ErroCarga(
            f"nenhuma linha do arquivo tem em {coluna} uma empresa do cliente "
            f"{fonte.cliente_id} (cfg.mapa_empresa: {listar_valores(sorted(do_cliente))})"
        )
    aviso = f"arquivo compartilhado: {sep.descartadas} linhas de outras empresas descartadas"
    if sep.sem_cliente:
        aviso += (
            f"; {coluna} sem cliente em cfg.mapa_empresa (descartadas): "
            f"{listar_valores(sep.sem_cliente)}"
        )
        # pendência em contagens: os códigos podem ser de outra empresa (ficam no aviso)
        n = len(sep.sem_cliente)
        progresso.pendencias.append(
            f"{n} {'unidade' if n == 1 else 'unidades'} do arquivo sem cadastro em nenhuma "
            f"empresa ({sep.linhas_sem_cliente} linhas fora da carga)"
        )
    if sep.sem_empresa:
        aviso += f"; {sep.sem_empresa} linhas sem {coluna} (descartadas)"
        progresso.pendencias.append(
            f"{sep.sem_empresa} linhas sem a unidade preenchida (fora da carga)"
        )
    progresso.avisos.append(aviso)
    return sep.dados


def carregar(
    conn: Conexao,
    settings: Settings,
    fonte: Fonte,
    baixar: Baixar,
    progresso: Progresso,
) -> None:
    tabela = fonte.tabela_destino
    if not tabela:
        raise ErroCarga("fonte do tipo 'tabela' sem tabela_destino em cfg.fonte_carga")

    tipos = tipos_da_tabela(conn, tabela)
    destino = list(tipos)
    if not destino:
        raise ErroCarga(
            f"a tabela mart.{tabela} não existe: crie com uma migration "
            "(o inventário do bucket sugere o SQL)"
        )
    if any(c not in destino for c in COLUNAS_SISTEMA):
        raise ErroCarga(f"mart.{tabela} não é uma tabela de dados (faltam colunas de sistema)")
    colunas = [c for c in destino if c not in COLUNAS_SISTEMA]
    if fonte.coluna_empresa and fonte.coluna_empresa not in colunas:
        raise ErroCarga(
            f"coluna de empresa {fonte.coluna_empresa!r} (cfg.fonte_carga.coluna_empresa) "
            f"não existe em mart.{tabela}"
        )

    if fonte.coluna_data and fonte.coluna_data not in colunas:
        raise ErroCarga(
            f"coluna de data {fonte.coluna_data!r} (cfg.fonte_carga.coluna_data) "
            f"não existe em mart.{tabela}"
        )

    origem = origem_das_colunas(colunas, fonte.de_para_colunas, tabela)
    lidas = list(dict.fromkeys(o for o in origem.values() if o is not None))

    arquivo = baixar_e_validar_data(conn, settings, fonte, baixar, progresso)

    nomes = arquivo.schema_arrow.names
    conferir_colunas(nomes, lidas)
    novas = [c for c in nomes if c not in lidas]
    if novas:
        progresso.avisos.append(
            f"colunas novas no arquivo, ainda sem coluna em mart.{tabela} (ignoradas): "
            f"{', '.join(novas)}"
        )

    dados = no_formato_do_mart(arquivo.read(columns=lidas), origem, tipos)
    if fonte.arquivo_compartilhado and fonte.coluna_empresa:
        dados = _so_do_cliente(conn, fonte, fonte.coluna_empresa, dados, progresso)
    # antes da janela: o resumo mensal usa o arquivo inteiro
    totais = _resumo(tabela, colunas, fonte, dados, progresso)
    if fonte.coluna_data and fonte.meses_retidos and progresso.data_snapshot:
        dados, fora, inicio, fim = janela.filtrar(
            dados,
            fonte.coluna_data,
            progresso.data_snapshot,
            fonte.meses_retidos,
            meses_fechados=fonte.meses_fechados,
        )
        if fim is None:
            progresso.avisos.append(
                f"janela de {fonte.meses_retidos} meses em {fonte.coluna_data}: "
                f"{fora} linhas antes de {inicio:%d/%m/%Y} ficaram de fora"
            )
        else:
            ultimo_dia = fim - timedelta(days=1)
            progresso.avisos.append(
                f"janela de {fonte.meses_retidos} meses fechados em {fonte.coluna_data} "
                f"({inicio:%d/%m/%Y} a {ultimo_dia:%d/%m/%Y}): "
                f"{fora} linhas fora do período ficaram de fora"
            )
    dados = converter_datas(dados, [c for c in colunas if tipos[c] == "date"])
    try:
        progresso.linhas_gravadas = _gravar(conn, fonte, tabela, colunas, dados, totais, progresso)
    except psycopg.errors.DataError as exc:
        raise ErroCarga(
            f"valor incompatível com o tipo de uma coluna de mart.{tabela}: {exc}"
        ) from exc


def _resumo(
    tabela: str,
    colunas: list[str],
    fonte: Fonte,
    dados: pa.Table,
    progresso: Progresso,
) -> list[resumo.Total] | None:
    """Totais mensais do arquivo inteiro; None se a tabela não tem modelo de resumo.

    Falha no resumo não derruba a carga da tabela: vira aviso e o resumo anterior fica. Vira
    também pendência, para a Gestão mostrar que o detalhe e o resumo ficaram de cargas
    diferentes (auditoria de 16/12/2026, OV-04: bloquear a troca ainda está a decidir).
    """

    def falhou(motivo: str) -> None:
        progresso.avisos.append(f"resumo mensal não calculado: {motivo}")
        progresso.pendencias.append(
            "resumo mensal não calculado: os totais por mês continuam os da carga anterior"
        )

    try:
        modelo = resumo.modelo_da_tabela(tabela, fonte.colunas_modelo)
    except ErroCarga as exc:
        falhou(str(exc))
        return None
    if modelo is None:
        return None
    faltando = [c for c in modelo.colunas if c not in colunas]
    if faltando:
        falhou(f"faltam em mart.{tabela} as colunas {faltando}")
        return None
    try:
        return resumo.calcular(dados, modelo, fonte.coluna_empresa)
    except ErroCarga as exc:
        falhou(str(exc))
        return None


def _gravar(
    conn: Conexao,
    fonte: Fonte,
    tabela: str,
    colunas: list[str],
    dados: pa.Table,
    totais: list[resumo.Total] | None,
    progresso: Progresso,
) -> int:
    alvo = sql.Identifier("mart", tabela)
    lista = sql.SQL(", ").join(sql.Identifier(c) for c in colunas)

    with conn.transaction():
        # Mesmos tipos da tabela de destino, sem as restrições.
        conn.execute(
            sql.SQL(
                "create temp table tmp_dados on commit drop as "
                "select _linha, {lista} from {alvo} with no data"
            ).format(lista=lista, alvo=alvo)
        )
        copiar(
            conn,
            sql.SQL("tmp_dados (_linha, {lista})").format(lista=lista),
            dados.select(colunas),
            numerar=True,
        )

        if fonte.coluna_empresa:
            col = sql.Identifier(fonte.coluna_empresa)
            sem_mapa = [
                r[0]
                for r in conn.execute(
                    sql.SQL(
                        """
                        select distinct t.{col}
                          from tmp_dados t
                         where not exists (
                                select 1 from cfg.mapa_empresa m
                                 where m.cliente_id = %s and m.empresa_origem = t.{col})
                         order by 1
                        """
                    ).format(col=col),
                    (fonte.cliente_id,),
                ).fetchall()
            ]
            if sem_mapa:
                raise ErroCarga(
                    f"{fonte.coluna_empresa} sem mapeamento em cfg.mapa_empresa para o cliente "
                    f"{fonte.cliente_id}: {listar_valores(sem_mapa)}"
                )
            empresa: sql.Composable = sql.SQL("m.empresa_id")
            juncao: sql.Composable = sql.SQL(
                "join cfg.mapa_empresa m"
                " on m.cliente_id = %(cliente)s and m.empresa_origem = t.{col}"
            ).format(col=col)
        else:
            empresa = sql.SQL("null::uuid")
            juncao = sql.SQL("")

        # TODAS as linhas do cliente nesta tabela saem; as do arquivo entram.
        conn.execute(
            sql.SQL("delete from {alvo} where _cliente_id = %s").format(alvo=alvo),
            (fonte.cliente_id,),
        )
        colunas_t = sql.SQL(", ").join(sql.Identifier("t", c) for c in colunas)
        gravadas = conn.execute(
            sql.SQL(
                "insert into {alvo} (_linha, _cliente_id, _empresa_id, {lista}) "
                "select t._linha, %(cliente)s, {empresa}, {colunas_t} from tmp_dados t {juncao}"
            ).format(alvo=alvo, lista=lista, empresa=empresa, colunas_t=colunas_t, juncao=juncao),
            {"cliente": fonte.cliente_id},
        ).rowcount

        # o resumo troca na mesma transação: tabela e resumo sempre do mesmo arquivo
        if totais is not None and progresso.data_snapshot is not None:
            n = resumo.gravar(
                conn,
                fonte.cliente_id,
                tabela,
                totais,
                progresso.data_snapshot,
                progresso.avisos,
            )
            progresso.avisos.append(f"resumo mensal: {n} totais gravados")
        return gravadas
